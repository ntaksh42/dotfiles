"""figures.py の単体テスト。python -m unittest claude/skills/visual-explain/tests/test_figures.py

シートに組み込んだときの検査は test_new_sheet.py に置き、ここでは図の関数を直接呼ぶ。
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('sheet_figures', ROOT / 'scripts' / 'figures.py')
fig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fig)


class FiguresTest(unittest.TestCase):
    def test_wrap_keeps_words(self):
        for text, width in (('効果と手間の 4 象限', 130), ('案を横並びのカード', 130), ('箱は 7 個まで', 90), ('visual-explain', 110)):
            lines = fig.wrap(text, width, split_long=True)
            self.assertTrue(all(len(l) > 1 for l in lines), lines)
        self.assertIn('カード', fig.wrap('案を横並びのカード', 130)[-1])
        self.assertEqual(fig.wrap('visual-explain', 110, split_long=True), ['visual-', 'explain'])

    def test_short_chain_is_horizontal(self):
        chain = fig.graph('a -> b -> c')
        self.assertEqual(len(set(re.findall(r'<rect x="[^"]+" y="([^"]+)"', chain))), 1)

    def test_grid_marks_state(self):
        grid = fig.grid('a | 済\nb | 未実施\nc | 失敗')
        for part in ('cell-done', '✓ 済', 'cell-todo', '○ 未実施', 'cell-fail'):
            self.assertIn(part, grid)


if __name__ == '__main__':
    unittest.main()
