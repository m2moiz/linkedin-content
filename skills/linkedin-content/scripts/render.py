#!/usr/bin/env python3
"""Render a visual spec (references/visuals.md, section Spec): python3 render.py <spec.json> <outdir>

Writes slide-NN.html per slide; with Playwright and Chromium also slide-NN.png (1080 x 1350) and, for a
carousel, carousel.pdf, and boxes.json (each text element's box per slide, so the pick page can let him point at it). Without them: visual.html and a line saying so. Exit 1 on "spec: <reason>" or
"render: overlap on slide N between <field> and <field>".
"""

import html
import json
import math
import re
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
LAYOUT_DIR, FONT_DIR = SKILL / "assets" / "layouts", SKILL / "assets" / "fonts"
LAYOUTS = ("cover", "list", "checklist", "compare", "stats", "chart", "closing")
GREY = "#BBBEC4"
BRAND_FOOTER = re.compile(r"[Ff]ooter[^`\n]*`([^`|]+)\|([^`]+)`")
BRAND_NAME = re.compile(r"^- Name:[ \t]*(\S.*?)[ \t]*$", re.M)
BAR = re.compile(r'<div class="region footer-bg"[^>]*></div>')


def find_brand(spec, spec_path=None):
    """The brand mark and author name: from the spec's "brand" ({"mark", "accent", "name"}), else from the footer line
    in brand.md in his LinkedIn folder (a parent of the spec, e.g. `Brand.AI | Author Name`), else the name he gave
    there. Nothing personal is built in; with none of them, the pages carry no mark."""
    b = spec.get("brand") or {}
    if not b and spec_path:
        for d in Path(spec_path).resolve().parents:
            f = d / "brand.md"
            if f.exists():
                said = f.read_text(encoding="utf-8")
                m = BRAND_FOOTER.search(said)
                if not m and (own := BRAND_NAME.search(said)):
                    b = {"mark": own[1]}
                if m:
                    mark, name = m.group(1).strip(), m.group(2).strip()
                    stem, dot, tail = mark.rpartition(".")
                    b = {"mark": stem, "accent": dot + tail, "name": name} if stem else {"mark": mark, "accent": "", "name": name}
                break
    mark, accent, name = b.get("mark", ""), b.get("accent", ""), b.get("name", "")
    html = esc(mark) + (f'<span class="accent">{esc(accent)}</span>' if accent else "")
    plain = " | ".join(x for x in (mark + accent, name) if x)
    return {"html": html, "name": name, "footer": plain}
METRICS = json.loads((FONT_DIR / "metrics.json").read_text(encoding="utf-8"))  # em advance per character, from font_metrics.py
REGION = re.compile(r'<div class="region ([^"]*)"(?: data-field="([^"]*)")? style="left:(-?\d+)px;top:(-?\d+)px;'
                    r'width:(\d+)px;height:(\d+)px[^"]*">(.*?)</div>', re.DOTALL)


def esc(text):
    return html.escape(str(text if text is not None else ""), quote=True)


def region(cls, x, y, w, h, text="", raw=False, more="", name=""):
    geo = f"left:{round(x)}px;top:{round(y)}px;width:{round(w)}px;height:{round(h)}px;{more}"
    field = f' data-field="{name}"' if name else ""
    return f'<div class="region {cls}"{field} style="{geo}">{text if raw else esc(text)}</div>\n'


INSIDE = 104  # where words start on a card. The cards share their edges with the title and the footer bar: 72 to 1008


def row_card(y, content_h, room):
    """A white card behind one row. It holds no text, so the overlap check and the pointing boxes pass it by.
    `room` is the free space to the next row: the card never reaches into it."""
    pad = max(3, min(36, room / 2 - 6))
    return region("row-card", 72, y - pad, 936, content_h + 2 * pad)


def text_w(text, size, heading=False, ls=0):
    """Width in px from the font's advance widths plus letter-spacing; kerning is ignored (about 1 percent)."""
    adv = METRICS["Heading" if heading else "Body"]
    return sum(adv.get(ch, 0.6) for ch in str(text)) * size + ls * len(str(text))


def lines(text, size, width, heading=False, ls=0):
    """Greedy word wrap: how many lines the text takes at this size inside the width."""
    n = 0
    for para in str(text or "").split("\n"):
        line, n = "", n + 1
        for word in para.split():
            cand = f"{line} {word}".strip()
            if line and text_w(cand, size, heading, ls) > width:
                line, n = word, n + 1
            else:
                line = cand
    return n


def fit_lines(text, width, base, max_lines, floor, heading=False, ls=0):
    """Largest size from base down to floor at which the text takes at most max_lines; returns (size, lines)."""
    for size in range(base, floor - 1, -2):
        if (n := lines(text, size, width, heading, ls)) <= max_lines:
            return size, n
    return floor, lines(text, floor, width, heading, ls)


def validate(spec):
    """Return the list of problems; an empty list means the spec can be rendered."""
    fmt, slides, errs = spec.get("format"), spec.get("slides"), []
    if fmt not in ("image", "carousel"):
        return ["format must be image or carousel"]
    if not isinstance(slides, list) or not 1 <= len(slides) <= 30 or (fmt == "image" and len(slides) != 1):
        return ["image needs exactly one slide, carousel 1 to 30"]
    for i, s in enumerate(slides, 1):
        at = f" (slide {i})"
        layout, items = s.get("layout", "list"), s.get("items") or []
        chart, columns, tiles, flow = s.get("chart"), s.get("columns"), s.get("tiles"), s.get("flow")
        if layout not in LAYOUTS:
            errs.append(f"unknown layout {layout!r}{at}")
            continue
        if not str(s.get("title") or "").strip():
            errs.append(f"title missing{at}")
        if s.get("accent") and s["accent"] not in str(s.get("title") or ""):
            errs.append(f"accent text is absent from title{at}")
        if s.get("strong") and s["strong"] not in str(s.get("subtitle") or ""):
            errs.append(f"strong text is absent from subtitle{at}")
        if len(items) > 7:
            errs.append(f"too many rows, split the slide{at}")
        if layout in ("cover", "closing", "chart", "stats") and items:
            errs.append(f"{layout} carries no rows, use list{at}")
        if layout in ("list", "checklist") and not items:
            errs.append(f"{layout} needs at least one item{at}")
        if (layout == "compare") != bool(columns):
            errs.append(f"compare needs columns and columns need the compare layout{at}")
        elif columns:
            if len(columns) != 2 or any(not str(c.get("title") or "").strip() for c in columns):
                errs.append(f"compare needs two columns, each with a title{at}")
            if not items or any(not isinstance(r.get("left"), str) or not isinstance(r.get("right"), str) for r in items):
                errs.append(f"compare needs rows with left and right text{at}")
        if (layout == "chart") != bool(chart):
            errs.append(f"chart needs chart data and chart data needs the chart layout{at}")
        elif chart:
            series = chart.get("series") or []
            if chart.get("type") not in ("bar", "column"):
                errs.append(f"chart type must be bar or column{at}")
            if not 2 <= len(series) <= 8 or any(
                    not str(d.get("label") or "").strip() or not isinstance(d.get("value"), (int, float))
                    or isinstance(d["value"], bool) or not math.isfinite(d["value"]) or d["value"] < 0 for d in series):
                errs.append(f"chart needs 2 to 8 values, each a label and a number from zero up{at}")
            if len({d.get("label") for d in series}) != len(series):
                errs.append(f"chart labels must be unique{at}")
            if len(str(chart.get("source") or "").strip()) < 4:
                errs.append(f"chart needs its source line{at}")
        if (flow or tiles) and layout != "stats":
            errs.append(f"flow and tiles need the stats layout{at}")
        if layout == "stats":
            if not flow and not tiles:
                errs.append(f"stats needs flow or tiles{at}")
            if tiles and (not 1 <= len(tiles) <= 4 or any(
                    not str(t.get("value") or "").strip() or not isinstance(t.get("label"), str) for t in tiles)):
                errs.append(f"stats needs 1 to 4 tiles, each with value and label{at}")
            if flow and (not isinstance(flow, list) or not 2 <= len(flow) <= 5):
                errs.append(f"flow is a list of 2 to 5 steps{at}")
        if s.get("action"):
            a = s["action"]
            if layout != "list" or fmt != "image":
                errs.append(f"action box needs a list layout on a single image{at}")
            elif not isinstance(a.get("title"), str) or not 1 <= len(a.get("items") or []) <= 4 or any(
                    not isinstance(x.get("label"), str) or not isinstance(x.get("text"), str) for x in a["items"]):
                errs.append(f"action needs a title and 1 to 4 items with label and text{at}")
        if re.search(r"\b(TODO|TBD|LOREM IPSUM|PLACEHOLDER)\b|\{\{", json.dumps(s), re.IGNORECASE):
            errs.append(f"unresolved placeholder in slide text{at}")
    return errs


def header(s, layout, fmt):
    """Title block geometry: the fitted title line count decides where the bar, subtitle and content start."""
    check = layout != "list"
    # a carousel page keeps one frame: logo row, page count, kicker, then the title, on every layout
    top, deck = (176 if fmt == "carousel" else 92 if s.get("kicker") else 64), fmt == "carousel"
    base, lh, pad, tail = (72, 1.1, 6, 22) if check else (64, 1.07, 10, 53)
    size, n = fit_lines(s.get("title"), 936, base, 3, 44, heading=True, ls=-2 if check else -1.8)
    title_h = pad + n * size * lh + tail
    bar = top + title_h + ((10 if deck else 6) if check else 16)
    sub = bar + ((28 if deck else 20) if check else 28)
    # the subtitle is measured too, at most two lines; it used to get a fixed box and could run out of it
    sbase, slh = (32, 1.25) if check else (38, 1.3)
    ssize, sn = fit_lines(s.get("subtitle"), 936, sbase, 2, 24)
    sub_h = max((84 if layout in ("stats", "chart") else 44) if check else 52, sn * ssize * slh + 6) if s.get("subtitle") else 0
    content = sub + sub_h + ((26 if deck else 16) if check else 30) if s.get("subtitle") else bar + ((38 if deck else 30) if check else 44)
    fields = {"title_top": top, "title_h": title_h, "title_style": f"font-size:{size}px", "bar_top": bar,
              "subtitle_h": sub_h, "subtitle_style": f"font-size:{ssize}px",
              "subtitle_top": sub, "kicker_top": 116 if deck else 54, "kicker_h": 58 if deck else 34}
    return {k: str(round(v)) if isinstance(v, (int, float)) else v for k, v in fields.items()}, content


def lone_row(it, top, number):
    """One point on a page: its card takes the page, and the words are as large as the card has room for."""
    y, h, x, w = top + 6, 1134 - top, 124, 832
    badge = 122 if number else 0
    for less in range(0, 45, 4):
        ts, tl = fit_lines(it.get("title"), w, 78 - less, 3, 78 - less, heading=True)
        bs, bl = fit_lines(it.get("body"), w, 56 - less // 2, 5, 56 - less // 2) if it.get("body") else (0, 0)
        flag = str(it.get("flag") or it.get("note") or "")
        fs, fl = fit_lines("RED FLAG  " + flag, w, 44 - less // 3, 2, 44 - less // 3) if flag else (0, 0)
        title_h, body_h, flag_h = tl * ts * 1.2 + 10, bl * bs * 1.3 + 6 if bl else 0, fl * fs * 1.3 + 6 if fl else 0
        total = badge + title_h + (26 + body_h if body_h else 0) + (34 + flag_h if flag_h else 0)
        if total <= h - 90 and tl <= 3 and bl <= 5 and fl <= 2:
            break
    out, at = [region("row-card", 72, y, 936, h)], y + (h - total) / 2
    if number:
        out.append(region("number check-number xl", x, at, 92, 92, f"{number:02d}", name="row1-number"))
    out.append(region("item-title", x, at + badge, w, title_h, it.get("title"), more=f"font-size:{ts}px;line-height:1.2", name="row1-title"))
    if body_h:
        out.append(region("item-body", x, at + badge + title_h + 26, w, body_h, it["body"], more=f"font-size:{bs}px;line-height:1.3", name="row1-body"))
    if flag_h:
        label = f'<span class="flag-label">{esc(it.get("flag_label") or "RED FLAG")}</span> ' if it.get("flag") else ""
        out.append(region("check-flag xl", x, at + total - flag_h, w, flag_h, label + esc(flag), raw=True, more=f"font-size:{fs}px", name="row1-flag" if it.get("flag") else "row1-note"))
    return "".join(out)


def checklist_rows(s, top):
    items, n = s["items"], len(s["items"])
    if n == 1:
        return lone_row(items[0], top, int(items[0].get("n", 1)))
    k = 0 if n > 5 else 2 if n <= 3 else 1  # dense, roomy, large
    tag, avail = ("dense", "roomy", "large")[k], 1158 - top
    # no number, no room kept for one; the large badge is wider, so the words start further right
    x, w = ((184, 796) if k < 2 else (200, 780)) if any(it.get("n", i + 1) for i, it in enumerate(items)) else (INSIDE, 872)
    flag_h, gap = (31, 42, 48)[k], (8, 24, 32)[k]
    for shrink in (0, 2, 4, 6, 8):
        rows = []
        for it in items:
            # the title is measured too: a long one wraps to two lines and pushes the body down (it used to overlap it)
            ts, tl = fit_lines(it.get("title"), min(w, 850), (36, 44, 54)[k] - shrink, 2, 28, heading=True)
            title_h = (2 if k == 0 else 5) + tl * ts * 1.2 + 2
            body_top = title_h + (2, 2, 4)[k]
            size, ln = fit_lines(it.get("body"), min(w, 850), (26, 34, 40)[k] - shrink, (1, 2, 2)[k], 20)
            fs, fl = fit_lines("RED FLAG  " + str(it.get("flag") or ""), min(w, 850), (25, 31, 35)[k] - shrink, 1, 20)
            flag_h = max(flag_h, fl * fs * 1.3 + 4)
            body_h = ln * size * 1.28 + 4
            rows.append((size, body_h, fs, body_top + body_h + ((2, 8, 12)[k] + flag_h if it.get("flag") else 0) + gap,
                         ts, title_h, body_top, flag_h))
        if (total := sum(r[3] for r in rows)) <= avail:
            break
    cut = min(gap - 4, max(0, total - avail) / n)
    # rows start under the title and the spare height is shared between the rows, so the list fills the page
    # (a short title once left a band under it, then a band above the footer; Cowork tests 4 Nov)
    spare = max(0, avail - total)
    y, out = top + min(spare, 24), []
    spread = min((spare - min(spare, 24)) / n, 72)
    rows = [(*r[:3], r[3] + spread, *r[4:]) for r in rows]
    for i, (it, (size, body_h, fs, step, ts, title_h, body_top, flag_h)) in enumerate(zip(items, rows)):
        step, nm = step - cut, f"row{i + 1}-"
        out.append(row_card(y, step - (gap - cut) - spread, gap - cut + spread))
        if it.get("n", i + 1):  # "n": 0 shows no number, as in a list
            out.append(region(f"number check-number {tag}", INSIDE - 12, y - 2, (76, 76, 84)[k], (84, 84, 92)[k],
                              f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        out.append(region(f"item-title check-title {tag}", x, y, w, title_h, it.get("title"),
                          more=f"font-size:{ts}px", name=nm + "title"))
        out.append(region(f"item-body check-body {tag}", x, y + body_top, w, body_h, it.get("body"),
                          more=f"font-size:{size}px", name=nm + "body"))
        if it.get("flag"):
            label = f'<span class="flag-label">{esc(it.get("flag_label") or "RED FLAG")}</span> {esc(it["flag"])}'
            out.append(region(f"check-flag {tag}", x, y + body_top + body_h + (2, 8, 12)[k], w, flag_h, label,
                              raw=True, more=f"font-size:{fs}px", name=nm + "flag"))
        if i < n - 1:
            out.append(region("line", 72, y + step - (gap + spread) / 2, 936, 1))  # centred in the widened gap
        y += step
    return "".join(out)


def list_rows(s, fmt, top):
    items, n, action = s["items"], len(s["items"]), s.get("action")
    if n == 1 and not action:
        return lone_row(items[0], top, int(items[0].get("n", 1))), ""
    for small in (36, 32, 28, 24) if action else (0,):  # the letters of the box, as large as the rows above it leave room for
        tall, side = round(small * 1.62), 0
        if action:
            side = max(text_w(a["label"], small, True) for a in action["items"]) * 1.04 + 36
        action_h = 66 + tall * len(action["items"]) if action else 0
        avail = 1120 - (action_h + 24 if action_h else 0) - top  # the dark footer bar sits at 1170 in both formats, as in his images
        for base in ((50, 46, 42, 38, 34, 30) if n <= 3 and not action else (42, 38, 34, 30)):
            rows = []
            for it in items:
                ts, tl = fit_lines(it.get("title"), 796, base + 6, 2, 28, heading=True)
                bs, bl = fit_lines(it.get("body"), 796, base, 3, 24)
                title_h, body_h, note_h = tl * ts * 1.18 + 5, bl * bs * 1.3 + 2, 50 if it.get("note") else 0
                rows.append((ts, title_h, bs, body_h, note_h, title_h + 6 + body_h + note_h + 24))
            if (total := sum(r[5] for r in rows)) <= avail:
                break
        if total <= avail and base > 34 and all(text_w(a["text"], small) * 1.04 <= 888 - side for a in (action or {"items": []})["items"]):
            break
    # free height goes between the rows and into their cards, so the words never sit on a card's edge
    gap = 24 + max(0, min(72 if n <= 3 else 48, (avail - total) / (n + 1)))
    y, out, box = top + max(0, (avail - total - (gap - 24) * n) / 2), [], []
    x, w = (184, 796) if any(it.get("n", i + 1) for i, it in enumerate(items)) else (INSIDE, 872)
    for i, (it, (ts, title_h, bs, body_h, note_h, step)) in enumerate(zip(items, rows)):
        nm = f"row{i + 1}-"
        out.append(row_card(y, step - 24, avail - total if n == 1 else gap))
        step += gap - 24
        if it.get("n", i + 1):  # "n": 0 shows no number, for a page that is not part of a sequence
            out.append(region("number", INSIDE - 8, y + 2, 68, 70, f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        out.append(region("item-title", x, y, w, title_h, it.get("title"), more=f"font-size:{ts}px", name=nm + "title"))
        out.append(region("item-body", x, y + title_h + 6, w, body_h, it.get("body"), more=f"font-size:{bs}px",
                          name=nm + "body"))
        if note_h:
            out.append(region("item-note", x, y + title_h + 12 + body_h, w, 44, it["note"], name=nm + "note"))
        if i < n - 1:
            out.append(region("line", 72, y + step - gap / 2, 936, 1))
        y += step
    if action:
        ay = 1120 - action_h
        box.append(region("action-bg", 72, ay, 936, action_h))
        box.append(region("action-title", 96, ay + 16, 888, 34, action["title"], more=f"font-size:{max(20, small - 10)}px", name="action-title"))
        for i, a in enumerate(action["items"]):
            at, h, size = ay + 56 + i * tall, round(small * 1.36) + 4, f"font-size:{small}px"
            box.append(region("action-label", 96, at, side - 16, h, a["label"], more=size, name=f"action{i + 1}-label"))
            box.append(region("action-text", 96 + side, at, 888 - side, h, a["text"], more=size, name=f"action{i + 1}-text"))
    return "".join(out), "".join(box)


def compare_parts(s, top):
    cols, items, n, result = s["columns"], s["items"], len(s["items"]), s.get("result")
    result = {"label": "RESULT", "left": "", "right": result} if isinstance(result, str) else result
    hi, tag = next((i for i, c in enumerate(cols) if c.get("on")), -1), "dense" if n > 5 else "large" if n <= 2 else "roomy"
    lx, lw, xs, cw, head = 100, 190, (300, 660), 348, top + 4
    subs = [c.get("sub") or c.get("subtitle") or "" for c in cols]
    if n <= 2 and not result:  # a short comparison sits in the middle of the page, headers and rows together
        block = (100 if any(subs) else 78) + n * min((1150 - head - (100 if any(subs) else 78)) / n, 300)
        head += max(0, (1150 - head - block) / 2)
    heads = []
    for i, (c, x) in enumerate(zip(cols, xs)):
        on, hs = " on" if i == hi else "", fit_lines(c["title"], cw - 32, 28, 1, 20, heading=True)[0]
        heads.append(region("cmp-head-bg" + on, x, head, cw, 84 if any(subs) else 62))
        heads.append(region("cmp-head" + on, x + 16, head + 8, cw - 32, 40, c["title"], more=f"font-size:{hs}px",
                            name=f"col{i + 1}-title"))
        if subs[i]:
            heads.append(region("cmp-head-sub", x + 16, head + 48, cw - 32, 28, subs[i], name=f"col{i + 1}-sub"))
    rows_top, bottom, rows = head + (100 if any(subs) else 78), 1150, []
    if result:
        fits = [fit_lines(result.get(side), cw - 32, 30, 2, 22, heading=True) for side in ("left", "right")]
        rs, rl = min(f[0] for f in fits), max(f[1] for f in fits)
        pill_h, text_h = (70, 46) if rl < 2 else (104, 80)
        pill_top = 1144 - pill_h
        bottom = pill_top - 8
    step = (bottom - rows_top) / n
    if n <= 2:  # one or two rows: a row the height of its words, not of the page (a lone row used to float apart)
        step = min(step, 300)
    # the words fill their row: the largest letters every row has the room for
    word = max((w for it in items for w in str(it.get("label") or it.get("title")).split()), key=lambda w: text_w(w, 10, True), default="")
    high = lambda it, a, b: max(32 + 6 + lines(it.get("label") or it.get("title"), a, lw, True) * a * 1.15 + 3, max(lines(it[side], b, cw - 32) for side in ("left", "right")) * b * 1.28 + (42 if n <= 4 and step > 170 else 18))
    size = next((k for k in range(46, {"dense": 24, "roomy": 28, "large": 36}[tag], -2) if text_w(word, min(k, 40), True) <= lw and all(high(it, min(k, 40), k) <= step - 22 for it in items)), 0)
    big = f"font-size:{size}px;" if size else ""
    for i, it in enumerate(items):
        y, nm = rows_top + i * step, f"row{i + 1}-"
        rows.append(region("row-card", 72, y - 8, 936, step - 10))  # each compared row on its own card
        rows.append(region("cmp-num", lx, y + 8, lw, 24, f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        rows.append(region(f"cmp-label {tag}", lx, y + 32, lw, step - 35, it.get("label") or it.get("title"), name=nm + "label", more=f"font-size:{min(size, 40)}px" if size else ""))
        for j, (side, x) in enumerate(zip(("left", "right"), xs)):
            # with room to spare the two sides start on the line of their label
            at, more = (32, "justify-content:flex-start") if n <= 4 and step > 170 else (8, "")
            rows.append(region(f"cmp-cell {tag}" + (" on" if j == hi else ""), x + 16, y + at, cw - 32, step - at - 10, it[side],
                               more=big + more, name=nm + side))
        if i < n - 1:
            rows.append(region("line", lx, y + step - 2, 936, 1))
    if result:
        rows.append(region("cmp-num", lx, pill_top + 14, lw, 40, result.get("label") or "RESULT", name="result-label"))
        for j, (side, x) in enumerate(zip(("left", "right"), xs)):
            on = " on" if j == hi else ""
            if str(result.get(side) or "").strip():  # a column with no result gets no empty box
                rows.append(region("cmp-result-bg" + on, x, pill_top, cw, pill_h))
            rows.append(region("cmp-result" + on, x + 16, pill_top + (pill_h - text_h) / 2, cw - 32, text_h, result.get(side),
                               more=f"font-size:{rs}px", name=f"result-{side}"))
    return "".join(heads), "".join(rows)


def one_tile(t, top):
    """One number that has the page to itself: as wide as it can be, and under it what it counts."""
    y, room, on, inner = top + 34, 1120 - top - 34, " on" if t.get("on") else "", 936 - 80
    size = next((k for k in range(min(300, int(room * .5)), 60, -4) if text_w(str(t["value"]), k, True, -1) * 1.04 <= inner), 60)
    label = next((k for k in range(48, 25, -2) if lines(t["label"], k, inner * .96) * k * 1.28 <= room - size * 1.36 - 110), 26)
    tall = max(1, lines(t["label"], label, inner * .96)) * label * 1.28 + 4
    h = min(room, size * 1.36 + tall + 46 + (34 if t.get("source") else 0))
    y += max(0, (room - h) / 2)
    out = [region("tile-bg" + on, 72, y, 936, h),
           region("tile-value" + on, 112, y + 20, inner, size * 1.36, t["value"], name="tile1-value", more=f"font-size:{size}px;line-height:1.36;padding-top:0;letter-spacing:-1px;"),
           region("tile-label" + on, 112, y + 22 + size * 1.36, inner, tall, t["label"], name="tile1-label", more=f"font-size:{label}px;line-height:1.28;")]
    if t.get("source"):
        out.append(region("tile-source" + on, 112, y + 30 + size * 1.36 + tall, inner, 30, t["source"], name="tile1-source", more="font-size:20px;"))
    return "".join(out)


def big(t):
    """0, 1 or 2: how much larger than the others he wants this number."""
    return min(2, int(t["big"])) if isinstance(t.get("big"), (bool, int, float)) else 0


def shares(tiles):
    """How much of the room each number gets: a number he wants larger takes more of it than the others."""
    parts = [1 + .5 * big(t) for t in tiles]
    return parts if len(set(parts)) > 1 else [1] * len(tiles)


def big_tiles(tiles, top):
    """Numbers that have the page to themselves: one full row each, as large as a phone needs them."""
    if len(tiles) == 1:
        return one_tile(tiles[0], top)
    n, gap, y = len(tiles), 24, top + 34
    parts = shares(tiles)
    each = min(330, (1120 - y - gap * (n - 1)) / sum(parts))  # the height of a number that has no more room than the others
    hs = [each * p for p in parts]
    y += max(0, (1120 - y - sum(hs) - gap * (n - 1)) / 2)
    values = [str(t["value"]) for t in tiles]
    fit = {p: next((k for k in range(int(min(190 * p, each * p * .62)), 60, -4) if max(text_w(v, k, True, -1) for v, q in zip(values, parts) if q == p) <= 470), 60) for p in set(parts)}
    x = 72 + 40 + max(text_w(v, fit[p], True, -1) for v, p in zip(values, parts)) * 1.04 + 44
    w = 1008 - 36 - x
    label = next((k for k in range(44, 25, -2) if all(lines(t["label"], k, w * .96) * k * 1.25 <= h - (76 if t.get("source") else 40) for t, h in zip(tiles, hs))), 26)
    out = []
    for i, t in enumerate(tiles):
        on, nm, at, h, size = " on" if t.get("on") else "", f"tile{i + 1}-", y + sum(hs[:i]) + i * gap, hs[i], fit[parts[i]]
        tall, under = max(1, lines(t["label"], label, w * .96)) * label * 1.25, 34 if t.get("source") else 0
        out.append(region("tile-bg" + on, 72, at, 936, h))
        out.append(region("tile-value" + on, 112, at + (h - size * 1.36) / 2, x - 112 - 20, size * 1.36, t["value"], name=nm + "value",
                          more=f"font-size:{size}px;line-height:1.36;padding-top:0;letter-spacing:-1px;"))
        box = (at + (h - tall - under) / 2, tall + 4, "") if under else (at + 10, h - 20, "display:flex;align-items:center;")  # its middle is the middle of the number
        out.append(region("tile-label" + on, x, box[0], w, box[1], t["label"], name=nm + "label", more=f"{box[2]}font-size:{label}px;line-height:1.25;"))
        if t.get("source"):
            out.append(region("tile-source" + on, x, at + (h + tall - under) / 2 + 8, w, 30, t["source"], name=nm + "source", more="font-size:20px;"))
    return "".join(out)


def side_tiles(tiles, top):
    """Two or three numbers next to each other, because he asked for that: tall cards, the numbers on one line and the words under them."""
    n, gap = len(tiles), 24
    y, long = top + 34, [max((text_w(x, 26) for x in str(t["label"]).split()), default=0) for t in tiles]
    for less in (1, .7, .4, 0):  # the longest word under a small number still needs its place
        parts = [1 + (p - 1) * less for p in shares(tiles)]
        ws = [(936 - gap * (n - 1)) * p / sum(parts) for p in parts]
        if all(word <= (w - 56) * .96 for word, w in zip(long, ws)):
            break
    h = min(600 if n == 2 else 520, 1120 - y)
    y += (1120 - y - h) / 2
    values = [str(t["value"]) for t in tiles]
    fit = {p: next((k for k in range(int(170 * (p + 1) / 2), 40, -4) if all(text_w(v, k, True, -1) * 1.04 <= w - 56 for v, w, q in zip(values, ws, parts) if q == p)), 40) for p in set(parts)}
    size = max(fit.values())
    label = next((k for k in range(46, 25, -2) if max(lines(t["label"], k, (w - 56) * .96) for t, w in zip(tiles, ws)) * k * 1.28 <= h - size * 1.2 - 130), 26)
    tall = max(max(1, lines(t["label"], label, (w - 56) * .96)) for t, w in zip(tiles, ws)) * label * 1.28 + 4
    at = y + (h - size * 1.2 - 22 - tall) / 2
    out = []
    for i, t in enumerate(tiles):
        x, w, inner, on, nm = 72 + sum(ws[:i]) + i * gap, ws[i], ws[i] - 56, " on" if t.get("on") else "", f"tile{i + 1}-"
        out.append(region("tile-bg" + on, x, y, w, h))
        own = fit[parts[i]]  # the numbers stand on one line, the large one and the small ones
        out.append(region("tile-value" + on, x + 28, at + .95 * (size - own) - .08 * own, inner, own * 1.36, t["value"], name=nm + "value", more=f"font-size:{own}px;line-height:1.36;padding-top:0;letter-spacing:-1px"))
        out.append(region("tile-label" + on, x + 28, at + size * 1.2 + 22, inner, tall, t["label"], name=nm + "label", more=f"font-size:{label}px"))
        if t.get("source"):
            out.append(region("tile-source" + on, x + 28, y + h - 46, inner, 30, t["source"], name=nm + "source"))
    return "".join(out)


def stats_parts(s, top):
    flow, tiles = [f if isinstance(f, dict) else {"text": f} for f in s.get("flow") or []], s.get("tiles") or []
    beside = s.get("side") and 2 <= len(tiles) <= 3
    if not flow:
        return "", (side_tiles if beside else big_tiles)(tiles, top)
    words = [str(f.get("text") or "") for f in flow]
    n, out, y = len(flow), [], top + 30
    longest = max((w for t in words for w in t.split()), key=lambda w: text_w(w, 10), default="")
    if n <= 3:  # side by side, with an arrow between them
        arrow = 56
        w = (936 - arrow * (n - 1)) / n
        size = next((k for k in range(42, 26, -2) if text_w(longest, k) <= (w - 44) * .96 and max(lines(t, k, (w - 44) * .96) for t in words) <= 3), 26)
        tall = max(lines(t, size, (w - 44) * .96) for t in words) * size * 1.3 + 4
        h = tall + 48 if tiles else max(tall + 48, min(420, 1120 - y))
        for i, f in enumerate(flow):
            x, on = 72 + i * (w + arrow), " on" if f.get("on") else ""
            out.append(region("flow-bg" + on, x, y, w, h))
            out.append(region("flow-lines" + on, x + 22, y + (h - tall) / 2, w - 44, tall, f.get("text"), name=f"step{i + 1}", more=f"font-size:{size}px"))
            if i < n - 1:
                out.append(region("flow-arrow", x + w, y + h / 2 - 40, arrow, 80, "→"))
    else:  # four or five steps stand under each other, each with its number: side by side their words would be tiny
        gap, h = 14, (min(112, (1120 - y - 14 * (n - 1)) / n) if not tiles else 84)
        size = next((k for k in range(40, 25, -2) if max(text_w(t, k) for t in words) <= 780 * .96), 26)
        for i, f in enumerate(flow):
            on, at = " on" if f.get("on") else "", y + i * (h + gap)
            out.append(region("flow-bg" + on, 72, at, 936, h))
            out.append(region("flow-label" + on, 100, at + (h - 44) / 2, 60, 44, f"{i + 1:02d}", more="font-size:32px;line-height:1.3;padding-top:0;color:var(--accent-dark)", name=f"step{i + 1}-number"))
            out.append(region("flow-lines" + on, 172, at + (h - size * 1.3) / 2, 808, size * 1.3 + 2, f.get("text"), name=f"step{i + 1}", more=f"font-size:{size}px"))
        h = n * h + (n - 1) * gap
    if not tiles:
        return "".join(out), ""
    under = y + h + 6  # the numbers get all the room that is left: they are what a reader takes away
    return "".join(out), side_tiles(tiles, under) if n <= 3 and beside else big_tiles(tiles, under) if n <= 3 else row_tiles(tiles, under + 30)


def row_tiles(tiles, y):
    """Numbers side by side, under a list of steps. Four of them stand two by two, each with its words beside it."""
    n, gap, out = len(tiles), 24, []
    if n == 4:
        gap, w = 16, 460
        h = min(150, (1134 - y - gap) / 2)
        size = next((k for k in range(60, 30, -2) if max(text_w(str(t["value"]), k, True, -1) for t in tiles) * 1.04 <= 200), 30)
        x0 = 24 + max(text_w(str(t["value"]), size, True, -1) for t in tiles) * 1.04 + 20
        inner = w - x0 - 18
        label = next((k for k in range(32, 21, -2) if max(lines(t["label"], k, inner * .96) for t in tiles) * k * 1.28 <= h - 20), 22)
        for i, t in enumerate(tiles):
            x, at, on, nm = 72 + i % 2 * (w + gap), y + i // 2 * (h + gap), " on" if t.get("on") else "", f"tile{i + 1}-"
            tall = max(1, lines(t["label"], label, inner * .96)) * label * 1.28 + 4
            out.append(region("tile-bg" + on, x, at, w, h))
            out.append(region("tile-value" + on, x + 24, at + (h - size * 1.2) / 2, x0 - 34, size * 1.2, t["value"], name=nm + "value", more=f"font-size:{size}px;line-height:1.2;padding-top:0;letter-spacing:-1px"))
            out.append(region("tile-label" + on, x + x0, at + (h - tall) / 2, inner, tall, t["label"], name=nm + "label", more=f"font-size:{label}px"))
        return "".join(out)
    w, h = (936 - gap * (n - 1)) / n, min(300, 1128 - y)
    inner = w - 48
    size = next((k for k in range(int(min(110, h * .5)), 36, -2) if max(text_w(str(t["value"]), k, True, -1) for t in tiles) * 1.04 <= inner), 36)
    label = next((k for k in range(34, 23, -2) if max(lines(t["label"], k, inner * .96) for t in tiles) * k * 1.28 <= h - size * 1.2 - 48 - (34 if any(t.get("source") for t in tiles) else 0)), 24)
    for i, t in enumerate(tiles):
        x, on, nm = 72 + i * (w + gap), " on" if t.get("on") else "", f"tile{i + 1}-"
        out.append(region("tile-bg" + on, x, y, w, h))
        out.append(region("tile-value" + on, x + 24, y + 18, inner, size * 1.2, t["value"], name=nm + "value", more=f"font-size:{size}px;line-height:1.2;padding-top:0;letter-spacing:-1px"))
        out.append(region("tile-label" + on, x + 24, y + 24 + size * 1.2, inner, max(1, lines(t["label"], label, inner * .96)) * label * 1.28 + 4, t["label"], name=nm + "label", more=f"font-size:{label}px"))
        if t.get("source"):
            out.append(region("tile-source" + on, x + 24, y + h - 40, inner, 30, t["source"], name=nm + "source"))
    return "".join(out)


def chart_svg(s, top):
    c, unit, data = s["chart"], s["chart"].get("unit") or "", s["chart"]["series"]
    w, h, vmax = 936, 1092 - top, max(d["value"] for d in data) or 1
    unit = unit.strip()

    def fmt(v):
        said = f"{int(v):,}" if float(v).is_integer() else f"{v:,.1f}"
        return unit + said if unit in ("€", "$", "£") else said + (" " if re.match(r"[^\W\d_]{2}", unit) else "") + unit

    def text(x, y, t, size, anchor, heading=False, fill="var(--ink)"):
        font = 'font-family="Heading" font-weight="800"' if heading else 'font-family="Body"'
        return (f'<text x="{x:.0f}" y="{y:.0f}" {font} font-size="{size}" fill="{fill}" '
                f'text-anchor="{anchor}" dominant-baseline="central">{esc(t)}</text>')

    parts = [f'<svg class="chart-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">']
    if c["type"] == "bar":
        row, x0 = h / len(data), 330
        names = next((k for k in range(38, 28, -2) if all(text_w(d["label"], k) <= x0 - 26 for d in data)), 28)
        span, bh = w - x0 - max(150, 36 + max(text_w(fmt(d["value"]), 34, True) for d in data) * 1.04), row * 0.62
        for i, d in enumerate(data):
            y, bw = i * row + (row - bh) / 2, d["value"] / vmax * span
            fill = "var(--accent)" if d.get("on") else GREY
            parts.append(f'<rect x="{x0}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="6" fill="{fill}"/>')
            parts.append(text(x0 - 20, y + bh / 2, d["label"], names, "end"))
            parts.append(text(x0 + bw + 22, y + bh / 2, fmt(d["value"]), 34, "start", heading=True))
        parts.append(f'<line x1="{x0}" y1="0" x2="{x0}" y2="{h}" stroke="var(--line)" stroke-width="2"/>')
    else:
        plot_h, col = h - 144, w / len(data)
        bw, base = col * 0.62, h - 64
        for i, d in enumerate(data):
            bh, x = d["value"] / vmax * (plot_h - (14 if len(data) <= 3 else 2)), i * col + (col - bw) / 2
            fill = "var(--accent)" if d.get("on") else GREY
            parts.append(f'<rect x="{x:.0f}" y="{base - bh:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="6" fill="{fill}"/>')
            parts.append(text(x + bw / 2, base - bh - (44 if len(data) <= 3 else 32), fmt(d["value"]), 56 if len(data) <= 3 else 38, "middle", True))
            parts.append(text(x + bw / 2, base + 34, d["label"], 34 if len(data) <= 3 else 28, "middle"))
        parts.append(f'<line x1="0" y1="{base}" x2="{w}" y2="{base}" stroke="var(--line)" stroke-width="2"/>')
    parts.append("</svg>")
    return region("chart", 72, top, w, h, "".join(parts), raw=True, name="chart")


def footer_size(text, width=480, box=82, largest=32, height=1.25):
    """Largest size whose wrapped lines fit a text box of the footer bar (480: slack for the bold weight)."""
    for size in range(largest, 17, -2):
        if lines(text, size, width) * size * height <= box:
            return size
    return 18


STAMP = re.compile(r'<meta name="rendered-by" content="render.py ([0-9a-f]{16})">')


def body_hash(page):
    """Hash of everything after the stamp line: a hand edit anywhere in the slide changes it."""
    import hashlib
    return hashlib.sha256(STAMP.sub("", page).encode()).hexdigest()[:16]


def stamp(page):
    """Mark a slide as made by this renderer; check_post.py refuses a slide whose stamp no longer matches."""
    return page.replace("<head>", f'<head><meta name="rendered-by" content="render.py {body_hash(page)}">', 1)


# "signed": nothing to say in the bar, so his name stands on the page itself. "light": he finds the dark bar and the dark box too heavy. "once": his mark stands in the bar and not at the top as well.
MOODS = """
.signed .footer-bg{height:2px!important;background:var(--line);border-radius:0;box-shadow:none}
.signed .check-brand,.signed .check-name{left:72px!important}
.once .brand.only-carousel{visibility:hidden}
.light .footer-bg,.light .tile-bg.on{background:#FFF7EA;border:3px solid var(--accent);box-shadow:0 12px 28px rgba(18,26,43,.10)}
.light.signed .footer-bg{background:var(--line);border:0;box-shadow:none}
.light .footer-copy,.light .tile-label.on,.light .check-brand>span,.signed .check-brand>span{color:var(--ink)!important}
.light .footer-source,.light .footer-name,.light .tile-source.on,.signed .footer-name{color:var(--muted)}
.light .tile-value.on{color:var(--accent-dark)}
"""
INK, BRAND = "#121a2b", "#E8961E"


def _mix(a, b, part):
    """A colour between two: `part` of the first one."""
    pair = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b)]
    return "#" + "".join(f"{round(x * part + y * (1 - part)):02x}" for x, y in zip(*pair))


def contrast(a, b):
    """How well one colour stands on the other, from 1 to 21, as the rules for readable text count it."""
    def shine(c):
        parts = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(k * (p / 12.92 if p <= .04045 else ((p + .055) / 1.055) ** 2.4) for k, p in zip((.2126, .7152, .0722), parts))
    hi, lo = sorted((shine(a), shine(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def tinted(tint):
    """The colour he wants on this one picture in place of the orange, kept readable: darker on white and lighter on the dark boxes when it has to be. His mark keeps its own."""
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(tint or "")):
        return ""
    on_white = next(c for k in range(20, -1, -1) if contrast(c := _mix(tint, "#000000", k / 20), "#FFFFFF") >= 3.2)
    on_dark = next(c for k in range(20, -1, -1) if contrast(c := _mix(tint, "#FFFFFF", k / 20), INK) >= 5.5)
    pale = _mix(tint, "#FFFFFF", .08)
    boxed = (f".slide:not(.light) .tile-bg.on{{background:{on_white}}}.slide:not(.light) .tile-value.on{{color:#fff}}" if contrast(on_white, "#FFFFFF") >= 4.5 else f".slide:not(.light) .tile-value.on{{color:{on_dark}}}")
    return (f":root{{--accent:{on_white};--accent-dark:{_mix(on_white, '#000000', .85)}}}.brand .accent,.check-brand .accent{{color:{BRAND}}}"
            f".cmp-head-bg.on,.flow-bg.on,.action-bg,.number,.light .footer-bg,.light .tile-bg.on{{background:{pale}}}.footer-kicker{{color:{on_dark}}}.cmp-result-bg.on,.action-bg{{box-shadow:0 10px 22px rgba(18,26,43,.16)}}{boxed}")


BARE = re.compile(r"(?i)^(?:an? (?:made-up )?example|sources? in|figures (?:from|in)|own )")  # says by itself what it is


def build_html(slide, index, total, layout_dir, font_dir, fmt="image", brand=None):
    """Fill the layout template for one slide; every {{placeholder}} is resolved or blanked."""
    layout = slide.get("layout", "list")
    template = (Path(layout_dir) / f"{layout}.html").read_text(encoding="utf-8")
    title = esc(slide.get("title"))
    if slide.get("accent"):
        title = title.replace(esc(slide["accent"]), f'<span class="accent">{esc(slide["accent"])}</span>', 1)
    light = layout == "cover"  # every other page carries his dark footer bar, as in his published images
    brand = brand or {"html": "", "name": "", "footer": ""}
    footer = slide.get("footer") or (brand["footer"] if light else "")
    if not footer and slide.get("source") and layout != "chart":  # no footer line: the source takes it, readable on a phone
        footer, slide = slide["source"] if BARE.match(slide["source"]) else f"Source: {slide['source']}", {**slide, "source": ""}
    source = slide["chart"]["source"] if layout == "chart" else slide.get("source")
    source = source if not source or BARE.match(source) else f"Source: {source}"
    size = fit_lines(source, 936, 24, 2, 14)[0] if layout == "chart" else footer_size(source, 515, 58, 24, 1.2)
    # the dark bar holds the closing line and the source under it: with a source the line gets less height, never the source less size
    bar = (1190, 62, 1254, 60) if source and layout != "chart" else (1192, 104, 1296, 22)
    said = footer_size(footer, box=bar[1] - 2)
    if bar[1] == 104:  # alone in the bar, the line stands in its middle, beside his name
        tall = min(104, round(lines(footer, said, 480) * said * 1.25) + 4)
        bar = (1245 - tall // 2, tall, *bar[2:])
    fields = {
        # The font folder goes in as a file URL (file:///C:/... on Windows); the path as text made a link no browser loads.
        "layout": layout, "mode": fmt + " light" * (slide.get("tone") == "light") + " once" * (slide.get("mark") == "once" and layout != "cover") + " signed" * (not footer and layout != "cover" and (not source or layout == "chart")), "font_dir": Path(font_dir).resolve().as_uri(),
        "title": title, "kicker": esc(slide.get("kicker")), "subtitle": esc(slide.get("subtitle")),
        "footer": esc(footer), "source": esc(source), "source_style": f"font-size:{size}px",
        "footer_style": f"font-size:{said}px",
        **dict(zip(("footer_top", "footer_h", "source_top", "source_h"), map(str, bar))),
        "page_number": f"{index + 1:02d} / {total:02d}", "brand": brand["html"], "name": esc(brand["name"]),
    }
    if layout in ("cover", "closing"):
        # his published covers: a big statement, often in capitals, one word in orange, fitted to the box
        caps = bool(slide.get("caps"))
        text = str(slide.get("title") or "")
        size, n = fit_lines(text.upper() if caps else text, 936, 120, 4, 60, heading=True, ls=-2)
        while size > 60 and n * size * 1.03 + 26 > 500:  # 26: padding plus the taller line an accent span makes (measured)
            size, n = size - 4, lines(text.upper() if caps else text, size - 4, 936, True, -2)
        # the statement and the line under it are one block in the middle of the page, never two texts with a hole between them
        ssize, sn = fit_lines(slide.get("subtitle"), 930, 48, 3, 34)
        title_h, sub_h = n * size * 1.03 + 26, sn * ssize * 1.3 + 8 if slide.get("subtitle") else 0
        room = (200 if slide.get("kicker") or fmt == "carousel" else 72, 1150)
        at = room[0] + max(0, (room[1] - room[0] - title_h - 68 - sub_h) * .44)
        fields.update({k: str(round(v)) for k, v in dict(title_top=at, title_h=title_h, bar_top=at + title_h + 26, subtitle_top=at + title_h + 68, subtitle_h=sub_h or 10).items()},
                      subtitle_style=f"font-size:{ssize}px")
        fields["title_style"] = f"font-size:{size}px" + (";text-transform:uppercase" if caps else "")
        sub = esc(slide.get("subtitle"))
        if slide.get("strong") and esc(slide["strong"]) in sub:
            sub = sub.replace(esc(slide["strong"]), f'<span class="strong">{esc(slide["strong"])}</span>', 1)
        fields["subtitle"] = sub
        fields["footer_w"] = "700" if fmt == "carousel" and layout == "cover" else "936"
    if layout in ("checklist", "list", "compare", "stats", "chart"):
        head, top = header(slide, layout, fmt)
        fields.update(head)
    if layout == "checklist":
        fields["items_html"] = checklist_rows(slide, top)
    elif layout == "list":
        fields["items_html"], fields["action_html"] = list_rows(slide, fmt, top)
    elif layout == "compare":
        fields["columns_html"], fields["items_html"] = compare_parts(slide, top)
    elif layout == "stats":
        fields["flow_html"], fields["tiles_html"] = stats_parts(slide, top)
    elif layout == "chart":
        fields["chart_svg"] = chart_svg(slide, top)
    if not (footer or source or brand["html"]):  # an empty dark bar says nothing
        template = BAR.sub("", template)
    for key, value in fields.items():
        template = template.replace("{{" + key + "}}", value)
    template = template.replace("</style>", MOODS + tinted(slide.get("tint")) + "</style>", 1)
    if slide.get("accent_only"):  # "orange only on X": numbers, flags, kicker and bar go to ink or grey (his ask, 4 Nov test)
        # his brand mark keeps its orange ".AI": it is his signature, not an accent (Cowork test 4 Nov turned it white)
        template = template.replace("</style>", ".kicker,.flag-label{color:var(--muted)!important}.number,.check-number{color:var(--ink)!important}"
                                                ".bar{background:var(--ink)!important}</style>", 1)
    return re.sub(r"\{\{[^}]*\}\}", "", template)


def overlaps(page, mode):
    """Pairs of visible text regions whose boxes intersect; regions overflow silently, so this is the only check."""
    boxes = []
    for cls, name, x, y, w, h, inner in REGION.findall(page):
        hidden = ("only-carousel" in cls and mode == "image") or ("only-image" in cls and mode == "carousel")
        if not hidden and re.sub(r"<[^>]+>", "", inner).strip():
            boxes.append((name or cls.split()[0], int(x), int(y), int(x) + int(w), int(y) + int(h)))
    return [(a[0], b[0]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]


# Both look at the whole page, or at one slide of it when they are given one.
OVERFLOW_JS = """(at) => [...(at || document).querySelectorAll('.region')].filter(e => {
  const st = getComputedStyle(e);
  return st.display !== 'none' && st.visibility !== 'hidden' && e.textContent.trim() &&
         (e.scrollHeight > e.clientHeight + 3 || e.scrollWidth > e.clientWidth + 3);
}).map(e => e.dataset.field || e.className).concat(
  (at ? [at] : [...document.querySelectorAll('.slide')]).flatMap(m => [...m.childNodes]).filter(n => n.nodeType === 3 && n.textContent.trim())
    .map(n => 'loose text on the slide: ' + n.textContent.trim().slice(0, 40)))"""


BOXES_JS = """(at) => [...(at || document).querySelectorAll('.region')].filter(e => {
  const st = getComputedStyle(e);
  return st.display !== 'none' && st.visibility !== 'hidden' && e.textContent.trim();
}).map(e => { const r = e.getBoundingClientRect(), o = at ? at.getBoundingClientRect() : {left: 0, top: 0};
  return {field: e.dataset.field || e.className.replace('region', '').trim().split(' ')[0] || 'text',
          text: e.textContent.replace(/\\s+/g, ' ').trim().slice(0, 120),
          x: Math.round(r.left - o.left), y: Math.round(r.top - o.top), w: Math.round(r.width), h: Math.round(r.height)}; })"""


def carousel_html(pages):
    css = re.search(r"<style>(.*?)</style>", pages[0], re.DOTALL).group(1)
    extra = "@page{size:1080px 1350px;margin:0}html,body{min-height:0}.slide+.slide{break-before:page}"
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{css}{extra}</style></head><body>'
            + "".join(re.search(r"<main.*?</main>", p, re.DOTALL).group(0) for p in pages) + "</body></html>")


def fallback(out, reason):
    shutil.copyfile(out / "slide-01.html", out / "visual.html")
    return 0, f"render: {reason}", []


def runs_out(spills):
    return 1, f"render: text runs out of its box on slide {spills[0][0]} in {spills[0][1]}", spills


def render(spec_path, outdir):
    code, said, _ = draw(spec_path, outdir)
    print(said)
    return code


def with_installed(out, pages, paths, fmt):
    """The pictures, made with a browser that is on this computer anyway, through shoot.py. Playwright is on none where nobody
    installed it, or it is there without its browser. What needs a live page is left out and said so."""
    import shoot
    browsers = shoot.installed()
    made, seen = 0, None
    with shoot.one_at_a_time():
        if browsers:  # one look at all slides together, for text the picture would cut off
            (out / "measure.html").write_text(carousel_html(pages), encoding="utf-8")
            look = "() => [...document.querySelectorAll('.slide')].map(at => ({spill: (%s)(at), boxes: (%s)(at)}))" % (OVERFLOW_JS, BOXES_JS)
            seen = next((x for _name, exe in browsers if (x := shoot.measure(exe, out / "measure.html", look, 1080, 1350))), None)
            (out / "measure.html").unlink()
            if spills := [(i, field) for i, slide in enumerate(seen or [], 1) for field in slide["spill"]]:
                return runs_out(spills)
        for path in paths:
            for _name, exe in browsers:
                if not shoot.shoot(exe, path, path.with_suffix(".png"), 1080, 1350):
                    made += 1
                    break
        if made == len(paths) and fmt == "carousel":
            (out / "carousel.html").write_text(carousel_html(pages), encoding="utf-8")
            for _name, exe in browsers:
                if not shoot.shoot(exe, out / "carousel.html", out / "carousel.pdf", 1080, 1350):
                    break
    if made == len(paths) and paths:
        (out / "boxes.json").write_text(json.dumps({p.with_suffix(".png").name: s["boxes"] for p, s in zip(paths, seen or [])}, indent=1), encoding="utf-8")
        return 0, f"rendered: {len(paths)} slides -> {out} (with {browsers[0][0]}{'' if seen else '; text running out of a box was not checked'})", []
    return fallback(out, "no picture could be made: no working Playwright, and shoot.py found no browser that works. Open visual.html in a browser and screenshot at 1080x1350")


def draw(spec_path, outdir):
    """(exit code, one line about it, the texts that do not fit as (slide, field))"""
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    if errs := validate(spec):
        return 1, f"spec: {errs[0]}", []
    out, slides, fmt = Path(outdir), spec["slides"], spec["format"]
    out.mkdir(parents=True, exist_ok=True)
    brand = find_brand(spec, spec_path)
    pages = [build_html(s, i, len(slides), LAYOUT_DIR, FONT_DIR, fmt, brand) for i, s in enumerate(slides)]
    paths = [out / f"slide-{i:02d}.html" for i in range(1, len(pages) + 1)]
    pages = [stamp(pg) for pg in pages]
    for i, (path, page) in enumerate(zip(paths, pages), 1):
        path.write_text(page, encoding="utf-8")
        if bad := overlaps(page, fmt):
            return 1, f"render: overlap on slide {i} between {bad[0][0]} and {bad[0][1]}", [(i, bad[0][0])]
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        return with_installed(out, pages, paths, fmt)
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except PlaywrightError:
            return with_installed(out, pages, paths, fmt)
        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
        boxes, spills = {}, []  # every text element's box per slide, so the pick page can let him point at it
        for i, path in enumerate(paths, 1):
            page.goto(path.resolve().as_uri())
            page.evaluate("document.fonts.ready")
            spills += [(i, field) for field in page.evaluate(OVERFLOW_JS)]  # the box check above cannot see text running out of its box
            if spills:
                continue
            page.screenshot(path=str(path.with_suffix(".png")), clip={"x": 0, "y": 0, "width": 1080, "height": 1350})
            boxes[path.with_suffix(".png").name] = page.evaluate(BOXES_JS)
        if spills:
            browser.close()
            return runs_out(spills)
        (out / "boxes.json").write_text(json.dumps(boxes, indent=1), encoding="utf-8")
        if fmt == "carousel":
            (out / "carousel.html").write_text(carousel_html(pages), encoding="utf-8")
            page.goto((out / "carousel.html").resolve().as_uri())
            page.pdf(path=str(out / "carousel.pdf"), prefer_css_page_size=True, print_background=True)
        browser.close()
    return 0, f"rendered: {len(paths)} slides -> {out}", []


def phone(outdir):
    """All pages at the size a phone shows them, in one picture. None when no browser here can make it."""
    import shoot
    out = Path(outdir)
    pages = sorted(out.glob("slide-*.png"))
    each, across = (360, min(3, len(pages))) if len(pages) > 1 else (640, 1)
    width, height = across * (each + 24) + 24, math.ceil(len(pages) / across) * (each * 5 // 4 + 24) + 24
    sheet = "".join(f'<img src="{p.name}">' for p in pages)
    style = (f'<!doctype html><meta charset="utf-8"><style>body{{margin:0;padding:24px;background:#9aa3b2;display:grid;grid-template-columns:repeat({across},{each}px);gap:24px}}'
                                    f'img{{width:{each}px;display:block}}</style>' + sheet)
    (out / "phone.html").write_text(style, encoding="utf-8")
    try:
        with shoot.one_at_a_time():
            for _name, exe in shoot.installed():
                if not shoot.shoot(exe, out / "phone.html", out / "phone.png", width, height):
                    return out / "phone.png"
        return None
    finally:
        (out / "phone.html").unlink(missing_ok=True)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(render(sys.argv[1], sys.argv[2]) if len(sys.argv) == 3 else __doc__.strip())
