"""limits.json と文書の数値がずれていないかを確かめる。python -m unittest claude/skills/visual-explain/tests/test_limits.py"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = json.loads((ROOT / 'limits.json').read_text(encoding='utf-8'))


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class LimitsInDocsTest(unittest.TestCase):
    def test_skill_md(self):
        c, h, s = LIMITS['chat'], LIMITS['hook'], LIMITS['sheet']
        text = read('SKILL.md')
        for phrase in (
            f"会話の目安は {c['lines']} 行・{c['chars']} 字・{c['items']} 項目・要判断 {c['decisions']} 問",
            f"hook の上限 ({h['lines']} 行・{h['chars']} 字・{h['bullets']} 項目)",
            f"段落が {s['paragraph']} 字超・本文 {s['per_figure']} 字ごとに図 1 枚",
            f"本文の文章が {s['prose']} 字以内",
        ):
            self.assertIn(phrase, text)

    def test_sheet_input(self):
        h, s, f = LIMITS['hook'], LIMITS['sheet'], LIMITS['figure']
        text = read('references/sheet-input.md')
        for phrase in (
            f"段落・箇条書き 1 つが {s['paragraph']} 字超",
            f"本文の文章 {s['per_figure']} 字ごとに図",
            f"結論 (タイトル) {s['title']} 字超",
            f"箇条書き {h['bullets']} 個まで",
            f"本文は {s['prose']} 字",
            f"表のセルと項目の内容・`対応:` は {s['cell']} 字",
            f"箱 {f['boxes']} 個まで、赤 (`!`) {f['red']} 個まで",
        ):
            self.assertIn(phrase, text)

    def test_scripts_read_limits(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('choose_form', ROOT / 'scripts' / 'choose-form.py')
        cf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cf)
        self.assertEqual((cf.CHAT_LINES, cf.CHAT_CHARS, cf.CHAT_ITEMS), (LIMITS['chat']['lines'], LIMITS['chat']['chars'], LIMITS['chat']['items']))


class SplitReferencesTest(unittest.TestCase):
    def test_every_figure_type_has_a_file(self):
        for kind in ('compare', 'stats', 'flow', 'bars', 'sequence', 'graph', 'nest', 'grid'):
            text = read(f'references/figures/{kind}.md')
            self.assertIn(f'```{kind}', text)


if __name__ == '__main__':
    unittest.main()
