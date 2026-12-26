"""visual-explain — 短い記法から報告シートの SVG を描く (new-sheet.py が読み込む)。

座標を手で書かずに図を足せるようにする。色は雛形の CSS が付けるので、ここでは fill や stroke を書かない。

flow (流れ・食い違い・前後): 1 行が 1 段。箱を `->` でつなぎ、`!` を前に付けた箱を要点として赤くする。
  `段名: ` で始めると左端に段の名前を出す。続く段で同じ列の箱がどちらも `!` なら、縦の点線で結ぶ。
  `# ` で始まる行は図の上に出す条件の文。

    # 保存に失敗したとき
    画面: 保存を押す -> 「保存しました」 -> !一覧に出る
    実際: 保存を押す -> 書き込みに失敗 -> !一覧に無い

bars (量): 1 行が 1 本。`ラベル | 値` で、値の最初の数で棒の長さを決め、値の文字はそのまま棒の端に出す。
  `!` を前に付けた行を要点として赤くする。`# ` で始まる行は図の上に出す文。

    # 閾値ごとに残る差し戻し
    今 (5 行・300 字) | 158 回
    !7 行・400 字 | 88 回
"""
import html
import json
import re
from pathlib import Path

PAD = 16
CHAR_W = {True: 8.5, False: 15}   # ASCII かどうかで 1 字の幅を見積もる (font-size 14px)
LINE_H = 20
_LIMITS = json.loads((Path(__file__).resolve().parent.parent / 'limits.json').read_text(encoding='utf-8'))['figure']
MAX_BOXES = _LIMITS['boxes']  # 1 枚の図の箱の上限 (状態の升目・量・やり取りは除く)
MAX_RED = _LIMITS['red']      # 1 枚の図で赤くする要素の上限
FIG_W = _LIMITS['width']      # 図を描く幅の上限。広く描くと狭い枠で縮み、文字が読めなくなる
MIN_SCALE = _LIMITS['min_scale']  # 表示で縮めてよい下限。これより狭い枠では横にスクロールさせる


def check_budget(kind: str, boxes: int, red: int):
    if boxes > MAX_BOXES:
        raise ValueError(f'{kind} の箱が {boxes} 個 (上限 {MAX_BOXES} 個) — 箱をまとめるか図を分ける')
    check_red(red)


def check_red(red: int):
    if red > MAX_RED:
        raise ValueError(f'赤 (!) が {red} 個 (上限 {MAX_RED} 個) — 要点の要素だけに付ける')


NUM_W = 10.5   # 数字は .num で太く大きく描くので、ASCII より広く見積もる
# 単独の数・金額・件数だけを目立たせ、型番・識別子・版番号 (V4、GPT-6.2、id=0、3.12.4) の数字は除外する
NUM_RUN = re.compile(r'(?<![A-Za-z0-9_=/.\#@])(?<![A-Za-z0-9]-)\d+(?:,\d{3})*(?:\.\d+)?(?![.\d])')


def text_w(s: str) -> float:
    return sum(NUM_W if c.isdigit() else CHAR_W[ord(c) < 128] for c in s)


def label_html(s: str, emphasize=True) -> str:
    """箱の文字。数字だけを .num で大きく描き、量の変化を文字を読む前に目に入れる。"""
    if not emphasize:
        return html.escape(s)
    out, last = [], 0
    for m in NUM_RUN.finditer(s):
        out += [html.escape(s[last:m.start()]), f'<tspan class="num">{html.escape(m.group(0))}</tspan>']
        last = m.end()
    return ''.join(out) + html.escape(s[last:])


# 折り返してよい塊: 英数字の語 (- _ / の後では切れる)、カタカナ語や漢字語とそれに続くひらがな、ひらがなの並び
CHUNK = re.compile(r'[\x21-\x7e]+|\s+|[ァ-ヺー・]+[ぁ-ゟ]*|[一-鿿々]+[ぁ-ゟ]*|[ぁ-ゟ]+|.')


def chunks(s: str):
    out = []
    for t in CHUNK.findall(s):
        if re.match(r'[\x21-\x7e]', t):
            parts = re.findall(r'[^\-_/]*[\-_/]+|[^\-_/]+', t)
        else:
            parts = [t]
        for part in parts:
            # 閉じ括弧・句読点は前の塊に、開き括弧の後は同じ塊に。「7 個」のような数と単位は離さない
            if out and (re.match(r'^[)\]）」』、。,.・]', part) or re.search(r'[(\[（「『]$', out[-1])
                        or (re.search(r'\d\s+$', out[-1]) and not part.isascii())):
                out[-1] += part
            elif out and part.isspace() and re.search(r'\d$', out[-1]):
                out[-1] += part
            else:
                out.append(part)
    return out


def greedy(tokens, width, split_long):
    lines, cur = [], ''
    queue = list(tokens)
    while queue:
        t = queue.pop(0)
        # 1 行に入らない塊は字で割る。英数字の語は split_long のときだけ割る
        if text_w(t.strip()) > width and len(t) > 1 and (split_long or not t.isascii()):
            cut = len(t) - 1
            while cut > 1 and text_w(t[:cut]) > width:
                cut -= 1
            queue.insert(0, t[cut:])
            t = t[:cut]
        if cur and text_w((cur + t).rstrip()) > width and not t.isspace():
            lines.append(cur.rstrip())
            cur = t
        else:
            cur += t
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or ['']


def wrap(s: str, width: float, *, split_long=False):
    """見積もった幅で、語の切れ目を選んで折り返す。行数を増やさない範囲で行の長さをそろえ、末尾の 1 字残りを防ぐ。"""
    tokens = chunks(s)
    lines = greedy(tokens, width, split_long)
    if len(lines) < 2:
        return lines
    longest = max(text_w(t.strip()) for t in tokens)
    narrow = max(width * 0.5, min(longest, width))
    while narrow < width:
        even = greedy(tokens, narrow, split_long)
        if len(even) == len(lines):
            return even
        narrow += 4
    return lines


def text_el(x, y, lines, anchor='middle', cls=''):
    """lines を y を中心に縦に並べた <text>。"""
    top = y - (len(lines) - 1) * LINE_H / 2 + 5
    c = f' class="{cls}"' if cls else ''
    num = cls not in ('cap', 'head', 'sub', 'edge-label', 'state', 'bar-label') and not cls.startswith('ui-')   # 見出し・補助・棒の項目名では数字を目立たせない
    if len(lines) == 1:
        return f'<text x="{x:.0f}" y="{top:.0f}" text-anchor="{anchor}"{c}>{label_html(lines[0], num)}</text>'
    spans = ''.join(f'<tspan x="{x:.0f}" dy="{0 if i == 0 else LINE_H}">{label_html(l, num)}</tspan>'
                    for i, l in enumerate(lines))
    return f'<text x="{x:.0f}" y="{top:.0f}" text-anchor="{anchor}"{c}>{spans}</text>'


BADGE = re.compile(r'(<g class="(key|changed)"><rect x="(\d+)" y="(\d+)"[^>]*/>)')


def badges(markup: str) -> str:
    """要点の箱に ! 、変更の焦点の箱に ✓ の印を添える。色を区別できなくても、どの箱が要点か分かるようにする。"""
    def add(m):
        x, y = int(m.group(3)), int(m.group(4))
        mark = '!' if m.group(2) == 'key' else '✓'
        return (m.group(1) + f'<g class="badge"><circle cx="{x + 2}" cy="{y + 2}" r="9"/>'
                f'<text x="{x + 2}" y="{y + 6}" text-anchor="middle">{mark}</text></g>')
    return BADGE.sub(add, markup)


def svg(height, body, label, width=None, fit=True):
    width = width or FIG_W
    # 広い画面でも描いた寸法より拡大しない (拡大すると箱の少ない図ほど縦に伸びる)。中央に置き、狭い画面では
    # MIN_SCALE まで縮め、それより狭ければ枠の中で横にスクロールさせる (文字を読めない大きさにしない)
    grow = (f' style="width:100%;max-width:{width}px;min-width:{width * MIN_SCALE:.0f}px;'
            'margin-left:auto;margin-right:auto"') if fit else ''
    return (f'<svg viewBox="0 0 {width} {height:.0f}" width="{width}"{grow} role="img" aria-label="{html.escape(label)}">'
            + badges(''.join(body)) + '</svg>')


def split_caption(code: str):
    caption, rows = [], []
    for line in code.splitlines():
        if not line.strip():
            continue
        if line.lstrip().startswith('#'):
            caption.append(line.lstrip().lstrip('#').strip())
        else:
            rows.append(line.strip())
    return ' '.join(caption), rows


LINKER = None   # new-sheet.py が差し込む。`path:行` を開く URL にする関数 (実在しないファイルなら None)
LINK_TAIL = re.compile(r'\s+@([^\s@]+:\d+)$')


class Named(str):
    """箱の名前。末尾に `@path:行` を書くと link に入り、箱を押すとそのファイルの行が開く。"""
    link = ''


def key_name(s: str):
    s = s.strip()
    key = s.startswith('!')
    s = s[1:].strip() if key else s
    m = LINK_TAIL.search(s)
    name = Named(s[:m.start()].strip() if m else s)
    name.link = m.group(1) if m else ''
    return key, name


def linked(markup: str, name) -> str:
    """箱の名前に根拠のリンクがあり、ファイルが実在するなら、箱をエディタで開くリンクで包む。"""
    uri = LINKER(name.link) if LINKER and getattr(name, 'link', '') else None
    return f'<a class="src" href="{html.escape(uri)}" data-src="{html.escape(name.link)}">{markup}</a>' if uri else markup


def take_steps(lines, kind):
    """`@steps` の行と、`@番号 説明` の行を抜き出す。返り値は (段階を追う図か, 番号 -> 説明, 残りの行)。"""
    steps, notes, rest = False, {}, []
    for line in lines:
        m = re.match(r'^@(\d+)\s+(.+)$', line)
        if line == '@steps':
            steps = True
        elif m:
            if int(m.group(1)) in notes:
                raise ValueError(f'{kind} の段の説明 @{m.group(1)} が 2 回ある')
            notes[int(m.group(1))] = m.group(2).strip()
        else:
            rest.append(line)
    if notes and not steps:
        raise ValueError(f'{kind} の段の説明 (@番号 説明) は、先頭に @steps を書いた図でだけ使う')
    return steps, notes, rest


def lit(markup: str, steps) -> str:
    """段階の番号を付ける。SHEET_JS が、選んだ段階の番号を持たない要素を薄くする。"""
    return f'<g data-step="{" ".join(map(str, steps))}">{markup}</g>' if steps else markup


def step_controls(labels, titles=None) -> str:
    """段階を送るボタン。JavaScript が無ければ隠れたままになり、図の全体が見える。"""
    buttons = ['<button type="button" data-step-move="-1">前へ</button>',
               '<button type="button" data-step-move="1">次へ</button>',
               '<button type="button" data-step-target="" aria-pressed="true">全体</button>']
    for i, label in enumerate(labels, 1):
        hint = f' title="{html.escape(titles[i - 1])}" aria-label="{i}: {html.escape(titles[i - 1])}"' if titles else ''
        buttons.append(f'<button type="button" data-step-target="{i}" aria-pressed="false"{hint}>{html.escape(label)}</button>')
    return '<div class="step-controls" role="group" aria-label="強調する段階" hidden>' + ''.join(buttons) + '</div>'


def step_figure(diagram: str, names, notes, kind) -> str:
    """図の下に段階を送るボタンと、段ごとの説明を置く。names は段の名前の列。"""
    if len(names) < 2:
        raise ValueError(f'{kind} の @steps には段が 2 つ以上要る')
    unknown = [n for n in sorted(notes) if not 1 <= n <= len(names)]
    if unknown:
        raise ValueError(f'{kind} の段の説明 @{unknown[0]} に当たる段が無い (段は 1〜{len(names)})')
    listed = ''.join(f'<p class="step-note" data-step="{n}"><b>{n} {html.escape(names[n - 1])}:</b> {html.escape(notes[n])}</p>'
                     for n in sorted(notes))
    if listed:
        listed = f'<div class="step-notes">{listed}</div>'
    return (f'<div class="step-scroll">{diagram}</div>'
            + step_controls([str(i) for i in range(1, len(names) + 1)], names) + listed)


FOLD = 4   # flow の 1 段に並べる箱の上限。超えたら 2 段に折り返す


def unify_arrows(s: str) -> str:
    """→ で書いた矢印も -> として読む (読まないと矢印ごと 1 つの箱の文字になる)。"""
    return s.replace('→', '->')


def flow(code: str) -> str:
    caption, lines = split_caption(code)
    steps, notes, lines = take_steps(lines, 'flow')
    rows = []
    for line in map(unify_arrows, lines):
        m = re.match(r'^([^:：]{1,16})[:：]\s*(.*)$', line)
        label, rest = (m.group(1).strip(), m.group(2)) if m and '->' not in m.group(1) and '@' not in m.group(1) else ('', line)
        boxes = [key_name(b) for b in rest.split('->') if b.strip()]
        if boxes:
            rows.append((label, boxes))
    if not rows:
        raise ValueError('flow の図に箱が無い — 「段名: 箱 -> 箱 -> !要点の箱」の形で 1 行 1 段に書く')
    check_budget('flow', sum(len(b) for _, b in rows), sum(k for _, b in rows for k, _ in b))
    # 1 段だけの長い流れは 2 段に折り返す (横に 5 つ以上並べると FIG_W に収まらず、縮むか要点が枠の外に出る)
    folded = len(rows) == 1 and len(rows[0][1]) > FOLD
    if folded:
        label, boxes = rows[0]
        per = -(-len(boxes) // 2)
        rows = [(label, boxes[:per]), ('', boxes[per:])]
    n = max(len(b) for _, b in rows)

    def at(r, i):   # 縦に並ぶ箱を 1 つの段にする。折り返した流れは通し番号
        return [i + 1 + (r * per if folded else 0)] if steps else None
    label_w = max((text_w(l) for l, _ in rows), default=0)
    label_w = min(label_w + 20, 140) if label_w else 0
    # FIG_W に収まるよう、箱が多いほど矢印の間を詰める。箱の幅は 96 を下限にし、収まらなければ図を広げる
    gap = (44 if n <= 3 else 32) if n > 1 else 0
    # 文字の長い箱は 2 行に収まる幅まで広げる (細いまま折り返すと縦に長くなる)
    want = min(220, max(text_w(name) for _, b in rows for _, name in b) / 2 + 24)
    width = min(FIG_W, max(380, n * 165, round(2 * PAD + label_w + n * want + gap * (n - 1))))
    bw = max(96, (width - 2 * PAD - label_w - gap * (n - 1)) / n)
    width = max(width, round(2 * PAD + label_w + n * bw + gap * (n - 1)))
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    prev = None   # (列ごとの要点か, 下端の y, 右端の中心 x)
    pair_labels = (rows[0][0], rows[1][0]) if not folded and len(rows) == 2 else ('', '')
    expect_pair = pair_labels[0] in ('期待', '理想', '想定')
    discrepancy_pair = expect_pair or (pair_labels[0] in ('画面', '表示') and pair_labels[1] in ('実際', '実態', '現実'))
    before_after_pair = pair_labels[0] in ('前', '変更前', '修正前', '旧') and pair_labels[1] in ('後', '変更後', '修正後', '新')
    col_marks = [any(i < len(b) and b[i][0] for _, b in rows) for i in range(n)] if (discrepancy_pair or before_after_pair) else []
    for r_idx, (label, boxes) in enumerate(rows):
        wrapped = [wrap(name, bw - 20, split_long=True) for _, name in boxes]
        row_label = wrap(label, label_w - 12, split_long=True) if label else []
        bh = max(46, max(map(len, [row_label, *wrapped])) * LINE_H + 22)
        if prev is not None:
            y += 40
            if folded:   # 前の段の最後の箱から、この段の最初の箱へ折り返す矢印
                x_end, x_start, mid = prev[2], PAD + label_w + bw / 2, y - 20
                body.append(lit(f'<g><polyline points="{x_end:.0f},{prev[1]:.0f} {x_end:.0f},{mid:.0f} '
                                f'{x_start:.0f},{mid:.0f} {x_start:.0f},{y - 2:.0f}"/>'
                                + arrow_head(x_start, mid, x_start, y - 2) + '</g>', at(r_idx, 0)))
        cy = y + bh / 2
        if row_label:
            body.append(text_el(PAD, cy, row_label, anchor='start'))
        for i, ((key, nm), lines_) in enumerate(zip(boxes, wrapped)):
            x = PAD + label_w + i * (bw + gap)
            box = (f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="8"/>'
                   + text_el(x + bw / 2, cy, lines_))
            if before_after_pair and r_idx == 0 and (key or col_marks[i]):
                g_cls = 'old'
            elif before_after_pair and r_idx == 1 and key:
                g_cls = 'changed'
            elif expect_pair and r_idx == 0 and (key or col_marks[i]):
                g_cls = 'expected'
            elif discrepancy_pair and r_idx == 0 and not key and col_marks[i]:
                g_cls = 'expected'
            else:
                g_cls = 'key' if key else ''
            body.append(lit(linked(f'<g class="{g_cls}">{box}</g>' if g_cls else f'<g>{box}</g>', nm), at(r_idx, i)))
            if i:
                x0, x1 = x - gap + 4, x - 6
                body.append(lit(f'<g><line x1="{x0:.0f}" y1="{cy:.0f}" x2="{x1:.0f}" y2="{cy:.0f}"/>'
                                f'<path d="M{x1 - 8:.0f} {cy - 6:.0f} L{x1:.0f} {cy:.0f} L{x1 - 8:.0f} {cy + 6:.0f}"/></g>',
                                at(r_idx, i)))
            connect = (prev[0][i] and key) or ((discrepancy_pair or before_after_pair) and (prev[0][i] or key)) if (not folded and prev is not None and i < len(prev[0])) else False
            if connect:
                cx = x + bw / 2
                c_cls = 'changed' if before_after_pair else 'key'
                body.append(lit(f'<g class="{c_cls}"><line x1="{cx:.0f}" y1="{prev[1]:.0f}" x2="{cx:.0f}" y2="{y:.0f}" '
                                f'stroke-dasharray="6 5"/></g>', at(r_idx, i)))
        prev = ([k for k, _ in boxes], y + bh, PAD + label_w + (len(boxes) - 1) * (bw + gap) + bw / 2)
        y += bh
    if folded:
        rows = [(rows[0][0], rows[0][1] + rows[1][1])]
    description = '。'.join((f'{name}、' if name else '') + ' → '.join(box for _, box in boxes)
                          for name, boxes in rows)
    diagram = svg(y + PAD, body, f'{caption}。{description}' if caption else description, width)
    if not steps:
        return diagram
    columns = [[str(b[i][1]) for _, b in rows if i < len(b)] for i in range(max(len(b) for _, b in rows))]
    return step_figure(diagram, [' / '.join(dict.fromkeys(names)) for names in columns], notes, 'flow')


NUM = re.compile(r'-?\d+(?:\.\d+)?')


def bars(code: str) -> str:
    caption, lines = split_caption(code)
    rows, ref = [], None   # ref: 基準線 (ラベル, 値の文字, 値)
    for line in lines:
        name, sep, value = line.rpartition('|')
        if line.startswith('@基準'):
            m = NUM.search(value.replace(',', ''))
            if not sep or not m or ref or not name[3:].strip():
                raise ValueError(f'bars の基準線は 1 本だけ、「@基準 ラベル | 値」の形で書く: {line}')
            ref = (name[3:].strip(), value.strip(), float(m.group(0)))
            continue
        if not sep:
            raise ValueError(f'bars の行に「|」が無い: {line} — 「ラベル | 値」の形で書く')
        key, name = key_name(name)
        m = NUM.search(value.replace(',', ''))
        if not m:
            raise ValueError(f'bars の値に数が無い: {line}')
        rows.append((key, name, value.strip(), float(m.group(0))))
    if not rows:
        raise ValueError('bars の図に行が無い — 「ラベル | 値」を 1 行 1 本で書く')
    top = max([v for *_, v in rows] + ([ref[2]] if ref else [])) or 1
    width = FIG_W
    label_w = min(max(text_w(n) for _, n, _, _ in rows) + 24, 240)
    value_w = min(max(text_w(v) for _, _, v, _ in rows) + 16, 200)
    area = max(120, width - 2 * PAD - label_w - value_w)
    body, val_layer, y = [], [], PAD
    if caption:
        cap_lines = wrap(caption, width - 2 * PAD)
        body.append(text_el(PAD, y + 8, cap_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(cap_lines)
    top_y = y
    if ref:
        y += 24   # 基準線のラベルを置く段
    for key, name, value, v in rows:
        lines_ = wrap(name, label_w - 16)
        val_lines = wrap(value, value_w - 12, split_long=True)
        h = max(36, max(len(lines_), len(val_lines)) * LINE_H + 12)
        cy = y + h / 2
        bw = max(2, area * max(v, 0) / top)
        x = PAD + label_w
        val_el = text_el(x + bw + 8, cy, val_lines, anchor='start', cls='halo' if ref else '')
        if ref:
            # 基準線が数値の上を横切らないよう、棒→基準線→縁取り付き数値の順に重ねる
            row = text_el(PAD, cy, lines_, anchor='start', cls='bar-label') + f'<rect class="bar" x="{x:.0f}" y="{cy - 12:.0f}" width="{bw:.0f}" height="24" rx="3"/>'
            body.append(f'<g class="key">{row}</g>' if key else f'<g>{row}</g>')
            val_layer.append(f'<g class="key">{val_el}</g>' if key else f'<g>{val_el}</g>')
        else:
            row = (text_el(PAD, cy, lines_, anchor='start', cls='bar-label')
                   + f'<rect class="bar" x="{x:.0f}" y="{cy - 12:.0f}" width="{bw:.0f}" height="24" rx="3"/>'
                   + val_el)
            body.append(f'<g class="key">{row}</g>' if key else f'<g>{row}</g>')
        y += h + 8
    label = caption or ' / '.join(f'{n} {v}' for _, n, v, _ in rows)
    if ref:
        rx = PAD + label_w + area * ref[2] / top
        end = 'end' if ref[2] / top > 0.7 else 'start'
        shift = -6 if end == 'end' else 6
        body.append(f'<g class="ref"><line x1="{rx:.0f}" y1="{top_y + 16:.0f}" x2="{rx:.0f}" y2="{y - 8:.0f}"/>'
                    + text_el(rx + shift, top_y + 6, [f'{ref[0]} {ref[1]}'], anchor=end, cls='sub') + '</g>')
        body.extend(val_layer)
        label += f'。基準線 {ref[0]} {ref[1]}'
    return svg(y - 8 + PAD, body, label, width)


def sequence(code: str) -> str:
    caption, lines = split_caption(code)
    steps = bool(lines and lines[0] == '@steps')
    if steps:
        lines.pop(0)
    actors = [name.strip() for name in lines.pop(0).split('|')] if lines else []
    if len(actors) < 2 or '' in actors or len(set(actors)) != len(actors) or not lines:
        raise ValueError('sequence は「画面 | サーバー」のように異なる登場主体を並べ、続く行にやり取りを書く')

    # 4 主体からは FIG_W を等分する。1 列が 100 を切る 7 主体以上だけ横に広げる (枠の中でスクロールする)
    width = 360 if len(actors) == 2 else 480 if len(actors) == 3 else max(FIG_W, 100 * len(actors))
    if len(actors) <= 3:   # 隣の主体への矢印の言葉が 2 行に収まるまで列を広げる (細いまま折り返すと縦に長くなる)
        longest = max((text_w(part.strip()) for line in lines for part in line.split('|')[1:]), default=0)
        width = round(min(FIG_W, max(width, (longest / 2 + 40) * len(actors))))
    lane = width / len(actors)
    positions = {name: (i + 0.5) * lane for i, name in enumerate(actors)}
    heading = wrap(caption, width - 2 * PAD, split_long=True) if caption else []
    top = PAD + (len(heading) * LINE_H + 8 if heading else 0)
    actor_lines = [wrap(name, lane - 24, split_long=True) for name in actors]
    header_height = max(map(len, actor_lines)) * LINE_H + 12
    header_bottom = top + header_height
    y = header_bottom + 10
    arrows, step_labels, descriptions = [], [], []
    for i, line in enumerate(lines, 1):
        key, rest = key_name(unify_arrows(line))
        route, _, content = rest.partition('|')
        label, _, annotation = (part.strip() for part in content.partition('|'))
        edge = re.fullmatch(r'(.+?)\s*(->|-x)\s*(.+)', route)
        if not edge or not label:
            raise ValueError(f'sequence のやり取りは「画面 -> サーバー | 保存を依頼 | 注釈」の形で書く: {line}')
        sender, operator, recipient = (part.strip() for part in edge.groups())
        if sender not in positions or recipient not in positions or sender == recipient:
            raise ValueError(f'sequence の矢印には先頭行にある異なる登場主体の名前を使う: {line}')

        x1, x2 = positions[sender], positions[recipient]
        mid, space = (x1 + x2) / 2, abs(x2 - x1) - 16
        labels = wrap(label, space, split_long=True)
        arrow_y = y + len(labels) * LINE_H + 7
        mark = x2 - (1 if x2 > x1 else -1) * 8
        arrow = (f'<line x1="{x1:.0f}" y1="{arrow_y:.0f}" x2="{x2:.0f}" y2="{arrow_y:.0f}"/>'
                 f'<path d="M{mark:.0f} {arrow_y - 4:.0f} L{x2:.0f} {arrow_y:.0f} L{mark:.0f} {arrow_y + 4:.0f}"/>')
        if operator == '-x':
            arrow = (f'<line x1="{x1:.0f}" y1="{arrow_y:.0f}" x2="{mark:.0f}" y2="{arrow_y:.0f}" stroke-dasharray="5 4"/>'
                     f'<path d="M{x2 - 4:.0f} {arrow_y - 4:.0f} l8 8 m0 -8 l-8 8"/>')
        note = wrap(annotation, space, split_long=True) if annotation else []
        cls = 'sequence-step key' if key else 'sequence-step'
        group = text_el(mid, y + len(labels) * LINE_H / 2, labels) + arrow
        if note:
            group += text_el(mid, arrow_y + 6 + len(note) * LINE_H / 2, note, cls='sequence-note')
        arrows.append(f'<g class="{cls}" data-step="{i}">{group}</g>')
        step_labels.append(label)
        route_description = f'{sender} → {recipient}'
        if operator == '-x':
            route_description += '（不達）'
        message = f'<b>{html.escape(route_description)}</b> {html.escape(label)}'
        if annotation:
            message += f'<br>{html.escape(annotation)}'
        descriptions.append(f'<li>{message}</li>')
        y = arrow_y + len(note) * LINE_H + 18

    body = [text_el(PAD, top - 8 - len(heading) * LINE_H / 2, heading, 'start', 'cap')] if heading else []
    for x, name_lines in zip(positions.values(), actor_lines):
        body.append(f'<rect x="{x - lane / 2 + 8:.0f}" y="{top:.0f}" width="{lane - 16:.0f}" height="{header_height}" rx="6"/>')
        body.append(text_el(x, top + header_height / 2, name_lines, cls='sequence-actor'))
        body.append(f'<line class="sequence-lane" x1="{x:.0f}" y1="{header_bottom:.0f}" x2="{x:.0f}" y2="{y:.0f}" stroke-dasharray="4 4"/>')
    diagram = svg(y, body + arrows, caption or 'やり取りの図', width, fit=False)
    controls = step_controls(step_labels) if steps else ''
    description = ('<figcaption><details class="sequence-description"><summary>やり取りを文章で読む</summary>'
                   '<ol>' + ''.join(descriptions) + '</ol></details></figcaption>')
    return (f'<figure class="figure sequence-figure">{controls}'
            f'<div class="sequence-scroll" style="--sequence-width:{width}px">{diagram}</div>{description}</figure>')


def arrow_head(x0, y0, x1, y1):
    """(x0,y0) から (x1,y1) へ向かう矢印の先の path。"""
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 or 1
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    bx, by = x1 - ux * 9, y1 - uy * 9
    return (f'<path d="M{bx - uy * 5:.0f} {by + ux * 5:.0f} L{x1:.0f} {y1:.0f} '
            f'L{bx + uy * 5:.0f} {by - ux * 5:.0f}"/>')


def graph(code: str) -> str:
    caption, lines = split_caption(code)
    steps, notes, lines = take_steps(lines, 'graph')
    step_names, step_at = [], {}   # 段の名前の列、箱の名前か (元, 先) -> 段の番号の列
    nodes, edges, clusters = {}, [], []   # 名前 -> 要点か、(元, 先, ラベル, 要点か)、(枠の名前, [箱])
    links = {}

    def node(raw):
        key, name = key_name(raw)
        if not name:
            raise ValueError('graph の箱の名前が空')
        nodes[name] = nodes.get(name, False) or key
        if name.link:
            links[str(name)] = name
        return name

    for line in map(unify_arrows, lines):
        if line.startswith('@枠'):
            title, sep, members = line[2:].partition(':')
            names = [key_name(m)[1] for m in members.replace('、', ',').split(',') if m.strip()]
            if not sep or not title.strip() or len(names) < 2:
                raise ValueError(f'graph の枠は「@枠 名前: 箱, 箱」の形で、箱を 2 つ以上書く: {line}')
            clusters.append((title.strip(), names))
            continue
        route, _, label = line.partition('|')
        names = [node(part) for part in route.split('->')]
        if len(names) < 2:
            raise ValueError(f'graph の行は「元 -> 先 | 矢印の言葉」の形で書く: {line}')
        key, label = key_name(label)
        for i, (a, b) in enumerate(zip(names, names[1:])):
            if a == b:
                raise ValueError(f'graph の矢印が同じ箱に戻っている: {a} — 別の箱を経由して戻す')
            last = i == len(names) - 2
            edges.append((a, b, label if last else '', key and last))
        if steps:   # 矢印の 1 行を 1 段にする
            step_names.append(' → '.join(names))
            for item in dict.fromkeys([*names, *zip(names, names[1:])]):
                step_at.setdefault(item, []).append(len(step_names))
    if not edges:
        raise ValueError('graph の図に矢印が無い — 「元 -> 先 | 矢印の言葉」を 1 行 1 本で書く')

    # 矢印の赤は、同じ行き先の赤い箱と 1 つに数える
    check_budget('graph', len(nodes), sum(nodes.values()) + sum(k and not nodes[b] for _, b, _, k in edges))
    for title, names in clusters:
        missing = [n for n in names if n not in nodes]
        if missing:
            raise ValueError(f'graph の枠「{title}」の箱が矢印に無い: {"、".join(missing)}')
    # 輪を閉じる矢印 (先が、まだ辿っている途中の箱) は戻りの矢印にして、段の計算から外す
    out = {}
    for i, (a, b, *_) in enumerate(edges):
        out.setdefault(a, []).append((i, b))
    back, state = set(), {}

    def walk(n):
        state[n] = 1
        for i, b in out.get(n, []):
            if state.get(b) == 1:
                back.add(i)
            elif b not in state:
                walk(b)
        state[n] = 2
    for n in nodes:
        if n not in state:
            walk(n)
    forward = [e for i, e in enumerate(edges) if i not in back]
    returns = [e for i, e in enumerate(edges) if i in back]
    # 段は入口からの最長の道のり
    rank = {n: 0 for n in nodes}
    for _ in range(len(nodes) + 1):
        moved = False
        for a, b, *_ in forward:
            if rank[b] < rank[a] + 1:
                rank[b], moved = rank[a] + 1, True
        if not moved:
            break
    layers = [[] for _ in range(max(rank.values()) + 1)]
    for n in nodes:
        layers[rank[n]].append(n)
    # 段をまたぐ矢印は、間の段に通り道を空けて他の箱を横切らないようにする
    paths = []
    for e, (a, b, label, key) in enumerate(forward):
        path = [a]
        for r in range(rank[a] + 1, rank[b]):
            layers[r].append((e, r))
            path.append((e, r))
        paths.append((path + [b], label, key))
    # 親の並び順に寄せて、矢印の交差を減らす
    for r in range(1, len(layers)):
        above = {n: i for i, n in enumerate(layers[r - 1])}

        def center(n, above=above):
            found = [above[p[i]] for p, _, _ in paths for i in range(len(p) - 1) if p[i + 1] == n]
            return sum(found) / len(found) if found else 0
        layers[r].sort(key=center)

    # 枝分かれの無い流れは横に並べる (FIG_W を超えるなら chain が段を折り返す。@枠 も同じ段に収まるなら横並びにする)
    if len(layers) == len(nodes) and all(rank[b] == rank[a] + 1 for a, b, *_ in forward) and not returns:
        chained = chain([layer[0] for layer in layers], nodes, edges, caption, links, clusters, step_at)
        if chained is not None:
            return step_figure(chained, step_names, notes, 'graph') if steps else chained
    side = (120 if any(label for _, _, label, _ in returns) else 60) if returns else 0   # 戻りの矢印を通す右の余白
    width = max(380, max(map(len, layers)) * 150 + 2 * PAD + side)   # 横に 4 つ並んでも FIG_W に収める
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    gap = 52 if any(label for _, label, _ in paths) else 32
    if clusters:
        gap += 16   # 枠の見出しを置く
        y += 20
    pos, boxes = {}, []   # 名前 -> (中心の x, 上端, 下端, 箱の幅)
    for layer in layers:
        slot = (width - 2 * PAD - side) / len(layer)
        bw = min(200, slot - 16)
        wrapped = {n: wrap(n, bw - 16, split_long=True) for n in layer if isinstance(n, str)}
        bh = max(46, max((len(v) for v in wrapped.values()), default=1) * LINE_H + 22)
        for i, n in enumerate(layer):
            cx = PAD + (i + 0.5) * slot
            pos[n] = (cx, y, y + bh, bw)
            if n in wrapped:
                box = (f'<rect x="{cx - bw / 2:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="8"/>'
                       + text_el(cx, y + bh / 2, wrapped[n]))
                boxes.append(lit(linked(f'<g class="key">{box}</g>' if nodes[n] else f'<g>{box}</g>', links.get(n, '')), step_at.get(n)))
        y += bh + gap
    labels = []
    for path, label, key in paths:
        points = [(pos[path[0]][0], pos[path[0]][2])]
        for n in path[1:-1]:
            points += [(pos[n][0], pos[n][1]), (pos[n][0], pos[n][2])]
        points.append((pos[path[-1]][0], pos[path[-1]][1]))
        line = ' '.join(f'{px:.0f},{py:.0f}' for px, py in points)
        arrow = f'<polyline points="{line}"/>' + arrow_head(*points[-2], *points[-1])
        cls = ' class="key"' if key else ''
        on = step_at.get((path[0], path[-1]))
        body.append(lit(f'<g{cls}>{arrow}</g>', on))
        if label:
            (x0, y0), (x1, y1) = points[-2], points[-1]
            labels.append(lit(f'<g{cls}>' + text_el(x0 + (x1 - x0) * 0.5, y0 + (y1 - y0) * 0.45,
                                                    wrap(label, 150, split_long=True), cls='edge-label') + '</g>', on))
    frames = []
    for title, names in clusters:
        x0 = min(pos[n][0] - pos[n][3] / 2 for n in names) - 10
        x1 = max(pos[n][0] + pos[n][3] / 2 for n in names) + 10
        y0, y1 = min(pos[n][1] for n in names) - 10, max(pos[n][2] for n in names) + 10
        for other, (cx, top, bottom, bw) in ((o, p) for o, p in pos.items() if isinstance(o, str) and o not in names):
            if cx + bw / 2 > x0 and cx - bw / 2 < x1 and bottom > y0 and top < y1:
                raise ValueError(f'graph の枠「{title}」の中に枠外の箱「{other}」が入る — 枠の箱を同じ段か隣の段にそろえる')
        frames.append(f'<g class="cluster"><rect x="{x0:.0f}" y="{y0 - 18:.0f}" width="{x1 - x0:.0f}" '
                      f'height="{y1 - y0 + 18:.0f}" rx="10"/>' + text_el(x0 + 8, y0 - 6, [title], anchor='start', cls='sub') + '</g>')
    for n, (a, b, label, key) in enumerate(returns):
        (ax, at, ab, aw), (bx, bt, bb, bw) = pos[a], pos[b]
        lane = width - side + 18 + 14 * n
        sy, ty = (at + ab) / 2, (bt + bb) / 2
        pts = [(ax + aw / 2, sy), (lane, sy), (lane, ty), (bx + bw / 2 + 6, ty)]
        line = ' '.join(f'{px:.0f},{py:.0f}' for px, py in pts)
        cls = 'back key' if key else 'back'
        labels.append(lit(f'<g class="{cls}"><polyline points="{line}"/>' + arrow_head(*pts[-2], *pts[-1])
                          + (text_el(lane + 8, (sy + ty) / 2, wrap(label, side - 34, split_long=True), anchor='start', cls='edge-label')
                             if label else '') + '</g>', step_at.get((a, b))))
    description = '。'.join(f'{a} → {b}' + (f' ({label})' if label else '') for a, b, label, _ in edges)
    diagram = svg(y - gap + PAD, frames + body + boxes + labels, f'{caption}。{description}' if caption else description, width)
    return step_figure(diagram, step_names, notes, 'graph') if steps else diagram


CHAIN_BW = 120


def chain_gap(edges):
    return 96 if any(label for _, _, label, _ in edges) else 36


def chain_width(n, edges, bw=CHAIN_BW):
    return max(380, n * bw + (n - 1) * chain_gap(edges) + 2 * PAD)


def chain(order, nodes, edges, caption, links=None, clusters=None, at=None):
    """graph のうち一直線のものを横に並べる。矢印の言葉は矢印の上に置く。
    横一列で FIG_W を超えるなら 2 段に折り返し、段をまたぐ矢印の言葉は折り返しの横線に置く。"""
    gap, at = chain_gap(edges), at or {}
    # 文字の長い箱は 2 行に収まる幅まで広げる。1 段に収まる数ずつ折り返し、段の箱の数はそろえる
    bw = round(min(200, max(CHAIN_BW, max(text_w(n) for n in order) / 2 + 24)))
    most = max(1, int((FIG_W - 2 * PAD + gap) // (bw + gap)))
    per = -(-len(order) // -(-len(order) // most))
    idx = {n: i for i, n in enumerate(order)}
    cluster_spans = []
    for title, names in (clusters or ()):
        positions = sorted(idx[n] for n in names)
        lo, hi = positions[0], positions[-1]
        for k in range(lo, hi + 1):
            if order[k] not in names:
                raise ValueError(f'graph の枠「{title}」の中に枠外の箱「{order[k]}」が入る — 枠の箱を隣り合わせる')
        if lo // per != hi // per:
            return None   # 段をまたぐ枠は縦積みの graph に任せる
        cluster_spans.append((title, lo, hi))
    width = chain_width(per, edges, bw)
    left = (width - per * bw - (per - 1) * gap) / 2
    body, frames, y = [], [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    if cluster_spans:
        y += 22
    names = [wrap(n, bw - 16, split_long=True) for n in order]
    labels = {(a, b): (wrap(label, gap - 10, split_long=True), key) for a, b, label, key in edges}
    bh = max(46, max(map(len, names)) * LINE_H + 22,
             max(len(lines_) for lines_, _ in labels.values()) * LINE_H * 2 + 12)
    row_y = {0: y}
    for i, (n, lines_) in enumerate(zip(order, names)):
        col = i % per
        if i and not col:   # 段を折り返す: 前の段の最後の箱から下りて、この段の最初の箱へ
            label, key = labels[(order[i - 1], n)]
            label = wrap(' '.join(label), width - 2 * PAD) if label != [''] else []
            row_gap = 40 + len(label) * LINE_H + (24 if cluster_spans else 0)
            x_end, x_start = left + (per - 1) * (bw + gap) + bw / 2, left + bw / 2
            mid = y + bh + row_gap / 2
            y += bh + row_gap
            row_y[i // per] = y
            part = (f'<polyline points="{x_end:.0f},{mid - row_gap / 2 + 2:.0f} {x_end:.0f},{mid:.0f} '
                    f'{x_start:.0f},{mid:.0f} {x_start:.0f},{y - 6:.0f}"/>' + arrow_head(x_start, mid, x_start, y - 6))
            if label:
                part += text_el((x_start + x_end) / 2, mid, label, cls='edge-label')
            body.append(lit(f'<g class="key">{part}</g>' if key else f'<g>{part}</g>', at.get((order[i - 1], n))))
        cy = y + bh / 2
        x = left + col * (bw + gap)
        box = f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw}" height="{bh:.0f}" rx="8"/>' + text_el(x + bw / 2, cy, lines_)
        body.append(lit(linked(f'<g class="key">{box}</g>' if nodes[n] else f'<g>{box}</g>', (links or {}).get(n, '')), at.get(n)))
        if col:
            label, key = labels[(order[i - 1], n)]
            x0, x1 = x - gap + 4, x - 6
            part = f'<line x1="{x0:.0f}" y1="{cy:.0f}" x2="{x1:.0f}" y2="{cy:.0f}"/>' + arrow_head(x0, cy, x1, cy)
            if label != ['']:
                part += text_el(x - gap / 2, cy - 6 - len(label) * LINE_H / 2, label, cls='edge-label')
            body.append(lit(f'<g class="key">{part}</g>' if key else f'<g>{part}</g>', at.get((order[i - 1], n))))
    for title, lo, hi in cluster_spans:
        ry = row_y[lo // per]
        x0 = left + (lo % per) * (bw + gap) - 8
        x1 = left + (hi % per) * (bw + gap) + bw + 8
        frames.append(f'<g class="cluster"><rect x="{x0:.0f}" y="{ry - 24:.0f}" width="{x1 - x0:.0f}" '
                      f'height="{bh + 32:.0f}" rx="10"/>' + text_el(x0 + 8, ry - 11, [title], anchor='start', cls='sub') + '</g>')
    bottom_pad = PAD + (8 if cluster_spans else 0)
    description = '。'.join(f'{a} → {b}' + (f' ({label})' if label else '') for a, b, label, _ in edges)
    return svg(y + bh + bottom_pad, frames + body, f'{caption}。{description}' if caption else description, width)


# 状態の語から升の見た目を決める。上から順に当てる (「未完了」は未)
STATUS = [('fail', r'失敗|NG|不合格', '✗'), ('todo', r'未', '○'), ('skip', r'対象外|見送り|不要', '−'),
          ('done', r'済|完了|通過|合格|OK', '✓')]


def status_of(state: str):
    return next(((cls, mark) for cls, pattern, mark in STATUS if re.search(pattern, state)), ('', ''))


def nest(code: str) -> str:
    caption, _ = split_caption(code)
    roots, stack = [], []   # 箱は (要点か, 名前, 子の列)
    for line in code.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        indent = len(line) - len(line.lstrip())
        key, name = key_name(line)
        item = (key, name, [])
        while stack and stack[-1][0] >= indent:
            stack.pop()
        (stack[-1][1][2] if stack else roots).append(item)
        stack.append((indent, item))
    if not roots:
        raise ValueError('nest の図に箱が無い — 1 行 1 箱で書き、中に入る箱は字下げする')
    def walk(item):
        yield item
        for child in item[2]:
            yield from walk(child)
    every = [i for root in roots for i in walk(root)]
    check_budget('nest', len(every), sum(i[0] for i in every))
    width = FIG_W
    body = []

    def draw(item, x, y, w):
        key, name, children = item
        lines_ = wrap(name, w - 20, split_long=True)
        head = len(lines_) * LINE_H + 18
        if not children:
            h = max(46, head)
            inner = text_el(x + w / 2, y + h / 2, lines_)
            parts = []
        else:
            inner = text_el(x + 12, y + head / 2, lines_, anchor='start')
            parts, cy = [], y + head
            # 続けて並ぶ葉は横に 3 つまで並べ、入れ子のある子は 1 行を使う (葉を横幅いっぱいに伸ばさない)
            groups = []
            for c in children:
                if not c[2] and groups and groups[-1][0] and len(groups[-1][1]) < 3:
                    groups[-1][1].append(c)
                else:
                    groups.append((not c[2], [c]))
            leaf_cols = max((len(g) for leaf, g in groups if leaf), default=1)
            for leaf, group in groups:
                # 葉の幅は図の中でそろえる。子が葉だけなら、その数で幅を分ける
                cols = (leaf_cols if len(groups) == 1 else max(leaf_cols, 2)) if leaf else 1
                cw = (w - 24 - 10 * (cols - 1)) / cols
                row = [draw(c, x + 12 + j * (cw + 10), cy, cw) for j, c in enumerate(group)]
                parts += [r[0] for r in row]
                cy += max(r[1] for r in row) + 10
            h = cy - y + 2
        box = f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="8"/>' + inner
        g = f'<g class="key">{box}</g>' if key else f'<g>{box}</g>'
        # 子は親の <g> の外に置き、親の赤が子へ移らないようにする
        return g + ''.join(parts), h

    y = PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    for root in roots:
        part, h = draw(root, PAD, y, width - 2 * PAD)
        body.append(part)
        y += h + 12

    def describe(item):
        inside = f' ({"、".join(describe(c) for c in item[2])})' if item[2] else ''
        return item[1] + inside
    description = '。'.join(map(describe, roots))
    return svg(y - 12 + PAD, body, f'{caption}。{description}' if caption else description, width).replace(
        '<svg ', '<svg class="nest" ', 1)


def grid(code: str) -> str:
    caption, lines = split_caption(code)
    cells = []
    for line in lines:
        name, sep, state = line.partition('|')
        key, name = key_name(name)
        if not sep or not name or not state.strip():
            raise ValueError(f'grid の行は「名前 | 状態」の形で書く: {line}')
        if '|' in state:
            raise ValueError(f'grid の 1 行に升が 2 つ以上ある: {line} — 1 行に 1 升だけ書く')
        cells.append((key, name, re.sub(r'^[✓✗○−]\s*', '', state.strip())))   # 印は状態の語から付ける
    if not cells:
        raise ValueError('grid の図に升が無い — 「名前 | 状態」を 1 行 1 升で書く')
    check_red(sum(c[0] for c in cells))
    cols = min(4, max(2, len(cells)))
    width = FIG_W
    cw = (width - 2 * PAD - 10 * (cols - 1)) / cols
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    for i in range(0, len(cells), cols):
        row = []
        for k, n, s in cells[i:i + cols]:
            cls, mark = status_of(s)
            row.append((k, cls, wrap(n, cw - 16, split_long=True), wrap(f'{mark} {s}'.strip(), cw - 16, split_long=True)))
        h = max(len(n) + len(s) for _, _, n, s in row) * LINE_H + 24
        left = PAD + (cw + 10) / 2 * (cols - len(cells)) if len(cells) < cols else PAD   # 1 升だけなら中央に置く
        for j, (key, cls, name, state) in enumerate(row):
            x = left + j * (cw + 10)
            top = y + 12
            box = (f'<rect x="{x:.0f}" y="{y:.0f}" width="{cw:.0f}" height="{h:.0f}" rx="8"/>'
                   + text_el(x + cw / 2, top + len(name) * LINE_H / 2, name)
                   + text_el(x + cw / 2, top + (len(name) + len(state) / 2) * LINE_H, state, cls='state'))
            group = 'key' if key else f'cell-{cls}' if cls else ''
            body.append(f'<g class="{group}">{box}</g>' if group else f'<g>{box}</g>')
        y += h + 10
    description = '。'.join(f'{n}: {s}' for _, n, s in cells)
    return svg(y - 10 + PAD, body, f'{caption}。{description}' if caption else description, width).replace(
        '<svg ', '<svg class="grid" ', 1)


def _focus_token(s: str):
    """compare の焦点印: !! は悪化・要対応 (赤 !)、! は改善の焦点 (緑 ✓)。"""
    s = s.strip()
    if s.startswith('!!'):
        return 'bad', s[2:].strip()
    if s.startswith('!'):
        return 'good', s[1:].strip()
    return '', s


AMOUNT = re.compile(r'(約\s*)?(\d+(?:,\d{3})*(?:\.\d+)?)\s*([^\d\s]{0,6})')


def amounts(before: str, after: str):
    """前後がどちらも同じ単位の量なら (前の値, 後の値, 単位)。そうでなければ None。

    単位の無い数は、状態コードや版番号のように大小に意味の無いことがあるので量とみなさない。
    """
    b, a = AMOUNT.fullmatch(before), AMOUNT.fullmatch(after)
    if not b or not a or not b.group(3) or b.group(3) != a.group(3):
        return None
    old, new = (float(m.group(2).replace(',', '')) for m in (b, a))
    return (old, new, b.group(3)) if max(old, new) > 0 else None


def compare_bars(caption, heads, rows, values, lone) -> str:
    """前後が量だけの compare。差の大きさが形で分かるよう、箱でなく棒で描く。単位が同じ行は同じ目盛りにする。"""
    width = 520
    label_w = min(150, max(text_w(r[0]) for r in rows) + 16)
    head_w = max(text_w(h) for h in heads) + 10
    value_w = max(text_w(v) for r in rows for v in r[1:3]) + 34   # ✓ と数字の太さの分を足す
    x = PAD + label_w + head_w
    area = max(80, width - PAD - x - value_w)
    tops = {}
    for old, new, unit in values:
        tops[unit] = max(tops.get(unit, 0), old, new)
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    for (name, before, after, focus), (old, new, unit) in zip(rows, values):
        names = wrap(name, label_w - 12, split_long=True)
        h = max(56, len(names) * LINE_H + 8)
        body.append(text_el(PAD, y + h / 2, names, anchor='start'))
        after_cls = 'key' if focus == 'bad' else ('changed' if focus == 'good' or lone else 'after')
        mark = {'key': ' !', 'changed': ' ✓'}.get(after_cls, '')
        for head, text, value, cls, cy in ((heads[0], before, old, 'old', y + h / 2 - 14),
                                           (heads[1], after + mark, new, after_cls, y + h / 2 + 14)):
            bw = max(2, area * value / tops[unit])
            body.append(f'<g class="{cls}">' + text_el(PAD + label_w, cy, [head], anchor='start', cls='sub')
                        + f'<rect class="bar" x="{x:.0f}" y="{cy - 10:.0f}" width="{bw:.0f}" height="20" rx="3"/>'
                        + text_el(x + bw + 8, cy, [text], anchor='start') + '</g>')
        y += h + 14
    description = '。'.join(f'{n}: {b} → {a}' for n, b, a, _ in rows)
    return svg(y - 14 + PAD, body, f'{caption}。{description}' if caption else description, width)


def compare(code: str) -> str:
    """変更の前後。1 行が 1 観点で「観点 | 前 -> 後」。矢印の無い行は変化なしとして 1 つの箱にまとめる。

    全行の前後が同じ単位の量なら、箱でなく棒で描く (compare_bars)。
    """
    caption, lines = split_caption(code)
    rows = []
    heads = ('前', '後')
    for line in lines:
        if line.startswith('@列'):
            parts = [p.strip() for p in line[2:].lstrip(':： ').split('|')]
            if len(parts) != 2 or not all(parts):
                raise ValueError(f'compare の列見出しは「@列 前 | 後」の形で 2 つ書く: {line}')
            heads = (parts[0], parts[1])
            continue
        name, sep, value = line.partition('|')
        name_focus, clean_name = _focus_token(name)
        if not sep or not clean_name or not value.strip():
            raise ValueError(f'compare の行は「観点 | 前 -> 後」の形で書く: {line}')
        before, arrow, after = unify_arrows(value).partition('->')
        if not arrow:   # 「観点 | 前 | 後」と表のように書いた行も前後として読む (読まないと「|」が文字のまま残る)
            before, arrow, after = value.partition('|')
        after_focus, after = _focus_token(after) if arrow else ('', '')
        focus = 'bad' if 'bad' in (name_focus, after_focus) else ('good' if (name_focus or after_focus) else '')
        if arrow and not (before.strip() and after):
            raise ValueError(f'compare の前か後が空: {line} — 無いものは「なし」と書く')
        if '->' in after or '|' in after:
            raise ValueError(f'compare の行に値が 3 つ以上ある: {line} — 「観点 | 前 -> 後」の 2 つにし、途中の段階は flow で描く')
        rows.append((clean_name, before.strip(), after, focus))
    if not rows:
        raise ValueError('compare の図に行が無い')
    if len(rows) > MAX_BOXES:
        raise ValueError(f'compare は {MAX_BOXES} 行まで ({len(rows)} 行) — 変わる観点に絞る')
    check_red(sum(bool(r[3]) for r in rows))
    changed = [r for r in rows if r[2]]
    lone = len(changed) == 1 and not changed[0][3]
    values = [amounts(b, a) for _, b, a, _ in rows]
    if all(values) and max(text_w(h) for h in heads) <= 120:   # 長い列見出しは棒の横に収まらないので箱で描く
        return compare_bars(caption, heads, rows, values, lone)
    # 短い文では 390px 幅のシートに収まる 448px に保ち、長い説明があるときだけ最大 560px まで広げて縦伸びを抑える
    longest = max((max(text_w(b), text_w(a)) for _, b, a, _ in rows if a), default=0)
    longest_name = max((text_w(n) for n, *_ in rows), default=0)
    label_w, mid = (min(116, max(96, round(longest_name / 2 + 20))) if longest > 240 else 96), 32
    want_col = min(192, longest / 2 + 24) if longest > 240 else 144
    width = min(FIG_W, 560, max(448, round(2 * PAD + label_w + 2 * want_col + mid)))
    col = (width - 2 * PAD - label_w - mid) / 2
    left, right = PAD + label_w, PAD + label_w + col + mid
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    body.append(text_el(left + col / 2, y + 10, [heads[0]], cls='head'))
    body.append(text_el(right + col / 2, y + 10, [heads[1]], cls='head'))
    y += 30

    def box(x, w, h, lines_, cls):
        return (f'<g class="{cls}"><rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="8"/>'
                + text_el(x + w / 2, y + h / 2, lines_) + '</g>')

    for name, before, after, focus in rows:
        names = wrap(name, label_w - 12, split_long=True)
        olds = wrap(before, (col if after else col * 2 + mid) - 20, split_long=True)
        news = wrap(after, col - 20, split_long=True) if after else []
        h = max(46, max(len(names), len(olds), len(news)) * LINE_H + 22)
        body.append(text_el(PAD, y + h / 2, names, anchor='start'))
        if after:
            cy, x0, x1 = y + h / 2, left + col + 6, right - 6
            body.append(box(left, col, h, olds, 'old'))
            body.append(f'<g><line x1="{x0:.0f}" y1="{cy:.0f}" x2="{x1:.0f}" y2="{cy:.0f}"/>'
                        + arrow_head(x0, cy, x1, cy) + '</g>')
            after_cls = 'key' if focus == 'bad' else ('changed' if focus == 'good' or lone else 'after')
            body.append(box(right, col, h, news, after_cls))
        else:
            body.append(box(left, col * 2 + mid, h, [f'{olds[0]} (変化なし)'] if len(olds) == 1 else olds + ['(変化なし)'], 'same'))
        y += h + 10
    description = '。'.join(f'{n}: {b} → {a}' if a else f'{n}: {b} (変化なし)' for n, b, a, _ in rows)
    return svg(y - 10 + PAD, body, f'{caption}。{description}' if caption else description, width)


def stats(code: str) -> str:
    """大きな数字のタイル。1 行が 1 枚で「値 | ラベル」。値を「前 -> 後」にすると前を小さく添える。"""
    caption, lines = split_caption(code)
    tiles = []
    for line in lines:
        value, sep, label = line.partition('|')
        key, value = key_name(value)
        if not sep or not value or not label.strip():
            raise ValueError(f'stats の行は「値 | ラベル」の形で書く: {line}')
        if not re.search(r'\d', value) and re.search(r'\d', label):   # bars の「ラベル | 値」と取り違えた
            raise ValueError(f'stats の値に数が無く、ラベルに数がある: {line} — '
                             f'「{"!" if key else ""}{label.strip()} | {value}」のように値を左に書く')
        before, arrow, after = unify_arrows(value).partition('->')
        tiles.append((key, before.strip() if arrow else '', (after if arrow else before).strip(), label.strip()))
    if not tiles or len(tiles) > 4:
        raise ValueError('stats のタイルは 1〜4 枚')
    check_red(sum(t[0] for t in tiles))
    width = FIG_W
    tw = (width - 2 * PAD - 10 * (len(tiles) - 1)) / max(len(tiles), 2)
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    labels = [wrap(t[3], tw - 16, split_long=True) for t in tiles]
    h = 82 + max(map(len, labels)) * LINE_H
    left = PAD + (width - 2 * PAD - len(tiles) * tw - 10 * (len(tiles) - 1)) / 2   # 1 枚だけなら中央に置く
    for i, ((key, before, value, _), label) in enumerate(zip(tiles, labels)):
        x = left + i * (tw + 10)
        cx = x + tw / 2
        inner = f'<rect x="{x:.0f}" y="{y:.0f}" width="{tw:.0f}" height="{h:.0f}" rx="8"/>'
        if before:
            inner += text_el(cx, y + 16, [f'{before} →'], cls='sub')
        # 長い値はタイルに収まる大きさまで縮める
        size = min(32, int((tw - 12) / max(text_w(value) / 14, 1)))
        inner += f'<text x="{cx:.0f}" y="{y + 55:.0f}" text-anchor="middle" class="big" style="font-size:{size}px">{html.escape(value)}</text>'
        inner += text_el(cx, y + 70 + len(label) * LINE_H / 2, label)
        body.append(f'<g class="key">{inner}</g>' if key else f'<g>{inner}</g>')
    description = '。'.join(f'{label}: {before + " → " if before else ""}{value}' for _, before, value, label in tiles)
    return svg(y + h + PAD, body, f'{caption}。{description}' if caption else description, width).replace(
        '<svg ', '<svg class="stats" ', 1)


MAX_TIMELINE = 10


def timeline(code: str) -> str:
    """時間の経過。1 行が 1 件で「時刻 | 出来事」。上から時間順に、縦の線へ点を打つ。"""
    caption, lines = split_caption(code)
    rows = []
    for line in lines:
        when, sep, what = line.partition('|')
        key, when = key_name(when)
        if not sep or not when or not what.strip():
            raise ValueError(f'timeline の行は「時刻 | 出来事」の形で書く: {line}')
        rows.append((key, str(when), what.strip()))
    if len(rows) < 2 or len(rows) > MAX_TIMELINE:
        raise ValueError(f'timeline は 2〜{MAX_TIMELINE} 行 ({len(rows)} 行) — 経過を追う出来事に絞る')
    check_red(sum(r[0] for r in rows))
    width = FIG_W
    when_w = min(max(text_w(w) for _, w, _ in rows) + 12, 160)
    dot_x = PAD + when_w + 14
    text_x = dot_x + 22
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    spans, items = [], []
    for key, when, what in rows:
        lines_ = wrap(what, width - PAD - text_x, split_long=True)
        h = max(36, len(lines_) * LINE_H + 14)
        cy = y + h / 2
        mark = (f'<g class="badge"><circle cx="{dot_x}" cy="{cy:.0f}" r="9"/>'
                f'<text x="{dot_x}" y="{cy + 4:.0f}" text-anchor="middle">!</text></g>' if key
                else f'<circle cx="{dot_x}" cy="{cy:.0f}" r="5"/>')
        row = text_el(PAD, cy, wrap(when, when_w, split_long=True), anchor='start', cls='sub') + mark + text_el(text_x, cy, lines_, anchor='start')
        items.append(f'<g class="key">{row}</g>' if key else f'<g>{row}</g>')
        spans.append(cy)
        y += h
    body.append(f'<g><line x1="{dot_x}" y1="{spans[0]:.0f}" x2="{dot_x}" y2="{spans[-1]:.0f}"/></g>')
    description = '。'.join(f'{w}: {t}' for _, w, t in rows)
    return svg(y + PAD, body + items, f'{caption}。{description}' if caption else description, width)


MAX_QUAD = 7


def quad(code: str) -> str:
    """2 軸の図。「横: 軸名 | 左の端 | 右の端」「縦: 軸名 | 下の端 | 上の端」を書き、点を「名前 | 横 | 縦」(0〜100) で置く。"""
    caption, lines = split_caption(code)
    axes, points = {}, []
    for line in lines:
        m = re.match(r'^([横縦])\s*[:：]\s*(.*)$', line)
        if m:
            parts = [p.strip() for p in m.group(2).split('|')]
            if len(parts) != 3 or not all(parts):
                raise ValueError(f'quad の軸は「{m.group(1)}: 軸名 | 端 | 端」の形で書く: {line}')
            axes[m.group(1)] = parts
            continue
        parts = [p.strip() for p in line.split('|')]
        if len(parts) != 3:
            raise ValueError(f'quad の点は「名前 | 横 | 縦」の形で書く (0〜100): {line}')
        key, name = key_name(parts[0])
        try:
            xv, yv = float(parts[1]), float(parts[2])
        except ValueError:
            raise ValueError(f'quad の位置は 0〜100 の数で書く: {line}') from None
        if not (0 <= xv <= 100 and 0 <= yv <= 100) or not name:
            raise ValueError(f'quad の位置は 0〜100 の数で書く: {line}')
        points.append((key, name, xv, yv))
    if set(axes) != {'横', '縦'}:
        raise ValueError('quad に「横: 軸名 | 左の端 | 右の端」と「縦: 軸名 | 下の端 | 上の端」を 1 行ずつ書く')
    if not points or len(points) > MAX_QUAD:
        raise ValueError(f'quad の点は 1〜{MAX_QUAD} 個 ({len(points)} 個)')
    check_budget('quad', len(points), sum(p[0] for p in points))
    width, left, plot_w, plot_h = FIG_W, PAD + 56, 480, 280
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    top = y + 6
    xy = [(left + xv / 100 * plot_w, top + (1 - yv / 100) * plot_h) for _, _, xv, yv in points]
    for i in range(len(points)):
        for j in range(i):
            if abs(xy[i][0] - xy[j][0]) < 90 and abs(xy[i][1] - xy[j][1]) < 24:
                raise ValueError(f'quad の点「{points[j][1]}」と「{points[i][1]}」が重なる — 位置を離す')
    body.append(f'<g class="frame"><rect x="{left}" y="{top:.0f}" width="{plot_w}" height="{plot_h}" rx="6"/>'
                f'<line x1="{left + plot_w / 2:.0f}" y1="{top:.0f}" x2="{left + plot_w / 2:.0f}" y2="{top + plot_h:.0f}"/>'
                f'<line x1="{left}" y1="{top + plot_h / 2:.0f}" x2="{left + plot_w}" y2="{top + plot_h / 2:.0f}"/></g>')
    xname, xlo, xhi = axes['横']
    yname, ylo, yhi = axes['縦']
    base = top + plot_h + 20
    body.append(text_el(left, base, [xlo], anchor='start', cls='sub') + text_el(left + plot_w / 2, base, [xname], cls='head')
                + text_el(left + plot_w, base, [xhi], anchor='end', cls='sub'))
    ax = left - 10
    body.append(text_el(ax, top + 8, [yhi], anchor='end', cls='sub') + text_el(ax, top + plot_h / 2, wrap(yname, 52, split_long=True), anchor='end', cls='head')
                + text_el(ax, top + plot_h - 8, [ylo], anchor='end', cls='sub'))
    for (key, name, xv, _), (px, py) in zip(points, xy):
        mark = (f'<g class="badge"><circle cx="{px:.0f}" cy="{py:.0f}" r="10"/>'
                f'<text x="{px:.0f}" y="{py + 4:.0f}" text-anchor="middle">!</text></g>' if key
                else f'<circle class="dot" cx="{px:.0f}" cy="{py:.0f}" r="6"/>')
        right = xv <= 65
        label = wrap(name, 130, split_long=True)
        text = text_el(px + (16 if right else -16), py, label, anchor='start' if right else 'end')
        body.append(f'<g class="key">{mark}{text}</g>' if key else f'<g>{mark}{text}</g>')
    description = f'横軸は{xname} ({xlo}→{xhi})、縦軸は{yname} ({ylo}→{yhi})。' + '。'.join(
        f'{n}: 横 {xv:g}・縦 {yv:g}' for _, n, xv, yv in points)
    return svg(base + 16 + PAD, body, f'{caption}。{description}' if caption else description, width)


SCREEN_PART = re.compile(r'(!{0,2})(?:\[([^\]]*)\]|\((~?)([^)]+)\)(\*\d*)?)\s*')
MAX_SCREEN_LINES = 9


def screen_bar(line: str, x, y, w):
    """入力欄 [文字] とボタン (文字) が並ぶ 1 行を描く。入力欄はボタンの残りの幅を分け合う。"""
    parts, pos = [], 0
    while pos < len(line):
        m = SCREEN_PART.match(line, pos)
        if not m:
            raise ValueError(f'screen の行を読めない: {line} — 入力欄は [文字]、ボタンは (文字)、押せないボタンは (~文字)')
        parts.append(m.groups())
        pos = m.end()
    fixed = sum(text_w(label) + 24 for _, field, _, label, _ in parts if field is None)
    fields = sum(field is not None for _, field, *_ in parts)
    room = w - fixed - 8 * (len(parts) - 1)
    field_w = room / fields if fields else 0
    if room < 0 or any(field is not None and text_w(field) + 16 > field_w for _, field, *_ in parts):
        raise ValueError(f'screen の 1 行に収まらない: {line} — 言葉を短くするか、行を分ける')
    out, cursor = [], ''
    for focus, field, off, label, click in parts:
        cls = {'!': 'changed', '!!': 'key'}.get(focus, '')
        if field is not None:
            pw = field_w
            out.append(f'<g class="{cls or "ui"}"><rect x="{x:.0f}" y="{y:.0f}" width="{pw:.0f}" height="28" rx="4"/>'
                       + text_el(x + 10, y + 14, [field], anchor='start', cls='ui-text') + '</g>')
        else:
            pw = text_w(label) + 24
            out.append(f'<g class="{cls or ("ui-off" if off else "ui-button")}"><rect x="{x:.0f}" y="{y:.0f}" width="{pw:.0f}" height="28" rx="5"/>'
                       + text_el(x + pw / 2, y + 14, [label], cls='ui-text') + '</g>')
            if click:
                cx, cy = x + pw - 14, y + 18
                cursor = (f'<path class="ui-cursor" d="M{cx:.0f} {cy:.0f} l0 18 l4 -4 l4 8 l4 -2 l-4 -8 l6 0 z"/>'
                          + (text_el(cx - 6, cy + 21, [f'×{click[1:]}'], anchor='end', cls='ui-click') if click[1:] else ''))
        x += pw + 8
    return ''.join(out), cursor


def screen(code: str) -> str:
    """画面の略図。`@見出し` ごとに窓を 1 つ描き、2 つなら左右に並べて前後を見比べる。

    行の書き方: `[入力欄] (ボタン) (~押せないボタン)`、`- 一覧の行 | 右の札`、`> コードや端末の行`、`---` は区切り線、
    それ以外は小さな文字。`!` は変わった所 (緑)、`!!` は困る所 (赤)、ボタンの後の `*2` は 2 回押すこと。
    """
    caption, lines = split_caption(code)
    windows = []
    for line in lines:
        if line.startswith('@'):
            windows.append((line[1:].strip(), []))
        elif not windows:
            raise ValueError(f'screen は「@見出し」の行から始める: {line}')
        else:
            windows[-1][1].append(line)
    if not 1 <= len(windows) <= 2 or not all(title and rows for title, rows in windows):
        raise ValueError('screen の窓は 1 つか 2 つで、それぞれに見出しと中身を書く')
    if max(len(rows) for _, rows in windows) > MAX_SCREEN_LINES:
        raise ValueError(f'screen の窓の中身は {MAX_SCREEN_LINES} 行まで — 変わる所の周りだけを描く')
    gap = 20
    width = FIG_W if len(windows) == 2 else 420
    w = (width - 2 * PAD - gap * (len(windows) - 1)) / len(windows)
    body, top = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, top + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        top += 14 + LINE_H * len(caption_lines)
    titles = [wrap(title, w, split_long=True) for title, _ in windows]
    frame = top + LINE_H * max(map(len, titles)) + 8
    drawn, bottom, said = [], 0, []
    for i, (title, rows) in enumerate(windows):
        x, y = PAD + i * (w + gap), frame + 36
        ix, iw, parts, cursors = x + 14, w - 28, [], []
        parts.append(text_el(x, top + LINE_H * len(titles[i]) / 2, titles[i], anchor='start', cls='ui-title'))
        for row in rows:
            if re.fullmatch(r'-{3,}', row):
                parts.append(f'<line class="ui-rule" x1="{x:.0f}" y1="{y + 2:.0f}" x2="{x + w:.0f}" y2="{y + 2:.0f}"/>')
                y += 12
                continue
            if re.match(r'!{0,2}[\[(]', row):
                markup, cursor = screen_bar(row, ix, y, iw)
                parts.append(markup)
                cursors.append(cursor)
                y += 36 + (16 if cursor else 0)
                continue
            m = re.match(r'([->])\s+(!{0,2})\s*(.+)$', row)
            kind, focus, text = m.groups() if m else ('', *re.match(r'(!{0,2})\s*(.*)$', row).groups())
            cls = {'!': 'changed', '!!': 'key'}.get(focus, '')
            text, _, tag = (p.strip() for p in text.partition('|')) if kind == '-' else (text, '', '')
            tag_w = text_w(tag) + 14 if tag else 0
            if iw - 26 - tag_w < 60:
                raise ValueError(f'screen の札が長い: {row} — 札は短い語にする')
            text_lines = wrap(text, iw - 26 - tag_w, split_long=True)
            h = len(text_lines) * LINE_H + (8 if kind == '-' or cls else 2)
            box = ''
            if kind == '-' or cls:
                box = f'<rect x="{ix:.0f}" y="{y:.0f}" width="{iw:.0f}" height="{h:.0f}" rx="4"/>'
            text_cls = {'-': 'ui-text', '>': 'ui-code'}.get(kind, 'ui-text' if cls else 'ui-note')
            parts.append(f'<g class="{cls or "ui"}">{box}'
                         + text_el(ix + (16 if cls else 10 if box else 0), y + h / 2, text_lines, anchor='start', cls=text_cls)
                         + (text_el(ix + iw - 10, y + h / 2, [tag], anchor='end', cls='ui-tag') if tag else '') + '</g>')
            y += h + 6
        drawn.append((x, parts, cursors))
        bottom = max(bottom, y + 8)
        said.append(f'{title}: ' + '、'.join(re.sub(r'^[->]\s+|!+|[\[\]()~]', '', r) for r in rows if not re.fullmatch(r'-{3,}', r)))
    check_red(sum(part.count('<g class="key">') for _, parts, _ in drawn for part in parts))
    for x, parts, cursors in drawn:   # 窓の高さを揃え、枠を中身の下に敷く
        body.append(f'<g class="ui-window"><rect x="{x:.0f}" y="{frame:.0f}" width="{w:.0f}" height="{bottom - frame:.0f}" rx="8"/>'
                    + f'<line x1="{x:.0f}" y1="{frame + 22:.0f}" x2="{x + w:.0f}" y2="{frame + 22:.0f}"/>'
                    + ''.join(f'<circle cx="{x + 14 + 12 * k:.0f}" cy="{frame + 11:.0f}" r="3.5"/>' for k in range(3)) + '</g>')
        body.extend(parts + cursors)
    description = '。'.join(said)
    return svg(bottom + PAD, body, f'{caption}。{description}' if caption else description, width)


RENDER = {'flow': flow, 'bars': bars, 'sequence': sequence, 'graph': graph, 'nest': nest, 'grid': grid,
          'compare': compare, 'stats': stats, 'timeline': timeline, 'quad': quad, 'screen': screen}
