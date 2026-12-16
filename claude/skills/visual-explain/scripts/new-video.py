#!/usr/bin/env python3
"""場面を書いた Markdown から、字幕付きの解説動画を作る。

既定では、ブラウザで再生する HTML と、全場面のコマを並べた PNG (目視用) だけを書き出す。
Orca の会話は <video> を読み込めないので、会話にはこの HTML を貼る。
--mp4 を付けると HyperFrames (npx) で mp4 も描画する。Node.js 22 以降と ffmpeg が要り、1〜数分かかる。
入力の書式は references/video.md。
"""
import argparse
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HYPERFRAMES = 'hyperframes@0.10.46'
MAX_SCENES = 12
MAX_BOXES = 5
MAX_ACTORS = 4
MAX_MESSAGES = 5
MAX_LABEL = 14
MAX_SECONDS = 30
SEQ_W = 1680          # やり取りの図の幅 (画面 1920px から左右の余白を引いた幅)
SEQ_TOP, SEQ_ROW = 144, 90
MESSAGE = re.compile(r'^(.+?)\s*(->|→|-x)\s*(.+?)\s*\|\s*(.+)$')


def figure(scene):
    """場面の図の行を、流れ (boxes) か、やり取り (actors と messages) として読む。"""
    lines, head = scene.pop('lines'), scene['head']
    scene.update(boxes=[], actors=[], messages=[])
    if not lines:
        return
    if not any('|' in line for line in lines):
        if len(lines) > 1:
            raise ValueError(f'場面「{head}」の流れの図は 1 行にする。やり取りなら 1 行目に「主体 | 主体」を書く')
        scene['boxes'] = [b.strip() for b in re.split(r'->|→', lines[0])]
        if len(scene['boxes']) > MAX_BOXES:
            raise ValueError(f'場面「{head}」の箱が {len(scene["boxes"])} 個ある。{MAX_BOXES} 個までにする')
        return
    actors = [a.strip() for a in lines[0].split('|')]
    if MESSAGE.match(lines[0]) or not 2 <= len(actors) <= MAX_ACTORS or not all(actors):
        raise ValueError(f'場面「{head}」のやり取りは、1 行目に主体を「画面 | API | DB」のように 2〜{MAX_ACTORS} 個並べる')
    if not 1 <= len(lines) - 1 <= MAX_MESSAGES:
        raise ValueError(f'場面「{head}」のやり取りは 1〜{MAX_MESSAGES} 行にする: {len(lines) - 1} 行ある')
    for line in lines[1:]:
        m = MESSAGE.match(line)
        if not m:
            raise ValueError(f'場面「{head}」のやり取りは「送り手 -> 受け手 | 言葉」と書く (届かないなら -x): {line}')
        src, arrow, dst, label = m.groups()
        if '|' in label:
            raise ValueError(f'場面「{head}」のやり取りに注釈は書けない。説明は字幕 (> ) に書く: {line}')
        for name in (src, dst):
            if name not in actors:
                raise ValueError(f'場面「{head}」の「{name}」が 1 行目の主体に無い: {line}')
        if src == dst:
            raise ValueError(f'場面「{head}」の送り手と受け手が同じ: {line}')
        key = label.startswith('!')
        label = label.lstrip('!').strip()
        if len(label) > MAX_LABEL:
            raise ValueError(f'場面「{head}」のやり取りの言葉が {len(label)} 字ある。{MAX_LABEL} 字までにする: {label}')
        scene['messages'].append({'src': actors.index(src), 'dst': actors.index(dst),
                                  'lost': arrow == '-x', 'key': key, 'label': label})
    scene['actors'] = actors


def parse(text: str):
    title, scenes = '', []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('# ') and not title:
            title = line[2:].strip()
        elif line.startswith('## '):
            scenes.append({'head': line[3:].strip(), 'lines': [], 'caption': ''})
        elif not scenes:
            raise ValueError(f'最初の ## より前に書けるのはタイトル (# ) だけ: {line}')
        elif line.startswith('> '):
            scenes[-1]['caption'] += line[2:].strip()
        else:
            scenes[-1]['lines'].append(line)
    for s in scenes:
        figure(s)
    if not title:
        raise ValueError('1 行目に「# タイトル」が要る')
    if not 1 <= len(scenes) <= MAX_SCENES:
        raise ValueError(f'場面 (## ) は 1〜{MAX_SCENES} 個にする: {len(scenes)} 個ある')
    for s in scenes:
        if not s['caption']:
            raise ValueError(f'場面「{s["head"]}」に字幕 (> ) が無い')
        if len(s['caption']) > 80:
            raise ValueError(f'場面「{s["head"]}」の字幕が {len(s["caption"])} 字ある。80 字までにして場面を分ける')
        # 日本語の字幕を読み終える時間 (約 7 字/秒) に、箱が出る時間か、やり取りが届く時間を足す
        s['dur'] = round(1.8 + len(s['caption']) / 7 + 0.4 * len(s['boxes']) + 0.8 * len(s['messages']), 1)
    total = sum(s['dur'] for s in scenes)
    if total > MAX_SECONDS:
        raise ValueError(f'動画が {total:.1f} 秒になる。{MAX_SECONDS} 秒までに収まるよう、場面を減らすか字幕を短くする')
    return title, scenes


def sequence(i, s, t, e):
    """やり取りの図。主体の箱と縦の線を置き、依頼の玉が送り手から受け手へ飛ぶ。届かない依頼は途中で ✕ になる。"""
    n = len(s['actors'])
    xs = [SEQ_W * (k + .5) / n for k in range(n)]
    height = SEQ_TOP + SEQ_ROW * (len(s['messages']) - 1) + 40
    parts, anim = [], [f'tl.fromTo("#s{i} .actor, #s{i} .life",{{opacity:0}},{{opacity:1,duration:.3,stagger:.08}},{t + .5:.2f});']
    for k, (x, name) in enumerate(zip(xs, s['actors'])):
        parts.append(f'<div class="actor" style="left:{x - 140:.0f}px">{e(name)}</div>'
                     f'<i class="life" style="left:{x - 1.5:.0f}px;height:{height - 84}px"></i>')
    for j, m in enumerate(s['messages']):
        a, b = xs[m['src']], xs[m['dst']]
        width, right = abs(b - a), b > a
        reach = width * (.55 if m['lost'] else 1)
        side = 'left' if right else 'right'
        cls = 'msg' + (' key' if m['key'] else '') + (' lost' if m['lost'] else '') + (' to-right' if right else ' to-left')
        mark = f'<b class="mark" style="{side}:{reach - 22:.0f}px">✕</b>' if m['lost'] else ''
        parts.append(f'<div id="s{i}m{j}" class="{cls}" style="left:{min(a, b):.0f}px;top:{SEQ_TOP + SEQ_ROW * j}px;width:{width:.0f}px">'
                     f'<i class="line" style="{side}:0"></i><span class="label" style="{side}:0;width:{reach:.0f}px">{e(m["label"])}</span>'
                     f'<i class="packet" style="{side}:-14px"></i>{mark}</div>')
        t0, q = t + .9 + .8 * j, f'#s{i}m{j}'
        move = reach if right else -reach
        anim += [f'tl.fromTo("{q} .packet",{{opacity:0}},{{opacity:1,duration:.08}},{t0:.2f});',
                 f'tl.fromTo("{q} .packet",{{x:0}},{{x:{move:.0f},duration:.5,ease:"power1.inOut"}},{t0:.2f});',
                 f'tl.fromTo("{q} .line",{{width:0}},{{width:{reach:.0f},duration:.5,ease:"power1.inOut"}},{t0:.2f});',
                 f'tl.to("{q} .packet",{{opacity:0,duration:.15}},{t0 + .55:.2f});',
                 f'tl.fromTo("{q} .label",{{opacity:0}},{{opacity:1,duration:.25}},{t0 + .4:.2f});']
        if m['lost']:
            anim.append(f'tl.fromTo("{q} .mark",{{opacity:0,scale:.3}},{{opacity:1,scale:1,duration:.25}},{t0 + .5:.2f});')
    return f'<div class="seq" style="height:{height}px">{"".join(parts)}</div>', anim


def composition(title: str, scenes) -> str:
    e = html.escape
    parts, anim, t = [], [], 0.0
    for i, s in enumerate(scenes):
        boxes, seq_anim = [], []
        if s['actors']:
            markup, seq_anim = sequence(i, s, t, e)
            boxes.append(markup)
        for n, b in enumerate(s['boxes']):
            if n:
                boxes.append('<i class="arrow">→</i>')
            key = b.startswith('!')
            boxes.append(f'<div class="box{" key" if key else ""}">{e(b.lstrip("!"))}</div>')
        parts.append(
            f'<section id="s{i}" class="clip scene" data-start="{t:.1f}" data-duration="{s["dur"]}" data-track-index="0">'
            f'<p class="meta">{e(title)}<span>{i + 1} / {len(scenes)}</span></p>'
            f'<h1>{e(s["head"])}</h1><div class="flow">{"".join(boxes)}</div>'
            f'<p class="caption">{e(s["caption"])}</p></section>')
        anim.append(f'tl.fromTo("#s{i} h1",{{opacity:0,y:30}},{{opacity:1,y:0,duration:.5}},{t:.2f});')
        if s['boxes']:
            anim.append(f'tl.fromTo("#s{i} .flow > *",{{opacity:0,y:24}},{{opacity:1,y:0,duration:.35,stagger:.2}},{t + .5:.2f});')
        anim += seq_anim
        anim.append(f'tl.fromTo("#s{i} .caption",{{opacity:0}},{{opacity:1,duration:.4}},{t + .4:.2f});')
        t = round(t + s['dur'], 1)
    return '''<!doctype html>
<html lang="ja"><head><meta charset="UTF-8">
<meta name="viewport" content="width=1920, height=1080">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1920px;height:1080px;overflow:hidden;background:#f7f5f0}
#root{position:relative;width:100%%;height:100%%;color:#23211d;font-family:"Yu Gothic UI","Meiryo",sans-serif}
.scene{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;padding:64px 120px 70px;background:#f7f5f0}
.meta{align-self:stretch;display:flex;justify-content:space-between;font-size:30px;color:#77716a}
h1{margin-top:60px;font-size:76px;line-height:1.3;text-align:center}
.flow{flex:1;display:flex;align-items:center;justify-content:center;gap:28px;width:100%%}
.box{flex:0 1 340px;min-width:0;padding:38px 26px;border:4px solid #c9c2b6;border-radius:22px;background:#fff;font-size:42px;line-height:1.45;text-align:center;overflow-wrap:anywhere}
.box.key{border-color:#c2410c;color:#9a3412;background:#fff7ed;font-weight:700}
.arrow{font-style:normal;font-size:54px;color:#a39b8e}
.seq{position:relative;flex:none;width:%dpx}
.actor{position:absolute;top:0;width:280px;padding:14px 0;border:4px solid #c9c2b6;border-radius:18px;background:#fff;font-size:38px;text-align:center}
.life{position:absolute;top:84px;border-left:3px dashed #c9c2b6}
.msg{position:absolute;height:4px;color:#77716a}
.msg.key{color:#c2410c}
.msg .line{position:absolute;top:0;height:4px;background:currentColor}
.msg.to-right:not(.lost) .line::after,.msg.to-left:not(.lost) .line::after{content:"";position:absolute;top:-10px;border-top:12px solid transparent;border-bottom:12px solid transparent}
.msg.to-right .line::after{right:-4px;border-left:22px solid currentColor}
.msg.to-left .line::after{left:-4px;border-right:22px solid currentColor}
.msg .label{position:absolute;bottom:14px;font-size:34px;line-height:1.3;text-align:center;white-space:nowrap;color:#23211d}
.msg.key .label{color:#9a3412;font-weight:700}
.msg .packet{position:absolute;top:-12px;width:28px;height:28px;border-radius:50%%;background:currentColor;opacity:0}
.msg .mark{position:absolute;top:-32px;width:44px;font-size:52px;line-height:1;text-align:center;color:#c2410c}
.caption{max-width:1500px;padding:24px 42px;border-radius:18px;background:#23211d;color:#fff;font-size:44px;line-height:1.55;text-align:center}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="%s" data-width="1920" data-height="1080">
%s
</div>
<script>
window.__timelines = window.__timelines || {};
const tl = gsap.timeline({ paused: true });
%s
window.__timelines["main"] = tl;
tl.seek(0);
</script></body></html>''' % (SEQ_W, t, '\n'.join(parts), '\n'.join(anim))


PLAYER_CSS = '''<style>
html,body{width:auto;height:auto;overflow:visible;background:transparent}
#stage{position:relative;width:100%;aspect-ratio:16/9;overflow:hidden;border-radius:8px;background:#f7f5f0;cursor:pointer}
#root{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0}
#bar{display:flex;align-items:center;gap:10px;padding-top:8px;font:13px sans-serif;color:var(--foreground,#171717)}
#bar button{min-width:6.5em;padding:4px 10px;font:inherit;color:inherit;background:transparent;border:1px solid var(--border,#d4d4d4);border-radius:6px;cursor:pointer}
#bar input{flex:1;min-width:0}
#bar output{min-width:5.5em;text-align:right;font-variant-numeric:tabular-nums}
</style>'''

PLAYER_JS = '''<script>
(function () {
  var root = document.getElementById('root'), total = Number(root.dataset.duration);
  if (typeof gsap === 'undefined') {
    root.outerHTML = '<p style="padding:24px;border:1px solid;border-radius:8px">動画の部品 (GSAP) を CDN から読めず、再生できない。ネットワークを確かめる。</p>';
    return;
  }
  var stage = document.createElement('div'); stage.id = 'stage';
  root.before(stage); stage.appendChild(root);
  var bar = document.createElement('div'); bar.id = 'bar';
  bar.innerHTML = '<button type="button"></button><input type="range" min="0" step="0.05" aria-label="再生位置"><output></output>';
  stage.after(bar);
  var btn = bar.querySelector('button'), seek = bar.querySelector('input'), out = bar.querySelector('output');
  var scenes = root.querySelectorAll('.scene'), t = 0, playing = false, last = 0;
  seek.max = total;
  function show() {
    scenes.forEach(function (s) {
      var a = Number(s.dataset.start), b = a + Number(s.dataset.duration);
      s.style.visibility = t >= a && (t < b || b >= total - .01) ? 'visible' : 'hidden';
    });
    tl.seek(t); seek.value = t;
    out.textContent = Math.floor(t) + ' / ' + Math.round(total) + ' 秒';
    btn.textContent = playing ? '一時停止' : t >= total ? 'もう一度' : '▶ 再生';
  }
  function tick(now) {
    if (!playing) return;
    t = Math.min(total, t + Math.max(0, now - last) / 1000); last = Math.max(last, now);
    if (t >= total) playing = false;
    show();
    if (playing) requestAnimationFrame(tick);
  }
  function toggle() {
    playing = !playing;
    if (playing) { if (t >= total) t = 0; last = performance.now(); requestAnimationFrame(tick); }
    show();
  }
  btn.onclick = stage.onclick = toggle;
  seek.oninput = function () { playing = false; t = Number(seek.value); show(); };
  new ResizeObserver(function () { root.style.transform = 'scale(' + stage.clientWidth / 1920 + ')'; }).observe(stage);
  var at = /[#&]t=([\\d.]+)/.exec(location.hash);
  if (at) { t = Number(at[1]); bar.style.display = 'none'; show(); return; }
  t = Math.min(2, total); show(); t = 0;
})();
</script>'''


def player(comp: str) -> str:
    return comp.replace('</head>', PLAYER_CSS + '</head>').replace('</body>', PLAYER_JS + '</body>')


def frame_sheet(page: Path, scenes, png: Path, work: Path):
    """各場面の終わり近く (要素が出そろった時点) のコマを、ヘッドレスのブラウザで 1 枚に並べて撮る。撮れなければ理由を返す。"""
    spec = importlib.util.spec_from_file_location('render_check', Path(__file__).with_name('render-check.py'))
    rc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rc)
    browser = rc.find_browser()
    if not browser:
        return 'Edge / Chrome が見つからない'
    cols, t, cells = min(3, len(scenes)), 0.0, []
    for s in scenes:
        t += s['dur']
        cells.append(f'<div><iframe src="{page.as_uri()}#t={t - .3:.2f}" width="1920" height="1080"></iframe></div>')
    rows = -(-len(scenes) // cols)
    sheet = work / 'frames.html'
    sheet.write_text('<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#888;display:grid;'
                     f'grid-template-columns:repeat({cols},640px);gap:8px;padding:8px}}div{{width:640px;height:360px;overflow:hidden}}'
                     'iframe{border:0;transform:scale(.3333);transform-origin:0 0}</style>' + ''.join(cells), encoding='utf-8')
    size = (cols * 648 + 8, rows * 368 + 8)
    proc = rc.launch(browser, size, ['--virtual-time-budget=8000', f'--screenshot={png}'], sheet.as_uri(), work / 'profile')
    try:
        proc.communicate(timeout=rc.TIMEOUT * 2)
    except subprocess.TimeoutExpired:
        proc.kill()
        return 'ブラウザが時間内に終わらなかった'
    return None if png.exists() else 'コマを撮れなかった'


def run(cmd, cwd=None):
    env = {**os.environ, 'HYPERFRAMES_TELEMETRY': '0', 'DO_NOT_TRACK': '1'}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit(f'NG  {Path(cmd[0]).stem} が失敗した:\n{(r.stdout + r.stderr)[-3000:]}')


def find(name: str, hint: str) -> str:
    found = shutil.which(name)
    # winget で入れた直後は、起動済みの端末の PATH に Links が無い
    if not found and os.environ.get('LOCALAPPDATA'):
        links = Path(os.environ['LOCALAPPDATA'], 'Microsoft', 'WinGet', 'Links')
        found = shutil.which(name, path=str(links))
        if found:
            os.environ['PATH'] += os.pathsep + str(links)
    if not found:
        sys.exit(f'NG  {name} が無い。{hint}')
    return found


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('source', help='場面の Markdown。- なら標準入力')
    ap.add_argument('--name', default='video', help='ファイル名の頭 (英数字とハイフン)')
    ap.add_argument('--out', type=Path, help='書き出すディレクトリ')
    ap.add_argument('--mp4', action='store_true', help='mp4 も描画する (HyperFrames と ffmpeg が要る)')
    a = ap.parse_args()
    text = sys.stdin.buffer.read().decode('utf-8-sig') if a.source == '-' else Path(a.source).read_text(encoding='utf-8-sig')
    try:
        title, scenes = parse(text)
    except ValueError as err:
        sys.exit(f'NG  {err}')

    if a.mp4:
        npx = find('npx', 'Node.js 22 以降を入れる')
        find('ffmpeg', 'winget install --id Gyan.FFmpeg --exact で入れる')

    scratch = os.environ.get('ORCA_CHAT_SCRATCH_DIR')
    out = a.out or (Path(scratch) if scratch else Path(tempfile.gettempdir(), 'report-sheets'))
    out.mkdir(parents=True, exist_ok=True)
    stem = f'{a.name}-{uuid.uuid4().hex[:4]}'
    mp4, frames, page = (out.resolve() / f'{stem}{x}' for x in ('.mp4', '-frames.png', '.html'))

    page.write_text(player(composition(title, scenes)), encoding='utf-8')
    seconds = sum(s['dur'] for s in scenes)
    with tempfile.TemporaryDirectory(prefix='explain-video-', ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        skipped = frame_sheet(page, scenes, frames, work)
        # mp4 の描画が失敗しても HTML で渡せるよう、先に場所を出す
        if skipped:
            print(f'??  コマの目視を省いた ({skipped})。報告に見た目は未検証と書く')
        else:
            print(f'コマ: {frames}  <- Read で見て、文字切れと重なりが無いか確かめる')
        if scratch and page.parent == Path(scratch).resolve():
            quoted = title.replace('"', "'")
            print(f'会話に貼る行: ::orca-visual{{file="{page.name}" title="{quoted}"}}  ({seconds:.0f} 秒)')
        else:
            print(f'再生ページ: {page}  ({seconds:.0f} 秒)')
        if a.mp4:
            sys.stdout.flush()
            (work / 'index.html').write_text(composition(title, scenes), encoding='utf-8')
            (work / 'hyperframes.json').write_text('{}', encoding='utf-8')
            (work / 'meta.json').write_text(json.dumps({'id': stem, 'name': stem}), encoding='utf-8')
            run([npx, '--yes', HYPERFRAMES, 'render', '-o', str(mp4)], cwd=work)
            print(f'動画: {mp4}  ({mp4.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
