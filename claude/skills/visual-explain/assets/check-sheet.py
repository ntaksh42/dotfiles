#!/usr/bin/env python3
"""visual-explain — 比較シートと報告シートの機械検査。

  python3 check-sheet.py ./review/<topic>.html

人に見せる前に「無言で壊れる不備」だけを捕まえる。画面を見ても気づけない類の欠陥:
  - TODO の残り
  - 問いカード・回答フォームの混入 (推奨は論点の下の .pick 行に書く)
  - 相対 URL の外部参照 (self-contained 違反)
  - 比較シート: 推奨の行 (.pick) が無い論点、文字の多すぎ (本文の文章 600 字超、結論 120 字超)
  - 報告シート (NG): 結論 40 字超、「次:」の埋め草、箇条書き 6 個以上、段落・箇条書き 1 つが 80 字超
  - 報告シート (警告): タイトルの状態の語の欠落・ずれ、
    本文 800 字超、表のセル 40 字超、畳みが本文より長い、
    表のセルの埋め草 (「特になし」「引き続き注視」など、することの無い対応案)
  - 詳細 (<!-- report-sheet detail -->): 本文の総量・箇条書きの個数の目安は当てない。段落の上限は当てる

終了コード 0 = 出してよい / 1 = 直してから出す。標準ライブラリのみ (python3.8+)。
"""
import argparse
import html as htmllib
import json
import re
import sys
from pathlib import Path


# 上限はスキル直下の limits.json にまとめてある (reply-check hook と共有)
LIMITS = json.loads((Path(__file__).resolve().parent.parent / 'limits.json').read_text(encoding='utf-8'))
PROSE_LIMIT = LIMITS['comparison']['prose']
CONCL_LIMIT = LIMITS['comparison']['title']
REPORT_PROSE_LIMIT = LIMITS['sheet']['prose']
REPORT_CONCL_LIMIT = LIMITS['sheet']['title']
REPORT_CELL_LIMIT = LIMITS['sheet']['cell']
REPORT_BULLET_LIMIT = LIMITS['hook']['bullets']      # 会話の箇条書きの上限と同じ
REPORT_PARA_LIMIT = LIMITS['sheet']['paragraph']     # 段落・箇条書き 1 つの上限
STATE_WORDS = r'対応不要|要判断\s*\d+\s*件|要対応|未完了'
FILLER = r'(特に)?(なし|無し|不要|対応不要|なし。|-|—|ー|－)|(引き続き|今後も)?(注視|様子見|監視|経過観察)(する)?|念のため(確認|見直し)(する)?|現状維持|そのまま'


def visible_len(fragment: str) -> int:
    text = htmllib.unescape(re.sub(r'<[^>]+>', '', fragment))
    return len(re.sub(r'\s+', '', text))


def prose_length(live: str):
    """本文の文章 (見出し・結論・段落・キャプション・表) の文字数。SVG と畳みの中は数えない。"""
    body = re.sub(r'<(svg|details|style)\b.*?</\1>', '', live, flags=re.DOTALL)
    parts = re.findall(r'<(h1|h2|p|figcaption|td|th|li)\b[^>]*>(.*?)</\1>', body, flags=re.DOTALL)
    concl = re.search(r'<div class=["\']concl["\'][^>]*>(.*?)</div>', body, flags=re.DOTALL)
    concl_html = concl.group(1) if concl else ''
    concl_len = visible_len(concl_html)
    # 結論の中の <p> は parts で数えているので、合計には足さない
    concl_rest = visible_len(re.sub(r'<p\b.*?</p>', '', concl_html, flags=re.DOTALL))
    gl = sum(visible_len(t) for t in re.findall(r'<div class=["\']gl["\'][^>]*>(.*?)</div>', body, flags=re.DOTALL))
    return sum(visible_len(t) for _, t in parts) + concl_rest + gl, concl_len


INLINE_SCRIPT = re.compile(r'<script\b(?![^>]*\bsrc=)[^>]*>.*?</script>', re.DOTALL)


def check_sheet(html: str):
    # 中身を持つ script (生成器の JS と、本文の文字を含む report-data) は検査しない。src 付きの script は外部参照の検査に残す
    html_wo_scripts = INLINE_SCRIPT.sub('', html)
    live = re.sub(r'<!--.*?-->', '', html_wo_scripts, flags=re.DOTALL)
    errors, warns = [], []
    n_todo = len(re.findall(r'TODO', html_wo_scripts))
    if n_todo:
        errors.append(f'TODO が {n_todo} 箇所残っている (雛形のコメントを埋めるか削る)')
    if re.search(r'class=["\'][^"\']*\bqcard\b', live) or re.search(r'<input[^>]*type=["\']radio', live):
        errors.append('問いカード / radio がある — 推奨は論点の下の .pick 行に書き、答えは会話で受ける')
    for m in re.finditer(r'<(?:script|link|img)[^>]*(?:src|href)=["\'](?!https:|data:|file:|#|mailto:|//)([^"\']+)["\']', live):
        warns.append(f'相対 URL の外部参照: {m.group(1)} (data URI か https 絶対 URL にする)')
    is_report = bool(re.search(r'<!-- report-sheet( detail)? -->', html))
    # 詳細 (本文 800 字超で new-sheet.py が選ぶ形) には、シートの字数・箇条書きの目安を当てない
    is_detail = '<!-- report-sheet detail -->' in html
    if not is_report and 'review-sheet-format: v6' not in html:
        warns.append('<!-- review-sheet-format: v6 --> が無い (どの規約で書いたシートかの目印)')
    total, concl = prose_length(live)
    if is_report:
        shown = re.sub(r'<(svg|details|style)\b.*?</\1>', '', live, flags=re.DOTALL)
        long_paras = [n for n in (visible_len(b) for _, b in re.findall(r'<(p|li)\b[^>]*>(.*?)</\1>', shown, flags=re.DOTALL))
                      if n > REPORT_PARA_LIMIT]
        if long_paras:
            errors.append(f'段落・箇条書き {len(long_paras)} 個が {REPORT_PARA_LIMIT} 字超 (最長 {max(long_paras)} 字)。'
                          '文を分けるか短くする。経緯は「## 付録」に畳む')
        title = re.search(r'<h1\b[^>]*>(.*?)</h1>', live, flags=re.DOTALL)
        n_dec = len(re.findall(r'<section class=["\']decision["\']', live))
        if title:
            state = re.search(r'<span class=["\']state\b[^"\']*["\'][^>]*>(.*?)</span>', title.group(1), flags=re.DOTALL)
            state_text = htmllib.unescape(re.sub(r'<[^>]+>', '', state.group(1))).strip() if state else ''
            if not re.fullmatch(STATE_WORDS, state_text):
                warns.append(f'状態の語「{state_text}」が決まった語でない — タイトルの先頭に 対応不要 / 要判断 n 件 / 要対応 / 未完了 のどれかを置く')
            else:
                dec_match = re.fullmatch(r'要判断\s*(\d+)\s*件', state_text)
                if dec_match and int(dec_match.group(1)) == 0:
                    errors.append('状態の語に「要判断 0 件」は使えない — 決めてもらうことが無ければ 対応不要 / 要対応 / 未完了 にする')
                elif dec_match and int(dec_match.group(1)) != n_dec:
                    errors.append(f'タイトルは「{state_text}」だが「## 要判断:」が {n_dec} 件 — 件数を合わせる')
                elif not dec_match and n_dec > 0:
                    errors.append(f'「## 要判断:」が {n_dec} 件あるのに状態の語が「{state_text}」 — タイトルを「# 要判断 {n_dec} 件 | ...」にする')
            concl = visible_len(title.group(1)) - visible_len(state_text)
        if not is_detail and total > REPORT_PROSE_LIMIT:
            warns.append(f'本文の文章が {total} 字 (目安 {REPORT_PROSE_LIMIT} 字以内)。説明は図のラベルへ移すか、項目を絞る。判断や行動に要る項目は畳まない')
        # 項目の根拠・対応と、図と同じ内容を伝える文章は付録の分量に含めない
        folded = sum(visible_len(t) for t in re.findall(
            r'<details\b(?![^>]*class=["\'](?:item|sequence-description)\b)[^>]*>(.*?)</details>', live, flags=re.DOTALL))
        if not is_detail and folded > total:
            warns.append(f'畳みの中 ({folded} 字) が本文 ({total} 字) より長い。読み手が判断や行動に使う項目が <details> に入っていないか見直す')
        if concl > REPORT_CONCL_LIMIT:
            errors.append(f'結論 (タイトル) が {concl} 字 (上限 {REPORT_CONCL_LIMIT} 字・1 文)。補足は次の行へ移す')
        body = re.sub(r'<svg\b.*?</svg>|<details\b(?![^>]*class=["\']item\b).*?</details>', '', live, flags=re.DOTALL)
        n_li = len(re.findall(r'<li\b', body))
        if not is_detail and n_li > REPORT_BULLET_LIMIT:
            errors.append(f'箇条書きが {n_li} 個 (上限 {REPORT_BULLET_LIMIT} 個)。6 個以上は「## 項目」に並べる')
        # 表のセルと、項目の内容・対応案 (どちらも 1 行で読める長さにする)
        cells = [a or b for a, b in re.findall(
            r'<td\b[^>]*>(.*?)</td>|<(?:span|p) class=["\']item-(?:body|act)["\']>(.*?)</(?:span|p)>',
            re.sub(r'<(span|code) class=["\']evidence-line["\'].*?</\1>', '', body, flags=re.DOTALL), flags=re.DOTALL)]
        long_cells = [n for n in (visible_len(t) for t in cells) if n > REPORT_CELL_LIMIT]
        if long_cells and not is_detail:
            warns.append(f'表のセル・項目の内容 {len(long_cells)} 個が {REPORT_CELL_LIMIT} 字超 (最長 {max(long_cells)} 字)。文でなく句で書く')
        fillers = [t for t in (htmllib.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in cells) if re.fullmatch(FILLER, t)]
        if fillers:
            warns.append(f'することの無い埋め草が {len(fillers)} 個 (例「{fillers[0]}」)。対応案のセルは空にし、全行で空なら列ごと削る')
        nxt = re.search(r'<div class=["\']next["\'][^>]*><b>.*?</b><span>(.*?)</span>', live, flags=re.DOTALL)
        if nxt:
            nxt_text = htmllib.unescape(re.sub(r'<[^>]+>', '', nxt.group(1))).strip()
            if re.match(r'(特に)?(なし|無し|不要|対応不要)(?![^\s。、])|(' + FILLER + r')。?$', nxt_text):
                errors.append(f'「次:」が埋め草 (「{nxt_text[:20]}」)。読み手がすることが無ければ「次:」の行を消す')
    if not is_report and total > PROSE_LIMIT:
        warns.append(f'本文の文章が {total} 字 (目安 {PROSE_LIMIT} 字以内)。絵で分かる説明から削り、判断外の決定は <details> へ')
    if not is_report and concl > CONCL_LIMIT:
        warns.append(f'結論が {concl} 字 (目安 {CONCL_LIMIT} 字以内・2 文まで)')
    ids = set(re.findall(r'\bid=["\']([^"\']+)["\']', live))
    points = sorted(i for i in ids if re.fullmatch(r'p\d+', i))
    if not is_report:
        for m in re.finditer(r'<section class=["\']pt["\'] id=["\'](p\d+)["\'][^>]*>(.*?)</section>', live, flags=re.DOTALL):
            if not re.search(r'class=["\']pick["\']', m.group(2)) or '推奨' not in m.group(2):
                errors.append(f'論点 #{m.group(1)} に推奨の行 (.pick) が無い — 推奨はシートの論点の下に書き、会話には書かない')
    return errors, warns, ids, points


def main() -> None:
    ap = argparse.ArgumentParser(description='比較シートと報告シートを、人に見せる前に検査する。')
    ap.add_argument('sheet', help='シート HTML (例: ./review/topic.html)')
    a = ap.parse_args()

    path = Path(a.sheet)
    if not path.is_file():
        sys.exit(f'check-sheet: シートが見つからない: {path}')
    errors, warns, _, _ = check_sheet(path.read_text(encoding='utf-8'))

    out = [f'  NG  {e}' for e in errors] + [f'  ??  {w}' for w in warns]
    if not out:
        out.append('  OK  不備なし。比較シートなら試問 (references/preflight.md) に進む')
    msg = f'check-sheet: {path}\n' + '\n'.join(out)
    try:
        print(msg)
    except UnicodeEncodeError:              # Windows の cp932 コンソール対策
        sys.stdout.buffer.write(msg.encode('utf-8', 'replace') + b'\n')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
