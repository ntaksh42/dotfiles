"""render-check.py と、図の書式の誤りに添える作例の単体テスト。ブラウザを起動するテストは、見つかったときだけ走る。"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = load('render_check', 'scripts/render-check.py')
ns = load('new_sheet_for_render', 'scripts/new-sheet.py')

OVERFLOW = '''# 対応不要 | 描画検査の試験
試す。

```svg
<svg viewBox="0 0 600 120" xmlns="http://www.w3.org/2000/svg"><rect x="10" y="10" width="100" height="40"/><text x="60" y="35" text-anchor="middle">とても長い言葉が箱から出る</text></svg>
```
'''


class MeasuredTest(unittest.TestCase):
    def test_reads_result_from_dumped_dom(self):
        dom = b'<html><body><pre id="render-check">{&quot;width&quot;:492,&quot;boxes&quot;:[],&quot;pageOverflow&quot;:0}</pre></body></html>'
        self.assertEqual(rc.measured(dom), {'width': 492, 'boxes': [], 'pageOverflow': 0})

    def test_missing_result_is_none(self):
        self.assertIsNone(rc.measured(b'<html></html>'))

    def test_off_skips(self):
        os.environ['VISUAL_EXPLAIN_RENDER'] = 'off'
        try:
            warns, shots, skipped = rc.check('x.html')
        finally:
            del os.environ['VISUAL_EXPLAIN_RENDER']
        self.assertEqual((warns, shots), ([], []))
        self.assertIn('off', skipped)

    def test_template_has_probe(self):
        self.assertIn("location.hash === '#render-check'", (ROOT / 'templates' / 'sheet.html').read_text(encoding='utf-8'))


class FigureExampleTest(unittest.TestCase):
    def test_error_carries_example(self):
        with self.assertRaises(ns.InputError) as cm:
            ns.fence_html('bars', 'ラベルだけ')
        self.assertIn('正しい例 (references/figures/bars.md)', str(cm.exception))
        self.assertIn('```bars', str(cm.exception))

    def test_every_type_has_example(self):
        for kind in ns.FIG.RENDER:
            self.assertIn(f'```{kind}', ns.figure_example(kind), kind)


class SheetWithUnavailableBrowserTest(unittest.TestCase):
    def test_returns_sheet_when_browser_cannot_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            browser = Path(tmp) / 'not-a-browser.exe'
            browser.write_bytes(b'not an executable')
            out = Path(tmp) / 'report.html'
            result = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/new-sheet.py'), '-', '--out', str(out)],
                input=sheet('```flow', '確認する -> !結果を見る', '```'),
                encoding='utf-8', capture_output=True,
                env={**os.environ, 'PYTHONUTF8': '1', 'VISUAL_EXPLAIN_RENDER': 'on',
                     'VISUAL_EXPLAIN_BROWSER': str(browser)},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(out.resolve().as_uri(), result.stdout)
            self.assertIn('見た目は未検証', result.stdout)
            self.assertNotIn('OK  不備なし', result.stdout)
            self.assertTrue(out.is_file())


checker = load('check_sheet_for_render', 'assets/check-sheet.py')


def sheet(*lines):
    return '\n'.join(('# 対応不要 | x',) + lines) + '\n'


class FigureClarityTest(unittest.TestCase):
    def warns(self, *lines):
        page = ns.build(sheet(*lines), 'R')
        return page, checker.check_sheet(page)[1]

    def test_compare_focus_only_on_marked_row(self):
        page, _ = self.warns('```compare', '# 上限を広げて差し戻しが減る', '行数 | 5 行 -> !7 行', '字数 | 300 字 -> 400 字', '```')
        self.assertEqual(page.count('<g class="changed">'), 1)
        self.assertEqual(page.count('<g class="after">'), 1)
        self.assertIn('✓</text>', page)

    def test_single_change_is_focus(self):
        page, _ = self.warns('```compare', '行数 | 5 -> 7', '表 | 不可', '```')
        self.assertIn('<g class="changed">', page)

    def test_numbers_and_key_badge(self):
        page, _ = self.warns('```flow', '# 237 行が 120 行に減る', '段: 読む -> !120 行', '```')
        self.assertIn('<tspan class="num">120</tspan>', page)
        self.assertNotIn('<tspan class="num">237</tspan>', page)   # 見出しの数字は目立たせない
        self.assertIn('<g class="badge">', page)


@unittest.skipUnless(rc.find_browser() and os.environ.get('VISUAL_EXPLAIN_RENDER') != 'off', 'Edge / Chrome が無い')
class BrowserTest(unittest.TestCase):
    def test_detects_text_overflowing_its_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = ns.build(OVERFLOW, 'test')
            path = Path(tmp) / 'overflow.html'
            path.write_text(page, encoding='utf-8')
            warns, shots, skipped = rc.check(path, need_shots=False)
        self.assertIsNone(skipped)
        self.assertTrue(any('はみ出す' in w for w in warns), warns)
        self.assertEqual(len(shots), 2)

    def test_detects_text_clipping_viewbox(self):
        clipped = sheet('```svg', '<svg viewBox="0 0 240 80" xmlns="http://www.w3.org/2000/svg"><g class="key"><line x1="10" y1="40" x2="100" y2="40"/><text x="160" y="45">枠の右端からはみ出す長い文字</text></g></svg>', '```')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'clipped.html'
            path.write_text(ns.build(clipped, 'test'), encoding='utf-8')
            warns, _, _ = rc.check(path, need_shots=False)
        self.assertTrue(any('図の枠から' in w for w in warns), warns)

    def test_first_figure_must_fit_first_screen(self):
        tall = sheet('```svg', '<svg viewBox="0 0 600 1600" xmlns="http://www.w3.org/2000/svg"><g class="key"><rect x="10" y="10" width="100" height="40"/></g></svg>', '```')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tall.html'
            path.write_text(ns.build(tall, 'test'), encoding='utf-8')
            warns, _, _ = rc.check(path)
        self.assertTrue(any('最初の画面' in w for w in warns), warns)

    def test_figure_in_folded_section_is_measured(self):
        svg = '<svg viewBox="0 0 {0} {1}" xmlns="http://www.w3.org/2000/svg"><rect x="10" y="10" width="60" height="40"/><text x="14" y="34">{2}</text></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'folded.html'
            path.write_text(ns.build(sheet('## 図 | 要約', '```svg', svg.format(600, 1600, '長い文字の並'), '```'), 'test'), encoding='utf-8')
            warns, _, _ = rc.check(path, need_shots=False)
        self.assertTrue(any('箱から' in w for w in warns), warns)
        self.assertFalse(any('最初の画面' in w for w in warns), warns)   # 畳んだ節の図は冒頭の図ではない

    def test_comment_in_closed_section_is_marked(self):
        out = self.run_in_page(sheet('## 原因 | 要約', '再試行は 3 回まで。'), """
    var block = document.querySelector('.block'), fold = block.querySelector('details'); fold.open = true;
    range(block.querySelector('p')); await wait(400); here.click(); type('5 回にして'); fold.open = false;
    out.marked = getComputedStyle(fold.querySelector('summary'), '::after').content;
    document.querySelector('.quoted-comment .quote-head button').click(); out.left = block.classList.contains('has-notes');""")
        self.assertIn('返答あり', out['marked'])
        self.assertFalse(out['left'])

    def test_choice_in_closed_section_is_marked(self):
        out = self.run_in_page('# 要対応 | x\n## 項目 | 要約\n- p: q\n  対応: r\n', """
    var block = document.querySelector('.block'), pick = block.querySelector('.item-ask button');
    pick.click(); out.marked = block.classList.contains('has-notes');
    pick.click(); out.left = block.classList.contains('has-notes');""")
        self.assertEqual((out['marked'], out['left']), (True, False))

    def test_jump_link_opens_the_folded_item(self):
        out = self.run_in_page('# 要対応 | x\n## 項目 | 要約\n- [優先] p: q\n- [優先] r: s\n', """
    var fold = document.querySelector('.block > details'); out.before = fold.open;
    location.hash = '#item-1'; await wait(300); out.after = fold.open;""")
        self.assertEqual((out['before'], out['after']), (False, True))

    def run_in_page(self, src, script):
        """シートを開いてスクリプトを動かし、script が out に入れた値を返す。"""
        probe = """<script>addEventListener('load', async function () {
  var out = {}, wait = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: function (t) { out.reply = t; return Promise.resolve(); } } });
  var here = document.querySelector('.quote-btn');
  function range(el) { var r = document.createRange(); r.selectNodeContents(el); getSelection().removeAllRanges(); getSelection().addRange(r); }
  function type(text) { var t = document.activeElement; t.value = text; t.dispatchEvent(new Event('input')); }
  function hit(el) { var b = el.getBoundingClientRect(); el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1, clientX: b.left + 4, clientY: b.top + 4 })); }
  try { """ + script + """ } catch (e) { out.error = String(e); }
  var pre = document.createElement('pre'); pre.id = 'render-check'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
});</script></body>"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / 'page.html'
            path.write_text(ns.build(src, 'test').replace('</body>', probe), encoding='utf-8')
            proc = rc.launch(rc.find_browser(), rc.DESKTOP, ['--virtual-time-budget=6000', '--dump-dom'], path.as_uri(), f'{tmp}/profile')
            try:
                out = rc.measured(proc.communicate(timeout=60)[0])
            finally:
                proc.kill()
        self.assertIsNotNone(out)
        self.assertNotIn('error', out)
        return out

    def test_comment_on_selected_text_and_figure_box(self):
        src = sheet('```flow', '保存する -> !検査する', '```', '## 要判断: 上限', '推奨: 5 回 — 短い', '他案: 8 回 — 長い / 遅い',
                    '## 原因', '再試行は 3 回まで。', '', '別の段落。')
        out = self.run_in_page(src, """
    document.querySelector('.block[data-title="原因"] details').open = true;
    var p = document.querySelector('.block[data-title="原因"] p');
    range(p); await wait(400); out.shown = !here.hidden; here.click();
    out.after = p.nextElementSibling.className; type('5 回にして');
    var box = Array.from(document.querySelectorAll('.lead svg text')).find(function (t) { return t.textContent.indexOf('検査する') >= 0; });
    hit(box); out.figShown = !here.hidden; here.click(); type('先にやる');
    var alt = document.querySelector('.choice.alt');
    range(alt); hit(alt); out.dragPicked = alt.classList.contains('picked');
    getSelection().removeAllRanges(); hit(alt); out.clickPicked = alt.classList.contains('picked');
    document.querySelector('.reply-bar button').click(); await wait(50); out.first = out.reply;
    document.querySelectorAll('.quoted-comment .quote-head button').forEach(function (b) { b.click(); });
    out.left = document.querySelectorAll('.quoted-comment, svg .quoted').length; out.bar = document.querySelector('.reply-bar').hidden;""")
        self.assertTrue(out['shown'] and out['figShown'], out)
        self.assertIn('quoted-comment', out['after'])
        self.assertIn('コメント:\n- 図の「検査する」: 先にやる\n- 「原因」の「再試行は 3 回まで。」: 5 回にして', out['first'])
        self.assertFalse(out['dragPicked'])   # 案の文を選んだだけでは、案を選んだことにしない
        self.assertTrue(out['clickPicked'])
        self.assertEqual((out['left'], out['bar']), (0, True))

    def test_same_words_in_two_cells_are_separate(self):
        out = self.run_in_page(sheet('## 原因', '| 箇所 | 状態 |', '|---|---|', '| 保存 | 未対応 |', '| 検査 | 未対応 |'), """
    document.querySelector('.block details').open = true;
    var cells = document.querySelectorAll('tbody tr td:last-child');
    range(cells[0]); await wait(400); window.dispatchEvent(new Event('scroll')); out.kept = !here.hidden; here.click(); type('A');
    range(cells[1]); await wait(400); here.click(); type('B');
    range(cells[1]); await wait(400); here.click(); out.boxes = document.querySelectorAll('.quoted-comment').length;
    document.querySelector('.reply-bar button').click(); await wait(50);""")
        self.assertTrue(out['kept'])
        self.assertEqual(out['boxes'], 2)   # 同じ場所をもう一度選んだときは増やさない
        self.assertIn('「原因」の「保存」の行の「未対応」: A', out['reply'])
        self.assertIn('「原因」の「検査」の行の「未対応」: B', out['reply'])


if __name__ == '__main__':
    unittest.main()
