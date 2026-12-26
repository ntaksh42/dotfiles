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

    def test_figures_fit_width(self):
        # 狭い枠で縮んでも文字が読めるよう、どの図も FIG_W 以内で描く
        samples = {
            'flow': 'a -> b -> c -> d -> e -> !f',
            'graph': 'a -> b\nb -> c\nb -> d\nb -> e\nb -> f',
            'bars': 'とても長い名前の項目 | 10 回\n短い | 3 回',
            'sequence': 'a | b | c | d\na -> b | x\nc -> d | y',
        }
        for kind, code in samples.items():
            width = float(re.search(r'viewBox="0 0 ([\d.]+)', fig.RENDER[kind](code)).group(1))
            self.assertLessEqual(width, fig.FIG_W, kind)

    def test_compare_fits_a_narrow_report(self):
        output = fig.compare('利用者への結果 | 例外で終了 -> !リンクと未検証を表示')
        width = int(re.search(r'viewBox="0 0 (\d+)', output).group(1))
        minimum = int(re.search(r'min-width:(\d+)px', output).group(1))
        self.assertEqual(minimum, round(width * fig.MIN_SCALE))
        self.assertLessEqual(minimum, 390 - 2 * 14)  # シートの左右に 14px ずつ余白がある

    def test_compare_draws_amounts_as_bars(self):
        out = fig.compare('小 | 40ms -> 20ms\n大 | 200ms -> !50ms')
        widths = [int(w) for w in re.findall(r'class="bar"[^>]*? width="(\d+)"', out)]
        self.assertAlmostEqual(widths[0] / widths[2], 40 / 200, delta=0.02)   # 単位が同じ行は同じ目盛り
        self.assertEqual(out.count('class="bar"'), 4)
        for boxes in ('a | 5 行 -> 7 字', 'a | 5 行 -> なし', 'a | 5 -> 7\nb | 不可', 'a | 0 件 -> 0 件', '状態 | 200 -> 500',
                      '@列 キャッシュを使わないとき | 使うとき\na | 5 ms -> 7 ms'):
            self.assertNotIn('class="bar"', fig.compare(boxes), boxes)

    def test_screen_draws_windows_and_marks(self):
        out = fig.screen('# 題\n@前\n[件名] (保存)*2\n一覧\n- !!件名 | 重複\n@後\n[件名] !(~保存中)\n> $ run')
        self.assertEqual(out.count('class="ui-window"'), 2)
        self.assertEqual((out.count('<g class="key">'), out.count('<g class="changed">'), out.count('class="badge"')), (1, 1, 2))
        self.assertIn('×2', out)
        self.assertIn('class="ui-code"', out)
        self.assertNotIn('!!', out)
        self.assertLessEqual(float(re.search(r'viewBox="0 0 ([\d.]+)', out).group(1)), fig.FIG_W)

    def test_screen_counts_only_red_marks(self):
        self.assertNotIn('class="key"', fig.screen('@a\n> echo !!\n> echo !!\n> echo !!'))

    def test_screen_rejects_bad_input(self):
        for code in ('[a]', '@前', '@a\nx\n@b\nx\n@c\nx', '@a\n(x) y', '@a\n[' + 'あ' * 40 + ']', '@a' + '\nx' * 10,
                     '@a\n- !!x\n- !!y\n- !!z', '@a\nx\n@b\n- 件名 | ' + '札' * 20):
            with self.assertRaises(ValueError, msg=code):
                fig.screen(code)

    def test_grid_rejects_two_cells_on_a_line(self):
        with self.assertRaises(ValueError):
            fig.grid('a | 済 | b | 未')

    def test_compare_reads_pipe_as_before_after(self):
        compare = fig.compare('条件 | 何でも | !同じ要素だけ\nid | 新しい id | 渡した id')
        self.assertNotIn('|', re.sub(r'<[^>]+>', '', compare))
        self.assertNotIn('変化なし', compare)
        self.assertIn('class="key"', compare.replace('class="changed"', 'class="key"'))

    def test_unicode_arrow_is_read(self):
        self.assertEqual(len(re.findall(r'<rect ', fig.flow('a → b → c'))), 3)
        self.assertEqual(len(re.findall(r'<rect ', fig.graph('a → b'))), 2)
        self.assertNotIn('変化なし', fig.compare('a | x → y'))

    def test_compare_rejects_three_values(self):
        for code in ('a | x -> y -> z', 'a | x | y | z'):
            with self.assertRaises(ValueError):
                fig.compare(code)

    def test_long_chain_folds_instead_of_stacking(self):
        chain = fig.graph('a -> b\nb -> c\nc -> d\nd -> e')
        self.assertEqual(len(set(re.findall(r'<rect x="[^"]+" y="([^"]+)"', chain))), 2)

    def test_long_text_widens_boxes(self):
        flow = fig.flow('とても長い説明の箱でここに長い文章を書いてしまったケース -> 次')
        self.assertGreater(float(re.search(r'viewBox="0 0 ([\d.]+)', flow).group(1)), 380)

    def test_single_tile_is_centered(self):
        for svg in (fig.stats('1 件 | a'), fig.grid('a | 済')):
            x, w = (float(v) for v in re.search(r'<rect x="([^"]+)" y="[^"]+" width="([^"]+)"', svg).groups())
            self.assertAlmostEqual(x + w / 2, fig.FIG_W / 2, delta=2)

    def test_stats_rejects_swapped_value_and_label(self):
        with self.assertRaisesRegex(ValueError, '「!\\$3 \\| 出力単価」'):
            fig.stats('!出力単価 | $3')

    def test_grid_does_not_repeat_mark(self):
        self.assertNotIn('✓ ✓', fig.grid('a | ✓ 済\nb | 済'))

    def test_long_flow_folds(self):
        rows = set(re.findall(r'<rect x="[^"]+" y="([^"]+)"', fig.flow('a -> b -> c -> d -> e')))
        self.assertEqual(len(rows), 2)

    def test_labeled_long_chain_folds(self):
        chain = fig.graph('a -> b | x\nb -> c | y\nc -> d | z')
        self.assertEqual(len(set(re.findall(r'<rect x="[^"]+" y="([^"]+)"', chain))), 2)
        self.assertIn('>y</text>', chain)   # 段をまたぐ矢印の言葉も残す

    def test_nest_leaves_share_a_row(self):
        nest = fig.nest('root\n  sub\n    a\n  b\n  c')
        widths = [float(w) for w in re.findall(r'<rect x="[^"]+" y="[^"]+" width="([^"]+)"', nest)]
        self.assertLess(widths[-1], widths[0] / 2)

    def test_grid_marks_state(self):
        grid = fig.grid('a | 済\nb | 未実施\nc | 失敗')
        for part in ('cell-done', '✓ 済', 'cell-todo', '○ 未実施', 'cell-fail'):
            self.assertIn(part, grid)

    def test_graph_draws_return_arrow_for_loop(self):
        svg = fig.graph('保存 -> 検査\n検査 -> 完了 | 成功\n検査 -> 再試行 | 失敗\n再試行 -> 保存 | 戻る')
        self.assertIn('class="back"', svg)
        self.assertEqual(float(re.search(r'viewBox="0 0 ([\d.]+)', svg).group(1)) <= fig.FIG_W, True)
        for body in ('a -> a', 'a -> b\nb -> a\nb -> b'):
            with self.assertRaises(ValueError):
                fig.graph(body)

    def test_graph_cluster_wraps_members_and_rejects_intruders(self):
        svg = fig.graph('@枠 検査層: 検査, 判定\n入力 -> 検査\n検査 -> 判定\n判定 -> 完了')
        self.assertIn('class="cluster"', svg)
        with self.assertRaises(ValueError):
            fig.graph('@枠 枠: 入力, 完了\n入力 -> 検査\n検査 -> 完了')
        with self.assertRaises(ValueError):
            fig.graph('@枠 枠: 入力, 無い\n入力 -> 検査')

    def test_bars_reference_line(self):
        svg = fig.bars('@基準 上限 | 100 回\n今 | 158 回\n後 | 88 回')
        self.assertIn('class="ref"', svg)
        self.assertIn('上限 100 回', svg)
        # 基準線は数値文字より背面 (先) に出力し、縁取り付き数値が線に切られないようにする
        self.assertLess(svg.index('class="ref"'), svg.index('>88</tspan> 回<'))
        with self.assertRaises(ValueError):
            fig.bars('@基準 a | 1\n@基準 b | 2\nx | 3')

    def test_numbers_skip_identifiers_and_bar_labels(self):
        bars = fig.bars('DeepSeek V4 Pro | 3.96 ドル\nGPT-6.2 Astra | 40 ドル\nClaude 5.2 | 20 ドル')
        self.assertNotIn('<tspan class="num">4</tspan>', bars)
        self.assertNotIn('<tspan class="num">6.2</tspan>', bars)
        self.assertNotIn('<tspan class="num">5.2</tspan>', bars)
        self.assertIn('<tspan class="num">3.96</tspan>', bars)
        self.assertIn('<tspan class="num">40</tspan>', bars)
        flow = fig.flow('id=0 の要素 -> Python 3.12.4 で送る -> !-40% 短縮')
        self.assertNotIn('<tspan class="num">0</tspan>', flow)
        self.assertNotIn('3.12', flow.split('class="num"')[1] if 'class="num"' in flow else '')
        self.assertIn('<tspan class="num">40</tspan>', flow)

    def test_compare_accepts_leading_bang_bad_focus_and_headers(self):
        good = fig.compare('!重なり | 0件 -> 2件\n設定 | 既定 -> 独自')
        self.assertNotIn('!重なり', good)
        self.assertIn('>重なり<', good)
        self.assertIn('<g class="changed">', good)
        bad = fig.compare('@列 既定 | 今\n!!重なり | 0件 -> 2件\n設定 | 既定 -> 独自')
        self.assertIn('>既定<', bad)
        self.assertIn('>今<', bad)
        self.assertIn('<g class="key">', bad)
        self.assertNotIn('<g class="changed">', bad)
        wide = fig.compare('ダイアログ待ち | 複数窓の走査で早期返却が不発になる -> !子スレッドへ文脈を継承して即返却する')
        self.assertGreater(int(re.search(r'viewBox="0 0 (\d+)', wide).group(1)), 448)

    def test_flow_expected_and_before_after_pairs(self):
        exp = fig.flow('期待: 保存を押す -> 1件できる\n実際: 保存を押す -> !2件できる')
        self.assertIn('<g class="expected">', exp)
        self.assertIn('stroke-dasharray="6 5"', exp)
        self.assertEqual(exp.count('class="badge"'), 1)
        scr = fig.flow('画面: 保存を押す -> 一覧に出る\n実際: 保存を押す -> !一覧に無い')
        self.assertIn('<g class="expected">', scr)
        self.assertIn('stroke-dasharray="6 5"', scr)
        exp_both = fig.flow('期待: 保存を押す -> !1件できる\n実際: 保存を押す -> !2件できる')
        self.assertIn('<g class="expected">', exp_both)
        self.assertEqual(exp_both.count('class="badge"'), 1)
        ba = fig.flow('前: ルート走査 -> !2回取得\n後: 属性のみ -> !1回取得')
        self.assertIn('<g class="old">', ba)
        self.assertIn('<g class="changed">', ba)
        self.assertIn('>✓</text>', ba)

    def test_linear_graph_with_cluster_stays_horizontal(self):
        svg = fig.graph('@枠 検査層: 検査, 判定\n入力 -> 検査\n検査 -> 判定\n判定 -> 出力')
        self.assertIn('class="cluster"', svg)
        box_ys = [y for x, y in re.findall(r'<g><rect x="([^"]+)" y="([^"]+)"', svg)]
        self.assertEqual(len(set(box_ys)), 1, svg)

    def test_box_link_only_when_file_exists(self):
        old = fig.LINKER
        try:
            fig.LINKER = lambda token: 'vscode://file/x:1' if token == 'a.py:1' else None
            self.assertIn('<a class="src"', fig.flow('画面 @a.py:1 -> 一覧'))
            self.assertNotIn('<a class="src"', fig.flow('画面 @none.py:9 -> 一覧'))
            self.assertNotIn('@', fig.flow('画面 @none.py:9 -> 一覧'))
        finally:
            fig.LINKER = old

    def test_steps_number_columns_and_folded_boxes(self):
        pair = fig.flow('@steps\n@2 ここで分かれる\n期待: 押す -> 1 件\n実際: 押す -> !2 件')
        self.assertEqual(pair.count('data-step="1"'), 2)            # 同じ列の箱 2 つ
        self.assertEqual(pair.count('<g data-step="2">'), 5)        # 箱 2 つ・矢印 2 本・縦の点線
        self.assertIn('<p class="step-note" data-step="2"><b>2 1 件 / 2 件:</b> ここで分かれる</p>', pair)
        folded = fig.flow('@steps\na -> b -> c -> d -> e')
        self.assertEqual(folded.count('data-step-target='), 6)
        self.assertEqual(folded.count('<g data-step="4">'), 2)      # 折り返しの矢印と箱
        self.assertNotIn('step-notes', folded)
        self.assertNotIn('data-step', fig.flow('a -> b'))

    def test_graph_steps_light_the_line_and_its_boxes(self):
        loop = fig.graph('@steps\n@3 やり直す\n保存 -> 検査\n検査 -> 完了 | 成功\n検査 -> !保存 | !失敗')
        self.assertIn('<g data-step="1 3"><g class="key"><rect', loop)      # 保存
        self.assertIn('<g data-step="1 2 3"><g><rect', loop)                # 検査
        self.assertIn('<g data-step="3"><g class="back key">', loop)
        self.assertIn('<b>3 検査 → 保存:</b> やり直す', loop)
        chained = fig.graph('@steps\na -> b | 送る\nb -> c')
        self.assertIn('<g data-step="1 2"><g><rect', chained)
        self.assertEqual(chained.count('<g data-step="2">'), 2)

    def test_steps_reject_unknown_numbers(self):
        for bad in ('@steps\n@3 無い段\na -> b', '@1 先頭の行が無い\na -> b', '@steps\n@1 x\n@1 y\na -> b', '@steps\na'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fig.flow(bad)
        with self.assertRaises(ValueError):
            fig.graph('@steps\n@2 無い段\na -> b\n')

    def test_timeline_and_quad(self):
        tl = fig.timeline('10:02 | 保存を依頼\n!10:05 | 重複に気づく')
        self.assertIn('class="badge"', tl)
        with self.assertRaises(ValueError):
            fig.timeline('10:02 | 1 件だけ')
        quad = fig.quad('横: 手間 | 小 | 大\n縦: 効果 | 低 | 高\n!輪 | 20 | 85\n枠 | 60 | 40')
        self.assertIn('輪', quad)
        for body in ('横: 手間 | 小 | 大\na | 1 | 2', '横: 手間 | 小 | 大\n縦: 効果 | 低 | 高\na | 120 | 2',
                     '横: 手間 | 小 | 大\n縦: 効果 | 低 | 高\na | 20 | 20\nb | 22 | 22'):
            with self.assertRaises(ValueError, msg=body):
                fig.quad(body)


if __name__ == '__main__':
    unittest.main()
