#!/usr/bin/env python3
"""visual-explain — 報告シートをヘッドレスのブラウザで描画し、見た目の崩れを捕まえる。

  python render-check.py <sheet.html>

new-sheet.py が生成のたびに呼ぶ (--no-render か環境変数 VISUAL_EXPLAIN_RENDER=off で省く)。単体でも動く。
  - 図の文字が箱からはみ出していないか (狭い幅で描画し、SVG の text と、それを囲む最小の rect を比べる)
  - 狭い幅 (500px) でページが横にはみ出していないか
  - 狭い幅で図が limits.json の min_scale より縮み、文字が読めない大きさになっていないか
  - 冒頭の図が PC 幅 (1280x900) の最初の画面に収まるか
  - 最初の画面のスクリーンショットを PC 幅と狭い幅で撮る。警告が出たときは、節をすべて開いてページ全体を撮る
測るのは雛形 (templates/sheet.html) の中のスクリプトで、URL に #render-check が付いたときだけ動く。
ブラウザは環境変数 VISUAL_EXPLAIN_BROWSER、PATH の msedge / chrome / chromium、既定のインストール先の順に探す。
見つからなければ何もせず、検査を省いたことだけを返す。標準ライブラリのみ。
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PHONE = (500, 900)   # ヘッドレスの Edge / Chrome は窓幅を 500px 未満にできない (それより狭いと撮った画面と配置の幅がずれる)
DESKTOP = (1280, 900)
TIMEOUT = 30
SHOT_MAX = 6000      # 警告が出たときに撮る画面の高さの上限
_FIGURE = json.loads((Path(__file__).resolve().parent.parent / 'limits.json').read_text(encoding='utf-8'))['figure']
FIG_W, MIN_SCALE = _FIGURE['width'], _FIGURE['min_scale']
CANDIDATES = [
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
]


def find_browser():
    env = os.environ.get('VISUAL_EXPLAIN_BROWSER')
    if env:
        return env if Path(env).exists() else None
    for name in ('msedge', 'microsoft-edge', 'google-chrome', 'chrome', 'chromium', 'chromium-browser'):
        found = shutil.which(name)
        if found:
            return found
    return next((p for p in CANDIDATES if Path(p).exists()), None)


def shot_dir() -> Path:
    d = Path(tempfile.gettempdir()) / 'report-sheets' / 'shots'
    d.mkdir(parents=True, exist_ok=True)
    return d


def launch(browser, size, extra, url, profile):
    args = [browser, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
            '--hide-scrollbars', f'--user-data-dir={profile}', f'--window-size={size[0]},{size[1]}',
            *extra, url]
    return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def measured(out: bytes):
    m = re.search(r'<pre id="render-check">(.*?)</pre>', out.decode('utf-8', 'replace'), flags=re.S)
    try:
        return json.loads(html.unescape(m.group(1)))
    except (AttributeError, ValueError):
        return None


def remove_profiles(path):
    # Edge の子プロセスが、起動元の終了後もしばらくプロファイルを開いている。
    deadline = time.monotonic() + 10
    while True:
        try:
            shutil.rmtree(path)
            return
        except OSError as exc:
            if isinstance(exc, FileNotFoundError) and not Path(path).exists():
                return
            # 子プロセスがファイルを更新している間は、削除中にファイルが増減することもある。
            if getattr(exc, 'winerror', None) not in (2, 3, 32, 33, 145) or time.monotonic() >= deadline:
                raise
        time.sleep(0.1)


def check(path, need_shots=True):
    """(警告の一覧, スクリーンショットの一覧, 省いた理由) を返す。省いたときは理由だけが入る。

    need_shots=False のときは、まず DOM 計測の 2 プロセスだけを走らせ、警告が出たときだけ画面を撮る。
    """
    if os.environ.get('VISUAL_EXPLAIN_RENDER') == 'off':
        return [], [], 'VISUAL_EXPLAIN_RENDER=off'
    browser = find_browser()
    if not browser:
        return [], [], 'Edge / Chrome が見つからない'
    path = Path(path).resolve()
    url = path.as_uri()
    shots = [shot_dir() / f'{path.stem}.{name}.png' for name in ('desktop', 'phone')]
    for s in shots:
        s.unlink(missing_ok=True)   # 前回の写真を今回のものと取り違えない
    tmp = tempfile.mkdtemp(prefix='ve-render-')
    try:
        # まず計測の 2 起動だけを並べて走らせる。通常のシートで崩れが無ければ撮影の 2 起動を省ける
        procs = [launch(browser, PHONE, ['--virtual-time-budget=3000', '--dump-dom'], url + '#render-check', f'{tmp}/a')]
        # PC 幅で測るのは冒頭の図の下端だけなので、節より前に図の無いシートでは起動しない
        has_figure = re.search(r'<svg\b|class="mermaid"', path.read_text(encoding='utf-8').split('<div class="block"')[0])
        if has_figure:
            procs.append(launch(browser, DESKTOP, ['--virtual-time-budget=3000', '--dump-dom'], url + '#render-check', f'{tmp}/e'))
        if need_shots:
            procs += [
                launch(browser, DESKTOP, [f'--screenshot={shots[0]}'], url, f'{tmp}/b'),
                launch(browser, PHONE, [f'--screenshot={shots[1]}'], url, f'{tmp}/c'),
            ]
        outs = []
        for p in procs:
            try:
                outs.append(p.communicate(timeout=TIMEOUT)[0])
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                outs.append(b'')

        def measure(out, size, profile):
            data = measured(out)
            if data is not None:
                return data
            # 初回の起動が遅いと、測る前に DOM が書き出されることがある。1 回だけ測り直す
            p = launch(browser, size, ['--virtual-time-budget=6000', '--dump-dom'], url + '#render-check', profile)
            try:
                return measured(p.communicate(timeout=TIMEOUT)[0])
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                return None

        data = measure(outs[0], PHONE, f'{tmp}/d')
        wide = measure(outs[1], DESKTOP, f'{tmp}/f') if has_figure else None
        warns = []
        if data is not None:
            warns = [
                (f'描画: 図 {b["fig"]} の「{b["text"]}」が図の枠から {b["over"]}px はみ出す — 言葉か図の幅を見直す'
                 if b.get('clip') else
                 f'描画: 図 {b["fig"]} の「{b["text"]}」が箱から {b["over"]}px はみ出す — 箱の言葉を短くする')
                for b in data.get('boxes', [])
            ]
            for s in data.get('scales', []):
                if s['scale'] < MIN_SCALE - 0.01:
                    warns.append(f'描画: 幅 {data.get("width", PHONE[0])}px で図 {s["fig"]} が {s["scale"]:.0%} に縮み、文字が'
                                 f' {14 * s["scale"]:.0f}px になる — 図を {FIG_W}px 以内で描く (横に並ぶ箱を減らすか縦に積む)')
            if data.get('pageOverflow'):
                warns.append(f'描画: 幅 {data.get("width", PHONE[0])}px でページが横に {data["pageOverflow"]}px はみ出す — 長いコードや表を確かめる')
            if wide and wide.get('firstFigureBottom', 0) > wide.get('height', DESKTOP[1]):
                warns.append(f'描画: 冒頭の図の下端が {wide["firstFigureBottom"]}px で、最初の画面 ({wide["height"]}px) に収まらない'
                             ' — 図の行を減らすか、図を分けて残りを自由な節へ移す')
            if warns:
                # 節は畳んで出るので、撮るときは開き、警告の箇所が写るようページの高さまで伸ばす
                # 窓の高さには枠の分が入り、ページが写る高さはそれより低い。測ったときの差を足さないと下端が切れる
                frame = PHONE[1] - data.get('height', PHONE[1])
                tall = min(max(data.get('pageHeight', 0) + frame, PHONE[1]), SHOT_MAX)
                url += '#render-open'
                shot_procs = [
                    launch(browser, (DESKTOP[0], tall), [f'--screenshot={shots[0]}'], url, f'{tmp}/g'),
                    launch(browser, (PHONE[0], tall), [f'--screenshot={shots[1]}'], url, f'{tmp}/h'),
                ]
                for sp in shot_procs:
                    try:
                        sp.communicate(timeout=TIMEOUT)
                    except subprocess.TimeoutExpired:
                        sp.kill()
                        sp.wait()
    finally:
        remove_profiles(tmp)
    if data is None:
        return [], [], 'ブラウザから測定結果を受け取れなかった'
    return warns, [s for s in shots if s.exists()], None


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    warns, shots, skipped = check(sys.argv[1])
    lines = [f'描画検査を省いた: {skipped}'] if skipped else []
    lines += [f'??  {w}' for w in warns] + [f'画面 {s}' for s in shots]
    if not skipped and not warns:
        lines.append('OK  描画の崩れなし')
    msg = '\n'.join(lines)
    try:
        print(msg)
    except UnicodeEncodeError:
        sys.stdout.buffer.write(msg.encode('utf-8', 'replace') + b'\n')
    sys.exit(1 if warns else 0)


if __name__ == '__main__':
    main()
