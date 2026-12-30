"""new-sheet.py の単体テスト。python -m unittest claude/skills/visual-explain/tests/test_new_sheet.py"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('new_sheet', ROOT / 'scripts' / 'new-sheet.py')
ns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ns)
cspec = importlib.util.spec_from_file_location('check_sheet', ROOT / 'assets' / 'check-sheet.py')
checker = importlib.util.module_from_spec(cspec)
cspec.loader.exec_module(checker)

FULL = """# 要判断 1 件 | 閾値だけ決めてほしい
テスト 12 件は通過した。
次: 閾値を選ぶ

```svg
<svg viewBox="0 0 100 50"><g class="key"><rect x="1" y="1" width="20" height="20"/></g></svg>
```

## 要判断: 行数の上限
推奨: **5 行のまま** — 誤検知 0 件
他案: 8 行 — 止まりにくい / 長文が残る

## 項目
- [優先] 表の検出: `|---|` を誤検出 <script>
  根拠: reply-check.mjs:17
  対応: フェンスを先に除く
- 単体テスト: 通過

## 注意点
- 実機では未検証

## 付録: 調査の経緯
ok 1 <b>
"""


class NewSheetTest(unittest.TestCase):
    def test_graph_nest_grid_pass_checker(self):
        figs = ('```graph\na -> b -> c\na -> !c | !飛ばす\n```\n', '```nest\n親\n  子\n    !孫\n  子2\n```\n', '```grid\na | 済\n!b | 未\n```\n')
        for fig in figs:
            errors, warns, _, _ = checker.check_sheet(ns.build('# 対応不要 | x\n' + fig, 'R'))
            self.assertEqual((errors, warns), ([], []), fig)

    def test_graph_rejects_self_loop_and_single_box(self):
        for body in ('a -> a', 'a', 'a -> '):
            with self.assertRaises(ns.InputError, msg=body):
                ns.build('# 対応不要 | x\n```graph\n' + body + '\n```\n', 'R')

    def test_sheet_without_figure_is_ng(self):
        for text, cue in (('失敗したら再試行する。', '戻る・繰り返す'), ('10:02 検知、10:05 停止、10:20 復旧', '時刻'),
                          ('課題: 遅い\n修正: 速くした', '前後の比較'), ('処理順を入れ替えた', '処理の順序'), ('本文', '図が 1 枚も無い')):
            errors, warns = ns.check_figures(f'# 対応不要 | x\n{text}\n')
            self.assertIn(cue, ''.join(errors), text)
            self.assertEqual(warns, [])
        self.assertTrue(ns.check_figures('# 対応不要 | x\n```text\n図なし: 例\n```\n')[0])
        self.assertTrue(ns.check_figures('# 対応不要 | x\n図なし:\n本文\n')[0])

    def test_figure_or_reason_passes(self):
        for lang in ('svg', 'compare', 'mermaid'):
            fig = f'```{lang}\na | 1 -> 2\n```\n'
            self.assertEqual(ns.check_figures(f'# 対応不要 | x\n{fig}再試行する\n'), ([], []))
            errors, warns = ns.check_figures(f'# 対応不要 | x\n## 節 | 要約\n{fig}')
            self.assertEqual(errors, [])
            self.assertIn('開くまで見えない', warns[0])
            self.assertTrue(ns.check_figures(f'# 対応不要 | x\n## 付録: ログ\n{fig}')[0])  # 付録の図は描かれない
        for fig in ('```\n<svg></svg>\n```\n', '  ```svg\n<svg></svg>\n  ```\n'):
            self.assertEqual(ns.check_figures('# 対応不要 | x\n' + fig), ([], []))
        self.assertEqual(ns.check_figures('# 対応不要 | x\n## 進捗 | 85%\n:::bar 移行|85\n')[0], [])
        src = '# 対応不要 | x\n図なし: 値を引く一覧\n'
        self.assertEqual(ns.check_figures(src), ([], []))
        self.assertNotIn('値を引く一覧', ns.build(src, 'R'))

    def test_cli_stops_sheet_without_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            for body, code in (('本文\n', 1), ('図なし: 値を引く一覧\n', 0)):
                run = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'new-sheet.py'), '-', '--out', str(Path(tmp) / 'a.html'), '--no-render'],
                                     input=('# 対応不要 | x\n' + body).encode(), capture_output=True, env={**os.environ, 'PYTHONUTF8': '1'})
                self.assertEqual(run.returncode, code, run.stdout.decode('utf-8'))

    def test_decision_count_mismatch_is_ng(self):
        mismatch = ns.build('# 要判断 2 件 | x\n## 要判断: A\n推奨: a — r\n', 'R')
        errors = checker.check_sheet(mismatch)[0]
        self.assertTrue(any('要判断' in e for e in errors), errors)
        wrong_state = ns.build('# 対応不要 | x\n## 要判断: A\n推奨: a — r\n', 'R')
        errors2 = checker.check_sheet(wrong_state)[0]
        self.assertTrue(any('要判断 1 件' in e for e in errors2), errors2)
        zero_state = ns.build('# 要判断 0 件 | x\n', 'R')
        errors3 = checker.check_sheet(zero_state)[0]
        self.assertTrue(any('要判断 0 件' in e for e in errors3), errors3)

    def test_infer_kind_prefers_title_over_section_headings(self):
        self.assertEqual(ns.infer_kind('生成器の改善案\nエラー時の扱い 前回との差分'), 'proposal')
        self.assertEqual(ns.infer_kind('原因を調べた\nXSS の確認'), 'security')
        page = ns.build('# 対応不要 | エラーを調べた\n', 'R', kind='proposal')
        self.assertIn('"kind": "proposal"', ns.DATA_RE.search(page).group(1))

    def test_compare_and_stats_pass_checker(self):
        for fig in ('```compare\n行数 | 5 -> 7\n表 | 不可\n```', '```stats\n63 件 | 通過\n158 -> 88 | 差し戻し\n0 件 | 失敗\n```'):
            page = ns.build('# 対応不要 | x\n' + fig, 'R')
            errors, warns, _, _ = checker.check_sheet(page)
            self.assertEqual(errors, [], fig)

    def test_change_points_appear_before_the_comparison(self):
        src = ('# 対応不要 | 描画検査の失敗後もリンクを返す\n'
               '課題: 作成済みのリンクが出ない。\n修正：検査に失敗しても `HTML` のリンクを返す。\n'
               '```compare\n利用者への結果 | エラーで終了 -> !リンクと未検証を表示\n```\n')
        page = ns.build(src, 'R')
        problem = '<p class="change-point"><b>課題</b><span>作成済みのリンクが出ない。</span></p>'
        fix = '<p class="change-point"><b>修正</b><span>検査に失敗しても <code>HTML</code> のリンクを返す。</span></p>'
        self.assertLess(page.index('</h1>'), page.index(problem))
        self.assertLess(page.index(problem), page.index(fix))
        self.assertLess(page.index(fix), page.index('<div class="lead">'))
        self.assertEqual(checker.check_sheet(page)[:2], ([], []))

    def test_figure_budget(self):
        for body in ('flow\na -> b -> c -> d\ne -> f -> g -> h', 'flow\n!a -> !b -> !c', 'nest\n!a\n!b\n!c', 'compare\nx |  -> 1'):
            with self.assertRaises(ns.InputError, msg=body):
                ns.build('# 対応不要 | x\n```' + body + '\n```\n', 'R')

    def test_full_sheet_passes_checker(self):
        page = ns.build(FULL, 'REPORT')
        errors, warns, _, _ = checker.check_sheet(page)
        self.assertEqual(errors, [])
        self.assertEqual(warns, [])
        self.assertIn('class="state ask"', page)
        self.assertIn('class="choice rec picked"', page)
        self.assertIn('class="item-act"', page)
        self.assertIn('class="item priority"', page)

    def test_escapes_html_outside_svg(self):
        page = ns.build(FULL, 'REPORT')
        self.assertIn('&lt;script&gt;', page)
        self.assertIn('ok 1 &lt;b&gt;', page)
        self.assertNotIn('<script>', page.split('</main>')[0])

    def test_two_columns_without_action(self):
        page = ns.build('# 対応不要 | 済んだ\n\n## 項目: 関数 / 役割\n- mkcd: 作って移動\n', 'R')
        self.assertNotIn('class="item-act"', page)
        self.assertIn('<strong class="item-name">mkcd</strong>', page)

    def test_no_next_box_without_next_line(self):
        page = ns.build('# 対応不要 | 済んだ\n', 'R')
        self.assertNotIn('class="next"', page)
        self.assertIn('class="next"', ns.build(FULL, 'R'))

    def test_rejects_three_column_names(self):
        with self.assertRaises(ns.InputError):
            ns.build('# 要対応 | x\n## 項目: 指摘 / 根拠 / 対応案\n- a: b\n', 'R')

    def test_evidence_renders_inline_links(self):
        page = ns.build('# 対応不要 | x\n## 項目\n- a: b\n  根拠: [仕様](https://example.com/s) と `f.py:3`\n', 'R')
        self.assertIn('<a href="https://example.com/s">仕様</a>', page)
        self.assertIn('<code>f.py:3</code>', page)
        self.assertNotIn('[仕様]', page)

    def test_rejects_bad_input(self):
        for src in ('結論だけ', '# 様子見 | x', '# 要対応 | x\n## 要判断: q\n他案: a\n'):
            with self.assertRaises(ns.InputError, msg=src):
                ns.build(src, 'R')

    def test_rejects_bad_title(self):
        for src in ('# 要対応 結論に区切りが無い', '# 要判断 n 件 | x', '# | 状態の語が無い'):
            with self.assertRaises(ns.InputError, msg=src):
                ns.build(src, 'R')

    def test_rejects_bad_decision(self):
        for src in ('# 要判断 1 件 | x\n## 要判断: q\n',
                    '# 要判断 1 件 | x\n## 要判断: q\n推奨: a\n理由をここに書く\n'):
            with self.assertRaises(ns.InputError, msg=src):
                ns.build(src, 'R')

    def test_rejects_bad_items(self):
        for src in ('# 要対応 | x\n## 項目\n',
                    '# 要対応 | x\n## 項目\n- 区切りの無い項目\n',
                    '# 要対応 | x\n## 項目\n- a: b\n  メモ: c\n',
                    '# 要対応 | x\n## 項目\n- a: b\n地の文\n'):
            with self.assertRaises(ns.InputError, msg=src):
                ns.build(src, 'R')

    def test_long_title_is_ng(self):
        page = ns.build('# 対応不要 | ' + 'あ' * 41 + '\n', 'R')
        errors, _, _, _ = checker.check_sheet(page)
        self.assertTrue(any('結論' in e for e in errors), errors)

    def test_sixth_bullet_is_folded(self):
        for src in ('# 対応不要 | x\n', '# 対応不要 | x\n## 一覧\n'):
            page = ns.build(src + ''.join(f'- 点{i}\n' for i in range(6)), 'R')
            self.assertEqual(checker.check_sheet(page)[0], [])
            self.assertRegex(page, r'<details class="fold"><summary>残り 1 個</summary>\s*<ul[^>]*><li>点5')

    def test_folded_list_numbering_and_blank_lines(self):
        mixed = ns.build('# 対応不要 | x\n## l\n- a\n- b\n- c\n1. d\n2. e\n3. f\n', 'R')
        self.assertIn('<ol start="3">', mixed)
        loose = ns.build('# 対応不要 | x\n## l\n' + '\n\n'.join(f'- 点{i}' for i in range(6)), 'R')
        self.assertIn('<summary>残り 1 個</summary>', loose)

    def test_folded_paragraph_is_still_checked(self):
        src = '# 対応不要 | x\n' + '- 点\n' * 5 + '- ' + 'あ' * 81 + '\n'
        errors, _, _, _ = checker.check_sheet(ns.build(src, 'R'))
        self.assertTrue(any('80 字超' in e for e in errors), errors)

    def test_new_count_ignores_written_badge(self):
        page = ns.build('# 対応不要 | x\n## 項目 | 要約\n- p: [!blue 新] 方式\n', 'R', prev=['p'])
        self.assertNotIn('新 1', page)

    def test_decisions_show_first(self):
        src = ('# 要判断 1 件 | x\n## 調査\n本文\n## 項目\n- [優先] p: 直す\n- q: 軽い\n'
               '## 注意点\n- 未検証\n## 要判断: どれ\n推奨: A\n')
        body = ns.build(src, 'R').split('<main>')[1]
        self.assertLess(body.index('class="decision"'), body.index('>調査<'))
        self.assertLess(body.index('<summary>項目 2 件 <span class="tag priority">優先 1</span></summary>'), body.index('>p<'))
        self.assertLess(body.index('>p<'), body.index('>q<'))
        self.assertIn('<summary>注意点 1 件</summary>', body)

    def test_folded_text_still_counts_for_layout(self):
        rows = ''.join('- ' + 'あ' * 70 + '\n' for _ in range(12))
        self.assertIn('<!-- report-sheet detail -->', ns.build('# 対応不要 | x\n## 注意点\n' + rows, 'R'))

    def test_five_bullets_and_40_chars_pass(self):
        src = '# 対応不要 | ' + 'あ' * 40 + '\n```flow\n!a -> b\n```\n' + ''.join(f'- 点{i}\n' for i in range(5))
        errors, _, _, _ = checker.check_sheet(ns.build(src, 'R'))
        self.assertEqual(errors, [])

    def test_confirmed_label_shows_no_tag(self):
        page = ns.build('# 対応不要 | x\n## 項目\n- [確認済み] a: b\n- [未検証] c: d\n', 'R')
        self.assertNotIn('>確認済み<', page)
        self.assertIn('class="tag unverified"', page)

    def test_lanes_put_priority_first(self):
        rows = '- [推測] g: 怪しい\n  対応: 確かめる\n' + ''.join(f'- r{i}: 軽い\n' for i in range(3)) + '- [優先] p: 直す\n  対応: 直す\n'
        page = ns.build('# 要対応 | x\n## 項目\n' + rows, 'R')
        body = page.split('<main>')[1]
        self.assertLess(body.index('>p<'), body.index('>r0<'))
        self.assertLess(body.index('>r0<'), body.index('>g<'))
        self.assertIn('class="item priority"', page)
        self.assertRegex(page, r'<details class="item priority"(?![^>]* open)[^>]*>')
        self.assertRegex(page, r'<details class="item guess"[^>]*>(?!.*open)')
        self.assertNotIn('ほかの', page)
        few = ns.build('# 要対応 | x\n## 項目\n- [優先] p: 直す\n- r: 軽い\n', 'R')
        self.assertNotIn('class="counts"', few)
        one = ns.build('# 対応不要 | x\n## 項目\n- a: b\n- c: d\n', 'R')
        self.assertNotIn('class="lane-h"', one)

    def test_figure_free_sheet_passes(self):
        for src in ('# 要判断 1 件 | x\n次: 選ぶ\n## 要判断: q\n推奨: a — 理由\n', '# 対応不要 | x\n'):
            self.assertEqual(checker.check_sheet(ns.build(src, 'R'))[:2], ([], []))

    def test_table_only_report_passes(self):
        src = ('# 対応不要 | 検索にかかる時間を比較した\n## 実行結果\n'
               '| 方法 | 所要時間 |\n|---|---|\n| A | 12 秒 |\n| B | 7 秒 |\n')
        page = ns.build(src, 'R')
        self.assertIn('<table', page)
        self.assertNotIn('<svg', page)
        self.assertEqual(checker.check_sheet(page)[:2], ([], []))

    def test_next_only_when_written(self):
        # 要判断があっても「次」の行は足さない。タイトルの「要判断 n 件」で伝わる
        page = ns.build('# 要判断 2 件 | x\n## 要判断: a\n推奨: a — r\n## 要判断: b\n推奨: b — r\n', 'R')
        self.assertNotIn('class="next"', page)
        self.assertIn('<h3>a</h3>', page)
        self.assertLess(page.index('reply-all-btn'), page.index('class="meta foot"'))
        page = ns.build('# 要判断 1 件 | x\n次: 先に再起動する\n## 要判断: a\n推奨: a — r\n', 'R')
        self.assertIn('先に再起動する', page)

    def test_filler_next_is_ng(self):
        for nxt in ('特になし', '特になし。push 済み', 'なし', '引き続き注視'):
            errors = checker.check_sheet(ns.build(f'# 対応不要 | x\n次: {nxt}\n```flow\n!a -> b\n```\n', 'R'))[0]
            self.assertTrue(any('次:' in e for e in errors), (nxt, errors))
        for nxt in ('閾値を選ぶ', '不要なファイルを消す'):
            errors = checker.check_sheet(ns.build(f'# 要対応 | x\n次: {nxt}\n```flow\n!a -> b\n```\n', 'R'))[0]
            self.assertEqual(errors, [], nxt)

    # ---- 自由な節と、形・種別・保存先の静的な判定 ----

    def test_free_section_renders_markdown(self):
        src = ('# 対応不要 | x\n## 背景\n段落の文。\n\n### 小見出し\n- a\n  - a1\n1. b\n'
               '| 列 | 値 |\n|---|---|\n| p \\| q | [!red 重大] |\n> 引用\n:::bar 進捗|85\n'
               '```js\nx < 1\n```\n')
        page = ns.build(src, 'R')
        self.assertIn('<summary>背景</summary>', page)
        self.assertIn('<ul><li>a<ul><li>a1</li></ul></li></ul><ol><li>b</li></ol>', page)
        self.assertIn('<td class="nw">p | q</td>', page)
        self.assertIn('class="tag tag-red">重大</span>', page)
        self.assertIn('<blockquote>引用</blockquote>', page)
        self.assertIn('width:85%', page)
        self.assertIn('<pre data-lang="js"><code>x &lt; 1</code></pre>', page)
        self.assertNotIn('<script', page.split('</main>')[0])

    def test_short_body_is_sheet_long_body_is_detail(self):
        short = ns.build('# 対応不要 | x\n## 背景\n' + 'あ' * 700 + '\n', 'R')
        self.assertIn('<!-- report-sheet -->', short)
        long = ns.build('# 対応不要 | x\n## 背景\n' + 'あ' * 801 + '\n', 'R')
        self.assertIn('<!-- report-sheet detail -->', long)
        # 付録の中は数えない
        appendix = ns.build('# 対応不要 | x\n## 付録: ログ\n' + 'あ' * 2000 + '\n', 'R')
        self.assertIn('<!-- report-sheet -->', appendix)

    def test_detail_skips_sheet_limits_but_keeps_title_limit(self):
        fig = '```flow\n!a -> b\n```\n'
        paras = ''.join('あ' * 70 + '\n\n' for _ in range(13))
        src = '# 要対応 | x\n' + ''.join(f'- 点{i}\n' for i in range(7)) + '## 背景\n' + paras
        errors, warns, _, _ = checker.check_sheet(ns.build(src, 'R'))
        self.assertEqual((errors, warns), ([], []))
        # 詳細でも段落とタイトルの上限は当てる
        errors = checker.check_sheet(ns.build('# 要対応 | x\n' + fig + '## 背景\n' + 'あ' * 81 + '\n', 'R'))[0]
        self.assertTrue(any('字超' in e for e in errors), errors)
        long_title = ns.build('# 要対応 | ' + 'あ' * 41 + '\n' + fig, 'R')
        self.assertTrue(any('結論' in e for e in checker.check_sheet(long_title)[0]))

    def test_detail_has_no_toc(self):
        body = ''.join(f'## 節{i}\n' + 'あ' * 200 + '\n' for i in range(5))
        page = ns.build('# 対応不要 | x\n' + body, 'R')
        self.assertIn('<!-- report-sheet detail -->', page)
        self.assertNotIn('<nav class="toc">', page)

    def test_long_table_folds(self):
        rows = ''.join(f'| r{i} | v |\n' for i in range(18))
        page = ns.build('# 対応不要 | x\n## 表\n| a | b |\n|---|---|\n' + rows, 'R')
        self.assertIn('残り 3 行を表示', page)

    def test_svg_and_links_are_sanitized(self):
        src = ('# 対応不要 | x\n```svg\n<svg onload="alert(1)"><script>x</script><g class="key"><rect/></g></svg>\n```\n'
               '## 背景\n[悪い](javascript:alert(1)) と [良い](https://example.com)\n')
        page = ns.build(src, 'R')
        self.assertNotIn('onload', page)
        self.assertNotIn('<script>x', page.split('</main>')[0])
        self.assertNotIn('javascript:', page)
        self.assertIn('<a href="https://example.com">良い</a>', page)

    def test_flow_fence_draws_svg_with_key_and_connector(self):
        src = ('# 要対応 | x\n```flow\n# 失敗したとき\n画面: 押す -> 「保存しました」 -> !一覧に出る\n'
               '実際: 押す -> 書き込みに失敗 -> !一覧に無い\n```\n')
        page = ns.build(src, 'R')
        fig = page.split('<svg', 1)[1].split('</svg>', 1)[0]
        self.assertEqual(fig.count('<rect'), 6)
        self.assertEqual(fig.count('<path'), 4)            # 矢印は 1 段に 2 本
        self.assertIn('stroke-dasharray', fig)              # 要点どうしを縦の点線で結ぶ
        self.assertEqual(fig.count('<g class="key">'), 3)  # 要点の箱 2 つと点線
        self.assertIn('>失敗したとき<', fig)
        self.assertIn('>画面<', fig)

    def test_flow_wraps_long_text_and_keeps_closing_paren(self):
        line = ' -> '.join(['とても長い説明の箱 (理由を書く)'] * 4)
        page = ns.build('# 対応不要 | x\n```flow\n' + line + '\n```\n', 'R')
        self.assertIn('<tspan', page)
        self.assertNotIn('>)</tspan>', page)

    def test_short_comparison_stays_compact_and_has_complete_text_alternative(self):
        src = ('# 対応不要 | x\n```flow\n# 保存時\n'
               '期待: 保存を押す -> !1件できる\n実際: 保存を押す -> !同じ記事が2件できる\n```\n')
        page = ns.build(src, 'R')
        self.assertRegex(page, r'<svg viewBox="0 0 (?:[1-3][0-9]{2}) [0-9]+"')
        self.assertIn('aria-label="保存時。期待、保存を押す → 1件できる。実際、保存を押す → 同じ記事が2件できる"', page)

    def test_sequence_fence_renders_lanes_notes_and_optional_controls(self):
        diagram = ('画面 | サーバー\n画面 -> サーバー | 保存を依頼 | 1件保存\n'
                   'サーバー -x 画面 | 応答が届かない\n'
                   '!画面 -> サーバー | 再試行 | & <script> を含む注釈\n')
        src = ('# 対応不要 | 保存の例\n```sequence\n@steps\n' + diagram + '```\n'
               '## 切り替えの無い図\n```sequence\n' + diagram + '```\n')
        page = ns.build(src, 'R')
        main = page.split('</main>')[0]
        self.assertEqual(main.count('class="figure sequence-figure"'), 2)
        self.assertEqual(main.count('class="sequence-lane"'), 4)
        self.assertEqual(main.count('stroke-dasharray="5 4"'), 2)
        self.assertEqual(main.count('class="sequence-step key"'), 2)
        self.assertEqual(main.count('class="step-controls"'), 1)
        self.assertIn('data-step-target="" aria-pressed="true">全体', main)
        self.assertIn('data-step-target="3" aria-pressed="false">再試行', main)
        self.assertIn('&amp; &lt;script&gt; を含む注釈', main)
        self.assertNotIn('<script>', main)

    def test_source_link_embeds_the_lines_it_points_to(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'a.py'
            src.write_text('\n'.join(f'行 {i} </script>' for i in range(1, 101)), encoding='utf-8')
            (Path(d) / 'b.bin').write_bytes(b'\0\n' * 9)
            token = src.as_posix()
            one = ns.source_excerpt(f'{token}:10')
            self.assertEqual((one['start'], one['first'], one['last'], len(one['lines'])), (7, 10, 10, 7))
            self.assertEqual(ns.source_excerpt(f'{token}:1')['start'], 1)
            self.assertEqual(ns.source_excerpt(f'{token}:99-400')['last'], 100)
            self.assertEqual(len(ns.source_excerpt(f'{token}:5-90')['lines']), ns.PEEK_LINES)
            self.assertIsNone(ns.source_excerpt(f'{token}:101'))
            self.assertIsNone(ns.source_excerpt(f'{Path(d).as_posix()}/b.bin:1'))
            page = ns.build(f'# 対応不要 | x\n\n## 項目\n- a: b\n  根拠: {token}:10\n', 'R')
            data = re.search(r'id="source-data">(.*?)</script>', page, re.S).group(1)
            self.assertEqual(json.loads(data)[f'{token}:10'], one)
        self.assertNotIn('id="source-data"', ns.build('# 対応不要 | x\n\n## 項目\n- a: b\n  根拠: none.py:3\n', 'R'))

    def test_sequence_fence_rejects_unknown_actors_and_missing_labels(self):
        header = '# 対応不要 | x\n```sequence\n'
        for invalid in ('画面 | 画面\n画面 -> 画面 | 保存',
                        '画面 | サーバー\n利用者 -> 画面 | 保存',
                        '画面 | サーバー\n画面 -> サーバー | '):
            with self.subTest(invalid=invalid), self.assertRaises(ns.InputError):
                ns.build(header + invalid + '\n```\n', 'R')

    def test_sequence_wraps_identifiers_with_no_spaces(self):
        actor = 'AzureDevOpsPullRequestStatusSynchronizer'
        path = '/api/v1/PullRequestSynchronizationStatus'
        note = 'refreshTokenExpirationTimestamp'
        src = ('# 対応不要 | x\n```sequence\n'
               f'画面 | {actor} | キャッシュ\n画面 -> {actor} | {path} | {note}\n```\n')
        page = ns.build(src, 'R')
        svg, alternative = page.split('<svg', 1)[1].split('</svg>', 1)
        alternative = alternative.split('</details>', 1)[0]
        for name in (actor, path, note):
            self.assertIn(name, alternative)
            self.assertNotIn(name, svg)
        self.assertGreaterEqual(svg.count('<tspan'), 6)

    def test_sequence_text_alternative_preserves_order_and_is_not_appendix(self):
        src = ('# 対応不要 | x\n```sequence\n画面 | サーバー\n'
               '画面 -> サーバー | 保存を依頼 | 記事を保存\n'
               '!サーバー -x 画面 | 応答 | タイムアウト\n```\n')
        page = ns.build(src, 'R')
        self.assertIn('<figure class="figure sequence-figure">', page)
        self.assertIn('<summary>やり取りを文章で読む</summary>', page)
        self.assertIn('<ol><li><b>画面 → サーバー</b> 保存を依頼<br>記事を保存</li>'
                      '<li><b>サーバー → 画面（不達）</b> 応答<br>タイムアウト</li></ol>', page)
        errors, warnings, _, _ = ns.load_checker().check_sheet(page)
        self.assertEqual((errors, warnings), ([], []))

    def test_bars_fence_scales_to_max_and_marks_key(self):
        page = ns.build('# 対応不要 | x\n```bars\n今 | 158 回\n!案 | 79 回\n```\n', 'R')
        widths = [int(w) for w in re.findall(r'class="bar" x="\d+" y="\d+" width="(\d+)"', page)]
        self.assertEqual(len(widths), 2)
        self.assertAlmostEqual(widths[1] / widths[0], 0.5, delta=0.02)
        self.assertIn('<g class="key"><text', page)
        self.assertIn('>79</tspan> 回<', page)  # 数字は .num で大きく描く

    def test_bad_figure_fence_is_input_error(self):
        for src in ('```flow\n\n```', '```bars\n値が無い\n```', '```bars\nラベル | なし\n```'):
            with self.assertRaises(ns.InputError, msg=src):
                ns.build('# 対応不要 | x\n' + src + '\n', 'R')

    def test_checker_leaves_drawing_style_to_the_writer(self):
        row = '<g><rect x="{}" y="10" width="80" height="40"/><text>{}</text></g>'
        svg = '<svg viewBox="0 0 640 80">' + ''.join(row.format(x, n) for x, n in ((10, 'alpha'), (110, 'beta'), (210, 'gamma'))) + '</svg>'
        src = '# 対応不要 | x\n```svg\n' + svg + '\n```\n## 項目\n- alpha: 1\n- beta: 2\n- gamma: 3\n'
        self.assertEqual(checker.check_sheet(ns.build(src, 'R'))[:2], ([], []))

    def test_hand_drawn_svg_gets_the_same_sizing(self):
        self.assertIn('max-width:600px;min-width:480px', ns.fence_html('svg', '<svg viewBox="0 0 600 80"></svg>'))
        self.assertIn('max-width:320px;min-width:256px', ns.fence_html('svg', '<svg width="320" viewBox="0 0 640 200"></svg>'))
        for svg in ('<svg viewBox="0 0 900 80"></svg>', '<svg viewBox="0 0 600 80" aria-label="前 -> 後" style="width:50%"></svg>', '<svg style="width:50%" viewBox="0 0 600 80"></svg>', '<svg></svg>'):
            self.assertIn(svg, ns.fence_html('svg', svg))

    def test_mermaid_adds_script_only_when_used(self):
        page = ns.build('# 対応不要 | x\n## 図\n```mermaid\nflowchart LR\n A-->B\n```\n', 'R')
        self.assertIn('<pre class="mermaid">', page)
        self.assertIn('mermaid.esm.min.mjs', page)
        self.assertNotIn('mermaid.esm', ns.build('# 対応不要 | x\n', 'R'))

    def test_infer_kind(self):
        cases = {'XSS の脆弱性を見つけた': 'security', 'PR #12 のレビュー結果': 'review',
                 'ログインが失敗する原因': 'bug', '生成器を統合する案': 'proposal',
                 'ライブラリの比較': 'research', 'ディレクトリ構成': 'investigation'}
        for words, kind in cases.items():
            self.assertEqual(ns.infer_kind(words), kind, words)

    def test_keep_path_numbers_from_existing(self):
        with tempfile.TemporaryDirectory() as d:
            conf = {'base_dir': d, 'subdirs': {}, 'prefixes': {}}
            first = ns.keep_path('bug', conf)
            self.assertEqual(first, Path(d) / 'bugs' / 'bug001.html')
            first.parent.mkdir(parents=True)
            (first.parent / 'bug007.html').write_text('x')
            (first.parent / 'bug008-mockup.html').write_text('x')
            self.assertEqual(ns.keep_path('bug', conf).name, 'bug008.html')

    def test_plan_paths(self):
        keep = Path('/k/bug001.html')
        with mock.patch.dict(os.environ, {'ORCA_CHAT_SCRATCH_DIR': ''}), \
                mock.patch.object(ns, 'keep_path', return_value=keep):
            sheet = ns.plan_paths('sheet', 'bug')
            self.assertEqual(len(sheet), 1)
            self.assertNotEqual(sheet[0], keep)
            self.assertEqual(ns.plan_paths('detail', 'bug'), [keep])
            self.assertEqual(ns.plan_paths('sheet', 'bug', save=True), [keep])
            self.assertEqual(ns.plan_paths('detail', 'bug', out='x.html'), [Path('x.html').resolve()])
        with mock.patch.dict(os.environ, {'ORCA_CHAT_SCRATCH_DIR': '/s'}), \
                mock.patch.object(ns, 'keep_path', return_value=keep):
            paths = ns.plan_paths('detail', 'bug', name='t')
            self.assertEqual(paths[0], keep)
            self.assertEqual(paths[1].parent, Path('/s'))

    # ---- 読んだ後に動くための仕掛け ----

    def test_evidence_links_existing_files_only(self):
        src = ('# 対応不要 | x\n## 項目\n- a: b\n'
               '  根拠: scripts/new-sheet.py:10 と missing.py:3 と `tests/test_new_sheet.py:1`\n')
        with mock.patch.object(ns, 'repo_root', return_value=ROOT):
            page = ns.build(src, 'R')
        self.assertRegex(page, r'href="vscode://file/[^"]*/scripts/new-sheet\.py:10"')
        self.assertRegex(page, r'href="vscode://file/[^"]*/tests/test_new_sheet\.py:1"')
        self.assertIn('<code>missing.py:3</code>', page)
        self.assertNotIn('missing.py:3"', page)

    def test_decision_rows_are_picked_not_copied(self):
        page = ns.build('# 要判断 1 件 | x\n## 要判断: 上限\n推奨: **5 行** — 理由\n他案: 8 行 — 利点 / 代償\n', 'R')
        # 案ごとのコピーボタンは無く、案の行を押して選ぶ。押す前は推奨が選ばれている
        self.assertNotIn('data-copy=', page)
        self.assertIn('class="choice rec picked" role="radio" tabindex="0" aria-checked="true" data-q="上限" data-name="5 行"', page)
        self.assertIn('class="choice alt" role="radio" tabindex="0" aria-checked="false" data-q="上限" data-name="8 行"', page)
        self.assertIn('role="radiogroup"', page)

    def test_diff_fence(self):
        page = ns.build('# 対応不要 | x\n## 差分\n```diff\n@@ -1 +1 @@\n-old\n+new\n>> [優先] ここが危ない\n ctx\n```\n', 'R')
        for cls in ('d-hunk', 'd-del', 'd-ctx', 'd-target priority d-add', 'd-note priority'):
            self.assertIn(f'class="{cls}"', page)
        self.assertIn('<span class="tag priority">優先</span> ここが危ない', page)
        self.assertIn('<pre class="diff numbered">', page)
        self.assertIn('<span class="ln">1</span><span class="tx">-old</span>', page)
        self.assertIn('<span class="ln">2</span><span class="tx"> ctx</span>', page)

    def test_diff_fence_with_path_line_header(self):
        src = '# 対応不要 | x\n## 箇所\n```diff\n@@ scripts/new-sheet.py:10 @@\n a\n b\n>> [推測] ここ\n```\n'
        with mock.patch.object(ns, 'repo_root', return_value=ROOT):
            page = ns.build(src, 'R')
        self.assertRegex(page, r'<div class="d-hunk">@@ <a class="src" href="vscode://file/[^"]*new-sheet\.py:10"')
        self.assertIn('<div class="d-target guess d-ctx"><span class="ln">11</span>', page)
        plain = ns.build('# 対応不要 | x\n## 箇所\n```diff\n@@ どこか @@\n a\n```\n', 'R')
        self.assertIn('<pre class="diff">', plain)  # 行が分からない見出しでは番号を出さない
        self.assertIn(r".join('\n')", page)  # JS の文字列の中で改行文字にならない

    # ---- 開く・判断する・残す ----

    def test_default_meta_has_time_and_head(self):
        with mock.patch.object(ns, 'git_head', return_value='main@abc1234'), \
                mock.patch.object(ns, 'repo_name', return_value='repo'):
            meta = ns.default_meta('sheet', 'bug')
            self.assertRegex(meta, r'^REPORT · \d{4}-\d\d-\d\d \d\d:\d\d · repo · main@abc1234$')
            self.assertIn('不具合 · bug001', ns.default_meta('detail', 'bug', 'bug001'))

    def test_report_data_and_action_row(self):
        src = '# 要対応 | x\n## 項目\n- [優先] 表: 誤検出\n  根拠: a.mjs:3\n  対応: **先に**除く\n- 他: ok\n'
        page = ns.build(src, 'R')
        data = ns.DATA_RE.search(page).group(1)
        self.assertIn('"state": "要対応"', data)
        self.assertIn('"key": "表"', data)
        self.assertIn('data-act="「表」を対応して: 先に除く (根拠: a.mjs:3)"', page)
        self.assertEqual(page.count('data-act='), 1)
        self.assertIn('@media print', page)
        self.assertIn('beforeprint', page)
        self.assertNotIn('localStorage', page)  # 済みのチェックは外した
        self.assertNotIn('type = \'checkbox\'', page)

    def test_item_keys_unique_by_name(self):
        src = '# 対応不要 | x\n## 項目\n- 解析: 入力が空だと落ちる\n- 解析: 入力が空だと落ちる別件\n'
        ctx = {}
        ns.render_body(src, None, ctx)
        self.assertEqual([it['key'] for it in ctx['items']], ['解析', '解析#2'])

    def test_diff_against_previous(self):
        src = '# 対応不要 | x\n## 項目\n- 残る: 書き直した\n- 足した: 新しい\n'
        page = ns.build(src, 'R', prev=['残る', '消えた'])
        self.assertEqual(page.count('<span class="tag tag-blue">新</span>'), 1)  # 内容を書き直した行は新でない
        self.assertIn('前回のシートにあって今回ない 1 件', page)
        self.assertIn('<li>消えた</li>', page)
        self.assertNotIn('tag-blue">新', ns.build(src, 'R'))  # 前回が無ければ札を出さない

    def test_gone_rows_counted_once_per_page(self):
        src = '# 対応不要 | x\n## 項目\n- A: 1\n## 項目: 名前 / 中身\n- B: 2\n'
        page = ns.build(src, 'R', prev=['A', 'B', 'C'])
        self.assertEqual(page.count('class="gone"'), 1)
        self.assertIn('前回のシートにあって今回ない 1 件', page)
        self.assertIn('<li>C</li>', page)
        no_items = ns.build('# 対応不要 | x\n## 背景\nあ\n', 'R', prev=['A'])
        self.assertIn('前回のシートにあって今回ない 1 件', no_items)

    def test_load_previous_by_name(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'ORCA_CHAT_SCRATCH_DIR': d}):
            self.assertIsNone(ns.load_previous(name='t'))
            (Path(d) / 't-ab12.html').write_text(ns.build('# 対応不要 | x\n## 項目\n- a: b\n', 'R'), encoding='utf-8')
            (Path(d) / 'tx-ab12.html').write_text('x', encoding='utf-8')
            self.assertEqual(ns.load_previous(name='t'), ['a'])

    def test_load_previous_from_kept_reports(self):
        # Orca の外の --save: scratch に写しが無くても、保存先から同じ id の最新の版を探す
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'ORCA_CHAT_SCRATCH_DIR': str(Path(d) / 'none')}):
            base = Path(d) / 'reports'
            (base / 'bugs').mkdir(parents=True)
            scratch = Path(d) / 'scratch'
            scratch.mkdir()
            files = [scratch / 'demo-ab12.html', base / 'bugs' / 'bug001.html', base / 'bugs' / 'bug002.html']
            for n, (p, name) in enumerate(zip(files, ('scratch', 'old', 'new'))):
                ctx = {}
                body, concl, toc, _ = ns.render_body(f'# 対応不要 | x\n## 項目\n- {name}: b\n', None, ctx)
                p.write_text(ns.wrap(body, concl, toc, 'sheet', 'R', ctx, 'bug', 'demo'), encoding='utf-8')
                os.utime(p, (1_700_000_000 + n, 1_700_000_000 + n))
            with mock.patch.dict(os.environ, {'ORCA_CHAT_SCRATCH_DIR': str(scratch)}):
                # scratch の写しより、後に書いた保存先の版を前回とする
                self.assertEqual(ns.load_previous(name='demo', base=base), ['new'])
                self.assertIsNone(ns.load_previous(name='other', base=base))

    def test_sheet_id_prefers_name(self):
        self.assertEqual(ns.sheet_id('x', 'demo', 'bugs/bug002'), 'demo')
        self.assertEqual(ns.sheet_id('x', None, 'bugs/bug002'), 'bugs/bug002')

    def test_read_data_rejects_bad_shapes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a.html'
            for raw in ('[1]', '{"items": [{"name": "no key"}, 3, {"key": "k", "label": 5}]}'):
                p.write_text(f'<script type="application/json" id="report-data">{raw}</script>', encoding='utf-8')
                data = ns.read_data(p)
                if raw == '[1]':
                    self.assertIsNone(data)
                else:
                    self.assertEqual(data['items'], [{'key': 'k'}])
            (Path(d) / 'b.html').write_text('<script type="application/json" id="report-data">[1, 2]</script>', encoding='utf-8')
            self.assertIn('保存したレポート 2 件', ns.write_index(Path(d)).read_text(encoding='utf-8'))

    def test_embedded_data_does_not_trip_checker(self):
        src = "# 対応不要 | `<input type='radio'>` と <!-- <script> と " + '<li>' + '\n```flow\n!a -> b\n```\n'
        page = ns.build(src, 'R')
        self.assertNotIn('<input', ns.DATA_RE.search(page).group(1))
        self.assertEqual(page.count('</script>'), 3)  # report-data と SHEET_JS と描画検査 (#render-check のときだけ動く) だけ
        errors, _, _, _ = checker.check_sheet(page)
        self.assertEqual(errors, [])
        self.assertIn('"concl": "`\\u003cinput', page)

    def test_excerpt_numbers_every_line_and_no_newline_marker(self):
        page = ns.build('# 対応不要 | x\n## 箇所\n```diff\n@@ f.py:10 @@\n-x = 1\n y\n```\n', 'R')
        self.assertIn('<span class="ln">10</span><span class="tx">-x = 1</span>', page)
        self.assertIn('<span class="ln">11</span><span class="tx"> y</span>', page)
        uni = ns.build('# 対応不要 | x\n## 差分\n```diff\n@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n c\n```\n', 'R')
        self.assertIn('<span class="ln">2</span><span class="tx"> c</span>', uni)

    def test_decision_first_row_must_be_recommendation_by_kind(self):
        with self.assertRaises(ns.InputError):
            ns.build('# 要判断 1 件 | x\n## 要判断: A\n他案: rec を含む — p / q\n', 'R')

    def test_one_reply_button_below_last_decision(self):
        one = '# 要判断 1 件 | x\n## 要判断: A\n推奨: a — r\n'
        self.assertEqual(ns.build(one, 'R').count('class="copy reply-all-btn"'), 1)
        two = one.replace('1 件', '2 件') + '## 要判断: B\n推奨: b — r\n他案: c — p / q\n'
        page = ns.build(two, 'R')
        self.assertEqual(page.count('class="copy reply-all-btn"'), 1)
        self.assertLess(page.index('data-q="B"'), page.index('reply-all-btn'))
        self.assertIn('data-q="B" data-name="c"', page)

    def test_choices_made_need_alternative(self):
        page = ns.build('# 対応不要 | x\n## 独断で決めたこと | 1 件\n- 保存: しない\n  別案: "残す"\n  別案: `7 日` 残す\n', 'R')
        self.assertIn('data-name="保存" data-alts="[&quot;\\&quot;残す\\&quot;&quot;, &quot;`7 日` 残す&quot;]"', page)
        self.assertIn('独断で決めたこと 1 件<span class="gist">1 件</span></summary>', page)
        for bad in ('- 保存: しない\n', '- 保存\n  別案: 残す\n', ''):
            with self.assertRaises(ns.InputError, msg=bad):
                ns.build('# 対応不要 | x\n## 独断で決めたこと\n' + bad, 'R')

    def test_facts_line(self):
        page = ns.build('# 対応不要 | x\n照合: 一致 12 / 訂正 0 / 未確認 2\n', 'R')
        self.assertIn('<span>一致 12 件</span><span>訂正 0 件</span><span class=open>未確認 2 件</span>', page)
        self.assertNotIn('class=open', ns.build('# 対応不要 | x\n照合: 一致 1 / 訂正 0 / 未確認 0\n', 'R'))
        with self.assertRaises(ns.InputError):
            ns.build('# 対応不要 | x\n照合: だいたい一致\n', 'R')

    def test_broken_sources_are_reported(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ns, 'repo_root', lambda: Path(d)):
            (Path(d) / 'a.py').write_text('1\n2\n', encoding='utf-8')
            src = '## 項目\n- a: b\n  根拠: a.py:2, a.py:1-3、`no.py:1`、a.py:0、[x.py:9](https://e.x)\n```\n  根拠: z.py:1\n```\n'
            found = ns.broken_sources(src)
        self.assertEqual(len(found), 3, found)
        self.assertIn('a.py:1-3」の行が無い', found[0])
        self.assertIn('no.py:1」のファイルが無い', found[1])

    def test_gist_goes_into_heading_even_when_folded(self):
        page = ns.build('# 要判断 1 件 | x\n## 要判断: q\n推奨: a — r\n## 一 | 要約 `c`\n本文\n## 二 | 畳む節\n本文\n'
                        '## 注意点 | 残り\n- n\n## 付録: 経緯 | ログ\nlog\n## 項目 | 済み\n- p: q\n', 'R')
        self.assertIn('<summary>一<span class="gist">要約 <code>c</code></span></summary>', page)
        for head in ('二', '注意点 1 件', '経緯', '項目 1 件'):
            self.assertRegex(page, f'<summary>{head}<span class="gist">')
        self.assertIn('data-title="二"', page)
        with self.assertRaises(ns.InputError):
            ns.build('# 対応不要 | x\n## 一 | ' + 'あ' * 41 + '\n本文\n', 'R')

    def test_pipe_in_heading_code_is_not_a_gist(self):
        page = ns.build('# 対応不要 | x\n## 付録: `git log | head` の出力\nlog\n## a \\| b | 要約\n本文\n', 'R')
        self.assertIn('<summary><code>git log | head</code> の出力</summary>', page)
        self.assertIn('a | b<span class="gist">要約</span></summary>', page)

    def test_gist_does_not_decide_kind(self):
        words = ns.render_body('# 対応不要 | x\n## 結果 | エラーは 0 件\n本文\n')[3]
        self.assertEqual(ns.infer_kind(words), 'investigation')

    def test_unreadable_source_does_not_stop_the_sheet(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ns, 'repo_root', lambda: Path(d)):
            (Path(d) / 'a.log').write_text('1\n', encoding='utf-8')
            with mock.patch.object(Path, 'read_bytes', side_effect=PermissionError):
                self.assertEqual(ns.broken_sources('## 項目\n- a: b\n  根拠: a.log:1\n'), [])

    def test_chosen_none_is_not_filler(self):
        page = ns.build('# 対応不要 | x\n## 独断で決めたこと\n- 互換対応: なし\n  別案: 旧形式も読む\n', 'R')
        self.assertEqual(checker.check_sheet(page)[1], [])

    def test_items_panel_has_one_heading(self):
        page = ns.build('# 要対応 | x\n## 項目: 観点 / 根拠\n- [優先] p: q\n', 'R')
        self.assertIn('data-title="項目: 観点 / 根拠">\n<details class="fold"><summary>項目 1 件 <span class="tag priority">優先 1</span></summary>', page)
        self.assertNotIn('class="tag priority"', ns.build('# 対応不要 | x\n## 項目\n- p: q\n', 'R'))

    def test_items_bar_counts_new_rows(self):
        src = '# 対応不要 | x\n## 項目\n- p: q\n- r: s\n'
        self.assertIn('<summary>項目 2 件 <span class="tag tag-blue">新 1</span></summary>', ns.build(src, 'R', prev=['p']))
        self.assertNotIn('>新', ns.build(src, 'R'))

    def test_blocks_carry_title_for_comments(self):
        page = ns.build('# 要判断 1 件 | x\n## 要判断: `A` "q"\n推奨: a — r\n## 付録: 経緯\nlog\n', 'R')
        self.assertIn('id="sec-1" data-title="A &quot;q&quot;"', page)
        self.assertIn('id="sec-2" data-title="経緯"', page)

    def test_jump_bar_only_in_detail(self):
        src = '# 要判断 1 件 | x\n## 要判断: A\n推奨: a — r\n## 項目\n- [優先] p: q\n'
        self.assertIn('<nav class="jump"><a href="#sec-1">要判断 1</a> <a href="#item-1">優先 1</a></nav>',
                      ns.build(src, 'R', layout='detail'))
        self.assertNotIn('<nav class="jump">', ns.build(src, 'R'))

    def test_single_target_has_no_jump_bar(self):
        self.assertNotIn('<nav class="jump">', ns.build('# 要判断 1 件 | x\n## 要判断: A\n推奨: a — r\n', 'R', layout='detail'))

    def test_every_section_but_decisions_is_folded(self):
        src = ('# 要判断 1 件 | x\n## 要判断: A\n推奨: a — r\n## 一\nあ\n## 図\n```svg\n<svg viewBox="0 0 10 10"></svg>\n```\n'
               '## 項目\n- [優先] p: q\n## 独断で決めたこと\n- 保存: しない\n  別案: 残す\n## 注意点\n- n\n## 付録: 経緯\nlog\n')
        blocks = ns.build(src, 'R').split('<div class="block"')[1:]
        self.assertEqual(len(blocks), 7)
        self.assertIn('<section class="decision"', blocks[0])
        for block in blocks[1:]:
            self.assertRegex(block, r'^[^>]*>\n<details(?: class="fold")?><summary>')

    def test_section_without_gist_is_ng(self):
        def missing(src):
            ctx = {}
            ns.render_body('# 要判断 1 件 | x\n## 要判断: A\n推奨: a — r\n' + src, None, ctx)
            return ns.missing_gists(ctx)
        self.assertEqual(missing('## 一 | 要約\nあ\n## 付録: 経緯\nlog\n'), [])
        found = missing('## 一\nあ\n## 項目\n- p: q\n## 注意点\n- n\n')
        self.assertEqual(len(found), 1)
        self.assertIn('3 個 (「一」「項目」「注意点」)', found[0])

    def test_format_errors_are_reported_together(self):
        src = '# 対応不要 | x\n## 図 | 要約\n```bars\nラベルだけ\n```\n## 項目 | 要約\n- 名前だけ\n## 背景\n本文\n'
        with self.assertRaises(ns.InputError) as caught:
            ns.build(src, 'R')
        for part in ('ラベルだけ', '名前だけ', '要約の無い節が 1 個 (「背景」)'):
            self.assertIn(part, str(caught.exception))

    def test_escaped_fences_are_read(self):
        page = ns.build('# 対応不要 | x\n\\`\\`\\`flow\na -> b\n\\`\\`\\`\n\\`c\\` を直す\n', 'R')
        self.assertIn('<svg', page)
        self.assertIn('<code>c</code>', page)
        quoted = '```text\n\\`\\`\\`flow\n```\n'
        self.assertEqual(ns.unescape_fences(quoted), quoted)

    def test_short_columns_do_not_wrap(self):
        page = ns.build('# 対応不要 | x\n## 表\n| 番号 | 説明 |\n|---|---|\n| 10 | 折り返してよい長さの説明の文 |\n', 'R')
        self.assertIn('<th class="nw">番号</th><th>説明</th>', page)
        self.assertIn('<td class="nw">10</td><td>', page)

    def test_long_source_path_shows_file_name(self):
        with mock.patch.object(ns, 'source_uri', return_value='vscode://file/x'):
            link = ns.source_link('src/features/pull-requests/PrDiffReview.tsx:352')
        self.assertIn('<code>PrDiffReview.tsx:352</code>', link)
        self.assertIn('data-src="src/features/pull-requests/PrDiffReview.tsx:352"', link)

    def test_ng_keeps_the_source_for_editing(self):
        src = '# 対応不要 | x\r\n' + 'あ' * 90 + '\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, 'TEMP': tmp, 'TMP': tmp, 'TMPDIR': tmp, 'PYTHONUTF8': '1'}
            env.pop('ORCA_CHAT_SCRATCH_DIR', None)
            run = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'new-sheet.py'), '-', '--name', 'x', '--no-render'],
                                 input=src.encode(), capture_output=True, env=env)
            self.assertEqual(run.returncode, 1)
            path = re.search(r'本文 (.+?\.md)', run.stdout.decode('utf-8')).group(1)
            self.assertEqual(Path(path).read_bytes().decode('utf-8'), src)

    def test_write_index(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / 'bugs').mkdir()
            (base / 'bugs' / 'bug001.html').write_text(
                ns.build('# 要対応 | 落ちる原因\n## 項目\n- [優先] 解析: 壊れる\n  対応: 直す\n- 他: ok\n', 'R'), encoding='utf-8')
            (base / 'old #3%.html').write_text('<title>古い報告</title>', encoding='utf-8')
            page = ns.write_index(base).read_text(encoding='utf-8')
        self.assertIn('保存したレポート 2 件', page)
        self.assertIn('href="bugs/bug001.html"', page)
        self.assertIn('href="old%20%233%25.html"', page)
        self.assertIn('古い報告', page)
        self.assertIn('<th scope="row">解析</th><td>直す</td>', page)
        self.assertNotIn('<th scope="row">他</th>', page)

    def test_write_index_takes_open_items_from_latest_version(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for n, created in ((1, '2026-01-01T00:00'), (2, '2026-02-01T00:00')):
                page = ns.wrap(*ns.render_body(f'# 要対応 | 版{n}\n## 項目\n- [優先] 甲{n}: 壊れる\n', None, ctx := {})[:3],
                               'sheet', 'R', ctx, 'bug', 'demo')
                page = page.replace(ns.DATA_RE.search(page).group(1).split('"created": "')[1].split('"')[0], created, 1)
                (base / f'bug00{n}.html').write_text(page, encoding='utf-8')
            index = ns.write_index(base).read_text(encoding='utf-8')
        self.assertIn('<th scope="row">甲2</th>', index)
        self.assertNotIn('<th scope="row">甲1</th>', index)
        self.assertIn('版1', index)  # 古い版も一覧の表には残す

    def test_independent_priority_findings_need_no_figures(self):
        src = ('# 要対応 | 保存先と再試行の確認が必要\n## 項目\n'
               '- [優先] 保存先: 画面で確認できない\n  対応: 保存先を表示する\n'
               '- [優先] 再試行: 可否を未確認\n  対応: 実機で確認する\n')
        page = ns.build(src, 'R')
        self.assertEqual(page.count('class="item priority"'), 2)
        self.assertNotIn('<svg', page)
        self.assertEqual(checker.check_sheet(page)[:2], ([], []))

    def test_longer_report_passes_with_single_figure(self):
        src = ('# 対応不要 | 公開前に中止できる\n```graph\n'
               '確認 -> 公開\n確認 -> !中止 | エラー\n```\n'
               '## 確認した範囲\n'
               '対象は一般利用者が使う公開画面と、管理者が同じページを公開するときの画面。どちらも確認結果が出るまで次の操作を待つ。\n\n'
               '一般利用者は自分が作成したページを確認した。管理者は別の利用者が作成したページも確認し、公開履歴と画面の表示を照合した。\n\n'
               '確認に成功すると、確認時の内容で公開される。別のタブから下書きを更新した場合は、最初の画面を開き直してから操作をやり直す。\n\n'
               '確認に失敗すると、公開済みの内容は切り替わらない。元の下書きも残るので、利用者は失敗の理由を確認して入力を編集できる。\n\n'
               '同じ入力で操作を繰り返した場合も、中止した回は公開履歴に追加されない。一度公開したページは、取り下げるまで閲覧できる。\n\n'
               '確認に時間がかかった場合の検証では、画面を離れた後に公開されていないかを、別の利用者の画面と公開履歴の両方で確かめた。\n\n'
               'スマートフォンでは表示の折り返しを確認した。長いタイトルで中止した場合も、理由の表示と編集へ戻る操作が同時に見える。\n')
        page = ns.build(src, 'R')
        body = page.split('<main>', 1)[1].split('</main>', 1)[0]
        self.assertGreater(checker.prose_length(body)[0], 400)
        self.assertEqual(page.count('<svg'), 1)
        self.assertEqual(checker.check_sheet(page)[:2], ([], []))


if __name__ == '__main__':
    unittest.main()
