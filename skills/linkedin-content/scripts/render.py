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


def find_brand(spec, spec_path=None):
    """The brand mark and author name: from the spec's "brand" ({"mark", "accent", "name"}), else from the footer line
    in brand.md in his LinkedIn folder (a parent of the spec, e.g. `Brand.AI | Author Name`). Nothing personal
    is built in; with neither, the pages carry no mark."""
    b = spec.get("brand") or {}
    if not b and spec_path:
        for d in Path(spec_path).resolve().parents:
            f = d / "brand.md"
            if f.exists():
                m = BRAND_FOOTER.search(f.read_text(encoding="utf-8"))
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


def row_card(y, content_h, room):
    """A white card behind one row, from 48 to 1032 across. It holds no text, so the overlap check and the
    pointing boxes pass it by. `room` is the free space to the next row: the card never reaches into it."""
    pad = max(3, min(16, room / 2 - 4))
    return region("row-card", 48, y - pad, 984, content_h + 2 * pad)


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
            if tiles and (not 2 <= len(tiles) <= 4 or any(
                    not str(t.get("value") or "").strip() or not isinstance(t.get("label"), str) for t in tiles)):
                errs.append(f"stats needs 2 to 4 tiles, each with value and label{at}")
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
    top = (200 if check else 224) if fmt == "carousel" else (56 if check else 62)
    base, lh, pad, tail = (72, 1.1, 6, 22) if check else (64, 1.07, 10, 53)
    size, n = fit_lines(s.get("title"), 936, base, 3, 44, heading=True, ls=-2 if check else -1.8)
    title_h = pad + n * size * lh + tail
    bar, sub = top + title_h + (4 if check else 16), top + title_h + (18 if check else 44)
    # the subtitle is measured too, at most two lines; it used to get a fixed box and could run out of it
    sbase, slh = (32, 1.25) if check else (38, 1.3)
    ssize, sn = fit_lines(s.get("subtitle"), 936, sbase, 2, 24)
    sub_h = max((84 if layout in ("stats", "chart") else 44) if check else 52, sn * ssize * slh + 6) if s.get("subtitle") else 0
    content = sub + sub_h + (16 if check else 22) if s.get("subtitle") else bar + (30 if check else 40)
    fields = {"title_top": top, "title_h": title_h, "title_style": f"font-size:{size}px", "bar_top": bar,
              "subtitle_h": sub_h, "subtitle_style": f"font-size:{ssize}px",
              "subtitle_top": sub, "kicker_top": 126 if fmt == "carousel" else 20, "kicker_h": 58 if fmt == "carousel" else 34}
    return {k: str(round(v)) if isinstance(v, (int, float)) else v for k, v in fields.items()}, content


def checklist_rows(s, top):
    items, n = s["items"], len(s["items"])
    k = 3 if n == 1 else 0 if n > 5 else 2 if n <= 3 else 1  # dense, roomy, large, and xl for a one-item page
    tag, avail = ("dense", "roomy", "large", "xl")[k], 1158 - top
    flag_h, gap = (31, 42, 48, 56)[k], (8, 24, 32, 0)[k]
    for shrink in (0, 4, 8):
        rows = []
        for it in items:
            # the title is measured too: a long one wraps to two lines and pushes the body down (it used to overlap it)
            ts, tl = fit_lines(it.get("title"), 850, (36, 44, 54, 64)[k] - shrink, (2, 2, 2, 3)[k], 28, heading=True)
            title_h = (2 if k == 0 else 5) + tl * ts * 1.2 + 2
            body_top = title_h + (2, 2, 4, 16)[k]
            size, ln = fit_lines(it.get("body"), 850, (24, 32, 38, 46)[k] - shrink, (1, 2, 2, 3)[k], 20)
            fs, fl = fit_lines("RED FLAG  " + str(it.get("flag") or ""), 850, (24, 30, 34, 40)[k] - shrink, (1, 1, 1, 2)[k], 20)
            flag_h = max(flag_h, fl * fs * 1.3 + 4)
            body_h = ln * size * 1.28 + 4
            rows.append((size, body_h, fs, body_top + body_h + ((2, 8, 12, 28)[k] + flag_h if it.get("flag") else 0) + gap,
                         ts, title_h, body_top, flag_h))
        if (total := sum(r[3] for r in rows)) <= avail:
            break
    cut = min(gap - 4, max(0, total - avail) / n)
    # rows start under the title and the spare height is shared between the rows, so the list fills the page
    # (a short title once left a band under it, then a band above the footer; Cowork tests 4 Nov)
    spare = max(0, avail - total)
    y, out = top + (spare / 2 if n == 1 else min(spare, 24)), []
    spread = 0
    if n > 1:
        spread = min((spare - min(spare, 24)) / n, 60)
        rows = [(*r[:3], r[3] + spread, *r[4:]) for r in rows]
    for i, (it, (size, body_h, fs, step, ts, title_h, body_top, flag_h)) in enumerate(zip(items, rows)):
        step, nm = step - cut, f"row{i + 1}-"
        out.append(row_card(y, step - (gap - cut) - spread, gap - cut + spread))
        out.append(region(f"number check-number {tag}", 72, y - 2, (76, 76, 84, 84)[k], (84, 84, 92, 100)[k],
                          f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        out.append(region(f"item-title check-title {tag}", 158, y, 850, title_h, it.get("title"),
                          more=f"font-size:{ts}px", name=nm + "title"))
        out.append(region(f"item-body check-body {tag}", 158, y + body_top, 850, body_h, it.get("body"),
                          more=f"font-size:{size}px", name=nm + "body"))
        if it.get("flag"):
            label = f'<span class="flag-label">{esc(it.get("flag_label") or "RED FLAG")}</span> {esc(it["flag"])}'
            out.append(region(f"check-flag {tag}", 158, y + body_top + body_h + (2, 8, 12, 28)[k], 850, flag_h, label,
                              raw=True, more=f"font-size:{fs}px", name=nm + "flag"))
        if i < n - 1:
            out.append(region("line", 72, y + step - (gap + spread) / 2, 936, 1))  # centred in the widened gap
        y += step
    return "".join(out)


def list_rows(s, fmt, top):
    items, n, action = s["items"], len(s["items"]), s.get("action")
    action_h = 60 + 52 * len(action["items"]) if action else 0
    avail = 1120 - (action_h + 24 if action_h else 0) - top  # the dark footer bar sits at 1170 in both formats, as in his images
    for base in (38, 34, 30):
        rows = []
        for it in items:
            big = n == 1  # one point on a page: large type, like the one-item checklist
            ts, tl = fit_lines(it.get("title"), 850, 56 if big else 36, 3 if big else 2, 28, heading=True)
            bs, bl = fit_lines(it.get("body"), 850, base + 8 if big else base, 4 if big else 3, 24)
            title_h, body_h, note_h = tl * ts * 1.18 + 5, bl * bs * 1.3 + 2, 50 if it.get("note") else 0
            rows.append((ts, title_h, bs, body_h, note_h, title_h + 6 + body_h + note_h + 24))
        if (total := sum(r[5] for r in rows)) <= avail:
            break
    y, out, box = top + max(0, (avail - total) / 2), [], []
    for i, (it, (ts, title_h, bs, body_h, note_h, step)) in enumerate(zip(items, rows)):
        nm = f"row{i + 1}-"
        out.append(row_card(y, step - 24, 24))
        if it.get("n", i + 1):  # "n": 0 shows no number, for a page that is not part of a sequence
            out.append(region("number", 72, y + 2, 64, 70, f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        out.append(region("item-title", 158, y, 850, title_h, it.get("title"), more=f"font-size:{ts}px", name=nm + "title"))
        out.append(region("item-body", 158, y + title_h + 6, 850, body_h, it.get("body"), more=f"font-size:{bs}px",
                          name=nm + "body"))
        if note_h:
            out.append(region("item-note", 158, y + title_h + 12 + body_h, 850, 44, it["note"], name=nm + "note"))
        if i < n - 1:
            out.append(region("line", 72, y + step - 12, 936, 1))
        y += step
    if action:
        ay = 1120 - action_h
        box.append(region("action-bg", 72, ay, 936, action_h))
        box.append(region("action-title", 96, ay + 14, 888, 32, action["title"], name="action-title"))
        for i, a in enumerate(action["items"]):
            box.append(region("action-label", 96, ay + 56 + i * 52, 170, 40, a["label"], name=f"action{i + 1}-label"))
            box.append(region("action-text", 276, ay + 56 + i * 52, 700, 40, a["text"], name=f"action{i + 1}-text"))
    return "".join(out), "".join(box)


def compare_parts(s, top):
    cols, items, n, result = s["columns"], s["items"], len(s["items"]), s.get("result")
    result = {"label": "RESULT", "left": "", "right": result} if isinstance(result, str) else result
    hi, tag = next((i for i, c in enumerate(cols) if c.get("on")), -1), "dense" if n > 5 else "large" if n <= 2 else "roomy"
    lx, lw, xs, cw, head = 72, 206, (290, 658), 350, top + 4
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
    for i, it in enumerate(items):
        y, nm = rows_top + i * step, f"row{i + 1}-"
        rows.append(region("row-card", 48, y - 8, 984, step - 8))  # each compared row on its own card
        rows.append(region("cmp-num", lx, y + 4, lw, 24, f"{int(it.get('n', i + 1)):02d}", name=nm + "number"))
        rows.append(region(f"cmp-label {tag}", lx, y + 28, lw, step - 31, it.get("label") or it.get("title"), name=nm + "label"))
        for j, (side, x) in enumerate(zip(("left", "right"), xs)):
            rows.append(region(f"cmp-cell {tag}" + (" on" if j == hi else ""), x + 16, y + 8, cw - 32, step - 18, it[side],
                               name=nm + side))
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


def stats_parts(s, top):
    flow, tiles, y = s.get("flow") or [], s.get("tiles") or [], top
    flow_h = 150 if flow else 0
    tile_h = 270 if any(t.get("source") for t in tiles) else 240
    spare = max(0, 1150 - y - flow_h - tile_h)
    gap_y, fl, tl = min(90, max(30, spare / (3 if flow else 2))), [], []
    y += gap_y
    if flow:
        n, aw = len(flow), 56
        w = (936 - aw * (n - 1)) / n
        for i, step in enumerate(flow):
            text, on = (step.get("text"), step.get("on")) if isinstance(step, dict) else (step, False)
            x, cls = 72 + i * (w + aw), " on" if on else ""
            fl.append(region("flow-bg" + cls, x, y, w, flow_h))
            fl.append(region("flow-lines" + cls, x + 20, y + 20, w - 40, flow_h - 40, text, name=f"step{i + 1}"))
            if i < n - 1:
                fl.append(region("flow-arrow", x + w, y + flow_h / 2 - 40, aw, 80, "→"))
        y += flow_h + gap_y
    if tiles:
        n, gap = len(tiles), 24
        w = (936 - gap * (n - 1)) / n
        for i, t in enumerate(tiles):
            x, on, nm = 72 + i * (w + gap), " on" if t.get("on") else "", f"tile{i + 1}-"
            tl.append(region("tile-bg" + on, x, y, w, tile_h))
            tl.append(region(f"tile-value n{n}" + on, x + 18, y + 14, w - 36, 86, t["value"], name=nm + "value"))
            tl.append(region("tile-label" + on, x + 18, y + 104, w - 36, tile_h - (150 if t.get("source") else 118),
                             t["label"], name=nm + "label"))
            if t.get("source"):
                tl.append(region("tile-source" + on, x + 18, y + tile_h - 42, w - 36, 30, t["source"], name=nm + "source"))
    return "".join(fl), "".join(tl)


def chart_svg(s, top):
    c, unit, data = s["chart"], s["chart"].get("unit") or "", s["chart"]["series"]
    w, h, vmax = 936, 1092 - top, max(d["value"] for d in data) or 1

    def fmt(v):
        return (f"{int(v):,}" if float(v).is_integer() else f"{v:,.1f}") + unit

    def text(x, y, t, size, anchor, heading=False, fill="var(--ink)"):
        font = 'font-family="Heading" font-weight="800"' if heading else 'font-family="Body"'
        return (f'<text x="{x:.0f}" y="{y:.0f}" {font} font-size="{size}" fill="{fill}" '
                f'text-anchor="{anchor}" dominant-baseline="central">{esc(t)}</text>')

    parts = [f'<svg class="chart-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">']
    if c["type"] == "bar":
        row, x0 = h / len(data), 330
        span, bh = w - x0 - 150, row * 0.62
        for i, d in enumerate(data):
            y, bw = i * row + (row - bh) / 2, d["value"] / vmax * span
            fill = "var(--accent)" if d.get("on") else GREY
            parts.append(f'<rect x="{x0}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="6" fill="{fill}"/>')
            parts.append(text(x0 - 16, y + bh / 2, d["label"], 30, "end"))
            parts.append(text(x0 + bw + 14, y + bh / 2, fmt(d["value"]), 34, "start", heading=True))
        parts.append(f'<line x1="{x0}" y1="0" x2="{x0}" y2="{h}" stroke="var(--line)" stroke-width="2"/>')
    else:
        plot_h, col = h - 144, w / len(data)
        bw, base = col * 0.62, h - 64
        for i, d in enumerate(data):
            bh, x = d["value"] / vmax * plot_h, i * col + (col - bw) / 2
            fill = "var(--accent)" if d.get("on") else GREY
            parts.append(f'<rect x="{x:.0f}" y="{base - bh:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="6" fill="{fill}"/>')
            parts.append(text(x + bw / 2, base - bh - 30, fmt(d["value"]), 56 if len(data) <= 3 else 38, "middle", True))
            parts.append(text(x + bw / 2, base + 32, d["label"], 28, "middle"))
        parts.append(f'<line x1="0" y1="{base}" x2="{w}" y2="{base}" stroke="var(--line)" stroke-width="2"/>')
    parts.append("</svg>")
    return region("chart", 72, top, w, h, "".join(parts), raw=True, name="chart")


def footer_size(text, width=480, box=82):
    """Largest size from 32 down whose wrapped lines fit the footer bar's 84 px text box (480: slack for the bold weight)."""
    for size in range(32, 17, -2):
        if lines(text, size, width) * size * 1.25 <= box:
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
        footer, slide = f"Source: {slide['source']}", {**slide, "source": ""}
    source = slide["chart"]["source"] if layout == "chart" else slide.get("source")
    source = f"Source: {source}" if source else ""
    size = fit_lines(source, 936, 22, 2, 14)[0] if layout == "chart" else fit_lines(source, 525, 17, 2, 12)[0]
    fields = {
        # The font folder goes in as a file URL (file:///C:/... on Windows); the path as text made a link no browser loads.
        "layout": layout, "mode": fmt, "font_dir": Path(font_dir).resolve().as_uri(),
        "title": title, "kicker": esc(slide.get("kicker")), "subtitle": esc(slide.get("subtitle")),
        "footer": esc(footer), "source": esc(source), "source_style": f"font-size:{size}px",
        "footer_style": f"font-size:{footer_size(footer)}px",
        "page_number": f"{index + 1:02d} / {total:02d}", "brand": brand["html"], "name": esc(brand["name"]),
    }
    if layout in ("cover", "closing"):
        # his published covers: a big statement, often in capitals, one word in orange, fitted to the box
        caps = bool(slide.get("caps"))
        text = str(slide.get("title") or "")
        size, n = fit_lines(text.upper() if caps else text, 936, 120 if caps else 96, 4, 60, heading=True, ls=-2)
        while size > 60 and n * size * 1.03 + 26 > 470:  # 26: padding plus the taller line an accent span makes (measured)
            size, n = size - 4, lines(text.upper() if caps else text, size - 4, 936, True, -2)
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
    for key, value in fields.items():
        template = template.replace("{{" + key + "}}", value)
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


OVERFLOW_JS = """() => [...document.querySelectorAll('.region')].filter(e => {
  const st = getComputedStyle(e);
  return st.display !== 'none' && st.visibility !== 'hidden' && e.textContent.trim() &&
         (e.scrollHeight > e.clientHeight + 3 || e.scrollWidth > e.clientWidth + 3);
}).map(e => e.dataset.field || e.className).concat(
  [...document.querySelectorAll('.slide')].flatMap(m => [...m.childNodes]).filter(n => n.nodeType === 3 && n.textContent.trim())
    .map(n => 'loose text on the slide: ' + n.textContent.trim().slice(0, 40)))"""


BOXES_JS = """() => [...document.querySelectorAll('.region')].filter(e => {
  const st = getComputedStyle(e);
  return st.display !== 'none' && st.visibility !== 'hidden' && e.textContent.trim();
}).map(e => { const r = e.getBoundingClientRect();
  return {field: e.dataset.field || e.className.replace('region', '').trim().split(' ')[0] || 'text',
          text: e.textContent.replace(/\\s+/g, ' ').trim().slice(0, 120),
          x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height)}; })"""


def carousel_html(pages):
    css = re.search(r"<style>(.*?)</style>", pages[0], re.DOTALL).group(1)
    extra = "@page{size:1080px 1350px;margin:0}html,body{min-height:0}.slide+.slide{break-before:page}"
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{css}{extra}</style></head><body>'
            + "".join(re.search(r"<main.*?</main>", p, re.DOTALL).group(0) for p in pages) + "</body></html>")


def fallback(out, reason):
    shutil.copyfile(out / "slide-01.html", out / "visual.html")
    print(f"render: {reason}")
    return 0


def render(spec_path, outdir):
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    if errs := validate(spec):
        print(f"spec: {errs[0]}")
        return 1
    out, slides, fmt = Path(outdir), spec["slides"], spec["format"]
    out.mkdir(parents=True, exist_ok=True)
    brand = find_brand(spec, spec_path)
    pages = [build_html(s, i, len(slides), LAYOUT_DIR, FONT_DIR, fmt, brand) for i, s in enumerate(slides)]
    paths = [out / f"slide-{i:02d}.html" for i in range(1, len(pages) + 1)]
    pages = [stamp(pg) for pg in pages]
    for i, (path, page) in enumerate(zip(paths, pages), 1):
        path.write_text(page, encoding="utf-8")
        if bad := overlaps(page, fmt):
            print(f"render: overlap on slide {i} between {bad[0][0]} and {bad[0][1]}")
            return 1
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        # No Playwright on this computer (it is on none where nobody installed it). The pictures are made with a
        # browser that is already there, through shoot.py. What needs a live page is left out and said so.
        import shoot
        browsers = shoot.installed()
        made = 0
        with shoot.one_at_a_time():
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
            (out / "boxes.json").write_text("{}", encoding="utf-8")
            print(f"rendered: {len(paths)} slides -> {out} (with {browsers[0][0]}; text running out of a box was not checked)")
            return 0
        return fallback(out, "no picture could be made: no Playwright, and shoot.py found no browser that works. Open visual.html in a browser and screenshot at 1080x1350")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except PlaywrightError:
            return fallback(out, "chromium missing, run: python3 -m playwright install chromium")
        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
        boxes = {}  # every text element's box per slide, so the pick page can let him point at it
        for i, path in enumerate(paths, 1):
            page.goto(path.resolve().as_uri())
            page.evaluate("document.fonts.ready")
            if spill := page.evaluate(OVERFLOW_JS):  # the box check above cannot see text running out of its box
                browser.close()
                print(f"render: text runs out of its box on slide {i} in {spill[0]}")
                return 1
            page.screenshot(path=str(path.with_suffix(".png")), clip={"x": 0, "y": 0, "width": 1080, "height": 1350})
            boxes[path.with_suffix(".png").name] = page.evaluate(BOXES_JS)
        (out / "boxes.json").write_text(json.dumps(boxes, indent=1), encoding="utf-8")
        if fmt == "carousel":
            (out / "carousel.html").write_text(carousel_html(pages), encoding="utf-8")
            page.goto((out / "carousel.html").resolve().as_uri())
            page.pdf(path=str(out / "carousel.pdf"), prefer_css_page_size=True, print_background=True)
        browser.close()
    print(f"rendered: {len(paths)} slides -> {out}")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(render(sys.argv[1], sys.argv[2]) if len(sys.argv) == 3 else __doc__.strip())
