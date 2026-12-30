# `svg` — 自由に描く図

位置・大きさ・形に意味を持たせたいときに使う。制約 (幅 640 以内、色は CSS 変数) は `../sheet-input.md` の「図」にある。

描く前に、形で見せることを 1 つ決める。

| 伝えること | 形にするもの |
|---|---|
| どこで起きたか、何が消えたか | 起きた場所。消えたものは、あった場所に点線の枠で残す |
| どれだけの割合か | 長さか太さ。数値と同じ縮尺で描く |
| 何を通り、何を通らないか | 関門と、その横を抜ける帯 |

作例: 編集の約半分が検査を通らないことを、帯の太さ (1 回 = 1px) と関門で見せる。

~~~text
```svg
<svg viewBox="0 0 640 224"><text x="20" y="22" text-anchor="start" class="sub">編集 153 回 (帯の太さが回数)</text>
<rect x="20" y="34" width="390" height="79" style="fill:var(--ag-green-bg);stroke:none"/>
<rect x="20" y="136" width="390" height="74" style="fill:var(--ag-red-bg);stroke:none"/>
<text x="34" y="70" text-anchor="start" class="big">Write・Edit</text>
<text x="34" y="92" text-anchor="start">79 回</text>
<text x="34" y="170" text-anchor="start" class="big">シェル</text>
<text x="34" y="192" text-anchor="start">74 回</text>
<rect x="262" y="26" width="22" height="95" rx="4" style="fill:var(--ag-green);stroke:none"/>
<text x="252" y="78" text-anchor="end">構文検査</text>
<line x1="273" y1="128" x2="273" y2="216" style="stroke:var(--ag-red);stroke-dasharray:4 5;stroke-width:2"/>
<g class="key"><text x="262" y="178" text-anchor="end">検査なしで素通り</text></g>
<polygon points="410,24 410,123 440,73.5" style="fill:var(--ag-green-bg)"/>
<polygon points="410,126 410,220 440,173" style="fill:var(--ag-red-bg)"/>
<text x="456" y="78" text-anchor="start">誤りをその場で直す</text>
<g class="key"><text x="456" y="170" text-anchor="start">誤りが残っても</text>
<text x="456" y="190" text-anchor="start">気づかない</text></g>
</svg>
```
~~~

座標の計算が多い図は、短いスクリプトで SVG を書き出して貼ると、ずれにくい。
