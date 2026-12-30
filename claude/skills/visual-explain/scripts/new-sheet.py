#!/usr/bin/env python3
"""visual-explain — Markdown から報告シートの HTML を作り、検査して場所を出す。

  python new-sheet.py <本文.md | -> [--name <英数字>] [--out <path>] [--meta <文字列>] [--save]

本文は「-」で標準入力から読める (Bash の heredoc で 1 回の呼び出しで済む)。書式は references/sheet-input.md。

形と保存先は呼び出し側が選ばず、この生成器が本文から決める:
  - 形: 本文の文章が 800 字以内なら「シート」、超えたら「詳細」(要判断・優先の帯、長い表の畳み、字数の上限なし)。choose_layout()
  - 種別: タイトルと見出しの語から review / bug / security / proposal / research / investigation を決める。infer_kind()
  - 保存先: 詳細と --save は output-config.toml の保存先へ連番で残す。シートは ORCA_CHAT_SCRATCH_DIR か
    一時ディレクトリの report-sheets/ に置く。Orca では残すものも scratch に写しを置いて会話に貼れるようにする。
    --out を渡すとそこだけに書く。
最後に assets/check-sheet.py の検査をかけ、NG があれば終了コード 1。標準ライブラリのみ (python3.8+)。
"""
import argparse
import datetime
import hashlib
import html
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.parse
from functools import lru_cache
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / 'templates' / 'sheet.html'
CHECKER = SKILL_DIR / 'assets' / 'check-sheet.py'
FIGURES = SKILL_DIR / 'scripts' / 'figures.py'
RENDER_CHECK = SKILL_DIR / 'scripts' / 'render-check.py'
CONFIG = SKILL_DIR / 'output-config.toml'
GIST = 40            # 見出しの帯に出す要約の字数の上限
BULLET_SHOWN = json.loads((SKILL_DIR / 'limits.json').read_text(encoding='utf-8'))['hook']['bullets']
PEEK_AROUND = 3      # 根拠の小窓に出す、指した行の前後の行数
PEEK_LINES = 30      # 小窓 1 つの行数の上限
PEEK_COLS = 200      # 小窓の 1 行の文字数の上限
SOURCE_SHOWN = 32    # `path:行` のリンクは、この字数を超えたらファイル名だけ見せる
NARROW_CELL = 8      # 表の列は、どのセルもこの字数以内なら折り返さない (番号や件数の列が縦に割れるのを防ぐ)
NARROW_TOTAL = 24    # 折り返さない列の字数の合計の上限 (狭い画面で表がはみ出さないように)
TABLE_FOLD = 15      # 自由な節の表は、データ行がこの数を超えたら残りを畳む
STATES = {'要判断': 'ask', '要対応': 'act', '未完了': 'act', '対応不要': ''}

# 種別: (表示名, 既定のサブディレクトリ, 既定の接頭辞)。output-config.toml で上書きできる
KINDS = {
    'review': ('レビュー', 'reviews', 'PR'),
    'bug': ('不具合', 'bugs', 'bug'),
    'investigation': ('調査', 'investigations', 'investigation'),
    'research': ('技術調査', 'research', 'research'),
    'security': ('セキュリティ', 'security', 'security'),
    'proposal': ('提案', 'proposals', 'proposal'),
}
# 上から順に見て、最初に当たった種別にする。どれにも当たらなければ investigation
KIND_RULES = [
    ('security', r'セキュリティ|脆弱|CVE|XSS|CSRF|インジェクション|権限昇格|秘密情報|認可'),
    ('review', r'レビュー|PR\s*#?\d|プルリク|Pull Request|差分'),
    ('bug', r'不具合|バグ|障害|クラッシュ|落ちる|失敗する|再現|根本原因|エラー'),
    ('proposal', r'提案|改善案|設計案|方針|計画|移行|統合|作り直'),
    ('research', r'比較|選定|技術調査|候補|ライブラリ|ベンチマーク'),
]


class InputError(Exception):
    pass


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FIG = load_module('sheet_figures', FIGURES)


# ---- 行内記法 ---------------------------------------------------------------

SAFE_URL = re.compile(r'^(https?:|mailto:|file:///|#|/|\.)', re.I)
INLINE = re.compile(r'`([^`]+)`|\*\*(.+?)\*\*|(?<![*\w])\*([^*\s][^*]*?)\*(?![*\w])'
                    r'|\[!(red|yellow|green|blue|gray)\s+([^\]]+)\]|\[([^\]]+)\]\(((?:[^()\s]|\([^()]*\))+)\)')


def inline(text: str) -> str:
    """1 行分の Markdown を HTML にする: `code`、**太字**、*斜体*、[!red 札]、[文字](URL)。それ以外はエスケープする。"""
    out, pos = [], 0
    for m in INLINE.finditer(text):
        out.append(html.escape(text[pos:m.start()], quote=False))
        code, bold, em, color, badge, label, url = m.groups()
        if code is not None:
            out.append(source_link(code) or f'<code>{html.escape(code, quote=False)}</code>')
        elif bold is not None:
            out.append(f'<b>{inline(bold)}</b>')
        elif em is not None:
            out.append(f'<em>{inline(em)}</em>')
        elif color is not None:
            out.append(f'<span class="tag tag-{color}">{html.escape(badge, quote=False)}</span>')
        elif SAFE_URL.match(url):
            out.append(f'<a href="{html.escape(url)}">{inline(label)}</a>')
        else:  # javascript: などは踏ませず、文字だけ残す
            out.append(inline(label))
        pos = m.end()
    out.append(html.escape(text[pos:], quote=False))
    return ''.join(out)


@lru_cache(maxsize=1)
def repo_root() -> Path:
    try:
        top = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True, timeout=5)
        if top.returncode == 0 and top.stdout.strip():
            return Path(top.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.cwd()


SOURCE_RE = re.compile(r'((?:[A-Za-z]:)?[\w.~/\-]*[\w-]\.\w+):(\d+)(?:-(\d+))?')


def source_path(token: str):
    """`path:line` が実在するファイルを指すなら (パス, 照合結果)。そうでなければ (None, None)。"""
    m = SOURCE_RE.fullmatch(token.strip())
    if not m:
        return None, None
    path = Path(os.path.expanduser(m.group(1)))
    if not path.is_absolute():
        path = repo_root() / path
    return (path, m) if path.is_file() else (None, None)


def source_uri(token: str):
    """`path:line` が実在するファイルを指すなら、エディタの該当行を開く URI。そうでなければ None。"""
    path, m = source_path(token)
    if not path:
        return None
    return 'vscode://file/' + urllib.parse.quote(path.resolve().as_posix(), safe='/:') + f':{m.group(2)}'


def source_link(token: str):
    """`path:line` が実在するファイルを指すなら、エディタの該当行を開くリンクにする。そうでなければ None。"""
    uri = source_uri(token)
    if not uri:
        return None
    full = token.strip()
    # 長いパスは表の列を押し広げて折り返すので、ファイル名だけ見せる。全体は title と小窓に出る
    shown = full if len(full) <= SOURCE_SHOWN else re.split(r'[\\/]', full)[-1]
    return (f'<a class="src" href="{html.escape(uri)}" data-src="{html.escape(full)}" title="{html.escape(full)} をエディタで開く">'
            f'<code>{html.escape(shown, quote=False)}</code></a>')


def source_excerpt(token: str):
    """`path:line` (`path:開始-終了`) の行と前後を抜き出す。読めない・テキストでない・行が無いときは None。"""
    path, m = source_path(token)
    if not path:
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b'\0' in raw:
        return None
    lines = raw.decode('utf-8-sig', 'replace').splitlines()
    first = int(m.group(2))
    last = min(max(first, int(m.group(3) or first)), len(lines))
    if not 1 <= first <= len(lines):
        return None
    start = max(1, first - PEEK_AROUND)
    end = min(len(lines), last + PEEK_AROUND, start + PEEK_LINES - 1)
    return {'path': m.group(1), 'start': start, 'first': first, 'last': last,
            'lines': [line[:PEEK_COLS] + ('…' if len(line) > PEEK_COLS else '') for line in lines[start - 1:end]]}


def source_data(body: str) -> str:
    """本文の根拠のリンクが指すコードを、小窓 (SHEET_JS) が読む形でページに埋める。根拠が無ければ ''。"""
    found = {}
    for token in dict.fromkeys(html.unescape(t) for t in re.findall(r' data-src="([^"]+)"', body)):
        excerpt = source_excerpt(token)
        if excerpt:
            found[token] = excerpt
    if not found:
        return ''
    text = json.dumps(found, ensure_ascii=False).replace('<', '\\u003c')
    return f'<script type="application/json" id="source-data">{text}</script>\n'


FIG.LINKER = source_uri   # 図の箱の `@path:行` をエディタで開くリンクにする


def mark_sources(text: str) -> str:
    """根拠の行の素の file:line をコード表記で包み、inline() でリンクにできるようにする。リンクとコードの中は触らない。"""
    parts = re.split(r'(`[^`]+`|\[[^\]]+\]\([^)]*\))', text)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r'(?<![\w/.:\-])' + SOURCE_RE.pattern + r'(?![\w/])',
                          lambda m: f'`{m.group(0)}`', parts[i])
    return ''.join(parts)


def broken_sources(src: str):
    """「根拠:」の行にある `path:行` のうち、ファイルか行が無いものを知らせる。リンクの中は見ない。"""
    out = []
    for line in re.findall(r'^[ \t]+根拠[ \t]*[:：][ \t]*(.+)$', re.sub(r'^```.*?^```', '', src, flags=re.M | re.S), flags=re.M):
        for part in re.findall(r'`([^`]+)`', mark_sources(re.sub(r'\[[^\]]+\]\([^)]*\)', '', line))):
            m = SOURCE_RE.fullmatch(part.strip())
            if not m or part in out:
                continue
            path, _ = source_path(part)
            if not path:
                out.append(f'根拠「{part}」のファイルが無い — リポジトリのルートからのパスか確かめる')
                continue
            try:
                count = len(path.read_bytes().splitlines())
            except OSError:   # 読めないファイルのためにシートの生成を止めない
                continue
            first, last = int(m.group(2)), int(m.group(3) or m.group(2))
            if not 1 <= first <= last <= count:
                out.append(f'根拠「{part}」の行が無い — 今のコードで行番号を確かめる')
    return list(dict.fromkeys(out))


def clean_svg(svg: str) -> str:
    """SVG から実行される部分 (script、foreignObject、on* 属性、javascript: の href) を落とす。"""
    svg = re.sub(r'(?is)<\s*(script|foreignObject)\b[^>]*>.*?<\s*/\s*\1\s*>', '', svg)
    svg = re.sub(r'(?is)<\s*/?\s*(script|foreignObject)\b[^>]*>', '', svg)
    svg = re.sub(r'(?is)\son[a-z]+\s*=\s*(".*?"|\'.*?\'|[^\s>]+)', '', svg)
    return re.sub(r'(?is)((?:xlink:)?href)\s*=\s*(["\']?)\s*javascript:[^"\'>]*\2', '', svg)


def fit_svg(svg: str) -> str:
    """手描きの SVG にも、記法の図と同じ寸法の決まりを付ける: 描いた幅より拡大せず、縮めきれなければ枠の中で横にスクロールさせる。

    幅が FIG_W を超える図と、自分で style を書いた図は触らない。
    """
    m = re.search(r'<svg\b(?:[^>"\']|"[^"]*"|\'[^\']*\')*>', svg)
    box = m and re.search(r'viewBox=["\'][\d.\-]+[ ,]+[\d.\-]+[ ,]+([\d.]+)', m.group(0))
    if not box or re.search(r'\sstyle\s*=', m.group(0)):
        return svg
    own = re.search(r'\swidth\s*=\s*["\']?([\d.]+)(?:px)?["\'\s>]', m.group(0))  # width を書いた図は、その幅を描いた幅とみなす
    w = float((own or box).group(1))
    if w > FIG.FIG_W:
        return svg
    style = f' style="width:100%;max-width:{w:.0f}px;min-width:{w * FIG.MIN_SCALE:.0f}px;margin-left:auto;margin-right:auto"'
    return svg[:m.start() + 4] + style + svg[m.start() + 4:]


def figure_example(lang: str) -> str:
    """図の書式の誤りに添える、references/figures/<型>.md の最初の作例。エージェントが読み直さずに直せるようにする。"""
    try:
        text = (SKILL_DIR / 'references' / 'figures' / f'{lang}.md').read_text(encoding='utf-8')
    except OSError:
        return ''
    m = re.search(r'^```' + re.escape(lang) + r'\n(.*?)^```', text, flags=re.M | re.S)
    if not m:
        return ''
    body = '\n'.join('    ' + line for line in m.group(1).rstrip('\n').split('\n'))
    return f'\n  正しい例 (references/figures/{lang}.md):\n    ```{lang}\n{body}\n    ```'


def fence_html(lang: str, code: str, figure_wrap=True) -> str:
    if lang in FIG.RENDER:
        try:
            figure = FIG.RENDER[lang](code)
        except ValueError as e:
            raise InputError(f'{e}{figure_example(lang)}') from None
        if lang == 'sequence':
            return figure
        return f'<div class="figure">{figure}</div>' if figure_wrap else f'<div class="lead">{figure}</div>'
    if lang == 'svg':
        svg = fit_svg(clean_svg(code))
        return f'<div class="figure">{svg}</div>' if figure_wrap else f'<div class="lead">{svg}</div>'
    if lang == 'mermaid':
        return f'<pre class="mermaid">{html.escape(code, quote=False)}</pre>'
    if lang == 'diff':
        return diff_html(code)
    attr = f' data-lang="{html.escape(lang)}"' if lang else ''
    return f'<pre{attr}><code>{html.escape(code, quote=False)}</code></pre>'


HUNK_RE = re.compile(r'^@@\s*(?:-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?|(.+?)(?::(\d+))?)\s*@@(.*)$')


def diff_html(code: str) -> str:
    """差分を行ごとに色分けする。「>> 指摘」の行は直前の行に付く注記として行の下に出す ([優先] などの札も付けられる)。

    見出しが `@@ -a,b +c,d @@` か `@@ <path>:<行> @@` なら、行番号を左に出す (<path>:<行> は根拠と同じくエディタへのリンク)。
    注記の付いた行は、札の色で塗って指している行を示す。
    """
    rows, old, new = [], None, None
    target = None  # 直前のコード行の rows での位置。注記が付いたら塗る
    for line in code.split('\n'):
        note = re.match(r'^>>\s*(?:\[([^\]]+)\]\s*)?(.*)$', line)
        if note:
            label, text = note.groups()
            kind = {'優先': ' priority', '推測': ' guess', '未検証': ' unverified'}.get(label or '', '')
            tag = f'<span class="tag{kind}">{html.escape(label)}</span> ' if label else ''
            if target is not None:
                rows[target] = rows[target].replace('<div class="', f'<div class="d-target{kind} ', 1)
            rows.append(f'<div class="d-note{kind}">{tag}{inline(text)}</div>')
            continue
        hunk = HUNK_RE.match(line)
        if hunk:
            a, c, path, at, rest = hunk.groups()
            old, new = (int(a), int(c)) if c else (None, int(at) if at else None)
            head = (source_link(f'{path.strip()}:{at}') if path and at else None) or html.escape(line, quote=False)
            if path and at and head.startswith('<a'):
                head = f'@@ {head} @@{html.escape(rest, quote=False)}'
            rows.append(f'<div class="d-hunk">{head}</div>')
            target = None
            continue
        if line.startswith('\\') and old is not None:  # 「\ No newline at end of file」は行を数えない
            rows.append(f'<div class="d-hunk"><span class="ln"></span><span class="tx">{html.escape(line, quote=False)}</span></div>')
            continue
        excerpt = new is not None and old is None  # @@ path:行 @@ の抜粋: 先頭の記号に関係なく全行が 1 行
        cls = 'd-ctx' if excerpt else 'd-add' if line.startswith('+') else 'd-del' if line.startswith('-') else 'd-ctx'
        num = ''
        if excerpt:
            num, new = str(new), new + 1
        elif new is not None:
            if cls == 'd-del':
                num, old = (str(old) if old is not None else ''), (old + 1 if old is not None else None)
            else:
                num, new = str(new), new + 1
                old = old + 1 if old is not None and cls == 'd-ctx' else old
        target = len(rows)
        rows.append(f'<div class="{cls}"><span class="ln">{num}</span><span class="tx">{html.escape(line, quote=False) or " "}</span></div>')
    numbered = ' numbered' if any('<span class="ln">' in r and '<span class="ln"></span>' not in r for r in rows) else ''
    return f'<pre class="diff{numbered}"><code>' + ''.join(rows) + '</code></pre>'


# ---- 自由な節の本文 (段落・小見出し・リスト・表・コード・図・引用・横棒) ----------

LIST_RE = re.compile(r'^(\s*)([-*]|\d+\.)\s+(.+)$')
BLOCK_START = re.compile(r'^\s*(#{2,3}\s|[-*]\s|\d+\.\s|\||>|```|:::)')


def split_row(row: str):
    cells = re.sub(r'^\||\|$', '', row.strip()).replace('\\|', '\x01').split('|')
    return [c.strip().replace('\x01', '|') for c in cells]


def render_table(rows):
    data = [r for r in rows if not re.fullmatch(r'\s*\|[\s\-:|]+\|\s*', r)]
    if not data:
        return ''
    header, body = split_row(data[0]), [split_row(r) for r in data[1:]]
    for cells in body:
        cells += [''] * (len(header) - len(cells))  # 足りないセルを埋めて列をずらさない
    narrow, used = set(), 0
    for i in range(len(header)):
        longest = max(CHECK.visible_len(inline(r[i])) for r in [header, *body])
        if longest <= NARROW_CELL and used + longest <= NARROW_TOTAL:
            narrow.add(i)
            used += longest

    def cell(tag, i, text):
        return f'<{tag} class="nw">{inline(text)}</{tag}>' if i in narrow else f'<{tag}>{inline(text)}</{tag}>'
    thead = '<tr>' + ''.join(cell('th', i, c) for i, c in enumerate(header)) + '</tr>'
    trs = ['<tr>' + ''.join(cell('td', i, c) for i, c in enumerate(cells)) + '</tr>' for cells in body]

    def table(part):
        return f'<table><thead>{thead}</thead><tbody>\n' + '\n'.join(part) + '\n</tbody></table>'
    if len(trs) <= TABLE_FOLD:
        return table(trs)
    return (table(trs[:TABLE_FOLD]) + f'\n<details class="rest"><summary>残り {len(trs) - TABLE_FOLD} 行を表示</summary>\n'
            + table(trs[TABLE_FOLD:]) + '\n</details>')


def fold(summary: str, content: str) -> str:
    """開くまで隠す部分。閉じの印 (<!--/fold-->) があるので、検査は畳みを外して中身も本文として数える。"""
    return f'<details class="fold"><summary>{summary}</summary>\n{content}\n</details><!--/fold-->'


def render_list(entries):
    """1 つの並びは BULLET_SHOWN 個まで見せ、残り (入れ子ごと) は畳む。"""
    top = min(e[0] for e in entries)
    starts = [i for i, e in enumerate(entries) if e[0] == top]
    if len(starts) <= BULLET_SHOWN:
        return list_html(entries)
    cut = starts[BULLET_SHOWN]
    rest = list_html(entries[cut:])
    before = 0  # 切れ目の直前まで続く番号付きの項目の数。番号はその続きから振る
    for i in reversed(starts[:BULLET_SHOWN]):
        if not entries[i][1]:
            break
        before += 1
    if entries[cut][1] and before:
        rest = rest.replace('<ol>', f'<ol start="{before + 1}">', 1)
    return list_html(entries[:cut]) + fold(f'残り {len(starts) - BULLET_SHOWN} 個', rest)


def list_html(entries):
    """(字下げ幅, 番号付きか, 本文) の列から入れ子のリストを作る。字下げは幅でなく出現した幅の順位を深さにする。"""
    levels = sorted({e[0] for e in entries})
    out, stack, open_li = [], [], []
    for indent, ordered, text in entries:
        depth, tag = levels.index(indent), 'ol' if ordered else 'ul'
        while len(stack) > depth + 1:
            if open_li.pop():
                out.append('</li>')
            out.append(f'</{stack.pop()}>')
        if len(stack) == depth + 1:
            if open_li[-1]:
                out.append('</li>')
                open_li[-1] = False
            if stack[-1] != tag:  # 箇条書きと番号付きが隣り合ったら別のリストにする
                out.append(f'</{stack[-1]}><{tag}>')
                stack[-1] = tag
        else:
            out.append(f'<{tag}>')
            stack.append(tag)
            open_li.append(False)
        out.append(f'<li>{inline(text)}')
        open_li[-1] = True
    while stack:
        if open_li.pop():
            out.append('</li>')
        out.append(f'</{stack.pop()}>')
    return ''.join(out)


def bar_html(spec: str):
    label, _, raw = spec.partition('|')
    digits = re.sub(r'\D', '', raw)
    pct = 0 if raw.strip().startswith('-') or not digits else min(100, int(digits[:4]))
    return (f'<div class="bar-row"><div class="bar-label">{inline(label.strip())}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%"></div></div>'
            f'<div class="bar-value">{pct}%</div></div>')


def render_blocks(lines):
    out, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        m = re.match(r'^\s*```(\w*)', line)
        if m:
            buf, i = [], i + 1
            while i < n and not re.match(r'^\s*```', lines[i]):
                buf.append(lines[i])
                i += 1
            out.append(fence_html(m.group(1), '\n'.join(buf)))
            i += 1
            continue
        m = re.match(r'^\s*:::bar\s+(.+)$', line)
        if m:
            out.append(bar_html(m.group(1)))
            i += 1
            continue
        if re.match(r'^\s*\|.*\|\s*$', line):
            rows = []
            while i < n and re.match(r'^\s*\|.*\|\s*$', lines[i]):
                rows.append(lines[i])
                i += 1
            out.append(render_table(rows))
            continue
        m = re.match(r'^###\s+(.+)$', line)
        if m:
            out.append(f'<h3>{inline(m.group(1).strip())}</h3>')
            i += 1
            continue
        if re.match(r'^\s*>', line):
            quote = []
            while i < n and re.match(r'^\s*>', lines[i]):
                quote.append(inline(re.sub(r'^\s*>\s?', '', lines[i])))
                i += 1
            out.append('<blockquote>' + '<br>'.join(quote) + '</blockquote>')
            continue
        if LIST_RE.match(line):
            entries = []
            while i < n and LIST_RE.match(lines[i]):
                lm = LIST_RE.match(lines[i])
                entries.append((len(lm.group(1).replace('\t', '    ')), lm.group(2)[0].isdigit(), lm.group(3)))
                i += 1
                ahead = i
                while ahead < n and not lines[ahead].strip():
                    ahead += 1
                if ahead < n and LIST_RE.match(lines[ahead]):  # 空行を挟んでも同じ並びとして数える
                    i = ahead
            out.append(render_list(entries))
            continue
        if not line.strip():
            i += 1
            continue
        para = []
        while i < n and lines[i].strip() and not BLOCK_START.match(lines[i]):
            para.append(inline(lines[i].strip()))
            i += 1
        if para:
            out.append('<p>' + ' '.join(para) + '</p>')
        else:
            i += 1
    return '\n'.join(out)


# ---- 決まった節 --------------------------------------------------------------

def unescape_fences(src: str) -> str:
    """シェルへ渡すときに付いたバッククォート前のバックスラッシュを外す。

    正しいフェンスが 1 つでもあれば、引用した文字とみなして触らない。
    """
    escaped = re.search(r'^\s*(?:\\`){3}', src, flags=re.M) and not re.search(r'^\s*```', src, flags=re.M)
    return src.replace('\\`', '`') if escaped else src


def split_sections(src: str):
    """フェンス (```) の中を壊さずに、## 見出しで区切る。返り値は (見出し, 行の配列) の列。"""
    sections, cur, fence = [], ('', []), False
    for line in src.replace('\r\n', '\n').split('\n'):
        if line.lstrip().startswith('```'):
            fence = not fence
        if not fence and line.startswith('## '):
            sections.append(cur)
            cur = (line[3:].strip(), [])
        else:
            cur[1].append(line)
    sections.append(cur)
    return sections


def bullets(lines):
    """「- 」で始まる項目を集める。続く字下げ行は直前の項目の続き行として持つ。"""
    items = []
    for line in lines:
        if re.match(r'^\s*[-*]\s+', line) and not line.startswith((' ', '\t')):
            items.append([re.sub(r'^\s*[-*]\s+', '', line).strip()])
        elif line.strip() and items and line.startswith((' ', '\t')):
            items[-1].append(line.strip())
        elif line.strip():
            raise InputError(f'箇条書きでない行: {line.strip()[:40]}')
    return items


def parse_title(lines):
    title_line = next((l for l in lines if l.startswith('# ')), None)
    if not title_line:
        raise InputError('1 行目に「# <状態の語> | <結論>」が無い')
    m = re.match(r'#\s*(.+?)\s*\|\s*(.+)$', title_line)
    if not m:
        raise InputError('タイトルは「# <状態の語> | <結論>」の形にする')
    state, concl = m.group(1).strip(), m.group(2).strip()
    key = re.sub(r'\s*\d+\s*件$', '', state)
    if key not in STATES:
        raise InputError(f'状態の語「{state}」は 対応不要 / 要判断 n 件 / 要対応 / 未完了 のどれかにする')
    return title_line, state, key, concl


def render_head(lines):
    title_line, state, key, concl = parse_title(lines)
    cls = ' '.join(c for c in ('state', STATES[key]) if c)
    parts = [f'<h1><span class="{cls}">{html.escape(state)}</span>{inline(concl)}</h1>']
    rest = lines[lines.index(title_line) + 1:]
    sub, nxt, pts, figs, fence = [], None, [], [], None
    changes = {'課題': [], '修正': []}
    facts = []
    for line in rest:
        if fence is not None:
            if line.lstrip().startswith('```'):
                figs.append(fence_html(fence[0], '\n'.join(fence[1]), figure_wrap=False))
                fence = None
            else:
                fence[1].append(line)
        elif line.lstrip().startswith('```'):
            fence = (line.strip()[3:].strip() or 'svg', [])
        elif re.match(r'^次\s*[:：]', line):
            nxt = re.sub(r'^次\s*[:：]\s*', '', line)
        elif re.match(r'^図なし\s*[:：]', line):
            continue  # 図を省く理由は check_figures が読む。シートには出さない
        elif re.match(r'^照合\s*[:：]', line):
            m = re.fullmatch(r'照合\s*[:：]\s*一致\s*(\d+)\s*/\s*訂正\s*(\d+)\s*/\s*未確認\s*(\d+)\s*', line)
            if not m:
                raise InputError(f'照合は「照合: 一致 12 / 訂正 1 / 未確認 2」の形にする: {line.strip()[:40]}')
            facts = [(name, n) for name, n in zip(('一致', '訂正', '未確認'), m.groups())]
        elif change := re.fullmatch(r'(課題|修正)\s*[:：]\s*(\S.*?)\s*', line):
            changes[change.group(1)].append(change.group(2))
        elif re.match(r'^[-*]\s+', line):
            pts.append(re.sub(r'^[-*]\s+', '', line))
        elif line.strip():
            sub.append(line.strip())
    for label, values in changes.items():
        parts.extend(f'<p class="change-point"><b>{label}</b><span>{inline(value)}</span></p>' for value in values)
    if sub:
        parts.append(f'<p class="sub">{inline(" ".join(sub))}</p>')
    if facts:
        parts.append('<div class="facts"><b>根拠との照合</b>' + ''.join(
            f'<span{" class=open" if name == "未確認" and int(n) else ""}>{name} {int(n)} 件</span>' for name, n in facts) + '</div>')
    if nxt:
        parts.append(f'<div class="next"><b>→</b><span>{inline(nxt)}</span></div>')
    parts += figs
    if pts:
        items = [f'<li>{inline(p)}</li>' for p in pts]
        parts.append('<ul class="points">' + ''.join(items[:BULLET_SHOWN]) + '</ul>')
        if items[BULLET_SHOWN:]:
            parts.append(fold(f'残り {len(items) - BULLET_SHOWN} 個', '<ul class="points">' + ''.join(items[BULLET_SHOWN:]) + '</ul>'))
    return parts, concl


def render_decision(title, lines):
    rows, kinds = [], []
    for line in lines:
        m = re.match(r'^(推奨|他案)\s*[:：]\s*(.+)$', line.strip())
        if m:
            cls = 'rec' if m.group(1) == '推奨' else 'alt'
            kinds.append(cls)
            # 案の名前 (「 — 」の前) を返答の文に使う。案の行を押すと選ばれ、下の 1 つのボタンで返答をコピーする
            name = re.split(r'\s+[—–-]{1,2}\s+', m.group(2), maxsplit=1)[0].replace('`', '').replace('**', '').strip()
            question = re.sub(r'^要判断\s*[:：]\s*', '', title)
            picked = ' picked' if cls == 'rec' else ''  # 押す前は推奨が選ばれている
            # data-q / data-name は、返答をコピーするボタン (SHEET_JS) が読む
            rows.append(f'<div class="choice {cls}{picked}" role="radio" tabindex="0" aria-checked="{"true" if picked else "false"}"'
                        f' data-q="{html.escape(question)}" data-name="{html.escape(name)}">'
                        f'<b>{m.group(1)}</b><p>{inline(m.group(2))}</p></div>')
        elif line.strip():
            raise InputError(f'要判断の中は「推奨:」「他案:」の行だけ: {line.strip()[:40]}')
    if not kinds or kinds[0] != 'rec':
        raise InputError(f'要判断「{title}」の最初の行は「推奨:」にする')
    # 見出しは問いだけにする。「要判断:」はタイトルの状態の語と琥珀の枠で伝わる
    question = re.sub(r'^要判断\s*[:：]\s*', '', title)
    return (f'<section class="decision" role="radiogroup" aria-label="{html.escape(plain(question))}"><h3>{inline(question)}</h3>'
            + ''.join(rows) + '</section>')


def plain(text: str) -> str:
    """行内記法の印 (**、札、リンク) を外した素の文。鍵や依頼文に使う。コード表記の ` は残す。"""
    text = re.sub(r'\[!(?:red|yellow|green|blue|gray)\s+([^\]]+)\]', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    return re.sub(r'\s+', ' ', text.replace('**', '')).strip()


def item_key(name: str, seen: dict) -> str:
    """項目の行の鍵 (前回との差分に使う)。名前で見分け、同じ名前が 2 回目以降に出たら「#2」のように番号を付ける。

    内容は鍵に含めない。内容を書き直した行は同じ項目のまま扱い、「新」を付けない。
    """
    base = plain(name)
    seen[base] = seen.get(base, 0) + 1
    return base if seen[base] == 1 else f'{base}#{seen[base]}'


def action_request(name, act, ev):
    """対応案を、会話に貼ればそのまま依頼になる 1 文にする。"""
    text = f'「{plain(name)}」を対応して: {plain(act)}'
    return text + (f' (根拠: {", ".join(plain(e) for e in ev)})' if ev else '')


def render_choices_made(lines):
    """頼まれていないのに書き手が決めたこと。別案へ変えるボタンは SHEET_JS が data-alts から足す。"""
    out = []
    for item in bullets(lines):
        m = re.match(r'^(.+?)\s*[:：]\s*(.+)$', item[0])
        alts = [re.fullmatch(r'別案\s*[:：]\s*(.+)', extra) for extra in item[1:]]
        if not m or not alts or not all(alts):
            raise InputError(f'独断で決めたことは「- 決めたこと: 選んだ内容」と、続き行の「別案: …」で書く: {item[0][:40]}')
        name, body = m.groups()
        alts = [a.group(1).strip() for a in alts]
        out.append(f'<div class="item" data-name="{html.escape(plain(name))}" data-alts="{html.escape(json.dumps([plain(a) for a in alts], ensure_ascii=False))}">'
                   f'<div class="item-head"><strong class="item-name">{inline(name)}</strong><span class="item-body chosen">{inline(body)}</span></div>'
                   + ''.join(f'<p class="item-alt">別案: {inline(a)}</p>' for a in alts) + '</div>')
    if not out:
        raise InputError('「## 独断で決めたこと」に項目が無い。決めたことが無ければ節ごと省く')
    return fold(f'独断で決めたこと {len(out)} 件', '<div class="content">' + '\n'.join(out) + '</div>')


def render_items(title, lines, ctx=None):
    cols = ['項目', '確認したこと・根拠']
    m = re.match(r'^項目\s*[:：]\s*(.+)$', title)
    if m:
        cols = [c.strip() for c in m.group(1).split('/')]
        if len(cols) != 2 or not all(cols):
            raise InputError(f'列名は「## 項目: <1 列目> / <2 列目>」の 2 つだけ (対応案の列は「対応:」から自動で付く): {title[:40]}')
    rows = []
    for item in bullets(lines):
        m = re.match(r'^(?:\[([^\]]+)\]\s*)?(.+?)\s*[:：]\s*(.+)$', item[0])
        if not m:
            raise InputError(f'項目は「- [ラベル] 名前: 内容」の形にする: {item[0][:40]}')
        label, name, body = m.groups()
        ev, act = [], ''
        for extra in item[1:]:
            e = re.match(r'^(根拠|対応)\s*[:：]\s*(.+)$', extra)
            if not e:
                raise InputError(f'項目の続き行は「根拠:」「対応:」だけ: {extra[:40]}')
            if e.group(1) == '根拠':
                ev.append(e.group(2))
            else:
                act = e.group(2)
        rows.append((label, name, body, ev, act))
    ctx = ctx if ctx is not None else {}
    prev = ctx.get('prev')
    if not rows:
        raise InputError('「## 項目」に項目が無い')
    # 表ではなく、札ごとのレーンに 1 行の見出しで並べる。対応と根拠は開いたときだけ出す
    order = ['優先', '', '確認済み']
    groups = {}
    for r in rows:
        groups.setdefault(r[0] or '', []).append(r)
    labels = sorted(groups, key=lambda l: (order.index(l) if l in order else (len(order) + (l in ('推測', '未検証'))), l))
    lane_names = {'': 'そのほか', '確認済み': 'そのほか'}  # 確認済みは既定の状態なので、その語を札にしない
    fresh = 0  # 前回から増えた項目の数
    out = ['<div class="lanes">']
    for label in labels:
        lane_id = f'lane-{len(ctx.get("lanes", [])) + 1}'
        ctx.setdefault('lanes', []).append(lane_id)
        kind = {'優先': 'priority', '推測': 'guess', '未検証': 'unverified'}.get(label, 'plain')
        shown = lane_names.get(label, label)
        # レーンが 1 つだけなら見出しは要らない
        lane_h = (f'<h3 class="lane-h"><span class="tag {kind}">{html.escape(shown)}</span>'
                  f'<span class="lane-n">{len(groups[label])} 件</span></h3>') if len(labels) > 1 else ''
        out.append(f'<section class="lane lane-{kind}" id="{lane_id}">{lane_h}')
        for label_, name, body, ev, act in groups[label]:
            key = item_key(name, ctx.setdefault('seen', {}))
            new = '<span class="tag tag-blue">新</span>' if prev is not None and key not in prev else ''
            fresh += bool(new)
            request = action_request(name, act, ev) if act else ''
            ctx.setdefault('items', []).append({'key': key, 'label': label_ or '', 'name': plain(name),
                                                'act': plain(act), 'request': request})
            attrs = f' id="item-{len(ctx["items"])}"'
            # 「直す」「そのまま」のボタンは SHEET_JS が data-act から足す (静的な字数の検査に数えない)
            attrs += f' data-name="{html.escape(plain(name))}" data-act="{html.escape(request)}"' if act else ''
            cls = f'item {kind}'
            head = (f'<strong class="item-name">{new}{inline(name)}</strong>'
                    f'<span class="item-body">{inline(body)}</span>')
            more = (f'<p class="item-act">{inline(act)}</p>' if act else '') + ''.join(
                f'<span class="evidence-line">{inline(mark_sources(e))}</span>' for e in ev)
            if more:
                out.append(f'<details class="{cls}"{attrs}><summary>{head}</summary><div class="more">{more}</div></details>')
            else:
                out.append(f'<div class="{cls}"{attrs}><div class="item-head">{head}</div></div>')
        out.append('</section>')
    out.append('</div>')
    out_text = '\n'.join(out)
    # 節を畳んでも、優先の項目と前回から増えた項目があることは帯で分かるようにする
    prio = f' <span class="tag priority">優先 {len(groups["優先"])}</span>' if '優先' in groups else ''
    prio += f' <span class="tag tag-blue">新 {fresh}</span>' if fresh else ''
    return fold(f'項目 {len(rows)} 件{prio}', out_text)


def gone_html(prev, items):
    """前回のシートにあって今回ない行。項目の節がいくつあっても、ページ全体で 1 回だけ数える。"""
    now = {it['key'] for it in items}
    gone = [k for k in (prev or []) if k not in now]
    if not gone:
        return ''
    names = ''.join(f'<li>{html.escape(k)}</li>' for k in gone)
    return (f'<details class="gone"><summary>前回のシートにあって今回ない {len(gone)} 件 (済んだか名前を変えた行)</summary>'
            f'<ul>{names}</ul></details>')


ITEMS_RE = re.compile(r'^項目(\s*[:：]|$)')


def render_section(title, lines, ctx):
    """1 節分の HTML。要判断のほかはすべて畳む。"""
    if title.startswith('要判断'):
        return render_decision(title, lines)
    if ITEMS_RE.match(title):
        return render_items(title, lines, ctx)
    if title == '独断で決めたこと':
        return render_choices_made(lines)
    if title == '注意点':
        notes = [f'<li>{inline(" ".join(i))}</li>' for i in bullets(lines)]
        return fold(f'注意点 {len(notes)} 件', '<div class="warn"><ul>' + ''.join(notes) + '</ul></div>')
    if title.startswith('付録'):
        summary = re.sub(r'^付録\s*[:：]?\s*', '', title) or '経緯'
        text = '\n'.join(lines).strip('\n')
        return f'<details><summary>{inline(summary)}</summary><pre>{html.escape(text, quote=False)}</pre></details>'
    return fold(inline(title), f'<div class="content">\n{render_blocks(lines)}\n</div>')  # 自由な節


def render_body(src: str, prev=None, ctx=None):
    """本文の HTML 片、結論、節の (id, 見出し) の列、本文の語 (種別の判定用) を返す。形には依らない。

    prev は同じ --name の前回のシートの項目の鍵の列 (無ければ None)。ctx には状態・項目・要判断の数を集め、
    wrap() がページの report-data に埋める (保存先の一覧と次回の差分が読む)。
    """
    ctx = ctx if ctx is not None else {}
    ctx['prev'] = prev
    sections = split_sections(unescape_fences(src))
    errors = []  # 書式の誤りは節ごとに集め、最後にまとめて知らせる (1 つずつ直して作り直す往復を減らす)
    try:
        body, concl = render_head(sections[0][1])
    except InputError as e:
        body, concl = [], ''
        errors.append(str(e))
    head_len = len(body)
    decisions = []
    toc = []
    n_dec = sum(1 for t, _ in sections[1:] if t.startswith('要判断'))
    seen = 0
    for n, (title, lines) in enumerate(sections[1:], 1):
        sid = f'sec-{n}'
        gist = ''
        if not title.startswith('要判断'):  # 要判断の見出しは問いなので、要約を付けない
            # コード表記の中の縦棒では分けない。それ以外の縦棒は `\\|` と書けば残せる
            if m := re.fullmatch(r'((?:`[^`]*`|[^`])+?) \| (.+)', title):
                title, gist = (s.strip() for s in m.groups())
            title = title.replace('\\|', '|')
            if len(plain(gist)) > GIST:
                errors.append(f'見出しの要約は {GIST} 字まで: {gist[:40]}')
            if not gist and not title.startswith('付録'):  # 付録は見出しに中身と分量を書く
                ctx.setdefault('no_gist', []).append(title)
        try:
            part = render_section(title, lines, ctx)
        except InputError as e:
            errors.append(str(e))
            continue
        if title.startswith('要判断'):
            ctx.setdefault('first_dec', sid)
            seen += 1
            if seen == n_dec:  # 最後の要判断の下に、選んだ案で返答するボタンを 1 つだけ置く
                part += '\n<div class="reply-all"><button type="button" class="copy reply-all-btn">返答をコピー</button></div>'
        if gist:  # 見出しの帯の 2 行目。要判断のほかの節はすべて畳むので、開かずに読めるのはここまで
            part = re.sub(r'(?=</summary>)', lambda _: f'<span class="gist">{inline(gist)}</span>', part, count=1)
        # data-title は、コメントがどの節へのものかを返答に書くために SHEET_JS が読む
        name = html.escape(plain(re.sub(r'^(要判断|付録)\s*[:：]\s*', '', title)).replace('`', ''))
        (decisions if title.startswith('要判断') else body).append(f'<div class="block" id="{sid}" data-title="{name}">\n{part}\n</div>')
        toc.append((sid, title))
        if ITEMS_RE.match(title):
            ctx['last_items'] = len(body) - 1
    if errors:
        raise InputError('\n  書式の誤り — '.join(errors + missing_gists(ctx)))
    gone = gone_html(prev, ctx.get('items', []))
    if gone and 'last_items' in ctx:  # 最後の項目の節の下に置く。項目の節が無ければ本文の最後に置く
        at = ctx['last_items']
        body[at] = body[at][:-len('\n</div>')] + '\n' + gone + '\n</div>'
    elif gone:
        body.append(gone)
    body[head_len:head_len] = decisions  # 決めてもらう問いは、書いた順に関係なく冒頭 (タイトル・図・要点) の直後に出す
    ctx.update(decisions=n_dec, state=parse_title(sections[0][1])[1], concl=concl)
    words = concl + '\n' + ' '.join(t for _, t in toc)
    return '\n'.join(body), concl, toc, words


# ---- 静的な判定 --------------------------------------------------------------

FIGURE_LANGS = {*FIG.RENDER, 'svg', 'mermaid'}
NO_FIGURE = re.compile(r'^図なし[ \t]*[:：][ \t]*\S', re.M)
FIGURE_CUES = [
    (re.compile(r'再試行|リトライ|繰り返|ループ|差し戻|やり直'), '戻る・繰り返す動き'),
    (re.compile(r'(?:(?:\b\d{1,2}:\d{2}\b|\b\d{4}-\d{2}-\d{2}\b|\d{1,2}月\d{1,2}日)[\s\S]*?){3}'), '時刻の並び'),
    (re.compile(r'(?=.*(?:効果|価値|影響))(?=.*(?:手間|工数|コスト|負担))', re.S), '2 軸の比較'),
    (re.compile(r'(?=.*(?:確認済み|対応済み|完了|通過))(?=.*(?:未確認|未検証|未対応|未実施))', re.S), '済みと未了の混ざる一覧'),
    (re.compile(r'応答|リクエスト|呼び出し|送信'), '主体どうしのやり取り'),
    (re.compile(r'(?:変更|修正)前(?:.|\n)*(?:変更|修正)後|^課題\s*[:：](?:.|\n)*?^修正\s*[:：]', re.M), '前後の比較'),
    (re.compile(r'処理順|順序|の順に'), '処理の順序'),
]


def missing_gists(ctx):
    """節は畳んで出すので、要約の無い節は開くまで中身が分からない。"""
    names = ctx.get('no_gist', [])
    if not names:
        return []
    return [f'要約の無い節が {len(names)} 個 (「{"」「".join(names)}」)。節は畳んで出すので、'
            f'「## 見出し | 要約 1 文」の形で、その節で分かることを {GIST} 字以内で書く']


def scan_figures(lines, bare=''):
    """(図のフェンスがあるか, フェンスの外の文) を返す。bare は言語名の無いフェンスの扱い (タイトルの下では svg として描く)。"""
    drawn, inside, outside = False, False, []
    for line in lines:
        if line.lstrip().startswith('```'):
            drawn = drawn or (not inside and (line.strip()[3:].strip() or bare) in FIGURE_LANGS)
            inside = not inside
        elif not inside:
            outside.append(line)
    return drawn, '\n'.join(outside)


def check_figures(src: str):
    """図の無いシートを止める。返り値は (NG の列, ?? の列)。

    図を省くのは、書き手が先頭に「図なし: <理由>」と書いたときだけ。畳まれる節の中にしか図が無ければ、開くまで見えないので知らせる。
    """
    (_, head), *sections = split_sections(unescape_fences(src))
    drawn, outside = scan_figures(head, bare='svg')
    if drawn or NO_FIGURE.search(outside):
        return [], []
    prose = [outside]
    for title, lines in sections:
        found, text = scan_figures(lines)
        # 付録は等幅の文字のまま出すので、図の記法があっても描かれない
        if not title.startswith('付録') and (found or re.search(r'^\s*:::bar\s', text, re.M)):
            return [], ['図が畳まれた節の中にしかなく、開くまで見えない。要点を伝える図をタイトルの下に置く']
        prose += [title, text]
    prose = '\n'.join(prose)
    cue = next((what for pattern, what in FIGURE_CUES if pattern.search(prose)), None)
    return ['図が 1 枚も無い。' + (f'{cue}があるので、それを図にして' if cue else '要点を形で見せる図を') + 'タイトルの下に置く'
            ' (選び方は references/sheet-input.md の「図」)。形にするものが無いときだけ、タイトルの下に「図なし: <理由>」と書く'], []


def load_checker():
    spec = importlib.util.spec_from_file_location('check_sheet', CHECKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHECK = load_checker()


def choose_layout(body_html: str) -> str:
    """本文の文章の字数 (検査と同じ数え方) が上限以内なら 'sheet'、超えたら 'detail'。"""
    total, _ = CHECK.prose_length(body_html)
    return 'detail' if total > CHECK.REPORT_PROSE_LIMIT else 'sheet'


def infer_kind(words: str) -> str:
    """タイトルと見出しの語から種別を決める。まずタイトル (1 行目) を見、当たらなければ見出しを見る。"""
    title, _, headings = words.partition('\n')
    for target in (title, headings):
        if not target:
            continue
        for kind, pattern in KIND_RULES:
            if re.search(pattern, target, flags=re.I):
                return kind
    return 'investigation'


def read_config(path=CONFIG):
    """output-config.toml の [output] base_dir、[output.subdirs]、[output.prefixes] だけを読む。"""
    conf = {'base_dir': '~/reports', 'subdirs': {}, 'prefixes': {}}
    if not path.is_file():
        return conf
    section = ''
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = re.sub(r'#.*$', '', raw).strip()
        m = re.fullmatch(r'\[(.+)\]', line)
        if m:
            section = m.group(1)
            continue
        m = re.fullmatch(r'(\S+)\s*=\s*"(.*)"', line)
        if not m:
            continue
        if section == 'output' and m.group(1) == 'base_dir':
            conf['base_dir'] = m.group(2)
        elif section in ('output.subdirs', 'output.prefixes'):
            conf[section.split('.')[1]][m.group(1)] = m.group(2)
    return conf


def keep_path(kind: str, conf=None):
    """残すレポートの保存先: <base_dir>/<サブディレクトリ>/<接頭辞><3 桁の連番>.html。番号は既存の最大 + 1。"""
    conf = conf or read_config()
    _, subdir, prefix = KINDS[kind]
    subdir = conf['subdirs'].get(kind, subdir)
    prefix = conf['prefixes'].get(kind, prefix)
    base = Path(os.path.expanduser(conf['base_dir']))
    out_dir = base / subdir if subdir else base
    nums = [int(m.group(1)) for p in (out_dir.glob(f'{prefix}*.html') if out_dir.is_dir() else [])
            if (m := re.fullmatch(re.escape(prefix) + r'(\d+)\.html', p.name))]
    return out_dir / f'{prefix}{(max(nums) + 1) if nums else 1:03d}.html'


def scratch_path(name):
    slug = re.sub(r'[^A-Za-z0-9-]+', '-', name or 'report').strip('-') or 'report'
    base = os.environ.get('ORCA_CHAT_SCRATCH_DIR') or str(Path(tempfile.gettempdir()) / 'report-sheets')
    return Path(base) / f'{slug}-{secrets.token_hex(2)}.html'


def plan_paths(layout, kind, out=None, name=None, save=False):
    """書き出す先の列。先頭が本体。Orca では scratch の写しも足す (会話に貼れるのは scratch の中だけ)。"""
    if out:
        return [Path(out).resolve()]
    paths = []
    if layout == 'detail' or save:
        paths.append(keep_path(kind))
    if os.environ.get('ORCA_CHAT_SCRATCH_DIR') or not paths:
        paths.append(scratch_path(name))
    return paths


# ---- 組み立て ----------------------------------------------------------------

MERMAID = '''<script type="module">
  // 表示側のテーマに合わせるため、prefers-color-scheme ではなく実際の背景の明るさで配色を選ぶ
  const bg = getComputedStyle(document.body).backgroundColor.match(/\\d+(\\.\\d+)?/g) || [255, 255, 255];
  const dark = (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) < 128;
  let folds = [];
  const touched = new Set();
  try {
    const { default: mermaid } = await import('https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs');
    mermaid.initialize({ startOnLoad: false, theme: dark ? 'dark' : 'neutral', securityLevel: 'strict',
                         fontFamily: getComputedStyle(document.body).fontFamily });
    // 畳みの中では文字の幅を測れないので、描く間だけ開く。読み手が開いた節と、描く間に触った節は閉じない
    folds = [...document.querySelectorAll('details:not([open])')].filter((d) => d.querySelector('pre.mermaid'));
    folds.forEach((d) => {
      d.open = true;
      for (const type of ['pointerdown', 'keydown', 'focusin']) d.addEventListener(type, () => touched.add(d), { once: true });
    });
    await mermaid.run({ querySelector: 'pre.mermaid' });
    // 横に長い図は元の 7 割までしか縮めず、はみ出すぶんは枠の中で横スクロールさせる
    for (const svg of document.querySelectorAll('pre.mermaid svg')) {
      const natural = svg.viewBox.baseVal && svg.viewBox.baseVal.width;
      const box = svg.parentElement.clientWidth - 32;
      if (!natural || natural <= box) continue;
      svg.style.maxWidth = 'none';
      svg.style.width = Math.round(Math.max(box, natural * 0.7)) + 'px';
    }
  } catch (e) {
    for (const el of document.querySelectorAll('pre.mermaid:not([data-processed])')) {
      const note = document.createElement('div');
      note.className = 'mermaid-note';
      note.textContent = '図を描画できませんでした。以下は図の定義です。';
      el.parentNode.insertBefore(note, el);
    }
  } finally {
    folds.forEach((d) => { if (!touched.has(d)) d.open = false; });
  }
</script>'''


SHEET_JS = """<script>
  // シートの仕掛け: コピー (要判断の返答・まとめての返答・コード) と、印刷時の畳みの展開。
  // クリップボードが使えない枠では選択して execCommand に戻る
  (function () {
    try { if (window.parent !== window) document.documentElement.classList.add('embedded'); } catch (e) {}
    function copy(text, btn) {
      var done = function () { var t = btn.textContent; btn.textContent = 'コピーした'; setTimeout(function () { btn.textContent = t; }, 1400); };
      var fallback = function () {
        var ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); done(); } catch (e) { btn.textContent = 'コピーできない'; }
        document.body.removeChild(ta);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
    }
    document.querySelectorAll('pre:not(.mermaid) > code').forEach(function (code) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'copy code-copy'; b.textContent = 'コピー';
      code.parentNode.appendChild(b);
      b.addEventListener('click', function () {
        var text = code.classList && code.parentNode.classList.contains('diff')
          ? Array.prototype.map.call(code.querySelectorAll('div:not(.d-note)'), function (d) { return (d.querySelector('.tx') || d).textContent; }).join('\\n')
          : code.textContent;
        copy(text, b);
      });
    });
    // 図の画像コピー: 描いた SVG に見た目 (computed style) を焼き込み、PNG にしてクリップボードへ。使えなければ保存する
    var FIG_PROPS = ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'font-size', 'font-weight', 'font-family', 'paint-order', 'stroke-linejoin', 'letter-spacing'];
    function figurePng(svg, done) {
      var clone = svg.cloneNode(true), src = svg.querySelectorAll('*'), dst = clone.querySelectorAll('*');
      src.forEach(function (el, i) {
        var cs = getComputedStyle(el), st = '';
        FIG_PROPS.forEach(function (p) { st += p + ':' + cs.getPropertyValue(p) + ';'; });
        dst[i].setAttribute('style', st);
      });
      var vb = svg.viewBox.baseVal, scale = 2;
      clone.removeAttribute('style'); clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
      clone.setAttribute('width', vb.width); clone.setAttribute('height', vb.height);
      var img = new Image();
      img.addEventListener('load', function () {
        var c = document.createElement('canvas'); c.width = vb.width * scale; c.height = vb.height * scale;
        var g = c.getContext('2d'); g.fillStyle = getComputedStyle(document.body).backgroundColor || '#fff';
        g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
        c.toBlob(done, 'image/png');
      });
      img.addEventListener('error', function () { done(null); });
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(clone));
    }
    var figButtons = [];
    function placeFigButtons() {
      figButtons.forEach(function (pair) {
        var host = pair[0], svg = pair[1], btn = pair[2];
        var gap = host.classList.contains('lead') ? Math.max(0, (host.clientWidth - svg.getBoundingClientRect().width) / 2) : 0;
        btn.style.right = Math.round(gap + 6) + 'px';
      });
    }
    document.querySelectorAll('.figure > svg, .lead > svg, .step-scroll > svg, .sequence-scroll > svg').forEach(function (svg) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'copy fig-copy'; b.textContent = '画像をコピー';
      var host = svg.closest('.figure, .lead') || svg.parentNode;
      host.appendChild(b);
      figButtons.push([host, svg, b]);
      b.addEventListener('click', function () {
        figurePng(svg, function (blob) {
          var t = b.textContent, say = function (m) { b.textContent = m; setTimeout(function () { b.textContent = t; }, 1400); };
          if (!blob) { say('画像にできない'); return; }
          var save = function () {
            var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'figure.png'; a.click(); say('保存した');
          };
          if (navigator.clipboard && window.ClipboardItem) navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]).then(function () { say('コピーした'); }, save); else save();
        });
      });
    });
    placeFigButtons();
    window.addEventListener('resize', placeFigButtons);
    document.addEventListener('toggle', placeFigButtons, true);  // 畳みの中の図は、開くまで幅が 0
    // 案の行を押す (Enter・Space でも) と、その問いの中で選んだ案が入れ替わる
    function pick(choice) {
      choice.parentNode.querySelectorAll('.choice').forEach(function (c) { c.classList.remove('picked'); c.setAttribute('aria-checked', 'false'); });
      choice.classList.add('picked'); choice.setAttribute('aria-checked', 'true');
      choice.closest('section.decision').setAttribute('data-chosen', '');
    }
    document.querySelectorAll('section.decision .choice').forEach(function (c) {
      c.addEventListener('click', function (e) { if (!e.target.closest('a') && window.getSelection().isCollapsed) pick(c); });
      c.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(c); } });
    });
    // 節ごとのコメント: 節の末尾 (要判断は枠の中) に入力欄を足す。書いたコメントは、返答のコピーに選んだ案と一緒に入る
    var notes = [];
    function noteBox(host, place, label, name) {
      var row = document.createElement('div'); row.className = 'comment';
      var b = document.createElement('button'); b.type = 'button'; b.className = 'copy comment-btn';
      b.textContent = name ? '' : label;  // 節のボタンは吹き出しの記号 (雛形の CSS) だけにする
      b.setAttribute('aria-expanded', 'false');
      if (name) { b.title = label; b.setAttribute('aria-label', '「' + name + '」に' + label); }
      var ta = document.createElement('textarea'); ta.rows = 3; ta.hidden = true;
      ta.setAttribute('aria-label', name ? '「' + name + '」へのコメント' : '全体へのコメント');
      b.addEventListener('click', function () {
        // 書きかけの欄は閉じない。見えないコメントが返答に入るのを防ぐ
        ta.hidden = !ta.hidden && !ta.value.trim();
        b.setAttribute('aria-expanded', String(!ta.hidden));
        if (!ta.hidden) ta.focus();
      });
      ta.addEventListener('input', function () { b.classList.toggle('written', !!ta.value.trim()); showReply(); });
      row.appendChild(b); row.appendChild(ta); host.insertBefore(row, place);
      notes.push({ name: name, el: ta });
    }
    // 指摘ごとの「直す・そのまま」と、独断で決めたことの「このまま・別案」。初めは何も選ばず、もう一度押すと外れる
    var asks = [];
    document.querySelectorAll('.item[data-act], .item[data-alts]').forEach(function (it) {
      var name = it.dataset.name, act = it.dataset.act;
      var options = act ? [['直す', act], ['そのまま', '「' + name + '」は対応しない']]
        : [['このまま', '「' + name + '」はこのままでよい']].concat(JSON.parse(it.dataset.alts).map(function (alt) {
          return ['別案: ' + alt, '「' + name + '」を別案に変えて: ' + alt];
        }));
      var ask = { name: name, act: !!act, say: '' };
      var row = document.createElement('div'); row.className = 'item-ask';
      row.setAttribute('role', 'group'); row.setAttribute('aria-label', '「' + name + '」への返答');
      options.forEach(function (o) {
        var b = document.createElement('button'); b.type = 'button'; b.className = 'copy'; b.textContent = o[0];
        b.setAttribute('aria-pressed', 'false');
        b.addEventListener('click', function () {
          var on = b.getAttribute('aria-pressed') !== 'true';
          row.querySelectorAll('button').forEach(function (x) { x.setAttribute('aria-pressed', String(on && x === b)); });
          ask.say = on ? o[1] : '';
          showReply();
        });
        row.appendChild(b);
      });
      if (it.tagName === 'DETAILS') it.after(row); else it.appendChild(row);  // 閉じた details の中では押せない
      ask.el = row;
      asks.push(ask);
    });
    function written() {
      return notes.filter(function (n) { return n.el.value.trim(); })
        .sort(function (a, b) { return a.el.compareDocumentPosition(b.el) & 4 ? -1 : 1; });  // ページに並ぶ順
    }
    var bar = document.createElement('div'); bar.className = 'reply-bar'; bar.hidden = true;
    var count = document.createElement('span'); count.setAttribute('role', 'status');
    var send = document.createElement('button'); send.type = 'button'; send.className = 'copy'; send.textContent = '返答をコピー';
    bar.appendChild(count); bar.appendChild(send);
    function showReply() {
      var n = written().length, picked = asks.filter(function (a) { return a.say; }).length;
      bar.hidden = !n && !picked;
      // 閉じた節の中のコメントと選択も返答に入るので、あることを帯に出す
      var replies = written().concat(asks.filter(function (a) { return a.say; }));
      document.querySelectorAll('main .block').forEach(function (block) {
        block.classList.toggle('has-notes', replies.some(function (w) { return w.el.closest('details') && block.contains(w.el); }));
      });
      count.textContent = [picked && '選択 ' + picked + ' 件', n && 'コメント ' + n + ' 件'].filter(Boolean).join('、');
    }
    document.querySelectorAll('main .block[data-title]').forEach(function (block) {
      noteBox(block.querySelector('section.decision') || block, null, 'コメント', block.dataset.title);
    });
    var main = document.querySelector('main');
    noteBox(main, main.querySelector('.meta.foot'), '全体にコメント', '');
    main.appendChild(bar);
    // 選んだ所へのコメント: 文を選ぶか図の箱を押すと「ここにコメント」を出し、押すと引用つきの入力欄をその近くに足す
    var marks = window.Highlight && window.CSS && CSS.highlights ? new Highlight() : null;
    if (marks) CSS.highlights.set('quoted', marks);
    var spot = null, selTimer = 0;
    var here = document.createElement('button'); here.type = 'button'; here.className = 'copy quote-btn'; here.textContent = 'ここにコメント'; here.hidden = true;
    document.body.appendChild(here);
    function hideHere() { here.hidden = true; spot = null; }
    function offer(next) { spot = next; here.hidden = false; placeHere(); }
    function placeHere() {
      if (!spot) return;
      var rects = spot.range ? spot.range.getClientRects() : spot.texts[spot.texts.length - 1].getClientRects(), rect = rects[rects.length - 1];
      if (!rect) { hideHere(); return; }
      here.style.visibility = rect.bottom < 0 || rect.top > innerHeight ? 'hidden' : '';  // 選んだ所が画面の外にある間は見せない
      here.style.left = Math.max(8, Math.min(rect.left, document.documentElement.clientWidth - here.offsetWidth - 8)) + 'px';
      here.style.top = Math.max(8, Math.min(rect.bottom + 6, innerHeight - here.offsetHeight - 8)) + 'px';
    }
    function selecting() { var s = window.getSelection(); return !!s && !s.isCollapsed && !!s.toString().trim(); }
    function tidy(text) {
      var chars = Array.from(text.replace(/\\s+/g, ' ').trim());
      return chars.length > 60 ? chars.slice(0, 59).join('') + '…' : chars.join('');
    }
    function offerSelection() {
      if (!selecting()) { if (spot && spot.range) hideHere(); return; }
      var sel = window.getSelection(), range = sel.getRangeAt(0).cloneRange(), node = range.startContainer;
      var el = node.nodeType === 1 ? node : node.parentElement;
      if (!el || el === main || !main.contains(el) || !main.contains(range.endContainer) || el.closest('.comment, .item-ask, .reply-bar')) { hideHere(); return; }
      offer({ el: el, quote: tidy(sel.toString()), range: range });
    }
    function offerFigure(e) {
      var svg = e.target.closest('svg');
      if (!svg || selecting() || e.target.closest('a')) return;
      var box = null, area = Infinity;
      svg.querySelectorAll('rect').forEach(function (r) {
        var b = r.getBoundingClientRect();
        if (e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom && b.width * b.height < area) { box = b; area = b.width * b.height; }
      });
      var texts = !box ? [] : Array.prototype.filter.call(svg.querySelectorAll('text'), function (t) {
        var b = t.getBoundingClientRect(), x = (b.left + b.right) / 2, y = (b.top + b.bottom) / 2;
        return !t.closest('.badge') && x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
      });
      // 窓のように文字の多い枠では、枠全体でなく押した文字だけを指す
      if (!texts.length || texts.length > 3) { var hit = e.target.closest('text'); texts = hit && !hit.closest('.badge') ? [hit] : []; }
      if (!texts.length) return;
      offer({ el: svg, fig: true, texts: texts, quote: tidy(texts.map(function (t) { return t.textContent; }).join(' ')) });
    }
    function quoteBox(s) {
      var block = s.el.closest('.block'), name = block ? block.dataset.title : '';
      // 同じ言葉が別の場所にもあるので、文字列でなく選んだ場所で見分ける
      var same = notes.filter(function (n) {
        if (!n.spot) return false;
        if (s.fig) return n.spot.fig && n.spot.texts[0] === s.texts[0];
        return n.spot.range && !n.spot.range.compareBoundaryPoints(0, s.range) && !n.spot.range.compareBoundaryPoints(2, s.range);
      })[0];
      if (same) { same.el.focus(); return; }
      var row = document.createElement('div'); row.className = 'comment quoted-comment';
      var head = document.createElement('div'); head.className = 'quote-head';
      var q = document.createElement('q'); q.textContent = s.quote;
      var x = document.createElement('button'); x.type = 'button'; x.className = 'copy'; x.textContent = '取り消す';
      var ta = document.createElement('textarea'); ta.rows = 2; ta.setAttribute('aria-label', '「' + s.quote + '」へのコメント');
      head.appendChild(q); head.appendChild(x); row.appendChild(head); row.appendChild(ta);
      // 開閉する項目の中を選んだときは、閉じても見えるよう項目の外 (返答のボタンがあればその後ろ) に置く
      var at = s.el.closest('details.item') || s.el;
      while (at.parentElement && !at.parentElement.matches('main, .block, .content, .lanes, .lane, .warn, .decision, details.fold')) at = at.parentElement;
      if (at.nextElementSibling && at.nextElementSibling.classList.contains('item-ask')) at = at.nextElementSibling;
      if (block && at.matches('summary, h2, h3')) block.appendChild(row); else at.after(row);
      // 表では同じ言葉のセルが並ぶので、どの行かが分かるよう行の先頭のセルを添える
      var tr = s.el.closest('tbody tr'), lead = tr ? tidy(tr.cells[0].textContent) : '';
      var note = { name: name, quote: s.quote, fig: !!s.fig, spot: s, row: lead !== s.quote ? lead : '', el: ta };
      notes.push(note);
      if (s.range && marks) marks.add(s.range);
      (s.texts || []).forEach(function (t) { t.classList.add('quoted'); });
      ta.addEventListener('input', showReply);
      x.addEventListener('click', function () {
        notes.splice(notes.indexOf(note), 1); row.remove();
        if (s.range && marks) marks.delete(s.range);
        (s.texts || []).forEach(function (t) { t.classList.remove('quoted'); });
        showReply();
      });
      ta.focus();
    }
    here.addEventListener('pointerdown', function (e) { e.preventDefault(); });  // 押しても選択を消さない
    here.addEventListener('click', function () {
      var s = spot; hideHere();
      if (!s) return;
      window.getSelection().removeAllRanges();
      quoteBox(s);
    });
    document.addEventListener('selectionchange', function () { clearTimeout(selTimer); selTimer = setTimeout(offerSelection, 200); });
    document.addEventListener('pointerdown', function (e) { if (e.target !== here) hideHere(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hideHere(); });
    window.addEventListener('scroll', placeHere, true);
    window.addEventListener('resize', placeHere);
    main.addEventListener('click', offerFigure);
    // 文を選ぶためのドラッグの終わりで、畳みを開閉しない
    main.addEventListener('click', function (e) { if (e.detail && selecting() && e.target.closest('summary')) e.preventDefault(); });
    function place(n) {
      if (!n.name && !n.quote) return '全体';
      return (n.name ? '「' + n.name + '」' : '') + (n.name && n.quote ? 'の' : '') + (n.fig ? '図の' : '') + (n.row ? '「' + n.row + '」の行の' : '') + (n.quote ? '「' + n.quote + '」' : '');
    }
    function replyText() {
      var picks = [], said = written();
      document.querySelectorAll('section.decision').forEach(function (sec) {
        var c = sec.querySelector('.choice.picked') || sec.querySelector('.choice.rec');
        if (c) picks.push({ q: c.getAttribute('data-q'), name: c.getAttribute('data-name'), chosen: sec.hasAttribute('data-chosen') });
      });
      if (!said.length && !asks.some(function (a) { return a.say; })) {
        if (picks.length === 1) return '要判断「' + picks[0].q + '」は「' + picks[0].name + '」で進めて';
        return '要判断への返答:\\n' + picks.map(function (p, i) { return (i + 1) + '. 「' + p.q + '」は「' + p.name + '」'; }).join('\\n') + '\\nこの内容で進めて';
      }
      // コメントは質問や反対のこともあるので「進めて」と書かず、選んでいない問いを承認として渡さない
      var out = ['シート「' + document.title + '」への返答'];
      if (picks.length) out.push('要判断:\\n' + picks.map(function (p, i) {
        return (i + 1) + '. 「' + p.q + '」は' + (p.chosen ? '「' + p.name + '」' : '未選択 (推奨は「' + p.name + '」)');
      }).join('\\n'));
      [['指摘', true], ['独断で決めたこと', false]].forEach(function (kind) {
        var all = asks.filter(function (a) { return a.act === kind[1]; });
        var rows = all.filter(function (a) { return a.say; }).map(function (a) { return '- ' + a.say; });
        var left = all.filter(function (a) { return !a.say; }).map(function (a) { return '「' + a.name + '」'; });
        if (left.length) rows.push('- 未選択: ' + left.join(''));
        if (rows.length) out.push(kind[0] + ':\\n' + rows.join('\\n'));
      });
      if (said.length) out.push('コメント:\\n' + said.map(function (n) {
        return '- ' + place(n) + ': ' + n.el.value.trim().replace(/\\r?\\n/g, '\\n  ');
      }).join('\\n'));
      return out.join('\\n\\n');
    }
    document.querySelectorAll('.reply-all-btn').forEach(function (b) {
      b.addEventListener('click', function () { copy(replyText(), b); });
    });
    send.addEventListener('click', function () { copy(replyText(), send); });
    // 段階を追う図: 「前へ」「次へ」か番号で 1 段ずつ明るくし、ほかを薄くする。端まで送ると全体に戻る
    document.querySelectorAll('.step-controls').forEach(function (controls) {
      var figure = controls.closest('.figure, .lead');
      var targets = Array.prototype.slice.call(controls.querySelectorAll('[data-step-target]'));
      var parts = figure.querySelectorAll('[data-step]');
      var at = 0;
      function show(i) {
        at = (i + targets.length) % targets.length;
        var target = targets[at].dataset.stepTarget;
        targets.forEach(function (b, n) { b.setAttribute('aria-pressed', String(n === at)); });
        parts.forEach(function (part) {
          part.classList.toggle('step-quiet', !!target && part.dataset.step.split(' ').indexOf(target) < 0);
        });
      }
      controls.hidden = false;
      targets.forEach(function (b, n) { b.addEventListener('click', function () { show(n); }); });
      controls.querySelectorAll('[data-step-move]').forEach(function (b) {
        b.addEventListener('click', function () { show(at + Number(b.dataset.stepMove)); });
      });
    });
    // 根拠の小窓: 根拠のリンクに触れるか Tab で選ぶと、生成時に抜き出したコードを出す。
    // マウスで押すとこれまでどおりエディタで開く。指で触れたときは小窓を出し、エディタへは小窓の中から開く
    (function () {
      var store = document.getElementById('source-data');
      if (!store) return;
      var data = JSON.parse(store.textContent), current = null, timer = 0, touched = false;
      var peek = document.createElement('div');
      peek.className = 'peek'; peek.id = 'peek'; peek.hidden = true; peek.setAttribute('role', 'tooltip');
      document.body.appendChild(peek);
      function add(parent, tag, cls, text) {
        var el = document.createElement(tag); el.className = cls;
        if (text !== undefined) el.textContent = text;
        parent.appendChild(el);
        return el;
      }
      function hide() {
        clearTimeout(timer);
        if (current) current.removeAttribute('aria-describedby');
        current = null; peek.hidden = true;
      }
      function place() {
        var r = current.getBoundingClientRect(), gap = 6, edge = 8;
        if (!r.width || r.bottom < 0 || r.top > innerHeight) { hide(); return; }
        var below = innerHeight - r.bottom - gap - edge, above = r.top - gap - edge;
        peek.style.maxHeight = '';
        var down = peek.offsetHeight <= below || below >= above;
        peek.style.maxHeight = Math.max(80, Math.min(360, down ? below : above)) + 'px';
        peek.style.left = Math.max(edge, Math.min(r.left, document.documentElement.clientWidth - peek.offsetWidth - edge)) + 'px';
        peek.style.top = (down ? r.bottom + gap : r.top - gap - peek.offsetHeight) + 'px';
      }
      function show(link) {
        clearTimeout(timer);
        if (link === current) return;
        hide();
        var src = data[link.dataset.src];
        current = link;
        peek.textContent = '';
        var head = add(peek, 'div', 'peek-head');
        add(head, 'b', '', src.path);
        add(head, 'span', '', src.first === src.last ? src.first + ' 行目' : src.first + '–' + src.last + ' 行目');
        var open = add(head, 'a', '', 'エディタで開く'); open.href = link.getAttribute('href'); open.tabIndex = -1;
        var code = add(peek, 'div', 'peek-code');
        src.lines.forEach(function (line, i) {
          var n = src.start + i, row = add(code, 'div', n >= src.first && n <= src.last ? 'hit' : '');
          add(row, 'span', 'n', String(n)); add(row, 'span', 't', line || ' ');
        });
        peek.hidden = false; peek.scrollTop = 0;
        link.setAttribute('aria-describedby', 'peek');
        place();
      }
      function later(fn, ms) { clearTimeout(timer); timer = setTimeout(fn, ms); }
      document.querySelectorAll('a.src[data-src]').forEach(function (link) {
        if (!data[link.dataset.src]) return;
        link.removeAttribute('title');
        link.addEventListener('pointerenter', function (e) { if (e.pointerType !== 'touch') later(function () { show(link); }, 120); });
        link.addEventListener('pointerleave', function (e) { if (e.pointerType !== 'touch') later(hide, 220); });
        link.addEventListener('pointerdown', function (e) { touched = e.pointerType === 'touch'; });
        link.addEventListener('pointercancel', function () { touched = false; });
        link.addEventListener('focus', function () { if (!touched) show(link); });
        link.addEventListener('blur', function () { later(hide, 220); });
        link.addEventListener('click', function (e) { if (touched) { e.preventDefault(); touched = false; show(link); } });
      });
      peek.addEventListener('pointerenter', function () { clearTimeout(timer); });
      peek.addEventListener('pointerleave', function (e) { if (e.pointerType !== 'touch') later(hide, 220); });
      document.addEventListener('pointerdown', function (e) { if (current && !peek.contains(e.target) && !current.contains(e.target)) hide(); });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
      window.addEventListener('scroll', function (e) { if (current && e.target !== peek) place(); }, true);
      window.addEventListener('resize', function () { if (current) place(); });
      window.addEventListener('beforeprint', hide);
    })();
    // 印刷・PDF では畳みをすべて開き、印刷が済んだら元に戻す。印刷前の通知が続いても、最初の状態だけを覚える
    var closed = null;
    window.addEventListener('beforeprint', function () {
      if (closed) return;
      closed = Array.prototype.filter.call(document.querySelectorAll('details'), function (d) { return !d.open; });
      closed.forEach(function (d) { d.open = true; });
    });
    window.addEventListener('afterprint', function () {
      (closed || []).forEach(function (d) { d.open = false; });
      closed = null;
    });
  })();
</script>"""


def slug(name):
    return re.sub(r'[^A-Za-z0-9-]+', '-', name or 'report').strip('-') or 'report'


def sheet_id(concl, name=None, kept=None):
    """同じレポートの版を見分ける名前。前回との差分と、保存先の一覧で版をまとめるのに使う。

    --name を最優先にする。保存先の連番は作り直すたびに変わるので、--name が無いときだけ使う。
    """
    if name:
        return slug(name)
    if kept:
        return kept
    return hashlib.sha1(concl.encode('utf-8')).hexdigest()[:10]


def report_data(ctx, layout, kind, sid):
    """ページに埋める機械向けの要約。保存先の一覧 (write_index) と、同じ --name の次回の差分 (load_previous) が読む。"""
    data = {'id': sid, 'state': ctx.get('state', ''), 'concl': ctx.get('concl', ''), 'kind': kind, 'layout': layout,
            'created': datetime.datetime.now().isoformat(timespec='minutes'), 'decisions': ctx.get('decisions', 0),
            'items': ctx.get('items', [])}
    # 「<」をすべて \\u003c にする。本文の </script> や <!-- で script 要素が途中で閉じたり続いたりしないように
    text = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    return f'<script type="application/json" id="report-data">{text}</script>\n'


def jump_bar(ctx, layout):
    """詳細の形で、要判断と優先の項目の数を上に留めて出し、押すと最初のものへ飛べるようにする。

    行き先が 1 つだけなら出さない (タイトルの「要判断 1 件」の繰り返しになる)。
    """
    if layout != 'detail' or ctx.get('decisions', 0) + sum(it['label'] == '優先' for it in ctx.get('items', [])) < 2:
        return ''
    links = []
    if ctx.get('decisions'):
        links.append(f'<a href="#{ctx.get("first_dec", "")}">要判断 {ctx["decisions"]}</a>')
    prio = [i for i, it in enumerate(ctx.get('items', []), 1) if it['label'] == '優先']
    if prio:
        links.append(f'<a href="#item-{prio[0]}">優先 {len(prio)}</a>')
    return f'<nav class="jump">{" ".join(links)}</nav>\n' if links else ''


def wrap(body, concl, toc, layout, meta, ctx=None, kind='investigation', sid=None):
    ctx = ctx or {}
    # 目次は出さない。節の行き来は上に留めた要判断・優先の帯 (jump_bar) で足りる
    # 生成時刻と版は読み手が最初に見るものではないので、本文の後ろに置く
    parts = [jump_bar(ctx, layout) + body, f'<div class="meta foot">{html.escape(meta)}</div>']
    page = TEMPLATE.read_text(encoding='utf-8')
    tab = concl if len(concl) <= 40 else concl[:39] + '…'
    return (page.replace('{{LAYOUT}}', ' detail' if layout == 'detail' else '')
                .replace('{{TAB_TITLE}}', html.escape(tab))
                .replace('{{BODY}}', '\n'.join(parts))
                .replace('{{SCRIPTS}}', report_data(ctx, layout, kind, sid or sheet_id(concl)) + source_data(body)
                         + (MERMAID if 'class="mermaid"' in body else '') + SHEET_JS))


def build(src: str, meta: str, layout=None, prev=None, kind=None):
    """本文から HTML を作る。layout を省くと choose_layout() で決める。"""
    ctx = {}
    body, concl, toc, words = render_body(src, prev, ctx)
    return wrap(body, concl, toc, layout or choose_layout(body), meta, ctx, kind or infer_kind(words))


def repo_name():
    return repo_root().name


def git_head():
    """'ブランチ@短い SHA'。Git の外や detached では取れる分だけ返す。"""
    def run(*args):
        try:
            r = subprocess.run(['git', *args], capture_output=True, text=True, timeout=5)
            return r.stdout.strip() if r.returncode == 0 else ''
        except (OSError, subprocess.SubprocessError):
            return ''
    branch, sha = run('rev-parse', '--abbrev-ref', 'HEAD'), run('rev-parse', '--short', 'HEAD')
    return f'{branch}@{sha}' if branch and sha else sha


def default_meta(layout, kind, doc_id=None):
    """タイトル上の小さな行。いつ・どのリポジトリのどの版を見て書いたかを後から分かるようにする。"""
    when = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    head = (KINDS[kind][0], doc_id) if layout == 'detail' or doc_id else ()
    return ' · '.join(p for p in ('REPORT', *head, when, repo_name(), git_head()) if p)


# ---- 前回のシートと保存先の一覧 ---------------------------------------------------

DATA_RE = re.compile(r'<script type="application/json" id="report-data">(.*?)</script>', re.DOTALL)


def read_data(path: Path):
    """保存したページの report-data を読む。無い (古いページ)・壊れている・形が違うときは None。

    返す辞書は、文字列の欄 (id・state・concl・kind・created) と、key が文字列の項目だけを持つ。
    """
    try:
        m = DATA_RE.search(path.read_text(encoding='utf-8'))
        raw = json.loads(m.group(1).replace('<\\/', '</')) if m else None
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    data = {k: raw[k] for k in ('id', 'state', 'concl', 'kind', 'created', 'layout') if isinstance(raw.get(k), str)}
    items = raw.get('items') if isinstance(raw.get('items'), list) else []
    data['items'] = [{k: it[k] for k in ('key', 'label', 'name', 'act') if isinstance(it.get(k), str)}
                     for it in items if isinstance(it, dict) and isinstance(it.get('key'), str)]
    return data


def load_previous(out=None, name=None, base=None):
    """同じ出力先 (--out) か同じ --name で前に作ったシートの項目の鍵。前回が無ければ None (差分の札を出さない)。

    --name のときは scratch の写しと保存先 (base) の同じ id の版を合わせ、書いた時刻が最も新しいものを前回とする。
    Orca の外の --save や詳細は scratch に写しを置かないので、保存先も探す。
    """
    cands = []
    if out and Path(out).is_file():
        cands = [Path(out)]
    elif name:
        scratch = Path(os.environ.get('ORCA_CHAT_SCRATCH_DIR') or Path(tempfile.gettempdir()) / 'report-sheets')
        s = slug(name)
        if scratch.is_dir():
            cands = [p for p in scratch.glob(f'{s}-*.html') if re.fullmatch(re.escape(s) + r'-[0-9a-f]{4}\.html', p.name)]
        if base and Path(base).is_dir():
            cands += [p for p in Path(base).rglob('*.html')
                      if p.name != 'index.html' and (read_data(p) or {}).get('id') == s]
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for p in cands:
        data = read_data(p)
        if data is not None:
            return [it['key'] for it in data['items']]
    return None


INDEX_JS = """<script>
  // 絞り込み: 種別・状態・語
  (function () {
    var q = document.getElementById('f-text'), k = document.getElementById('f-kind'), s = document.getElementById('f-state');
    function apply() {
      var text = q.value.trim().toLowerCase();
      document.querySelectorAll('tr[data-kind]').forEach(function (tr) {
        var ok = (!k.value || tr.getAttribute('data-kind') === k.value) && (!s.value || tr.getAttribute('data-state') === s.value)
          && (!text || tr.textContent.toLowerCase().indexOf(text) >= 0);
        tr.style.display = ok ? '' : 'none';
      });
    }
    [q, k, s].forEach(function (el) { el.addEventListener('input', apply); });
  })();
</script>"""


def write_index(base: Path):
    """保存先の直下に index.html を作り直す。残したレポートの一覧と、要対応・未完了のレポートに残る優先の項目を載せる。

    同じ id の版が複数あれば、優先の項目は最新の版からだけ集める (古い版は一覧の表には残す)。
    """
    rows, open_items, latest = [], [], set()
    pages = []
    for p in base.rglob('*.html'):
        if p.name == 'index.html':
            continue
        data = read_data(p)
        if data is None:  # report-data の無い古いページはタイトルだけ拾う
            m = re.search(r'<title>(.*?)</title>', p.read_text(encoding='utf-8', errors='replace'), re.DOTALL)
            data = {'concl': html.unescape(m.group(1)) if m else p.stem, 'kind': p.parent.name if p.parent != base else '',
                    'items': []}
        data.setdefault('created', datetime.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec='minutes'))
        pages.append((p, data))
    for p, data in sorted(pages, key=lambda x: x[1]['created'], reverse=True):
        href = html.escape(urllib.parse.quote(p.relative_to(base).as_posix()))
        state = re.sub(r'\s*\d+\s*件$', '', data.get('state', ''))
        kind = data.get('kind', '')
        concl = html.escape(data.get('concl', p.stem))
        rows.append(f'<tr data-kind="{html.escape(kind)}" data-state="{html.escape(state)}">'
                    f'<td>{html.escape(data["created"].replace("T", " "))}</td><td>{html.escape(KINDS.get(kind, (kind,))[0])}</td>'
                    f'<td>{html.escape(data.get("state", ""))}</td><td><a href="{href}">{concl}</a></td></tr>')
        sid = data.get('id')
        if sid and sid in latest:
            continue
        if sid:
            latest.add(sid)
        if state in ('要対応', '未完了'):
            for it in data['items']:
                if it.get('label') == '優先':
                    open_items.append(f'<tr><th scope="row">{html.escape(it.get("name", ""))}</th>'
                                      f'<td>{html.escape(it.get("act", ""))}</td><td><a href="{href}">{concl}</a></td></tr>')
    kinds = ''.join(f'<option value="{k}">{v[0]}</option>' for k, v in KINDS.items())
    states = ''.join(f'<option>{s}</option>' for s in STATES)
    body = [f'<div class="meta">REPORTS · {html.escape(str(base))}</div>',
            f'<h1>保存したレポート {len(rows)} 件</h1>']
    if open_items:
        body.append('<h2>要対応・未完了のレポートに残る優先の項目</h2><table class="items"><thead><tr>'
                    '<th>項目</th><th>対応案</th><th>レポート</th></tr></thead><tbody>' + ''.join(open_items) + '</tbody></table>')
    body.append('<h2>一覧</h2><div class="filters"><input id="f-text" type="search" placeholder="語で絞る">'
                f'<select id="f-kind"><option value="">すべての種別</option>{kinds}</select>'
                f'<select id="f-state"><option value="">すべての状態</option>{states}</select></div>'
                '<table class="index"><thead><tr><th>作成</th><th>種別</th><th>状態</th><th>結論</th></tr></thead><tbody>'
                + ''.join(rows) + '</tbody></table>')
    page = (TEMPLATE.read_text(encoding='utf-8').replace('{{LAYOUT}}', ' index').replace('{{TAB_TITLE}}', '保存したレポート')
            .replace('{{BODY}}', '\n'.join(body)).replace('{{SCRIPTS}}', INDEX_JS))
    out = base / 'index.html'
    out.write_text(page, encoding='utf-8')
    return out


def say(msg):
    try:
        print(msg)
    except UnicodeEncodeError:  # Windows の cp932 コンソール対策
        sys.stdout.buffer.write(msg.encode('utf-8', 'replace') + b'\n')


def main():
    ap = argparse.ArgumentParser(description='Markdown から報告シートを作る。形・種別・保存先は本文から決める')
    ap.add_argument('source', help='本文の Markdown。- なら標準入力')
    ap.add_argument('--name', help='scratch に置くファイル名の頭 (英数字とハイフン)')
    ap.add_argument('--out', help='保存先を決め打ちする (このときは他の場所へ書かない)')
    ap.add_argument('--meta', help='タイトル上の小さな行 (省略時は REPORT · 種別 · 番号 · 日付 · リポジトリ名)')
    ap.add_argument('--kind', choices=list(KINDS), help='レポートの種別を上書きする (省略時はタイトルと見出しから決める)')
    ap.add_argument('--save', action='store_true', help='ユーザーが保存を頼んだとき。シートでも output-config.toml の保存先へ残す')
    ap.add_argument('--no-render', action='store_true', help='ヘッドレスのブラウザでの描画検査 (scripts/render-check.py) を省く')
    a = ap.parse_args()
    try:
        src = sys.stdin.buffer.read().decode('utf-8-sig') if a.source == '-' else Path(a.source).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeDecodeError) as e:
        say(f'new-sheet: 本文を読めない — {e}')
        sys.exit(2)
    retry = ''
    if a.source == '-':  # 直すときに全文を渡し直さずに済むよう、本文を残す
        kept_src = Path(tempfile.gettempdir()) / 'report-sheets' / 'src' / (scratch_path(a.name).stem + '.md')
        kept_src.parent.mkdir(parents=True, exist_ok=True)
        kept_src.write_bytes(src.encode('utf-8'))   # 改行を変換させない (CRLF が二重になる)
        retry = f'  本文 {kept_src}  (全文を書き直さず、該当行だけ Edit し、- の代わりにこのパスを渡す)'
    base = Path(os.path.expanduser(read_config()['base_dir']))
    prev = load_previous(a.out, a.name, base)
    ctx = {}
    try:
        body, concl, toc, words = render_body(src, prev, ctx)
    except InputError as e:
        say(f'new-sheet: 書式の誤り — {e}\n  書式は references/sheet-input.md' + (f'\n{retry}' if retry else ''))
        sys.exit(2)
    layout, kind = choose_layout(body), (a.kind or infer_kind(words))
    paths = plan_paths(layout, kind, a.out, a.name, a.save)
    kept = paths[0] if (layout == 'detail' or a.save) and not a.out else None
    sid = sheet_id(concl, a.name, kept.relative_to(base).with_suffix('').as_posix() if kept else None)
    meta = a.meta or default_meta(layout, kind, kept.stem if kept else None)
    page = wrap(body, concl, toc, layout, meta, ctx, kind, sid)
    # 書く前に検査する。NG のシートは保存先にも一覧にも残さない (scratch と --out には直す材料として書く)
    errors, warns, _, _ = CHECK.check_sheet(page)
    errors = errors + missing_gists(ctx)
    warns = warns + broken_sources(src)
    figure_errors, figure_warns = check_figures(src)
    errors, warns = errors + figure_errors, warns + figure_warns
    if errors and kept:
        paths = paths[1:] or [scratch_path(a.name)]
        kept = None
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(page, encoding='utf-8')
    index = write_index(base) if kept else None
    # 描画検査: 図の文字のはみ出しとスマホ幅の横はみ出し。NG のときは直すのが先なので測らない
    render_warns, shots, skipped = [], [], None
    if not errors and not a.no_render:
        try:
            render_warns, shots, skipped = load_module('sheet_render_check', RENDER_CHECK).check(
                paths[0], need_shots=False)
        except OSError as exc:
            skipped = f'ブラウザの起動・描画・後片付けでエラーが発生した ({exc})'
        warns = warns + render_warns

    shape = f'形: {"詳細" if layout == "detail" else "シート"}' + (f' / 種別: {kind}' if kept else '')
    if errors and (layout == 'detail' or a.save) and not a.out:
        shape += ' / NG のため保存先と一覧には書いていない'
    if prev is not None:
        shape += f' / 前回との差分: 新 {sum(1 for it in ctx.get("items", []) if it["key"] not in prev)} 件'
    out = [f'new-sheet: {paths[0]}', f'  {shape}', f'  url  {paths[0].as_uri()}']
    out += [f'  写し {p}' for p in paths[1:]]
    if index:
        out.append(f'  一覧 {index}')
    orca = os.environ.get('ORCA_CHAT_SCRATCH_DIR')
    shown = next((p for p in paths if orca and p.parent == Path(orca).resolve()), None)
    if shown:
        title = html.unescape(page.split('<title>')[1].split('</title>')[0]).replace('"', '')
        out.append(f'  会話に貼る行: ::orca-visual{{file="{shown.name}" title="{title}"}}')
    out += [f'  NG  {e}' for e in errors] + [f'  ??  {w}' for w in warns]
    if retry and (errors or warns):
        out.append(retry)
    if render_warns:
        out += [f'  画面 {p}  (Read で見て確かめる)' for p in shots]
    if skipped and not a.no_render:
        out.append(f'  描画検査を省いた: {skipped} — 見た目は未検証')
    if not errors and not warns and not skipped:
        out.append('  OK  不備なし')
    say('\n'.join(out))
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
