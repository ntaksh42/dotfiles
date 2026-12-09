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
        page, warns = self.warns('```compare', '# 上限を広げて差し戻しが減る', '行数 | 5 行 -> !7 行', '字数 | 300 字 -> 400 字', '```')
        self.assertEqual(page.count('<g class="changed">'), 1)
        self.assertEqual(page.count('<g class="after">'), 1)
        self.assertIn('✓</text>', page)
        self.assertFalse([w for w in warns if '焦点' in w], warns)

    def test_compare_without_focus_warns(self):
        _, warns = self.warns('```compare', '# 上限を広げて差し戻しが減る', '行数 | 5 -> 7', '字数 | 300 -> 400', '```')
        self.assertTrue([w for w in warns if 'compare の図に焦点が無い' in w], warns)

    def test_single_change_is_focus(self):
        page, _ = self.warns('```compare', '行数 | 5 -> 7', '表 | 不可', '```')
        self.assertIn('<g class="changed">', page)

    def test_topic_caption_warns(self):
        _, warns = self.warns('```flow', '# 今回の変更', '段: a -> !b', '```')
        self.assertTrue([w for w in warns if '題名止め' in w], warns)
        _, warns = self.warns('```flow', '# 保存すると記事が 2 件できる', '段: a -> !b', '```')
        self.assertFalse([w for w in warns if '題名止め' in w], warns)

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


if __name__ == '__main__':
    unittest.main()
