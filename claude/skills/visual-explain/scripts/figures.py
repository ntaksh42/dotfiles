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
NUM_RUN = re.compile(r'\d[\d,.]*')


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
    num = cls not in ('cap', 'head', 'sub', 'edge-label', 'state')   # 見出しと補助の文字では数字を目立たせない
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


def key_name(s: str):
    s = s.strip()
    return (True, s[1:].strip()) if s.startswith('!') else (False, s)


FOLD = 4   # flow の 1 段に並べる箱の上限。超えたら 2 段に折り返す


def unify_arrows(s: str) -> str:
    """→ で書いた矢印も -> として読む (読まないと矢印ごと 1 つの箱の文字になる)。"""
    return s.replace('→', '->')


def flow(code: str) -> str:
    caption, lines = split_caption(code)
    rows = []
    for line in map(unify_arrows, lines):
        m = re.match(r'^([^:：]{1,16})[:：]\s*(.*)$', line)
        label, rest = (m.group(1).strip(), m.group(2)) if m and '->' not in m.group(1) else ('', line)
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
    prev = None   # (列ごとの要点か, 下端の y)
    for label, boxes in rows:
        wrapped = [wrap(name, bw - 20, split_long=True) for _, name in boxes]
        row_label = wrap(label, label_w - 12, split_long=True) if label else []
        bh = max(46, max(map(len, [row_label, *wrapped])) * LINE_H + 22)
        if prev is not None:
            y += 40
            if folded:   # 前の段の最後の箱から、この段の最初の箱へ折り返す矢印
                x_end, x_start, mid = prev[2], PAD + label_w + bw / 2, y - 20
                body.append(f'<g><polyline points="{x_end:.0f},{prev[1]:.0f} {x_end:.0f},{mid:.0f} '
                            f'{x_start:.0f},{mid:.0f} {x_start:.0f},{y - 2:.0f}"/>'
                            + arrow_head(x_start, mid, x_start, y - 2) + '</g>')
        cy = y + bh / 2
        if row_label:
            body.append(text_el(PAD, cy, row_label, anchor='start'))
        for i, ((key, _), lines_) in enumerate(zip(boxes, wrapped)):
            x = PAD + label_w + i * (bw + gap)
            box = (f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="8"/>'
                   + text_el(x + bw / 2, cy, lines_))
            body.append(f'<g class="key">{box}</g>' if key else f'<g>{box}</g>')
            if i:
                x0, x1 = x - gap + 4, x - 6
                body.append(f'<g><line x1="{x0:.0f}" y1="{cy:.0f}" x2="{x1:.0f}" y2="{cy:.0f}"/>'
                            f'<path d="M{x1 - 8:.0f} {cy - 6:.0f} L{x1:.0f} {cy:.0f} L{x1 - 8:.0f} {cy + 6:.0f}"/></g>')
            if not folded and prev is not None and i < len(prev[0]) and prev[0][i] and key:
                cx = x + bw / 2
                body.append(f'<g class="key"><line x1="{cx:.0f}" y1="{prev[1]:.0f}" x2="{cx:.0f}" y2="{y:.0f}" '
                            f'stroke-dasharray="6 5"/></g>')
        prev = ([k for k, _ in boxes], y + bh, PAD + label_w + (len(boxes) - 1) * (bw + gap) + bw / 2)
        y += bh
    if folded:
        rows = [(rows[0][0], rows[0][1] + rows[1][1])]
    description = '。'.join((f'{name}、' if name else '') + ' → '.join(box for _, box in boxes)
                          for name, boxes in rows)
    return svg(y + PAD, body, f'{caption}。{description}' if caption else description, width)


NUM = re.compile(r'-?\d+(?:\.\d+)?')


def bars(code: str) -> str:
    caption, lines = split_caption(code)
    rows = []
    for line in lines:
        name, sep, value = line.rpartition('|')
        if not sep:
            raise ValueError(f'bars の行に「|」が無い: {line} — 「ラベル | 値」の形で書く')
        key, name = key_name(name)
        m = NUM.search(value.replace(',', ''))
        if not m:
            raise ValueError(f'bars の値に数が無い: {line}')
        rows.append((key, name, value.strip(), float(m.group(0))))
    if not rows:
        raise ValueError('bars の図に行が無い — 「ラベル | 値」を 1 行 1 本で書く')
    top = max(v for *_, v in rows) or 1
    width = FIG_W
    label_w = min(max(text_w(n) for _, n, _, _ in rows) + 24, 240)
    value_w = max(text_w(v) for _, _, v, _ in rows) + 16
    area = width - 2 * PAD - label_w - value_w
    body, y = [], PAD
    if caption:
        body.append(text_el(PAD, y + 8, wrap(caption, width - 2 * PAD), anchor='start', cls='cap'))
        y += 18 + LINE_H * len(wrap(caption, width - 2 * PAD))
    for key, name, value, v in rows:
        lines_ = wrap(name, label_w - 16)
        h = max(36, len(lines_) * LINE_H + 12)
        cy = y + h / 2
        bw = max(2, area * max(v, 0) / top)
        x = PAD + label_w
        row = (text_el(PAD, cy, lines_, anchor='start')
               + f'<rect class="bar" x="{x:.0f}" y="{cy - 12:.0f}" width="{bw:.0f}" height="24" rx="3"/>'
               + text_el(x + bw + 8, cy, [value], anchor='start'))
        body.append(f'<g class="key">{row}</g>' if key else f'<g>{row}</g>')
        y += h + 8
    label = caption or ' / '.join(f'{n} {v}' for _, n, v, _ in rows)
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
    arrows, buttons, descriptions = [], [], []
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
        if steps:
            buttons.append(f'<button type="button" data-step-target="{i}" aria-pressed="false">{html.escape(label)}</button>')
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
    controls = ''
    if steps:
        buttons.insert(0, '<button type="button" data-step-target="" aria-pressed="true">全体</button>')
        controls = '<div class="sequence-controls" role="group" aria-label="強調する段階" hidden>' + ''.join(buttons) + '</div>'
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
    nodes, edges = {}, []   # 名前 -> 要点か、(元, 先, ラベル, 要点か)

    def node(raw):
        key, name = key_name(raw)
        if not name:
            raise ValueError('graph の箱の名前が空')
        nodes[name] = nodes.get(name, False) or key
        return name

    for line in map(unify_arrows, lines):
        route, _, label = line.partition('|')
        names = [node(part) for part in route.split('->')]
        if len(names) < 2:
            raise ValueError(f'graph の行は「元 -> 先 | 矢印の言葉」の形で書く: {line}')
        key, label = key_name(label)
        for i, (a, b) in enumerate(zip(names, names[1:])):
            last = i == len(names) - 2
            edges.append((a, b, label if last else '', key and last))
    if not edges:
        raise ValueError('graph の図に矢印が無い — 「元 -> 先 | 矢印の言葉」を 1 行 1 本で書く')

    # 矢印の赤は、同じ行き先の赤い箱と 1 つに数える
    check_budget('graph', len(nodes), sum(nodes.values()) + sum(k and not nodes[b] for _, b, _, k in edges))
    # 段は入口からの最長の道のり。箱の数だけ回しても段が動くなら、矢印が輪になっている
    rank = {n: 0 for n in nodes}
    for _ in range(len(nodes) + 1):
        moved = False
        for a, b, *_ in edges:
            if rank[b] < rank[a] + 1:
                rank[b], moved = rank[a] + 1, True
        if not moved:
            break
    else:
        raise ValueError('graph の矢印が輪になっている — 戻る矢印は箱の言葉にするか sequence で描く')
    layers = [[] for _ in range(max(rank.values()) + 1)]
    for n in nodes:
        layers[rank[n]].append(n)
    # 段をまたぐ矢印は、間の段に通り道を空けて他の箱を横切らないようにする
    paths = []
    for e, (a, b, label, key) in enumerate(edges):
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

    # 枝分かれの無い流れは横に並べる (FIG_W を超えるなら chain が段を折り返す)
    if len(layers) == len(nodes) and all(rank[b] == rank[a] + 1 for a, b, *_ in edges):
        return chain([layer[0] for layer in layers], nodes, edges, caption)
    width = max(380, max(map(len, layers)) * 150 + 2 * PAD)   # 横に 4 つ並んでも FIG_W に収める
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    gap = 52 if any(label for _, label, _ in paths) else 32
    pos, boxes = {}, []   # 名前 -> (中心の x, 上端, 下端)
    for layer in layers:
        slot = (width - 2 * PAD) / len(layer)
        bw = min(200, slot - 16)
        wrapped = {n: wrap(n, bw - 16, split_long=True) for n in layer if isinstance(n, str)}
        bh = max(46, max((len(v) for v in wrapped.values()), default=1) * LINE_H + 22)
        for i, n in enumerate(layer):
            cx = PAD + (i + 0.5) * slot
            pos[n] = (cx, y, y + bh)
            if n in wrapped:
                box = (f'<rect x="{cx - bw / 2:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="8"/>'
                       + text_el(cx, y + bh / 2, wrapped[n]))
                boxes.append(f'<g class="key">{box}</g>' if nodes[n] else f'<g>{box}</g>')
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
        body.append(f'<g{cls}>{arrow}</g>')
        if label:
            (x0, y0), (x1, y1) = points[-2], points[-1]
            labels.append(f'<g{cls}>' + text_el(x0 + (x1 - x0) * 0.5, y0 + (y1 - y0) * 0.45,
                                                wrap(label, 150, split_long=True), cls='edge-label') + '</g>')
    description = '。'.join(f'{a} → {b}' + (f' ({label})' if label else '') for a, b, label, _ in edges)
    return svg(y - gap + PAD, body + boxes + labels, f'{caption}。{description}' if caption else description, width)


CHAIN_BW = 120


def chain_gap(edges):
    return 96 if any(label for _, _, label, _ in edges) else 36


def chain_width(n, edges, bw=CHAIN_BW):
    return max(380, n * bw + (n - 1) * chain_gap(edges) + 2 * PAD)


def chain(order, nodes, edges, caption):
    """graph のうち一直線のものを横に並べる。矢印の言葉は矢印の上に置く。
    横一列で FIG_W を超えるなら 2 段に折り返し、段をまたぐ矢印の言葉は折り返しの横線に置く。"""
    gap = chain_gap(edges)
    # 文字の長い箱は 2 行に収まる幅まで広げる。1 段に収まる数ずつ折り返し、段の箱の数はそろえる
    bw = round(min(200, max(CHAIN_BW, max(text_w(n) for n in order) / 2 + 24)))
    most = max(1, int((FIG_W - 2 * PAD + gap) // (bw + gap)))
    per = -(-len(order) // -(-len(order) // most))
    width = chain_width(per, edges, bw)
    left = (width - per * bw - (per - 1) * gap) / 2
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    names = [wrap(n, bw - 16, split_long=True) for n in order]
    labels = {(a, b): (wrap(label, gap - 10, split_long=True), key) for a, b, label, key in edges}
    bh = max(46, max(map(len, names)) * LINE_H + 22,
             max(len(lines_) for lines_, _ in labels.values()) * LINE_H * 2 + 12)
    for i, (n, lines_) in enumerate(zip(order, names)):
        col = i % per
        if i and not col:   # 段を折り返す: 前の段の最後の箱から下りて、この段の最初の箱へ
            label, key = labels[(order[i - 1], n)]
            label = wrap(' '.join(label), width - 2 * PAD) if label != [''] else []
            row_gap = 40 + len(label) * LINE_H
            x_end, x_start = left + (per - 1) * (bw + gap) + bw / 2, left + bw / 2
            mid = y + bh + row_gap / 2
            y += bh + row_gap
            part = (f'<polyline points="{x_end:.0f},{mid - row_gap / 2 + 2:.0f} {x_end:.0f},{mid:.0f} '
                    f'{x_start:.0f},{mid:.0f} {x_start:.0f},{y - 6:.0f}"/>' + arrow_head(x_start, mid, x_start, y - 6))
            if label:
                part += text_el((x_start + x_end) / 2, mid, label, cls='edge-label')
            body.append(f'<g class="key">{part}</g>' if key else f'<g>{part}</g>')
        cy = y + bh / 2
        x = left + col * (bw + gap)
        box = f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw}" height="{bh:.0f}" rx="8"/>' + text_el(x + bw / 2, cy, lines_)
        body.append(f'<g class="key">{box}</g>' if nodes[n] else f'<g>{box}</g>')
        if col:
            label, key = labels[(order[i - 1], n)]
            x0, x1 = x - gap + 4, x - 6
            part = f'<line x1="{x0:.0f}" y1="{cy:.0f}" x2="{x1:.0f}" y2="{cy:.0f}"/>' + arrow_head(x0, cy, x1, cy)
            if label != ['']:
                part += text_el(x - gap / 2, cy - 6 - len(label) * LINE_H / 2, label, cls='edge-label')
            body.append(f'<g class="key">{part}</g>' if key else f'<g>{part}</g>')
    description = '。'.join(f'{a} → {b}' + (f' ({label})' if label else '') for a, b, label, _ in edges)
    return svg(y + bh + PAD, body, f'{caption}。{description}' if caption else description, width)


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


def compare(code: str) -> str:
    """変更の前後。1 行が 1 観点で「観点 | 前 -> 後」。矢印の無い行は変化なしとして 1 つの箱にまとめる。"""
    caption, lines = split_caption(code)
    rows = []
    for line in lines:
        name, sep, value = line.partition('|')
        if not sep or not name.strip() or not value.strip():
            raise ValueError(f'compare の行は「観点 | 前 -> 後」の形で書く: {line}')
        before, arrow, after = unify_arrows(value).partition('->')
        if not arrow:   # 「観点 | 前 | 後」と表のように書いた行も前後として読む (読まないと「|」が文字のまま残る)
            before, arrow, after = value.partition('|')
        key, after = key_name(after) if arrow else (False, '')
        if arrow and not (before.strip() and after):
            raise ValueError(f'compare の前か後が空: {line} — 無いものは「なし」と書く')
        if '->' in after or '|' in after:
            raise ValueError(f'compare の行に値が 3 つ以上ある: {line} — 「観点 | 前 -> 後」の 2 つにし、途中の段階は flow で描く')
        rows.append((name.strip(), before.strip(), after, key))
    if not rows:
        raise ValueError('compare の図に行が無い')
    if len(rows) > MAX_BOXES:
        raise ValueError(f'compare は {MAX_BOXES} 行まで ({len(rows)} 行) — 変わる観点に絞る')
    check_red(sum(r[3] for r in rows))
    changed = [r for r in rows if r[2]]
    lone = len(changed) == 1 and not changed[0][3]
    # 390px 幅のシートでも、修正前と修正後が同じ画面に入る幅に収める。
    width, label_w, mid = min(FIG_W, 448), 96, 32
    col = (width - 2 * PAD - label_w - mid) / 2
    left, right = PAD + label_w, PAD + label_w + col + mid
    body, y = [], PAD
    if caption:
        caption_lines = wrap(caption, width - 2 * PAD, split_long=True)
        body.append(text_el(PAD, y + len(caption_lines) * LINE_H / 2, caption_lines, anchor='start', cls='cap'))
        y += 18 + LINE_H * len(caption_lines)
    body.append(text_el(left + col / 2, y + 10, ['前'], cls='head'))
    body.append(text_el(right + col / 2, y + 10, ['後'], cls='head'))
    y += 30

    def box(x, w, h, lines_, cls):
        return (f'<g class="{cls}"><rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="8"/>'
                + text_el(x + w / 2, y + h / 2, lines_) + '</g>')

    for name, before, after, key in rows:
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
            body.append(box(right, col, h, news, 'changed' if key or lone else 'after'))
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


RENDER = {'flow': flow, 'bars': bars, 'sequence': sequence, 'graph': graph, 'nest': nest, 'grid': grid,
          'compare': compare, 'stats': stats}
