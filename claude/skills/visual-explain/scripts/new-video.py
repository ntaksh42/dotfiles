#!/usr/bin/env python3
"""場面を書いた Markdown から、字幕付きの解説動画を作る。

既定では、ブラウザで再生する HTML と、全場面のコマを並べた PNG (目視用) だけを書き出す。
Orca の会話は <video> を読み込めないので、会話にはこの HTML を貼る。
--mp4 を付けると HyperFrames (npx) で mp4 も描画する。Node.js 22 以降と ffmpeg が要り、1〜数分かかる。
入力の書式は references/video.md。
"""
import argparse
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HYPERFRAMES = 'hyperframes@0.10.46'
MAX_SCENES = 12
MAX_BOXES = 5
MAX_ACTORS = 4
MAX_MESSAGES = 5
MAX_LABEL = 14
MAX_SECONDS = 30
SEQ_W = 1680          # やり取りの図の幅 (画面 1920px から左右の余白を引いた幅)
SEQ_TOP, SEQ_ROW = 144, 90
MESSAGE = re.compile(r'^(.+?)\s*(->|→|-x)\s*(.+?)\s*\|\s*(.+)$')


def figure(scene):
    """場面の図の行を、流れ (boxes) か、やり取り (actors と messages) として読む。"""
    lines, head = scene.pop('lines'), scene['head']
    scene.update(boxes=[], actors=[], messages=[])
    if not lines:
        return
    if not any('|' in line for line in lines):
        if len(lines) > 1:
            raise ValueError(f'場面「{head}」の流れの図は 1 行にする。やり取りなら 1 行目に「主体 | 主体」を書く')
        scene['boxes'] = [b.strip() for b in re.split(r'->|→', lines[0])]
        if len(scene['boxes']) > MAX_BOXES:
            raise ValueError(f'場面「{head}」の箱が {len(scene["boxes"])} 個ある。{MAX_BOXES} 個までにする')
        return
    actors = [a.strip() for a in lines[0].split('|')]
    if MESSAGE.match(lines[0]) or not 2 <= len(actors) <= MAX_ACTORS or not all(actors):
        raise ValueError(f'場面「{head}」のやり取りは、1 行目に主体を「画面 | API | DB」のように 2〜{MAX_ACTORS} 個並べる')
    if not 1 <= len(lines) - 1 <= MAX_MESSAGES:
        raise ValueError(f'場面「{head}」のやり取りは 1〜{MAX_MESSAGES} 行にする: {len(lines) - 1} 行ある')
    for line in lines[1:]:
        m = MESSAGE.match(line)
        if not m:
            raise ValueError(f'場面「{head}」のやり取りは「送り手 -> 受け手 | 言葉」と書く (届かないなら -x): {line}')
        src, arrow, dst, label = m.groups()
        if '|' in label:
            raise ValueError(f'場面「{head}」のやり取りに注釈は書けない。説明は字幕 (> ) に書く: {line}')
        for name in (src, dst):
            if name not in actors:
                raise ValueError(f'場面「{head}」の「{name}」が 1 行目の主体に無い: {line}')
        if src == dst:
            raise ValueError(f'場面「{head}」の送り手と受け手が同じ: {line}')
        key = label.startswith('!')
        label = label.lstrip('!').strip()
        if len(label) > MAX_LABEL:
            raise ValueError(f'場面「{head}」のやり取りの言葉が {len(label)} 字ある。{MAX_LABEL} 字までにする: {label}')
        scene['messages'].append({'src': actors.index(src), 'dst': actors.index(dst),
                                  'lost': arrow == '-x', 'key': key, 'label': label})
    scene['actors'] = actors


def parse(text: str):
    title, scenes = '', []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('# ') and not title:
            title = line[2:].strip()
        elif line.startswith('## '):
            scenes.append({'head': line[3:].strip(), 'lines': [], 'caption': ''})
        elif not scenes:
            raise ValueError(f'最初の ## より前に書けるのはタイトル (# ) だけ: {line}')
        elif line.startswith('> '):
            scenes[-1]['caption'] += line[2:].strip()
        else:
            scenes[-1]['lines'].append(line)
    for s in scenes:
        figure(s)
    if not title:
        raise ValueError('1 行目に「# タイトル」が要る')
    if not 1 <= len(scenes) <= MAX_SCENES:
        raise ValueError(f'場面 (## ) は 1〜{MAX_SCENES} 個にする: {len(scenes)} 個ある')
    for s in scenes:
        if not s['caption']:
            raise ValueError(f'場面「{s["head"]}」に字幕 (> ) が無い')
        if len(s['caption']) > 80:
            raise ValueError(f'場面「{s["head"]}」の字幕が {len(s["caption"])} 字ある。80 字までにして場面を分ける')
        # 日本語の字幕を読み終える時間 (約 7 字/秒) に、箱が出る時間か、やり取りが届く時間を足す
        s['dur'] = round(1.8 + len(s['caption']) / 7 + 0.4 * len(s['boxes']) + 0.8 * len(s['messages']), 1)
    total = sum(s['dur'] for s in scenes)
    if total > MAX_SECONDS:
        raise ValueError(f'動画が {total:.1f} 秒になる。{MAX_SECONDS} 秒までに収まるよう、場面を減らすか字幕を短くする')
    return title, scenes


def sequence(i, s, t, e):
    """やり取りの図。主体の箱と縦の線を置き、依頼の玉が送り手から受け手へ飛ぶ。届かない依頼は途中で ✕ になる。"""
    n = len(s['actors'])
    xs = [SEQ_W * (k + .5) / n for k in range(n)]
    height = SEQ_TOP + SEQ_ROW * (len(s['messages']) - 1) + 40
    parts, anim = [], [f'tl.fromTo("#s{i} .actor, #s{i} .life",{{opacity:0}},{{opacity:1,duration:.3,stagger:.08}},{t + .5:.2f});']
    for k, (x, name) in enumerate(zip(xs, s['actors'])):
        parts.append(f'<div class="actor" style="left:{x - 140:.0f}px">{e(name)}</div>'
                     f'<i class="life" style="left:{x - 1.5:.0f}px;height:{height - 84}px"></i>')
    for j, m in enumerate(s['messages']):
        a, b = xs[m['src']], xs[m['dst']]
        width, right = abs(b - a), b > a
        reach = width * (.55 if m['lost'] else 1)
        side = 'left' if right else 'right'
        cls = 'msg' + (' key' if m['key'] else '') + (' lost' if m['lost'] else '') + (' to-right' if right else ' to-left')
        mark = f'<b class="mark" style="{side}:{reach - 22:.0f}px">✕</b>' if m['lost'] else ''
        parts.append(f'<div id="s{i}m{j}" class="{cls}" style="left:{min(a, b):.0f}px;top:{SEQ_TOP + SEQ_ROW * j}px;width:{width:.0f}px">'
                     f'<i class="line" style="{side}:0"></i><span class="label" style="{side}:0;width:{reach:.0f}px">{e(m["label"])}</span>'
                     f'<i class="packet" style="{side}:-14px"></i>{mark}</div>')
        t0, q = t + .9 + .8 * j, f'#s{i}m{j}'
        move = reach if right else -reach
        anim += [f'tl.fromTo("{q} .packet",{{opacity:0}},{{opacity:1,duration:.08}},{t0:.2f});',
                 f'tl.fromTo("{q} .packet",{{x:0}},{{x:{move:.0f},duration:.5,ease:"power1.inOut"}},{t0:.2f});',
                 f'tl.fromTo("{q} .line",{{width:0}},{{width:{reach:.0f},duration:.5,ease:"power1.inOut"}},{t0:.2f});',
                 f'tl.to("{q} .packet",{{opacity:0,duration:.15}},{t0 + .55:.2f});',
                 f'tl.fromTo("{q} .label",{{opacity:0}},{{opacity:1,duration:.25}},{t0 + .4:.2f});']
        if m['lost']:
            anim.append(f'tl.fromTo("{q} .mark",{{opacity:0,scale:.3}},{{opacity:1,scale:1,duration:.25}},{t0 + .5:.2f});')
    return f'<div class="seq" style="height:{height}px">{"".join(parts)}</div>', anim


GSAP_CDN = '<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>'

# HTML 再生ページ用の軽量タイムライン (CDN 不要でオフラインでも動く)。HyperFrames (--mp4) は実物の GSAP を使う
LOCAL_TIMELINE_JS = '''<script>
window.gsap = {
  timeline: function () {
    var tweens = [], lastTo = new Map();
    var EASES = {
      'none': function (p) { return p; },
      'power1.out': function (p) { return 1 - (1 - p) * (1 - p); },
      'power1.inOut': function (p) { return p < .5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2; }
    };
    function parseSel(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }
    function add(sel, fromVars, toVars, start) {
      var els = parseSel(sel), dur = Number(toVars.duration || 0), stagger = Number(toVars.stagger || 0);
      var ease = toVars.ease || 'power1.out';  // GSAP の既定と同じ
      if (!EASES[ease]) throw new Error('未対応の ease: ' + ease);
      els.forEach(function (el, idx) {
        var props = {};
        Object.keys(toVars).forEach(function (k) {
          if (k === 'duration' || k === 'stagger' || k === 'ease') return;
          var key = k, to = Number(toVars[k]);
          var prev = lastTo.get(el);
          var from = fromVars && k in fromVars ? Number(fromVars[k])
            : (prev && k in prev ? prev[k] : (k === 'opacity' || k === 'scale' ? 1 : 0));
          props[key] = [from, to];
          if (!prev) { prev = {}; lastTo.set(el, prev); }
          prev[key] = to;
        });
        tweens.push({ el: el, props: props, start: start + stagger * idx, dur: dur, ease: ease });
      });
    }
    return {
      fromTo: function (sel, f, t, at) { add(sel, f, t, Number(at || 0)); return this; },
      to: function (sel, t, at) { add(sel, null, t, Number(at || 0)); return this; },
      seek: function (time) {
        var state = new Map();
        tweens.forEach(function (tw) {
          var s = state.get(tw.el);
          if (!s) { s = {}; state.set(tw.el, s); }
          Object.keys(tw.props).forEach(function (k) {
            var pair = tw.props[k];
            if (time < tw.start) {
              if (!(k in s)) s[k] = pair[0];
            } else {
              var p = tw.dur > 0 ? Math.min(1, (time - tw.start) / tw.dur) : 1;
              var ep = EASES[tw.ease](p);
              s[k] = pair[0] + (pair[1] - pair[0]) * ep;
            }
          });
        });
        state.forEach(function (s, el) {
          if ('opacity' in s) el.style.opacity = String(s.opacity);
          if ('width' in s) el.style.width = s.width + 'px';
          if ('x' in s || 'y' in s || 'scale' in s) {
            var parts = [];
            if ('x' in s || 'y' in s) parts.push('translate3d(' + (s.x || 0) + 'px,' + (s.y || 0) + 'px,0)');
            if ('scale' in s) parts.push('scale(' + s.scale + ')');
            el.style.transform = parts.join(' ');
          }
        });
      }
    };
  }
};
</script>'''


def composition(title: str, scenes) -> str:
    e = html.escape
    parts, anim, t = [], [], 0.0
    for i, s in enumerate(scenes):
        boxes, seq_anim = [], []
        if s['actors']:
            markup, seq_anim = sequence(i, s, t, e)
            boxes.append(markup)
        for n, b in enumerate(s['boxes']):
            if n:
                boxes.append('<i class="arrow">→</i>')
            key = b.startswith('!')
            boxes.append(f'<div class="box{" key" if key else ""}">{e(b.lstrip("!"))}</div>')
        parts.append(
            f'<section id="s{i}" class="clip scene" data-start="{t:.1f}" data-duration="{s["dur"]}" data-track-index="0">'
            f'<p class="meta">{e(title)}<span>{i + 1} / {len(scenes)}</span></p>'
            f'<h1>{e(s["head"])}</h1><div class="flow">{"".join(boxes)}</div>'
            f'<p class="caption">{e(s["caption"])}</p></section>')
        anim.append(f'tl.fromTo("#s{i} h1",{{opacity:0,y:30}},{{opacity:1,y:0,duration:.5}},{t:.2f});')
        if s['boxes']:
            anim.append(f'tl.fromTo("#s{i} .flow > *",{{opacity:0,y:24}},{{opacity:1,y:0,duration:.35,stagger:.2}},{t + .5:.2f});')
        anim += seq_anim
        anim.append(f'tl.fromTo("#s{i} .caption",{{opacity:0}},{{opacity:1,duration:.4}},{t + .4:.2f});')
        t = round(t + s['dur'], 1)
    return '''<!doctype html>
<html lang="ja"><head><meta charset="UTF-8">
<meta name="viewport" content="width=1920, height=1080">
%s
<style>
:root{--v-bg:#f7f5f0;--v-ink:#23211d;--v-muted:#77716a;--v-card:#fff;--v-line:#c9c2b6;--v-arrow:#a39b8e;--v-key:#c2410c;--v-key-ink:#9a3412;--v-key-bg:#fff7ed;--v-cap-bg:#23211d;--v-cap-ink:#fff;--v-cap-line:transparent}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1920px;height:1080px;overflow:hidden;background:var(--v-bg)}
#root{position:relative;width:100%%;height:100%%;color:var(--v-ink);font-family:"IBM Plex Sans JP","Segoe UI","Hiragino Kaku Gothic ProN","Yu Gothic UI","Meiryo",sans-serif}
.scene{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;padding:64px 120px 70px;background:var(--v-bg)}
.meta{align-self:stretch;display:flex;justify-content:space-between;font-size:30px;color:var(--v-muted)}
h1{margin-top:60px;font-size:76px;line-height:1.3;text-align:center}
.flow{flex:1;display:flex;align-items:center;justify-content:center;gap:28px;width:100%%}
.box{flex:0 1 340px;min-width:0;padding:38px 26px;border:4px solid var(--v-line);border-radius:22px;background:var(--v-card);font-size:42px;line-height:1.45;text-align:center;overflow-wrap:anywhere}
.box.key{border-color:var(--v-key);color:var(--v-key-ink);background:var(--v-key-bg);font-weight:700}
.arrow{font-style:normal;font-size:54px;color:var(--v-arrow)}
.seq{position:relative;flex:none;width:%dpx}
.actor{position:absolute;top:0;width:280px;padding:14px 0;border:4px solid var(--v-line);border-radius:18px;background:var(--v-card);font-size:38px;text-align:center}
.life{position:absolute;top:84px;border-left:3px dashed var(--v-line)}
.msg{position:absolute;height:4px;color:var(--v-muted)}
.msg.key{color:var(--v-key)}
.msg .line{position:absolute;top:0;height:4px;background:currentColor}
.msg.to-right:not(.lost) .line::after,.msg.to-left:not(.lost) .line::after{content:"";position:absolute;top:-10px;border-top:12px solid transparent;border-bottom:12px solid transparent}
.msg.to-right .line::after{right:-4px;border-left:22px solid currentColor}
.msg.to-left .line::after{left:-4px;border-right:22px solid currentColor}
.msg .label{position:absolute;bottom:14px;font-size:34px;line-height:1.3;text-align:center;white-space:nowrap;color:var(--v-ink)}
.msg.key .label{color:var(--v-key-ink);font-weight:700}
.msg .packet{position:absolute;top:-12px;width:28px;height:28px;border-radius:50%%;background:currentColor;opacity:0}
.msg .mark{position:absolute;top:-32px;width:44px;font-size:52px;line-height:1;text-align:center;color:var(--v-key)}
.caption{max-width:1500px;padding:24px 42px;border-radius:18px;background:var(--v-cap-bg);color:var(--v-cap-ink);border:2px solid var(--v-cap-line);font-size:44px;line-height:1.55;text-align:center}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="%s" data-width="1920" data-height="1080">
%s
</div>
<script>
window.__timelines = window.__timelines || {};
const tl = gsap.timeline({ paused: true });
%s
window.__timelines["main"] = tl;
tl.seek(0);
</script></body></html>''' % (GSAP_CDN, SEQ_W, t, '\n'.join(parts), '\n'.join(anim))


PLAYER_CSS = '''<style>
:root{
  color-scheme:light dark;
  --v-bg:var(--muted,light-dark(#f7f5f0,#1c1f24));
  --v-ink:var(--foreground,light-dark(#23211d,#e6e8eb));
  --v-muted:var(--muted-foreground,light-dark(#77716a,#9aa4ae));
  --v-card:var(--card,light-dark(#ffffff,#252a31));
  --v-line:var(--border,light-dark(#c9c2b6,#3a414b));
  --v-arrow:var(--muted-foreground,light-dark(#a39b8e,#7a8490));
  --v-key:light-dark(#c2410c,#fb923c);
  --v-key-ink:light-dark(#9a3412,#fdba74);
  --v-key-bg:light-dark(#fff7ed,rgba(251,146,60,.16));
  --v-cap-bg:light-dark(#23211d,#0f1216);
  --v-cap-ink:light-dark(#ffffff,#f3f4f6);
  --v-cap-line:light-dark(transparent,#3a414b);
  --v-link:var(--primary,light-dark(#2563eb,#6ea0ff));
}
@supports not (color:light-dark(#000,#fff)){
  :root{--v-bg:var(--muted,#f7f5f0);--v-ink:var(--foreground,#23211d);--v-muted:var(--muted-foreground,#77716a);--v-card:var(--card,#ffffff);--v-line:var(--border,#c9c2b6);--v-arrow:var(--muted-foreground,#a39b8e);--v-key:#c2410c;--v-key-ink:#9a3412;--v-key-bg:#fff7ed;--v-cap-bg:#23211d;--v-cap-ink:#ffffff;--v-cap-line:transparent;--v-link:var(--primary,#2563eb)}
  @media (prefers-color-scheme:dark){:root{--v-bg:var(--muted,#1c1f24);--v-ink:var(--foreground,#e6e8eb);--v-muted:var(--muted-foreground,#9aa4ae);--v-card:var(--card,#252a31);--v-line:var(--border,#3a414b);--v-arrow:var(--muted-foreground,#7a8490);--v-key:#fb923c;--v-key-ink:#fdba74;--v-key-bg:rgba(251,146,60,.16);--v-cap-bg:#0f1216;--v-cap-ink:#f3f4f6;--v-cap-line:#3a414b;--v-link:var(--primary,#6ea0ff)}}
}
html,body{width:auto;height:auto;overflow:visible;background:var(--background,transparent);color:var(--v-ink)}
#stage{position:relative;width:100%;aspect-ratio:16/9;overflow:hidden;border-radius:var(--radius,8px);border:1px solid var(--v-line);background:var(--v-bg);cursor:pointer}
#root{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0}
#bar{display:flex;align-items:center;gap:8px;padding-top:8px;font:13px/1.4 var(--font-sans,sans-serif);color:var(--v-ink)}
#bar button,#scenes button{padding:4px 10px;font:inherit;color:inherit;background:transparent;border:1px solid var(--v-line);border-radius:6px;cursor:pointer}
#bar button:hover,#scenes button:hover{border-color:var(--v-link)}
#bar button:disabled{opacity:.4;cursor:default}
#bar button:focus-visible,#scenes button:focus-visible{outline:2px solid var(--v-link);outline-offset:2px}
#bar .play{min-width:6.5em}
#bar .nav{min-width:2.4em;padding:4px 6px}
#bar input{flex:1;min-width:0;accent-color:var(--v-key)}
#bar output{min-width:5.5em;text-align:right;font-variant-numeric:tabular-nums;color:var(--v-muted)}
#scenes{display:flex;flex-wrap:wrap;gap:6px;padding-top:6px;font:12.5px/1.4 var(--font-sans,sans-serif)}
#scenes button{color:var(--v-muted);padding:3px 9px}
#scenes button[aria-current="step"]{border-color:var(--v-key);color:var(--v-key-ink);background:var(--v-key-bg);font-weight:600}
</style>'''

PLAYER_JS = '''<script>
(function () {
  var root = document.getElementById('root'), total = Number(root.dataset.duration);
  var stage = document.createElement('div'); stage.id = 'stage';
  root.before(stage); stage.appendChild(root);
  var bar = document.createElement('div'); bar.id = 'bar';
  bar.innerHTML = '<button type="button" class="play"></button><button type="button" class="nav prev" aria-label="前の場面">◀</button><button type="button" class="nav next" aria-label="次の場面">▶</button><input type="range" min="0" step="0.05" aria-label="再生位置"><output></output>';
  stage.after(bar);
  var btn = bar.querySelector('.play'), prevBtn = bar.querySelector('.prev'), nextBtn = bar.querySelector('.next');
  var seek = bar.querySelector('input'), out = bar.querySelector('output');
  var scenes = Array.prototype.slice.call(root.querySelectorAll('.scene'));
  var ranges = scenes.map(function (s) {
    var a = Number(s.dataset.start), d = Number(s.dataset.duration);
    return { el: s, start: a, end: a + d, head: (s.querySelector('h1') || {}).textContent || '' };
  });
  var nav = null, tabs = [];
  if (ranges.length > 1) {
    nav = document.createElement('div'); nav.id = 'scenes';
    ranges.forEach(function (r, idx) {
      var b = document.createElement('button'); b.type = 'button';
      b.textContent = (idx + 1) + '. ' + r.head;
      b.addEventListener('click', function () { jumpTo(idx); });
      nav.appendChild(b); tabs.push(b);
    });
    bar.after(nav);
  }
  var t = 0, playing = false, last = 0;
  seek.max = total;
  function currentIndex() {
    for (var i = 0; i < ranges.length; i++) {
      if (t >= ranges[i].start && (t < ranges[i].end || i === ranges.length - 1)) return i;
    }
    return 0;
  }
  function show() {
    var cur = currentIndex();
    ranges.forEach(function (r, i) {
      r.el.style.visibility = i === cur ? 'visible' : 'hidden';
      if (tabs[i]) tabs[i].setAttribute('aria-current', i === cur ? 'step' : 'false');
    });
    tl.seek(t); seek.value = t;
    out.textContent = Math.floor(t) + ' / ' + Math.round(total) + ' 秒';
    btn.textContent = playing ? '一時停止' : t >= total ? 'もう一度' : '▶ 再生';
    prevBtn.disabled = cur === 0;
    nextBtn.disabled = cur === ranges.length - 1;
  }
  function jumpTo(idx) {
    idx = Math.max(0, Math.min(ranges.length - 1, idx));
    var r = ranges[idx];
    t = playing ? r.start : Math.max(r.start, r.end - .3);
    show();
  }
  function tick(now) {
    if (!playing) return;
    t = Math.min(total, t + Math.max(0, now - last) / 1000); last = Math.max(last, now);
    if (t >= total) playing = false;
    show();
    if (playing) requestAnimationFrame(tick);
  }
  function toggle() {
    playing = !playing;
    if (playing) { if (t >= total) t = 0; last = performance.now(); requestAnimationFrame(tick); }
    show();
  }
  btn.onclick = stage.onclick = toggle;
  prevBtn.onclick = function () { jumpTo(currentIndex() - 1); };
  nextBtn.onclick = function () { jumpTo(currentIndex() + 1); };
  seek.oninput = function () { playing = false; t = Number(seek.value); show(); };
  document.addEventListener('keydown', function (e) {
    var tag = e.target && e.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (e.code === 'Space' && tag !== 'BUTTON') { e.preventDefault(); toggle(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); jumpTo(currentIndex() - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); jumpTo(currentIndex() + 1); }
    else if (e.key === 'Home') { e.preventDefault(); playing = false; t = 0; show(); }
  });
  function fit() { root.style.transform = 'scale(' + (stage.clientWidth / 1920) + ')'; }
  new ResizeObserver(fit).observe(stage); fit();
  if (location.hash === '#video-check') {
    bar.style.display = 'none';
    if (nav) nav.style.display = 'none';
    stage.style.width = '1920px'; root.style.transform = 'none';
    var issues = [];
    ranges.forEach(function (r, idx) {
      t = Math.max(r.start, r.end - .3); show();
      var sr = r.el.getBoundingClientRect();
      var h1 = r.el.querySelector('h1'), cap = r.el.querySelector('.caption');
      var h1r = h1 && h1.getBoundingClientRect(), capr = cap && cap.getBoundingClientRect();
      r.el.querySelectorAll('.box, .actor, .caption, h1, .msg .label').forEach(function (el) {
        var er = el.getBoundingClientRect();
        var overX = Math.max(el.scrollWidth - el.clientWidth, sr.left - er.left, er.right - sr.right);
        var overY = Math.max(el.scrollHeight - el.clientHeight, er.bottom - sr.bottom);
        if (overX > 4 || overY > 4) {
          issues.push({ scene: idx + 1, head: r.head, text: el.textContent.trim().slice(0, 24), over: Math.round(Math.max(overX, overY)) });
        }
      });
      var fig = r.el.querySelector('.seq') || r.el.querySelector('.flow');
      if (fig && capr) {
        var fr = fig.getBoundingClientRect();
        if (fr.bottom > capr.top + 4) issues.push({ scene: idx + 1, head: r.head, text: '図と字幕が重なる', over: Math.round(fr.bottom - capr.top) });
        if (h1r && fr.top < h1r.bottom - 4) issues.push({ scene: idx + 1, head: r.head, text: '見出しと図が重なる', over: Math.round(h1r.bottom - fr.top) });
      }
    });
    var pre = document.createElement('pre'); pre.id = 'video-check'; pre.textContent = JSON.stringify(issues);
    document.body.appendChild(pre);
    return;
  }
  var at = /[#&]t=([\\d.]+)/.exec(location.hash);
  if (at) { t = Number(at[1]); bar.style.display = 'none'; if (nav) nav.style.display = 'none'; show(); return; }
  t = Math.min(2, total); show(); t = 0;
})();
</script>'''


def player(comp: str) -> str:
    return (comp.replace(GSAP_CDN, LOCAL_TIMELINE_JS)
            .replace('</head>', PLAYER_CSS + '</head>')
            .replace('</body>', PLAYER_JS + '</body>'))


def video_issues(out: bytes):
    m = re.search(r'<pre id="video-check">(.*?)</pre>', out.decode('utf-8', 'replace'), flags=re.S)
    try:
        items = json.loads(html.unescape(m.group(1)))
    except (AttributeError, ValueError):
        return ['描画検査を省いた (結果を読み取れない)。はみ出しと重なりは未検証と書く']
    return [f'描画: 場面 {it["scene"]}「{it["head"]}」の「{it["text"]}」が {it["over"]}px はみ出す/重なる'
            for it in items]


def frame_sheet(page: Path, scenes, png: Path, work: Path):
    """各場面の終わり近くのコマを 1 枚に並べて撮り、同時にはみ出し・重なりを計測する。(警告一覧, 省いた理由) を返す。"""
    spec = importlib.util.spec_from_file_location('render_check', Path(__file__).with_name('render-check.py'))
    rc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rc)
    browser = rc.find_browser()
    if not browser:
        return [], 'Edge / Chrome が見つからない'
    cols, t, cells = min(3, len(scenes)), 0.0, []
    for s in scenes:
        t += s['dur']
        cells.append(f'<div><iframe src="{page.as_uri()}#t={t - .3:.2f}" width="1920" height="1080"></iframe></div>')
    rows = -(-len(scenes) // cols)
    sheet = work / 'frames.html'
    sheet.write_text('<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#888;display:grid;'
                     f'grid-template-columns:repeat({cols},640px);gap:8px;padding:8px}}div{{width:640px;height:360px;overflow:hidden}}'
                     'iframe{border:0;transform:scale(.3333);transform-origin:0 0}</style>' + ''.join(cells), encoding='utf-8')
    size = (cols * 648 + 8, rows * 368 + 8)
    shot_proc = rc.launch(browser, size, ['--virtual-time-budget=8000', f'--screenshot={png}'], sheet.as_uri(), work / 'profile')
    check_proc = rc.launch(browser, (1920, 1080), ['--virtual-time-budget=3000', '--dump-dom'],
                           page.as_uri() + '#video-check', work / 'profile-check')
    warns = []
    try:
        shot_proc.communicate(timeout=rc.TIMEOUT * 2)
    except subprocess.TimeoutExpired:
        shot_proc.kill()
        shot_proc.wait()
        check_proc.kill()
        check_proc.wait()
        return [], 'ブラウザが時間内に終わらなかった'
    try:
        out = check_proc.communicate(timeout=rc.TIMEOUT)[0]
        warns = video_issues(out)
    except subprocess.TimeoutExpired:
        check_proc.kill()
        check_proc.wait()
        warns = ['描画検査を省いた (ブラウザが時間内に終わらなかった)。はみ出しと重なりは未検証と書く']
    return warns, (None if png.exists() else 'コマを撮れなかった')


def run(cmd, cwd=None):
    env = {**os.environ, 'HYPERFRAMES_TELEMETRY': '0', 'DO_NOT_TRACK': '1'}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit(f'NG  {Path(cmd[0]).stem} が失敗した:\n{(r.stdout + r.stderr)[-3000:]}')


def find(name: str, hint: str) -> str:
    found = shutil.which(name)
    # winget で入れた直後は、起動済みの端末の PATH に Links が無い
    if not found and os.environ.get('LOCALAPPDATA'):
        links = Path(os.environ['LOCALAPPDATA'], 'Microsoft', 'WinGet', 'Links')
        found = shutil.which(name, path=str(links))
        if found:
            os.environ['PATH'] += os.pathsep + str(links)
    if not found:
        sys.exit(f'NG  {name} が無い。{hint}')
    return found


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('source', help='場面の Markdown。- なら標準入力')
    ap.add_argument('--name', default='video', help='ファイル名の頭 (英数字とハイフン)')
    ap.add_argument('--out', type=Path, help='書き出すディレクトリ')
    ap.add_argument('--mp4', action='store_true', help='mp4 も描画する (HyperFrames と ffmpeg が要る)')
    a = ap.parse_args()
    text = sys.stdin.buffer.read().decode('utf-8-sig') if a.source == '-' else Path(a.source).read_text(encoding='utf-8-sig')
    try:
        title, scenes = parse(text)
    except ValueError as err:
        sys.exit(f'NG  {err}')

    if a.mp4:
        npx = find('npx', 'Node.js 22 以降を入れる')
        find('ffmpeg', 'winget install --id Gyan.FFmpeg --exact で入れる')

    scratch = os.environ.get('ORCA_CHAT_SCRATCH_DIR')
    out = a.out or (Path(scratch) if scratch else Path(tempfile.gettempdir(), 'report-sheets'))
    out.mkdir(parents=True, exist_ok=True)
    stem = f'{a.name}-{uuid.uuid4().hex[:4]}'
    mp4, frames, page = (out.resolve() / f'{stem}{x}' for x in ('.mp4', '-frames.png', '.html'))

    page.write_text(player(composition(title, scenes)), encoding='utf-8')
    seconds = sum(s['dur'] for s in scenes)
    with tempfile.TemporaryDirectory(prefix='explain-video-', ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        warns, skipped = frame_sheet(page, scenes, frames, work)
        # mp4 の描画が失敗しても HTML で渡せるよう、先に場所を出す
        if skipped:
            print(f'??  コマの目視を省いた ({skipped})。報告に見た目は未検証と書く')
        else:
            for w in warns:
                print(f'??  {w}')
            print(f'コマ: {frames}  <- Read で見て、文字切れと重なりが無いか確かめる')
        if scratch and page.parent == Path(scratch).resolve():
            quoted = title.replace('"', "'")
            print(f'会話に貼る行: ::orca-visual{{file="{page.name}" title="{quoted}"}}  ({seconds:.0f} 秒)')
        else:
            print(f'再生ページ: {page}  ({seconds:.0f} 秒)')
        if a.mp4:
            sys.stdout.flush()
            (work / 'index.html').write_text(composition(title, scenes), encoding='utf-8')
            (work / 'hyperframes.json').write_text('{}', encoding='utf-8')
            (work / 'meta.json').write_text(json.dumps({'id': stem, 'name': stem}), encoding='utf-8')
            run([npx, '--yes', HYPERFRAMES, 'render', '-o', str(mp4)], cwd=work)
            print(f'動画: {mp4}  ({mp4.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
