#!/usr/bin/env python3
"""場面を書いた Markdown から、字幕付きの解説動画 (mp4) を作る。

HyperFrames (npx) で描画する。Node.js 22 以降と ffmpeg が要る。入力の書式は references/video.md。
mp4 のほかに、全場面のコマを並べた PNG (目視用) と、同じ場面をブラウザで再生する HTML を書き出す。
Orca の会話は <video> を読み込めないので、会話にはこの HTML を貼る。
"""
import argparse
import html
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
MAX_SECONDS = 30


def parse(text: str):
    title, scenes = '', []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('# ') and not title:
            title = line[2:].strip()
        elif line.startswith('## '):
            scenes.append({'head': line[3:].strip(), 'boxes': [], 'caption': ''})
        elif not scenes:
            raise ValueError(f'最初の ## より前に書けるのはタイトル (# ) だけ: {line}')
        elif line.startswith('> '):
            scenes[-1]['caption'] += line[2:].strip()
        elif scenes[-1]['boxes']:
            raise ValueError(f'箱の行は 1 場面に 1 行: {line}')
        else:
            scenes[-1]['boxes'] = [b.strip() for b in re.split(r'->|→', line)]
    if not title:
        raise ValueError('1 行目に「# タイトル」が要る')
    if not 1 <= len(scenes) <= MAX_SCENES:
        raise ValueError(f'場面 (## ) は 1〜{MAX_SCENES} 個にする: {len(scenes)} 個ある')
    for s in scenes:
        if not s['caption']:
            raise ValueError(f'場面「{s["head"]}」に字幕 (> ) が無い')
        if len(s['caption']) > 80:
            raise ValueError(f'場面「{s["head"]}」の字幕が {len(s["caption"])} 字ある。80 字までにして場面を分ける')
        if len(s['boxes']) > MAX_BOXES:
            raise ValueError(f'場面「{s["head"]}」の箱が {len(s["boxes"])} 個ある。{MAX_BOXES} 個までにする')
        # 日本語の字幕を読み終える時間 (約 7 字/秒) に、箱が出る時間を足す
        s['dur'] = round(1.8 + len(s['caption']) / 7 + 0.4 * len(s['boxes']), 1)
    total = sum(s['dur'] for s in scenes)
    if total > MAX_SECONDS:
        raise ValueError(f'動画が {total:.1f} 秒になる。{MAX_SECONDS} 秒までに収まるよう、場面を減らすか字幕を短くする')
    return title, scenes


def composition(title: str, scenes) -> str:
    e = html.escape
    parts, anim, t = [], [], 0.0
    for i, s in enumerate(scenes):
        boxes = []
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
</script></body></html>''' % (t, '\n'.join(parts), '\n'.join(anim))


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
  t = Math.min(2, total); show(); t = 0;
})();
</script>'''


def player(comp: str) -> str:
    return comp.replace('</head>', PLAYER_CSS + '</head>').replace('</body>', PLAYER_JS + '</body>')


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
    a = ap.parse_args()
    text = sys.stdin.buffer.read().decode('utf-8-sig') if a.source == '-' else Path(a.source).read_text(encoding='utf-8-sig')
    try:
        title, scenes = parse(text)
    except ValueError as err:
        sys.exit(f'NG  {err}')

    npx = find('npx', 'Node.js 22 以降を入れる')
    ffmpeg = find('ffmpeg', 'winget install --id Gyan.FFmpeg --exact で入れる')

    scratch = os.environ.get('ORCA_CHAT_SCRATCH_DIR')
    out = a.out or (Path(scratch) if scratch else Path(tempfile.gettempdir(), 'report-sheets'))
    out.mkdir(parents=True, exist_ok=True)
    stem = f'{a.name}-{uuid.uuid4().hex[:4]}'
    mp4, frames, page = (out.resolve() / f'{stem}{x}' for x in ('.mp4', '-frames.png', '.html'))

    with tempfile.TemporaryDirectory(prefix='explain-video-', ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        (work / 'index.html').write_text(composition(title, scenes), encoding='utf-8')
        (work / 'hyperframes.json').write_text('{}', encoding='utf-8')
        (work / 'meta.json').write_text(json.dumps({'id': stem, 'name': stem}), encoding='utf-8')
        run([npx, '--yes', HYPERFRAMES, 'render', '-o', str(mp4)], cwd=work)

        # 各場面の終わり近く (要素が出そろった時点) を 1 コマずつ抜き、1 枚に並べる
        t = 0.0
        for i, s in enumerate(scenes):
            t += s['dur']
            run([ffmpeg, '-y', '-ss', f'{t - 0.3:.2f}', '-i', str(mp4), '-frames:v', '1',
                 '-vf', 'scale=640:-1', str(work / f'f{i:02}.png')])
        cols = min(3, len(scenes))
        run([ffmpeg, '-y', '-i', str(work / 'f%02d.png'), '-frames:v', '1',
             '-vf', f'tile={cols}x{-(-len(scenes) // cols)}:padding=8:color=gray', str(frames)])

    page.write_text(player(composition(title, scenes)), encoding='utf-8')

    print(f'動画: {mp4}  ({sum(s["dur"] for s in scenes):.0f} 秒, {mp4.stat().st_size / 1e6:.1f} MB)')
    print(f'コマ: {frames}  <- Read で見て、文字切れと重なりが無いか確かめる')
    if scratch and page.parent == Path(scratch).resolve():
        quoted = title.replace('"', "'")
        print(f'会話に貼る行: ::orca-visual{{file="{page.name}" title="{quoted}"}}')
    else:
        print(f'再生ページ: {page}')


if __name__ == '__main__':
    main()
