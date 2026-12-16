"""new-video.py の単体テスト。python -m unittest claude/skills/visual-explain/tests/test_new_video.py"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('new_video', ROOT / 'scripts' / 'new-video.py')
nv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nv)

SEQ = """# 二重保存
## 応答が届かない
画面 | API | DB
画面 -> API | 保存を依頼
API -> DB | 記事を書く
API -x 画面 | !応答
> 書き込みは成功し、応答だけ届きません。
"""


class ParseTest(unittest.TestCase):
    def test_flow_scene(self):
        title, scenes = nv.parse('# t\n## 流れ\nA -> !B -> C\n> 字幕です。\n')
        self.assertEqual(title, 't')
        self.assertEqual(scenes[0]['boxes'], ['A', '!B', 'C'])
        self.assertEqual(scenes[0]['messages'], [])

    def test_sequence_scene(self):
        _, scenes = nv.parse(SEQ)
        s = scenes[0]
        self.assertEqual(s['actors'], ['画面', 'API', 'DB'])
        self.assertEqual([(m['src'], m['dst'], m['lost'], m['key']) for m in s['messages']],
                         [(0, 1, False, False), (1, 2, False, False), (1, 0, True, True)])
        self.assertEqual(s['messages'][2]['label'], '応答')

    def test_sequence_errors(self):
        cases = {
            '画面 | API\n画面 -> DB | 保存': '主体に無い',
            '画面 | API\n画面 -> 画面 | 保存': '同じ',
            '画面 | API\n画面 -> API | 保存 | 注釈': '注釈',
            '画面 | API\n画面 -> API | ' + 'あ' * 15: '14 字',
            '画面 | API\n画面 API 保存': '送り手 -> 受け手',
            '画面 | API | DB | 鍵 | 外\n画面 -> API | 保存': '2〜4 個',
            '画面 | API\n' + '画面 -> API | 保存\n' * 6: '1〜5 行',
            'A -> B\nC -> D': '1 行にする',
        }
        for body, message in cases.items():
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, message):
                nv.parse(f'# t\n## 場面\n{body}\n> 字幕。\n')

    def test_duration_counts_messages_and_cap(self):
        _, scenes = nv.parse(SEQ)
        caption = len('書き込みは成功し、応答だけ届きません。')
        self.assertEqual(scenes[0]['dur'], round(1.8 + caption / 7 + 0.8 * 3, 1))
        long = '# t\n' + ''.join(f'## s{i}\n画面 | API\n' + '画面 -> API | 保存\n' * 5 + f'> {"あ" * 40}\n' for i in range(4))
        with self.assertRaisesRegex(ValueError, '30 秒'):
            nv.parse(long)


class CompositionTest(unittest.TestCase):
    def test_lost_message_stops_midway_with_mark(self):
        _, scenes = nv.parse(SEQ)
        page = nv.composition('二重保存', scenes)
        lost = re.search(r'<div id="s0m2" class="msg key lost to-left"[^>]*width:(\d+)px">.*?</div>', page)
        self.assertIsNotNone(lost)
        self.assertIn('class="mark"', lost.group(0))
        width = int(lost.group(1))
        self.assertIn(f'{{width:{width * .55:.0f},', page)

    def test_player_seeks_to_hash_time(self):
        page = nv.player(nv.composition(*nv.parse(SEQ)))
        self.assertIn('id="root"', page)
        self.assertIn(r'/[#&]t=([\d.]+)/', page)


if __name__ == '__main__':
    unittest.main()
