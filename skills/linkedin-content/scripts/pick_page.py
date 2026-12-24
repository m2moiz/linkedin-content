#!/usr/bin/env python3
"""Write one self-contained pick page (HTML) from a small JSON spec.

Usage: pick_page.py <spec.json> <out.html>

One page per screen the author sees, in four stages: plan the week (the direction, then a day's three ideas),
drafts (three texts shown as LinkedIn posts, then the polished one), visual assets (a tab per format, three
variants in the drawn one) and finished posts (the post as it will look, with what he needs to post it).
Every page has the same frame: the stage bar on top (five stages, refining between drafts and visual assets), the week's days on the left with their status for this
stage, one white sheet that fits the window. A long text or a tall image scrolls inside its own box; the page
does not scroll on a desktop window. Every element carries its resting style inline, so the page is fully
styled where a preview drops <style> blocks (Cowork on Windows); hover, focus and narrow widths live in the
<style> block for browsers. Images are inlined. Nothing is loaded from the network.

Spec (plain text everywhere; escaped here):
  title     "Monday · three drafts"                              (required)
  sub       one line under the title                             (optional)
  stage     "plan" | "drafts" | "refining" | "visual" | "finished"  (optional; the stage bar)
  stage_note  a few words on where in the stage, e.g. "Monday"   (optional)
  steps     the rail: [{"label":"Direction","state":"done","href":"direction.html"},
             {"label":"Mon","num":"9","note":"What great looks like","badge":"3 drafts","state":"now","href":"..."}]
              (a step with a num is a calendar tile: weekday, date, the day's theme, and its status for this stage
              in "badge"; without a num a small tile with a check, dot or hollow mark; href makes it a link)
  rail_title  small-caps line above the rail, e.g. "Week of 9 November"
  author    {"name":"Author Name","headline":"...","photo":"path"} for the LinkedIn preview; headline and photo
              come from his folder and are left out when it has none (required with drafts, refining, package)
  table     {"head":[...],"rows":[[...],...],"change":true}      (the week's direction; change adds a Change button per row)
  options   2 or 3 of {"hook":"...", "recommended":true (exactly one; shown first as 1),
              "label":"checklist" (shape or layout), "lines":[["Why now","..."],["You add","..."]],
              "text":"full post text" (shown as a LinkedIn post, cut at "...more" about where LinkedIn cuts it),
              "image":"path.png", "format":"infographic" (with formats), "meta":"pill · pill",
              "file":"visual-1/slide-01.png", "needs":"one question for him",
              "sources":[["SAP Community, 6 Jul 2026","https://..."],["Your Radar, 25 Oct digest",""]] (links he can open),
              "open":"/abs/path/carousel.pdf" (an "Open full size" link under the visual),
              "reason":"why this alternative is worth a look, only from facts on its card"}
  why       one line, why the recommended option                 (required with options)
  formats   visual assets: [{"key":"infographic","label":"Infographic","recommended":true,"reason":"...",
              "phrase":"infographic","note":"a fact from his folder about this format","none":false}]
              (exactly one recommended; a format with options is drawn, the others say which word to type;
              "none":true is the text-only tab)
  refining  the picked draft through its rounds: {"before": the draft as picked, "after": the refined text,
              "facts":[["claim as written","source with date","checked|open"]], "first_comment": text,
              "rounds":[{"title","result","chip","warn":bool,"open":bool,"score":{...},"notes":[...],"changes":[[before, after]]}],
              "ask_you","ask_why"}  (stage "refining"; the text on the left, the rounds and his comments on the right)
  score     on an option or a round: {"total":7.5,"bar":7,"parts":[["the opening line",7],...],"note":"..."}, said in words
  package   the finished post: {"post","first_comment","image","image_file","ask_you","ask_why",
              "steps":[...],"checks":[[text,"ok|warn"]],"not_checked"}
  applied   [["Days, not hours.", "Your correction of 29 October"], ...]  (max 4; the notes box)
  applied_what  what the notes shaped: "these ideas" (default), "these drafts", "these visuals", "this plan"
  ask, ask_note, commands  the phrases he can type, as copy buttons in the rail ("another three", "go")
  foot      one line                                              (optional)
"""

from __future__ import annotations

import his_text
import post_review
from board_state import unanswered
import base64
import difflib
import html
import json
import mimetypes
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "pick"
STYLE_SHEET = ASSETS / "pick.css"
FONTS = ASSETS / "fonts.css"  # self-hosted Source Serif 4 and Source Sans 3, embedded; browsers only

# Tokens. The same values are written inline and used by pick.css.
DESK, PAPER, PANEL, INK, INK2, INK3 = "#ECEEF1", "#FFFFFF", "#F1F5F8", "#1B1F27", "#4A5160", "#5F6773"
RULE, ACCENT, FIELD, AMBER_BG, AMBER = "#D8DDE3", "#1F5F8B", "#F7F8FA", "#FFF4E0", "#7A4E00"
FONT = "'Source Sans 3', 'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Arial, sans-serif"
SERIF = "'Source Serif 4 Display', 'Source Serif Pro', Georgia, 'Times New Roman', serif"
LI_FONT = "-apple-system, system-ui, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"  # LinkedIn's own stack
SERIF_I = "'Source Serif 4 Text', 'Source Serif Pro', Georgia, 'Times New Roman', serif"

# Resting styles, inlined on every element (class names match pick.css).
S = {
    # the frame: one window, nothing scrolls but the box that holds a long text or a tall image
    "page": "height:100vh;box-sizing:border-box;margin:0;padding:20px 28px;display:grid;grid-template-columns:230px minmax(0,1fr);gap:24px",
    "page-norail": "grid-template-columns:minmax(0,1100px);justify-content:center",
    "rail": f"align-self:start;display:flex;flex-direction:column;gap:6px;max-height:calc(100vh - 100px);overflow:auto;"
            f"background:{PAPER};border-radius:14px;padding:14px 8px 16px;box-sizing:border-box;"
            "box-shadow:0 1px 2px rgba(27,31,39,0.06),0 12px 32px rgba(27,31,39,0.08)",
    "rail-with-stages": "margin-top:60px",  # level with the sheet, which sits under the stage bar
    "tile": f"display:grid;grid-template-columns:40px 1fr;gap:0 10px;align-items:center;padding:8px 12px;border-radius:12px;text-decoration:none;border:1.5px solid {RULE};color:{INK3}",
    "tile-num": f"font-family:{SERIF};font-size:30px;line-height:1;font-weight:600",
    "tile-badge": "text-transform:none;letter-spacing:0;font-size:13px",
    "page-col": "min-width:0;min-height:0;display:flex;flex-direction:column",
    "sheet": f"container-type:inline-size;flex:1 1 auto;min-height:0;overflow:auto;display:flex;flex-direction:column;"
             f"background:{PAPER};border-radius:14px;padding:26px 36px 22px;box-sizing:border-box;"
             "box-shadow:0 1px 2px rgba(27,31,39,0.06),0 12px 32px rgba(27,31,39,0.08);min-width:0",
    "h1": f"font-family:{SERIF};font-size:30px;line-height:1.15;font-weight:600;letter-spacing:-0.005em;margin:0 0 6px",
    "sub": f"font-size:17px;color:{INK2};margin:0 0 16px;max-width:60em",
    "fill": "flex:1 1 auto;min-height:0;display:flex;flex-direction:column",
    "tablewrap": "flex:1 1 auto;min-height:0;overflow:auto",
    "car": "position:relative;flex:1 1 auto;min-height:0;display:flex;flex-direction:column",
    "track": "position:relative;flex:1 1 auto;min-height:0;display:flex;gap:16px;overflow-x:auto;scroll-snap-type:x mandatory;align-items:stretch;padding:2px 0 4px",
    "pager": f"display:flex;align-items:center;justify-content:center;gap:14px;margin:10px 0 0;font-family:{FONT}",
    "card": f"background:{PAPER};border:1px solid {RULE};border-radius:12px;padding:22px 26px 24px;display:flex;flex-direction:column;gap:12px;overflow:auto;min-height:0;box-sizing:border-box",
    "card-img": f"display:block;max-width:100%;width:auto;height:auto;max-height:calc(100vh - 430px);border:1px solid {RULE};border-radius:6px",
    # an option with a text or an image: what it is on one side, the thing itself on the other
    # side by side without the stylesheet: flex-wrap sets the post or image left of what it is when there is room
    # and stacks them when there is not (the container query this replaced lived in <style>, which Cowork may drop)
    "split": "display:flex;flex-wrap:wrap;gap:20px 32px;align-items:flex-start",
    "split-img": "flex:1 1 auto;min-height:0;align-items:stretch;flex-wrap:wrap",
    "split-info": "flex:1 1 280px;display:flex;flex-direction:column;gap:12px;min-width:0;position:sticky;top:0;padding-top:6px;"
                  "max-height:calc(100vh - 300px);overflow:auto",
    "split-media": "flex:1 1 420px;max-width:555px;min-width:0;order:-1",
    "link": f"color:{ACCENT};font-family:{FONT};font-size:15px;font-weight:600;text-underline-offset:3px",
    # the LinkedIn preview: the feed's own proportions, type and colours, from his files only
    "li": f"background:#FFFFFF;border-radius:8px;box-shadow:0 0 0 1px rgba(0,0,0,0.10),0 2px 8px rgba(0,0,0,0.05);font-family:{LI_FONT};"
          "color:rgba(0,0,0,0.9);max-width:555px;overflow:hidden;flex-shrink:0",
    "li-head": "display:flex;gap:8px;padding:12px 16px 0;align-items:flex-start",
    "li-av": "width:48px;height:48px;border-radius:50%;flex:0 0 48px;object-fit:cover;background:#DCE6F0;color:#38434F;"
             "display:flex;align-items:center;justify-content:center;font-size:17px;font-weight:600",
    "li-who": "display:flex;flex-direction:column;min-width:0",
    "li-name": "font-size:14px;font-weight:600;line-height:20px",
    "li-sub": "font-size:12px;line-height:16px;color:rgba(0,0,0,0.6);display:flex;align-items:center;gap:4px",
    "li-text": "padding:8px 16px 4px;font-size:14px;line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere",
    "li-sum": "display:block;list-style:none;cursor:pointer;position:relative",
    "li-clamp": "max-height:60px;overflow:hidden;padding-bottom:0;margin-bottom:4px",  # three 20 px lines, no ellipsis
    "li-more": "position:absolute;right:16px;bottom:0;padding:0 0 0 32px;line-height:20px;font-size:14px;color:rgba(0,0,0,0.6);"
               "background:linear-gradient(90deg,rgba(255,255,255,0),#FFFFFF 28px)",
    "li-img": "display:block;width:100%;height:auto;margin:8px 0 0",
    "li-ask": f"background:{AMBER_BG};color:{AMBER};font-weight:600;border-radius:4px;padding:1px 4px",
    "li-doc": "margin:8px 0 0;padding:8px 16px;background:#1D2226;color:#FFFFFF;font-size:14px;font-weight:600",
    # a carousel, one page at a time
    "pv": "height:100%;display:flex;flex-direction:column;align-items:center;min-height:0",
    "pv-stage": "flex:1 1 auto;min-height:0;display:flex;justify-content:center;align-items:flex-start;width:100%",
    "pv-bar": "flex:none;display:flex;align-items:center;gap:12px;margin:8px 0 0",
    "pv-btn": f"width:34px;height:34px;border-radius:50%;border:1px solid {RULE};background:{PAPER};"
              f"color:{INK};display:inline-flex;align-items:center;justify-content:center;cursor:pointer",
    "pv-prev": "",
    "pv-next": "",
    "pv-count": f"font-family:{FONT};font-size:14px;font-weight:600;color:{INK2};font-variant-numeric:tabular-nums;min-width:3.2em;text-align:center",
    "li-acts": "display:flex;justify-content:space-around;border-top:1px solid rgba(0,0,0,0.08);margin:8px 12px 0;padding:2px 0 4px",
    "li-act": "display:inline-flex;align-items:center;gap:6px;padding:10px 8px;font-size:14px;font-weight:600;color:rgba(0,0,0,0.6)",
    # visual assets: one tab per format
    "fmt": "flex:1 1 auto;min-height:0;display:flex;flex-direction:column",
    "tabs": f"display:flex;gap:4px;flex-wrap:wrap;margin:0 0 12px;padding:4px;background:{PANEL};border-radius:12px;align-self:flex-start",
    "tab": f"display:inline-flex;align-items:center;gap:7px;font-family:{FONT};font-size:15px;font-weight:600;padding:8px 14px;border-radius:9px;"
           f"border:0;background:transparent;color:{INK2};cursor:pointer;line-height:1.2",
    "tab-on": f"display:inline-flex;align-items:center;gap:7px;font-family:{FONT};font-size:15px;font-weight:600;padding:8px 14px;border-radius:9px;"
              f"border:0;background:{PAPER};color:{INK};cursor:pointer;line-height:1.2;box-shadow:0 1px 2px rgba(27,31,39,0.08),0 4px 10px rgba(27,31,39,0.06)",
    "tab-star": f"color:{ACCENT};display:inline-flex",
    "fpanel": "flex:1 1 auto;min-height:0;display:flex;flex-direction:column",
    "fmt-why": f"font-family:{SERIF_I};font-style:italic;font-size:17px;line-height:1.45;margin:0 0 12px;color:{INK}",
    "empty": f"flex:1 1 auto;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:12px;padding:32px 36px;"
             f"border:1.5px dashed {RULE};border-radius:12px;background:{FIELD}",
    "empty-title": f"font-family:{SERIF};font-size:24px;font-weight:600;margin:0",
    "empty-p": f"font-family:{FONT};font-size:17px;line-height:1.5;color:{INK2};margin:0;max-width:34em",
    # the finished post: the preview on one side, what he needs to post it on the other
    "pk": "flex:1 1 auto;min-height:0;display:flex;gap:24px;align-items:stretch",  # wraps only on narrow screens (pick.css)
    "pk-preview": "flex:1 1 420px;max-width:555px;min-width:0",
    "pk-side": "flex:1 1 280px;min-width:0",
    "pk-col": "min-height:0;overflow:auto;padding:2px 4px 2px 2px;display:flex;flex-direction:column;gap:14px",
    "ul": f"margin:0;padding:0 0 0 20px;font-family:{FONT};font-size:16px;line-height:1.5;display:grid;gap:6px;color:{INK}",
    "applied": f"margin:12px 0 0;font-family:{FONT};font-size:15px;color:{INK2}",
    "foot": f"margin:10px 0 0;font-size:14px;color:{INK3};max-width:60em",
    "body": f"margin:0;background:{DESK};color:{INK};font-family:{FONT};font-size:18px;line-height:1.5;"
            "-webkit-font-smoothing:antialiased",
    "rail-title": f"font-family:{SERIF};font-variant-caps:small-caps;font-size:17px;font-weight:600;letter-spacing:0.03em;color:{INK3};padding:0 10px 6px",
    "rail-item": f"display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:12px;font-size:15px;text-decoration:none;color:{INK3};border:1.5px solid {RULE}",
    "rail-item-done": f"color:{INK};background:{PAPER}",
    "rail-item-now": f"background:{ACCENT};border-color:{ACCENT};color:{PAPER};font-weight:600",
    "tile-done": f"background:{PAPER};color:{INK}",
    "tile-now": f"background:{ACCENT};border-color:{ACCENT};color:{PAPER};box-shadow:0 6px 16px rgba(27,31,39,0.16)",
    "tile-kicker": f"font-family:{FONT};font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:{INK3}",
    "tile-kicker-now": "color:rgba(255,255,255,0.85)",
    "tile-note": f"font-family:{FONT};font-size:14px;line-height:1.25",
    "rail-mark": "width:22px;height:22px;border-radius:50%;border:1.5px solid #B9C0C8;display:inline-flex;align-items:center;justify-content:center;flex:0 0 22px;box-sizing:border-box",
    "rail-mark-done": f"background:{ACCENT};border-color:{ACCENT};color:{PAPER}",
    "rail-mark-now": f"border:2px solid {ACCENT}",
    "rail-dot": f"width:8px;height:8px;border-radius:50%;background:{ACCENT};display:block",
    # the stage bar (accepted live, 4 Nov 2026): the whole flow as chevron steps, the current one in accent
    "stages": f"display:flex;margin:0 0 14px;font-family:{FONT};filter:drop-shadow(0 1px 1px rgba(27,31,39,0.06))",
    "stage": f"flex:1 1 0;min-width:0;padding:12px 10px 12px 26px;background:{PAPER};color:{INK3};font-size:15px;white-space:nowrap;"
             "overflow:hidden;text-overflow:ellipsis;margin-left:-8px;"
             "clip-path:polygon(0 0,calc(100% - 14px) 0,100% 50%,calc(100% - 14px) 100%,0 100%,14px 50%)",
    "stage-first": "margin-left:0;padding-left:16px;border-radius:10px 0 0 10px;"
                   "clip-path:polygon(0 0,calc(100% - 14px) 0,100% 50%,calc(100% - 14px) 100%,0 100%)",
    "stage-now": f"background:{ACCENT};color:{PAPER};font-weight:600;flex-grow:1.6",
    "stage-done": f"color:{INK}",
    "stage-count": "display:none",
    "rail-mark-inv": f"border-color:{PAPER}",
    "rail-dot-inv": f"background:{PAPER}",
    "steps": "display:flex;align-items:center;flex-wrap:wrap;gap:0;margin:0 0 28px;padding:0;list-style:none",
    "step": "display:flex;align-items:center;gap:8px;font-size:15px;line-height:1.2",
    "step-line": f"flex:0 0 22px;height:1px;background:{RULE};margin:0 8px",
    "circle": f"width:26px;height:26px;border-radius:50%;border:1.5px solid {INK3};display:inline-flex;"
              f"align-items:center;justify-content:center;color:{INK3};flex:0 0 26px;box-sizing:border-box",
    "circle-done": f"background:{ACCENT};border-color:{ACCENT};color:{PAPER}",
    "circle-now": f"background:{PAPER};border:2px solid {ACCENT};color:{ACCENT}",
    "dot": f"width:10px;height:10px;border-radius:50%;background:{ACCENT};display:block",
    "step-label": f"color:{INK3}",
    "step-label-now": f"color:{INK};font-weight:600",
    "table": "width:100%;border-collapse:collapse;margin:0 0 24px;font-size:17px",
    "th": f"text-align:left;font-size:13px;font-weight:600;letter-spacing:0.02em;color:{INK3};"
          f"padding:0 12px 10px 0;border-bottom:1px solid {INK}",
    "td": f"padding:12px 12px 12px 0;border-bottom:1px solid {RULE};vertical-align:top",
    "td-first": "font-weight:600;white-space:nowrap",
    "b": f"font-weight:600;color:{INK}",
    # option cards (accepted live, 4 Nov 2026): every option reads top to bottom: number, heading, the reason when
    # recommended, the text or image, then a strip of facts side by side when the sheet has room
    "cards": "display:grid;grid-template-columns:minmax(0,1fr);gap:16px;margin:8px 0 0",
    # the options as full slides (accepted live, 4 Nov 2026): one card in focus, arrows on the sheet edges
    "slide": "flex:0 0 100%;scroll-snap-align:center;box-sizing:border-box",
    "arw": f"position:absolute;top:50%;z-index:4;width:44px;height:44px;margin-top:-40px;border-radius:50%;border:1px solid {RULE};"
           f"background:{PAPER};color:{INK};display:inline-flex;align-items:center;justify-content:center;cursor:pointer;"
           "box-shadow:0 4px 14px rgba(27,31,39,0.12)",
    "prev": "left:-22px",
    "next": "right:-22px",
    "dots": "display:flex;gap:8px",
    "pdot": f"width:10px;height:10px;border-radius:50%;border:0;padding:0;background:{RULE};cursor:pointer",
    "count": f"font-size:14px;color:{INK2};font-variant-numeric:tabular-nums",
    "card-rec": f"background:{PANEL};border:1.5px solid {ACCENT}",
    "card-top": "display:flex;align-items:baseline;gap:12px",
    "card-num": f"font-family:{SERIF};font-size:32px;line-height:1;font-weight:600;color:{INK3}",
    "card-num-rec": f"color:{ACCENT};font-size:36px",
    "card-tag": f"font-family:{SERIF};font-variant-caps:small-caps;font-size:18px;font-weight:600;letter-spacing:0.03em;color:{ACCENT}",
    "card-hook": f"font-family:{SERIF};font-size:25px;line-height:1.2;font-weight:600;margin:0;max-width:30em",
    "card-hook-rec": "font-size:30px",
    "card-why": f"font-family:{SERIF_I};font-style:italic;font-size:18px;line-height:1.45;margin:0;max-width:46em;color:{INK}",
    "card-lab": f"display:block;font-family:{FONT};font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:{INK3};margin:0 0 4px",
    "card-facts": f"display:grid;grid-template-columns:minmax(0,1fr);gap:0;margin:8px 0 0;padding:0;background:{PAPER};border:1px solid {RULE};border-radius:10px",
    "card-fact": "min-width:0;padding:14px 18px",
    "card-fact-next": f"border-top:1px solid {RULE}",
    "card-fact-lab": f"display:block;font-family:{FONT};font-size:12px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;color:{INK2};margin:0 0 6px;line-height:1.3",
    "pills": "display:flex;flex-wrap:wrap;gap:6px",
    "pill": f"font-family:{FONT};font-size:14px;color:{INK};padding:3px 10px;border-radius:999px;background:{PANEL};border:1px solid {RULE}",
    "quote": f"font-family:{SERIF_I};font-style:italic;font-size:17px",
    "card-p": f"font-family:{FONT};font-size:16px;line-height:1.5;margin:0",
    "go": f"font-family:{FONT};font-size:16px;font-weight:600;padding:10px 18px;border-radius:10px;cursor:pointer;"
          f"line-height:1.2;white-space:nowrap;border:1px solid {INK};background:{PAPER};color:{INK}",
    "go-rec": f"border-color:{ACCENT};background:{ACCENT};color:{PAPER}",
    "rail-again": f"margin:14px 0 0;padding:16px 12px 0;border-top:1px solid {RULE};display:flex;flex-direction:column;gap:8px",
    "rail-again-title": f"font-family:{SERIF};font-variant-caps:small-caps;font-size:17px;font-weight:600;letter-spacing:0.03em;color:{INK3}",
    "again": f"display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;font-family:{FONT};font-size:16px;"
             f"font-weight:600;padding:10px 16px;border-radius:10px;cursor:pointer;line-height:1.2;border:1px solid {INK};background:{PAPER};color:{INK}",
    "rail-again-note": f"font-family:{FONT};font-size:14px;color:{INK3};margin:0;line-height:1.4",
    # the finished post and the polished draft (4 Nov 2026), same world as the option cards
    "pk-alert": f"display:grid;gap:4px;margin:0 0 14px;padding:14px 18px;background:{AMBER_BG};color:{AMBER};border-radius:12px;font-family:{FONT};font-size:16px;line-height:1.5",
    "pk-alert-title": f"font-weight:700;color:{INK}",
    "pk-alert-q": f"font-weight:600;color:{INK}",
    # comments: select words, click Comment, type
    "lc": f"display:flex;flex-direction:column;gap:10px;margin:6px 0 0;padding:14px 0 0;border-top:1px solid {RULE}",
    "lc-empty": f"font-family:{FONT};font-size:15px;line-height:1.45;color:{INK2};margin:0",
    "lc-list": "display:flex;flex-direction:column;gap:8px",
    "lc-item": f"display:grid;gap:6px;padding:10px 12px;border:1px solid {RULE};border-radius:10px;background:{PAPER}",
    "lc-q": f"font-family:{SERIF_I};font-style:italic;font-size:15px;line-height:1.4;margin:0;color:{INK};border-left:2px solid #E8961E;padding-left:8px",
    "lc-ta": f"width:100%;box-sizing:border-box;font-family:{FONT};font-size:15px;line-height:1.4;padding:8px 10px;border:1px solid {RULE};"
             f"border-radius:8px;background:{PAPER};color:{INK};resize:vertical",
    "lc-rm": f"justify-self:start;font-family:{FONT};font-size:13px;color:{INK2};background:none;border:0;padding:0;cursor:pointer;text-decoration:underline;text-underline-offset:3px",
    "lc-pop": f"position:fixed;z-index:60;display:none;align-items:center;gap:6px;font-family:{FONT};font-size:14px;font-weight:600;padding:8px 12px;"
              f"border-radius:10px;border:0;background:{INK};color:{PAPER};cursor:pointer;box-shadow:0 6px 18px rgba(27,31,39,0.25)",
    "go-sm": "font-size:14px;padding:6px 12px",
    "td-act": "text-align:right;white-space:nowrap;padding-right:0",
    # refining: the text on the left, the rounds and his comments in a bar on the right
    "rf": "flex:1 1 auto;min-height:0;display:flex;gap:20px 28px;align-items:stretch",  # wraps only on narrow screens (pick.css)
    "rf-main": "flex:1 1 440px;min-height:0;display:flex;flex-direction:column;min-width:0",
    "segs": f"display:inline-flex;gap:4px;padding:4px;background:{PANEL};border-radius:10px;align-self:flex-start",
    "seg": f"font-family:{FONT};font-size:14px;font-weight:600;padding:6px 12px;border-radius:7px;border:0;background:transparent;color:{INK2};cursor:pointer",
    "seg-on": f"font-family:{FONT};font-size:14px;font-weight:600;padding:6px 12px;border-radius:7px;border:0;background:{PAPER};color:{INK};cursor:pointer;"
              "box-shadow:0 1px 2px rgba(27,31,39,0.08),0 4px 10px rgba(27,31,39,0.06)",
    "rf-legend": f"font-family:{FONT};font-size:13px;color:{INK3};margin:8px 0 8px",
    "rf-scroll": f"flex:1 1 auto;min-height:0;overflow:auto;border:1px solid {RULE};border-radius:12px;background:{PAPER};padding:18px 20px",
    "rf-view": "",
    "sf": "display:grid;gap:0;margin:0 0 16px",
    "sf-row": f"display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 16px;padding:10px 0;border-bottom:1px solid {RULE}",
    "sf-claim": f"grid-column:1;font-family:{SERIF_I};font-style:italic;font-size:15px;line-height:1.4;margin:0;color:{INK}",
    "sf-src": f"grid-column:1;font-family:{FONT};font-size:13.5px;line-height:1.4;margin:0;color:{INK2}",
    "rf-text": f"white-space:pre-wrap;font-family:{LI_FONT};font-size:15px;line-height:22px;color:rgba(0,0,0,0.9);max-width:36em",
    "df-ins": "background:#E2F3E7;color:#14532D;text-decoration:none;border-radius:3px;padding:0 1px",
    "df-del": "background:#FBE7E4;color:#8A2E16;text-decoration:line-through;text-decoration-thickness:1px;border-radius:3px;padding:0 1px",
    "rf-side": "flex:0 1 340px;min-height:0;display:flex;flex-direction:column;min-width:280px",
    "rf-pane": "flex:1 1 auto;min-height:0;overflow:auto;flex-direction:column;gap:8px;display:flex;padding:2px",
    "rd": f"border:1px solid {RULE};border-radius:12px;background:{PAPER}",
    "rd-key": f"border-color:{ACCENT}",
    "rd-sum": "display:grid;grid-template-columns:26px minmax(0,1fr) auto;gap:10px;align-items:center;padding:10px 12px;cursor:pointer;list-style:none",
    "rd-num": f"width:26px;height:26px;border-radius:50%;background:{PANEL};color:{INK};font-family:{FONT};font-size:13px;font-weight:700;"
              "display:inline-flex;align-items:center;justify-content:center",
    "rd-title": f"font-family:{FONT};font-size:15px;font-weight:600;color:{INK}",
    "rd-result": f"font-family:{FONT};font-size:13.5px;color:{INK2};line-height:1.35",
    "rd-chip": f"font-family:{FONT};font-size:12.5px;font-weight:600;padding:3px 9px;border-radius:999px;background:{PANEL};color:{INK};white-space:nowrap;border:1px solid {RULE}",
    "rd-chip-warn": f"background:{AMBER_BG};color:{AMBER};border-color:#F2D7A6",
    "rd-body": "padding:0 14px 12px 48px;display:grid;gap:8px",
    "rd-p": f"font-family:{FONT};font-size:14.5px;line-height:1.45;margin:0;color:{INK}",
    "rd-ul": f"margin:0;padding:0 0 0 18px;font-family:{FONT};font-size:14.5px;line-height:1.45;display:grid;gap:4px;color:{INK}",
    "rd-change": f"display:grid;gap:3px;font-family:{FONT};font-size:14px;line-height:1.4;padding:8px 10px;background:{FIELD};border-radius:8px",
    "rd-arrow": f"font-size:12px;color:{INK3};text-transform:uppercase;letter-spacing:0.08em",
    "box": f"background:{PAPER};border:1px solid {RULE};border-radius:12px;padding:20px 22px;display:flex;flex-direction:column;gap:12px;min-width:0",
    "box-head": "display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap",
    "box-title": f"font-family:{SERIF};font-size:21px;font-weight:600;margin:0",
    "copy-src": f"white-space:pre-wrap;overflow-wrap:anywhere;font-family:{FONT};font-size:17px;line-height:1.55;margin:0;max-width:36em;color:{INK}",
    "copy-btn": f"display:inline-flex;align-items:center;gap:8px;font-family:{FONT};font-size:15px;font-weight:600;padding:8px 14px;border-radius:10px;"
                f"border:1px solid {ACCENT};background:{ACCENT};color:{PAPER};cursor:pointer;white-space:nowrap",
    "box-meta": f"font-family:{FONT};font-size:14px;color:{INK2};margin:0",
    "steps-ol": f"margin:0;padding:0 0 0 22px;font-family:{FONT};font-size:16px;line-height:1.55;display:grid;gap:8px;color:{INK}",
    "checks": "display:flex;flex-wrap:wrap;gap:8px",
    "check": f"display:inline-flex;align-items:center;gap:7px;font-family:{FONT};font-size:14px;padding:5px 12px;border-radius:999px;border:1px solid {RULE};background:{PANEL};color:{INK}",
    "check-warn": f"background:{AMBER_BG};border-color:#F2D7A6;color:{AMBER}",
    "card-needs": f"font-family:{FONT};font-size:15px;margin:0;padding:8px 12px;background:{AMBER_BG};color:{AMBER};border-radius:6px",
    "applied-plain": "margin-top:12px",
    "notes-box": f"background:{PANEL};border:1px solid {PANEL};border-radius:12px;padding:0 20px;position:relative",
    "notes-sum": f"display:flex;align-items:center;gap:10px;padding:12px 0;cursor:pointer;list-style:none;color:{INK};font-size:15px",
    "notes-badge": f"display:inline-flex;width:22px;height:22px;border-radius:50%;background:{ACCENT};color:{PAPER};"
                   "align-items:center;justify-content:center;flex:0 0 22px",
    "notes-chev": f"margin-left:auto;color:{INK3};display:inline-flex;align-items:center;gap:6px;font-size:15px",
    # opens as a pop-over above its line, so the cards above it keep their height (it used to squeeze them)
    "notes-ledger": f"position:absolute;left:0;right:0;bottom:calc(100% + 8px);z-index:20;max-height:50vh;overflow:auto;padding:4px 20px 12px;"
                    f"background:{PAPER};border:1px solid {RULE};border-radius:12px;box-shadow:0 12px 32px rgba(27,31,39,0.18)",
    "notes-head": f"display:grid;grid-template-columns:1fr auto;gap:4px 24px;padding:12px 0 5px;font-size:11px;"
                  f"letter-spacing:0.08em;text-transform:uppercase;color:{INK3}",
    "notes-row": f"display:grid;grid-template-columns:1fr auto;gap:4px 24px;align-items:baseline;padding:9px 0;border-top:1px solid {RULE}",
    "notes-rule": f"color:{INK};font-size:14px",
    "notes-src": f"font-family:{SERIF};font-variant-caps:small-caps;letter-spacing:0.03em;color:{ACCENT};font-size:14px;white-space:nowrap",
    "ask-note": f"flex-basis:100%;font-size:15px;font-weight:400;color:{INK2};margin:0",
    "ask": "display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:22px 0 0;font-size:18px;font-weight:600",
    "btn": f"font-family:{FONT};font-size:17px;font-weight:600;padding:10px 18px;border-radius:10px;"
           f"border:1px solid {INK};background:{PAPER};color:{INK};cursor:pointer;line-height:1.2",
    "btn-primary": f"background:{ACCENT};border-color:{ACCENT};color:{PAPER}",
    # claims and their sources: every claim in a post carries a number that opens its source (his 29 Oct rule)
    "cl": "background:linear-gradient(transparent 60%,#FDE7C2 60%);border-radius:2px",
    "cl-n": f"font-family:{FONT};font-size:11px;font-weight:700;color:{ACCENT};vertical-align:super;line-height:0;margin-left:1px;text-decoration:none",
    "src-ol": f"margin:0;padding:0 0 0 20px;font-family:{FONT};font-size:14px;line-height:1.45;display:grid;gap:6px;color:{INK}",
    "src-why": f"color:{INK2}",
    "src-q": f"display:block;margin:4px 0 2px;padding:6px 10px;border-left:3px solid {RULE};background:{FIELD};font-family:{SERIF_I};font-style:italic;font-size:14px;line-height:1.4;color:{INK}",
    "src-v": f"display:inline-block;margin-top:3px;font-family:{FONT};font-size:12.5px;font-weight:600;padding:2px 8px;border-radius:999px;background:#E3F3E8;color:#1E6B3A;border:1px solid #BFE3CB",
    "src-v-warn": f"background:{AMBER_BG};color:{AMBER};border-color:#F2D7A6",
    "src-by": f"font-family:{FONT};font-size:12.5px;color:{INK3};margin-left:6px",
    "rv": "margin:0;padding:0;list-style:none;display:grid;gap:8px",
    "rv-li": f"display:grid;gap:2px;padding:8px 10px;border:1px solid {RULE};border-radius:8px;background:{PAPER};font-family:{FONT};font-size:14px;line-height:1.4;color:{INK}",
    "rv-who": "font-weight:600",
    "rv-meta": f"font-size:12.5px;color:{INK2}",
    # other hooks for a draft, each with its score; one click asks for it
    "hk": "display:grid;gap:8px;margin:0;padding:0;list-style:none",
    "hk-li": f"display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;align-items:start;padding:8px 10px;border:1px solid {RULE};border-radius:8px;background:{PAPER}",
    "hk-text": f"font-family:{LI_FONT};font-size:14px;line-height:20px;margin:0;color:rgba(0,0,0,0.9);white-space:pre-wrap",
    "hk-meta": f"grid-column:1;font-family:{FONT};font-size:12.5px;color:{INK2};margin:0",
    # point at anything to comment: a chip on hover, a small editor, one tray that copies every comment at once
    "pc-chip": f"position:fixed;z-index:61;display:none;align-items:center;gap:6px;font-family:{FONT};font-size:13px;font-weight:600;padding:6px 10px;"
               f"border-radius:999px;border:0;background:{INK};color:{PAPER};cursor:pointer;box-shadow:0 4px 14px rgba(27,31,39,0.25)",
    "pc-ed": f"position:fixed;z-index:62;display:none;flex-direction:column;gap:8px;width:320px;padding:12px;border-radius:12px;background:{PAPER};"
             f"border:1px solid {RULE};box-shadow:0 12px 32px rgba(27,31,39,0.22);font-family:{FONT}",
    "pc-lab": f"font-size:13px;font-weight:600;color:{INK2};margin:0;line-height:1.35",
    "pc-row": "display:flex;gap:8px;justify-content:flex-end",
    "pc-tray": f"position:fixed;z-index:60;left:28px;bottom:20px;display:flex;flex-direction:column;gap:8px;width:230px;box-sizing:border-box;padding:10px 12px;"
               f"border-radius:14px;background:{PAPER};border:1px solid {RULE};box-shadow:0 8px 24px rgba(27,31,39,0.16);font-family:{FONT};font-size:14px;color:{INK}",
    "pc-head": "display:flex;align-items:center;flex-wrap:wrap;gap:8px 10px",
    "pc-n": f"font-weight:600;color:{INK};background:none;border:0;padding:0;cursor:pointer;font-family:{FONT};font-size:14px",
    "pc-hint": f"color:{INK2};font-size:13.5px",
    "pc-items": f"margin:0;padding:0 0 0 18px;max-height:30vh;overflow:auto;display:none;gap:6px;font-size:13.5px;line-height:1.4;color:{INK}",
    "pc-x": f"margin-left:6px;font-family:{FONT};font-size:12px;color:{INK2};background:none;border:0;padding:0;cursor:pointer;text-decoration:underline",
    # a visual whose elements can be pointed at: boxes measured by render.py, drawn over the image
    "vx": "position:relative;width:fit-content;max-width:100%;margin:0 auto",
    "vx-el": "position:absolute;box-sizing:border-box;border:2px solid transparent;border-radius:4px;cursor:pointer",
    # the week at a glance, with one next step
    "bd": "display:flex;flex-direction:column;gap:18px",
    "bd-next": f"display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding:18px 20px;border-radius:14px;background:{PANEL};border:1.5px solid {ACCENT}",
    "bd-next-t": f"font-family:{SERIF};font-size:24px;font-weight:600;margin:0;flex:1 1 280px",
    "bd-days": "display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px",
    "bd-day": f"display:flex;flex-direction:column;gap:6px;padding:14px;border-radius:12px;border:1.5px solid {RULE};background:{PAPER};text-decoration:none;color:{INK}",
    "bd-day-now": f"border-color:{ACCENT};box-shadow:0 6px 16px rgba(27,31,39,0.12)",
    "bd-d": f"font-family:{SERIF};font-size:20px;font-weight:600",
    "bd-th": f"font-family:{FONT};font-size:14px;color:{INK2};line-height:1.35",
    "bd-st": f"align-self:flex-start;font-family:{FONT};font-size:12.5px;font-weight:600;padding:3px 10px;border-radius:999px;background:{PANEL};color:{INK}",
    "bd-acts": "display:flex;gap:10px;flex-wrap:wrap",
    # one page of answers, sent in one go
    "fm": "display:flex;flex-direction:column;gap:12px",
    "fm-prog": f"font-family:{FONT};font-size:15px;color:{INK2};margin:0",
    "fm-item": f"display:grid;gap:8px;padding:14px 16px;border-radius:12px;border:1px solid {RULE};background:{PAPER}",
    "fm-done": f"opacity:0.7;background:{PANEL}",
    "fm-lab": f"font-family:{FONT};font-size:16px;font-weight:600;color:{INK};display:flex;gap:10px;align-items:center",
    "fm-q": f"font-family:{FONT};font-size:15px;line-height:1.45;color:{INK2};margin:0",
    "fm-in": f"width:100%;box-sizing:border-box;font-family:{FONT};font-size:15px;line-height:1.45;padding:9px 11px;border:1px solid {RULE};border-radius:8px;background:#fff;color:{INK};color-scheme:light",
    "fm-ch": f"display:inline-flex;align-items:center;gap:6px;font-family:{FONT};font-size:14.5px;padding:6px 12px;border-radius:999px;border:1px solid {RULE};background:#fff;color:{INK};cursor:pointer",
    "fm-foot": "display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:4px",
    "before": f"display:flex;gap:10px;align-items:center;font-family:{FONT};font-size:13px;color:{INK2};margin:0",
    "before-img": f"width:72px;height:auto;border:1px solid {RULE};border-radius:4px",
}

REFRESH_SVG = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7"/>'
               '<path d="M20 4v7h-7"/></svg>')
CHEVRON_SVG = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>')
CHECK_SVG = ('<svg width="12" height="10" viewBox="0 0 12 10" aria-hidden="true"><path d="M1 5.2 4.3 8.5 11 1.5" '
             'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')


class SpecError(ValueError):
    pass


def esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def el(tag: str, cls: str, inner: str = "", extra: str = "") -> str:
    style = ";".join(S[c] for c in cls.split() if c in S)
    return f'<{tag} class="{cls}" style="{style}"{extra}>{inner}</{tag}>'


def validate(spec: dict) -> None:
    if not isinstance(spec, dict):
        raise SpecError("spec must be an object")
    if not spec.get("title"):
        raise SpecError("missing title")
    if spec.get("stage") and spec["stage"] not in ("plan", "drafts", "refining", "visual", "finished"):
        raise SpecError(f"stage must be plan, drafts, refining, visual or finished, not {spec['stage']!r}")
    options, table, formats = spec.get("options"), spec.get("table"), spec.get("formats")
    board, form = spec.get("board"), spec.get("form")
    if not (options or table or formats or spec.get("package") or spec.get("refining") or board or form):
        raise SpecError("spec needs options, formats, a table, the refining rounds, a package, a board or a form")
    if board:
        if not board.get("days"):
            raise SpecError("board: needs the days")
        nxt = board.get("next") or {}
        if not (nxt.get("label") and nxt.get("phrase")):
            raise SpecError("board: next needs a label and the phrase it sends")
    if form:
        if not form.get("fields"):
            raise SpecError("form: needs fields")
        for f in form["fields"]:
            if not (f.get("key") and f.get("label")):
                raise SpecError("form: each field needs a key and a label")
            if f.get("kind", "text") not in ("text", "long", "choice", "done", "todo"):
                raise SpecError(f"form: field {f['key']}: kind must be text, long, choice, done or todo")
            if f.get("kind") == "choice" and not f.get("choices"):
                raise SpecError(f"form: field {f['key']}: a choice needs choices")
    texts = [o for o in options or [] if o.get("text")]
    if (texts or spec.get("package") or spec.get("refining")) and not (spec.get("author") or {}).get("name"):
        raise SpecError("author: needs a name for the LinkedIn preview")
    photo = (spec.get("author") or {}).get("photo")
    if photo and not Path(photo).is_file():
        raise SpecError(f"author: photo not found: {photo}")
    ref = spec.get("refining")
    if ref:
        if not (ref.get("before") and ref.get("after")):
            raise SpecError("refining: needs the text before and after")
        if not ref.get("rounds"):
            raise SpecError("refining: needs at least one round")
        for r in ref["rounds"]:
            if not r.get("title"):
                raise SpecError("refining: every round needs a title")
            for pair in r.get("changes", []):
                if len(pair) != 2:
                    raise SpecError("refining: each change is [before, after]")
    for kind in ("package",):
        block = spec.get(kind)
        if block:
            if not block.get("post"):
                raise SpecError(f"{kind}: needs the post text")
            if block.get("image") and not Path(block["image"]).is_file():
                raise SpecError(f"{kind}: image not found: {block['image']}")
            for c in block.get("checks", []):
                if len(c) != 2 or c[1] not in ("ok", "warn"):
                    raise SpecError(f"{kind}: each check is [text, ok|warn]")
    if formats:
        if len([f for f in formats if f.get("recommended")]) != 1:
            raise SpecError("formats: exactly one recommended")
        keys = [f.get("key") for f in formats]
        if len(set(keys)) != len(keys) or not all(keys):
            raise SpecError("formats: each needs its own key")
        for f in formats:
            if not f.get("phrase"):
                raise SpecError(f"formats: {f['key']} needs the phrase he types for it")
            drawn = [o for o in options or [] if o.get("format") == f["key"]]
            if drawn and not 2 <= len(drawn) <= 3:
                raise SpecError(f"formats: {f['key']} has {len(drawn)} variants, need 2 or 3")
        stray = [o for o in options or [] if o.get("format") not in keys]
        if stray:
            raise SpecError("formats: every option needs the key of its format")
    if options:
        if not formats and not 2 <= len(options) <= 3:
            raise SpecError(f"options: {len(options)} given, need 2 or 3")
        rec = [o for o in options if o.get("recommended")]
        if len(rec) != 1:
            raise SpecError(f"options: {len(rec)} recommended, need exactly 1")
        for i, o in enumerate(options, 1):
            for pg in o.get("pages", []):
                if not Path(pg).is_file():
                    raise SpecError(f"option {i}: page not found: {pg}")
            if not (o.get("hook") or o.get("text") or o.get("image") or o.get("pages")):
                raise SpecError(f"option {i}: needs a hook, a text or an image")
            if o.get("image") and not Path(o["image"]).is_file():
                raise SpecError(f"option {i}: image not found: {o['image']}")
        if not spec.get("why"):
            raise SpecError("missing why (one line on the recommended option)")
    if table:
        head, rows = table.get("head"), table.get("rows")
        if not head or not rows:
            raise SpecError("table needs head and rows")
        for r in rows:
            if len(r) != len(head):
                raise SpecError(f"table row has {len(r)} cells, head has {len(head)}")
    def check_claims(where: str, text: str, claims: list, final: bool = False) -> None:
        for c in claims or []:
            if not (isinstance(c, dict) and c.get("text") and c.get("source")):
                raise SpecError(f"{where}: each claim needs its text and its source")
            if c["text"] not in text:
                raise SpecError(f"{where}: claim not found in the text: {c['text'][:60]!r}")
            v = c.get("verdict")
            if v is not None and v not in VERDICTS:
                raise SpecError(f"{where}: verdict must be one of {', '.join(VERDICTS)}, not {v!r}")
            if not final:
                continue
            if not v:  # the refined and the finished text are shown only after the fact check (references/writing.md)
                raise SpecError(f"{where}: claim {c['text'][:50]!r} has no fact-check verdict; run the fact check first")
            if v not in VERDICTS_OK:
                raise SpecError(f"{where}: claim {c['text'][:50]!r} is '{v}' in its source; cut it, rewrite it to the source, or ask him")
            if v != "ask him" and not c.get("quote"):
                raise SpecError(f"{where}: claim {c['text'][:50]!r} has no quote from its source")

    def check_reviews(where: str, reviews) -> None:
        if not reviews:
            raise SpecError(f"{where}: needs reviews, who checked it (the critique and the fact check, from reviews/)")
        for r in reviews:
            if not (isinstance(r, dict) and r.get("who") and r.get("at")):
                raise SpecError(f"{where}: each review needs who and at")
            if r.get("kind") not in REVIEW_KINDS:
                raise SpecError(f"{where}: review kind must be one of {', '.join(REVIEW_KINDS)}")
    for i, o in enumerate(options or [], 1):
        check_claims(f"option {i}", o.get("text", ""), o.get("claims"))
        for h in o.get("hooks", []):
            if not (h.get("label") and h.get("text")):
                raise SpecError(f"option {i}: each other hook needs a label and its text")
            if h.get("score") is not None and h["score"] < 3:
                raise SpecError(f"option {i}: hook {h['label']} scores {h['score']} of 5; under 3 is never shown")
    if ref:
        check_claims("refining", ref["after"], ref.get("claims"), final=True)
        check_reviews("refining", ref.get("reviews"))
    if spec.get("package"):
        package = spec["package"]
        if unanswered(package["post"], package.get("first_comment", "")):
            raise SpecError("package: resolve unanswered questions before copying the finished post")
        if any(c.get("verdict") == "ask him" for c in package.get("claims") or [] if isinstance(c, dict)):
            raise SpecError("package: the fact checker still has an unanswered question")
        check_claims("package", package["post"], package.get("claims"), final=True)
        check_reviews("package", spec["package"].get("reviews"))
        fs = spec["package"].get("final_score")
        if fs is not None:
            if not isinstance(fs.get("text"), (int, float)) or not isinstance(fs.get("bar"), (int, float)):
                raise SpecError("package: final_score needs the text's score and his bar as numbers")
            vt, vp = fs.get("visual_checks_total"), fs.get("visual_checks_passed")
            if (vt is None) != (vp is None) or (vt is not None and not (isinstance(vt, int) and isinstance(vp, int) and 0 <= vp <= vt)):
                raise SpecError("package: final_score counts the visual checks that passed out of the checks run, both whole numbers")
        for h in spec["package"].get("hooks", []):
            if not (h.get("label") and h.get("text")):
                raise SpecError("package: each other hook needs a label and its text")
            if h.get("score") is not None and h["score"] < 3:
                raise SpecError(f"package: hook {h['label']} scores {h['score']} of 5; under 3 is never shown")
    if len(spec.get("commands", [])) > 6:
        raise SpecError("commands: at most 6")
    if len(spec.get("applied", [])) > 4:
        raise SpecError("applied: at most 4 lines")
    for st in spec.get("steps", []):
        if st.get("state", "") not in ("", "done", "now", "next"):
            raise SpecError(f"step {st.get('label')!r}: state must be done, now, next or empty")


def inline_image(path: str) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


STAGES = [("plan", "Plan the week"), ("drafts", "Drafts"), ("refining", "Refining"), ("visual", "Visual assets"),
          ("finished", "Finished posts")]


def render_stages(spec: dict) -> str:
    """The whole flow as chevron steps, so he always sees where this page sits."""
    keys = [k for k, _ in STAGES]
    if spec.get("stage") not in keys:
        return ""
    now = keys.index(spec["stage"])
    items = []
    for i, (key, label) in enumerate(STAGES):
        cls = "stage" + (" stage-first" if i == 0 else "") + (" stage-now" if i == now else " stage-done" if i < now else "")
        text = esc(label) + (f" · {esc(spec['stage_note'])}" if i == now and spec.get("stage_note") else "")
        if i == now + 1:
            cls += " stage-next"
        items.append(el("div", cls, text, ' aria-current="step"' if i == now else ""))
    count = el("div", "stage-count", f"Step {now + 1} of {len(STAGES)}")
    return el("nav", "stages", "".join(items) + count, ' aria-label="Where you are"')


def render_rail(spec: dict, extra: str = "") -> str:
    """The week on the left, on every page: each day with its status for this stage; done = check, now = filled."""
    items = []
    for s in spec["steps"]:
        state = s.get("state", "")
        current = ' aria-current="page"' if state == "now" else ""
        if s.get("num"):  # calendar tile (accepted live, 4 Nov 2026)
            cls = "tile" + (" tile-done" if state == "done" else " tile-now" if state == "now" else "")
            badge = f" · {el('span', 'tile-badge', esc(s['badge']))}" if s.get("badge") else ""
            kicker = el("span", "tile-kicker tile-kicker-now" if state == "now" else "tile-kicker", esc(s["label"]) + badge)
            note = el("span", "tile-note", esc(s.get("note", "")))
            body = el("span", "tile-num", esc(s["num"])) + f'<span style="display:grid;gap:2px">{kicker}{note}</span>'
        else:
            cls = "rail-item" + (" rail-item-done" if state == "done" else " rail-item-now" if state == "now" else "")
            mark_cls = "rail-mark" + (" rail-mark-done" if state == "done" else " rail-mark-now rail-mark-inv" if state == "now" else "")
            inner = CHECK_SVG if state == "done" else el("span", "rail-dot rail-dot-inv") if state == "now" else ""
            note = f' <span style="opacity:0.75">· {esc(s["note"])}</span>' if s.get("note") else ""
            body = el("span", mark_cls, inner) + f"<span>{esc(s['label'])}{note}</span>"
        if s.get("href"):
            items.append(el("a", cls, body, f' href="{esc(s["href"])}"' + current))
        else:
            items.append(el("div", cls, body, ' aria-current="step"' if state == "now" else ""))
    title = el("div", "rail-title", esc(spec["rail_title"])) if spec.get("rail_title") else ""
    cls = "rail rail-with-stages" if spec.get("stage") else "rail"
    return el("nav", cls, title + "".join(items) + extra, ' aria-label="The week"')


def sentence(text: str) -> str:
    """A fact as a sentence: capital first, full stop last, curly quotes, a quoted line in italic serif."""
    t = text.strip()
    t = t[:1].upper() + t[1:]
    if t and t[-1] not in ".!?\"”":
        t += "."
    t = esc(t).replace("&#x27;", "’")
    return re.sub(r"&quot;(.+?)&quot;", lambda m: f'<span class="quote" style="{S["quote"]}">“{m.group(1)}”</span>', t)


def cap_first(t: str) -> str:
    return t[:1].upper() + t[1:]


# LinkedIn's feed shows about three lines of a post (about 210 characters) and then "...more".
LI_PER_LINE, LI_LINES, LI_CHARS = 80, 3, 210  # 80: measured at 14px in the feed's 523 px text column


def li_cut(text: str) -> tuple[str, str]:
    """Split a post where the feed cuts it: three lines, counting a wrapped line as two, at most 210 characters,
    on a word boundary. The head is always a prefix of the text, so head + rest is the post unchanged."""
    out, used = [], 0
    for line in text.split("\n"):
        need = max(1, -(-len(line) // LI_PER_LINE))
        if used + need <= LI_LINES:
            out.append(line)
            used += need
            continue
        room = (LI_LINES - used) * LI_PER_LINE
        if room > 0:
            part = line[:room]
            cut = part.rfind(" ")
            out.append(part[:cut] if cut > 0 else part)
        break
    head = "\n".join(out)
    if len(head) > LI_CHARS:
        cut = head.rfind(" ", 0, LI_CHARS)
        head = head[:cut if cut > 0 else LI_CHARS]
    return head, text[len(head):]


GLOBE_SVG = ('<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm4.9 6h-2.1a11 11 0 0 0-.9-3.9A5 5 0 0 1 12.9 7ZM8 3c.5.6 1.1 2 1.3 4H6.7C6.9 5 7.5 3.6 8 3ZM3.1 9h2.1a11 11 0 0 0 .9 3.9A5 5 0 0 1 3.1 9Zm2.1-2H3.1a5 5 0 0 1 3-3.9A11 11 0 0 0 5.2 7ZM8 13c-.5-.6-1.1-2-1.3-4h2.6C9.1 11 8.5 12.4 8 13Zm1.9-.1a11 11 0 0 0 .9-3.9h2.1a5 5 0 0 1-3 3.9Z"/></svg>')
_ACT = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>')
LI_ACTS = [("Like", '<path d="M7 10v11H3V10h4Zm0 0 4-7a2.5 2.5 0 0 1 2.5 2.5V9h5.6a2 2 0 0 1 2 2.4l-1.5 8A2 2 0 0 1 18.6 21H7"/>'),
           ("Comment", '<path d="M21 12a8.5 8.5 0 0 1-12.4 7.6L3 21l1.4-5.2A8.5 8.5 0 1 1 21 12Z"/>'),
           ("Repost", '<path d="m17 2 3 3-3 3"/><path d="M4 11V9a4 4 0 0 1 4-4h12"/><path d="m7 22-3-3 3-3"/><path d="M20 13v2a4 4 0 0 1-4 4H4"/>'),
           ("Send", '<path d="M22 2 11 13"/><path d="m22 2-7 20-4-9-9-4 20-7Z"/>')]
_OPEN_ALL = "if(this.open){this.querySelector('summary').style.display='none';}"


_PV_STEP = ("var v=this.closest('.pv'),im=v.querySelectorAll('.pv-img'),i=(+v.getAttribute('data-i'))+{d};"
            "if(i<0||i>=im.length)return;[].forEach.call(im,function(x,k){{x.style.display=k===i?'block':'none';}});"
            "v.setAttribute('data-i',i);v.querySelector('.pv-count').textContent=(i+1)+' / '+im.length;"
            "v.querySelector('.pv-prev').disabled=i===0;v.querySelector('.pv-next').disabled=i===im.length-1;")


def _open_link(path: str) -> str:
    """The visual at full size, opened from his folder: the page shows it small on a laptop screen."""
    return (f'<a class="link" style="{S["link"]};font-size:14px;margin:6px 0 0" href="{esc(Path(path).resolve().as_uri())}" '
            f'target="_blank" rel="noopener">Open full size</a>')


SLIDE_W, SLIDE_H = 1080, 1350
_VX_ON = "this.style.borderColor='#E8961E';this.style.background='rgba(232,150,30,0.10)'"
_VX_OFF = "this.style.borderColor='transparent';this.style.background='transparent'"
_VX_CLICK = "event.stopPropagation();window.PC&&PC.open(this,'',event.clientX+12,event.clientY+12)"


def load_boxes(path: str) -> list:
    """The text boxes render.py measured on a slide (boxes.json beside it): what he can point at on the image."""
    f = Path(path).parent / "boxes.json"
    if not f.is_file():
        return []
    try:
        return json.loads(his_text.read(f)).get(Path(path).name, [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return []


def vx_overlay(boxes: list, page: int | None = None) -> str:
    """One clickable box per element of the slide; pointing at it outlines it, a click opens the comment editor."""
    out = []
    for b in boxes:
        words = re.sub(r"\s+", " ", b.get("text", "")).strip()
        what = (b.get("field") or "text").replace("_", " ").replace("-", " ")
        label = (f"page {page} · " if page else "") + what + (f" “{words[:40]}{'…' if len(words) > 40 else ''}”" if words else "")
        geo = (f"left:{b['x'] / SLIDE_W * 100:.2f}%;top:{b['y'] / SLIDE_H * 100:.2f}%;"
               f"width:{b['w'] / SLIDE_W * 100:.2f}%;height:{b['h'] / SLIDE_H * 100:.2f}%")
        out.append(f'<div class="vx-el" style="{S["vx-el"]};{geo}" data-c="{esc(label)}" title="Comment on {esc(what)}" '
                   f'onmouseover="{esc(_VX_ON)}" onmouseout="{esc(_VX_OFF)}" onclick="{esc(_VX_CLICK)}"></div>')
    return "".join(out)


def vx_wrap(img: str, path: str, page: int | None = None, cls: str = "", style: str = "") -> str:
    """The image with its pointable elements over it, when render.py measured them; the plain image otherwise."""
    boxes = load_boxes(path)
    if not boxes and not cls:
        return img
    classes = f"vx {cls}".strip()
    return f'<div class="{classes}" style="{S["vx"]}{style}">{img}{vx_overlay(boxes, page)}</div>'


def page_viewer(pages: list[str], alt: str, img_cls: str = "card-img", full: str = "") -> str:
    """A carousel shown the way LinkedIn shows a document: one page at a time, arrows on the sides, a page count.
    Without JavaScript the first page shows, which is the cover he judges first anyway."""
    imgs = ""
    for k, pg in enumerate(pages):
        hide = "" if k == 0 else ";display:none"
        if load_boxes(pg):  # the wrapper is what pages in and out, so the boxes go with their page
            img = f'<img class="{img_cls}" style="{S[img_cls]}" alt="{esc(alt)}, page {k + 1} of {len(pages)}" src="{inline_image(pg)}">'
            imgs += vx_wrap(img, pg, k + 1, "pv-img", hide)
        else:
            imgs += (f'<img class="{img_cls} pv-img" style="{S[img_cls]}{hide}" '
                     f'alt="{esc(alt)}, page {k + 1} of {len(pages)}" src="{inline_image(pg)}">')
    prev = el("button", "pv-btn pv-prev", ARROW_L, f' type="button" aria-label="Previous page" disabled onclick="{esc(_PV_STEP.format(d=-1))}"')
    nxt = el("button", "pv-btn pv-next", ARROW_R, f' type="button" aria-label="Next page" onclick="{esc(_PV_STEP.format(d=1))}"')
    count = el("span", "pv-count", f"1 / {len(pages)}", ' aria-live="polite"')
    # the controls sit under the page, never on it
    bar = prev + count + nxt + (_open_link(full).replace("margin:6px 0 0", "margin:0 0 0 8px") if full else "")
    return el("div", "pv", el("div", "pv-stage", imgs) + el("div", "pv-bar", bar), ' data-i="0"')


VERDICTS = {"found": "Found in the source", "own file": "From your files", "ask him": "Only you can confirm",
            "differs": "The source says something else", "not found": "Not in the source", "not opened": "The source would not open"}
VERDICTS_OK = ("found", "own file", "ask him")
REVIEW_KINDS = ("separate agent", "separate pass, same session", "separate call")


def _claim_title(c: dict) -> str:
    return "Source: " + ", ".join(x for x in (c["source"], c.get("date", "")) if x) + (f". {c['why']}" if c.get("why") else "")


def li_text(text: str, claims: list | None = None) -> str:
    """The post text, escaped, with every [ask you: ...] gap marked so he sees at once what only he can fill,
    and every claim underlined with a number that opens its source (or names it, when it is his own note)."""
    out = re.sub(r"\[ask (?:you|[A-Z][a-z]+): ?(.*?)\]", lambda m: f'<mark class="li-ask" style="{S["li-ask"]}">Needs from you: {m.group(1)}</mark>', esc(text))
    for n, c in enumerate(claims or [], 1):
        e = esc(c["text"])
        if e not in out:
            continue
        title = esc(_claim_title(c))
        if c.get("url"):
            num = (f'<a class="cl-n" style="{S["cl-n"]}" href="{esc(c["url"])}" target="_blank" rel="noopener" '
                   f'title="{title}" onclick="event.stopPropagation()">{n}</a>')
        else:
            num = f'<span class="cl-n" style="{S["cl-n"]}" title="{title}">{n}</span>'
        out = out.replace(e, f'<span class="cl" style="{S["cl"]}" title="{title}">{e}</span>{num}', 1)
    return out


def render_sources(claims: list) -> str:
    """Every claim of the post, numbered as in the text: the source, its date, the link, and why it backs the line."""
    items = []
    for c in claims:
        name = esc(", ".join(x for x in (c["source"], c.get("date", "")) if x))
        if c.get("url"):
            name = f'<a class="link" style="{S["link"]};font-size:14px" href="{esc(c["url"])}" target="_blank" rel="noopener">{name}</a>'
        quote = f"“{esc(c['text'])}”"
        why = f' <span class="src-why" style="{S["src-why"]}">· {esc(c["why"])}</span>' if c.get("why") else ""
        proof = ""
        if c.get("quote"):  # the source's own words, copied by the fact checker, so he need not click to see it holds
            proof += f'<q class="src-q" style="{S["src-q"]}">{esc(c["quote"])}</q>'
        if c.get("verdict"):
            v = c["verdict"]
            st = S["src-v"] + (";" + S["src-v-warn"] if v not in ("found", "own file") else "")
            by = ", ".join(x for x in (c.get("checked_by", ""), c.get("checked_at", "")) if x)
            proof += (f'<span class="src-v" style="{st}">{esc(VERDICTS.get(v, v))}</span>'
                      + (f'<span class="src-by" style="{S["src-by"]}">checked by {esc(by)}</span>' if by else ""))
        items.append(f"<li>{quote} · {name}{why}{proof}</li>")
    return el("ol", "src-ol", "".join(items))


def li_post(author: dict, text: str, image: str = "", alt: str = "", commentable: bool = False,
            pages: list[str] | None = None, doc_title: str = "", claims: list | None = None) -> str:
    """The post as the LinkedIn feed shows it: his photo or initials, name, headline, the text cut at ...more,
    the image under it, the action bar. Drawn from his files only; nothing is fetched from LinkedIn."""
    name = author["name"]
    if author.get("photo"):
        av = f'<img class="li-av" style="{S["li-av"]}" alt="" src="{inline_image(author["photo"])}">'
    else:
        av = el("span", "li-av", esc("".join(w[0] for w in name.split()[:2]).upper()), ' aria-hidden="true"')
    who = el("span", "li-name", esc(name))
    if author.get("headline"):
        who += el("span", "li-sub", esc(author["headline"]))
    who += el("span", "li-sub", "Now · " + GLOBE_SVG)
    out = el("div", "li-head", av + el("span", "li-who", who))
    if li_cut(text)[1]:
        # The preview is cut at exactly three lines, as the feed does; "...more" sits over the end of the third
        # line. Opening it shows the whole text; the closed preview hides itself (stylesheet, or the handler).
        more = el("span", "li-more", "…more")
        summary = el("summary", "li-sum", el("div", "li-text li-clamp", li_text(text, claims)) + more)
        full = el("div", "li-text", li_text(text, claims), _SELECT if commentable else "")
        out += el("details", "li-details", summary + full, f' ontoggle="{esc(_OPEN_ALL)}"')
    else:
        out += el("div", "li-text", li_text(text, claims), _SELECT if commentable else "")
    if pages:  # a document post: LinkedIn puts the title and page count above the pages
        bar = el("div", "li-doc", esc(doc_title or "Document") + f" · {len(pages)} pages")
        out += bar + page_viewer(pages, alt or "the carousel", "li-img")
    elif image:
        out += vx_wrap(f'<img class="li-img" style="{S["li-img"]}" alt="{esc(alt or "the image")}" src="{inline_image(image)}">', image)
    acts = "".join(el("span", "li-act", _ACT.format(svg) + esc(label)) for label, svg in LI_ACTS)
    out += el("div", "li-acts", acts, ' aria-hidden="true"')
    return el("article", "li", out, ' aria-label="How the post looks on LinkedIn"')


def _num(x: float) -> str:
    return f"{x:g}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def score_sentence(sc: dict) -> str:
    """A score as he would say it: the total against his bar, then the strongest and weakest parts by name."""
    out = f"Scores {_num(sc['total'])} out of 10. Your bar is {_num(sc['bar'])}."
    parts = sc.get("parts", [])
    if parts:
        hi, lo = max(v for _, v in parts), min(v for _, v in parts)
        best = [n for n, v in parts if v == hi]
        if hi != lo:
            worst = [n for n, v in parts if v == lo]
            each = lambda ns: " each" if len(ns) > 1 else ""
            out += f" Strongest: {_and(best)} ({_num(hi)}{each(best)}). Weakest: {_and(worst)} ({_num(lo)}{each(worst)})."
        else:
            out += f" Every part scores {_num(hi)}."
    if sc.get("note"):
        out += " " + cap_first(sc["note"].strip().rstrip(".")) + "."
    return out


def render_card(o: dict, idx: int, why: str, author: dict | None = None) -> str:
    """One option: number (and "Recommended") with its Choose button, the heading, the reason, the facts it rests
    on, what it needs from him; a text is shown beside that as a LinkedIn post, an image as the image."""
    rec = bool(o.get("recommended"))
    label = o.get("label", "")
    heading = o.get("hook") or cap_first(label)
    top = el("span", "card-num card-num-rec" if rec else "card-num", str(idx))
    if rec:
        top += el("span", "card-tag", "Recommended")
    # the choice sits on the card (accepted live, 4 Nov 2026); a click copies the number for the chat
    copy_js = (f"var b=this,c=b.closest('[data-draft]'),s=b.closest('[data-c]'),m=(window.LC&&c)?LC.msg(c):'',"
               f"p=(window.PC&&s)?PC.msg(s.getAttribute('data-c')):'',t='{idx}'+(m?'\\n'+m:'')+(p?'\\n'+p:'');m=m||p;"
               f"if(window.PC&&PC.can==='available'){{PC.post(t,b);return;}}"
               f"if(navigator.clipboard){{navigator.clipboard.writeText(t).then(function(){{"
               f"var l='Copied {idx}'+(m?' with your comments':'')+' · paste it in the chat';"
               f"if(window.LC){{LC.mark(b,l);}}else{{b.textContent=l;b.classList.add('copied');}}}},function(){{}});}}")
    top += ('<span style="margin-left:auto">'
            + el("button", "go go-rec" if rec else "go", f"Choose {idx}", f' type="button" onclick="{esc(copy_js)}"')
            + "</span>")
    info = el("div", "card-top", top)
    if o.get("hook") and label:
        info += el("span", "card-lab", esc(label))
    if heading:
        info += el("h2", "card-hook card-hook-rec" if rec else "card-hook", esc(heading), ' data-c="the hook"')
    reason = why if rec else o.get("reason", "")
    if reason:  # every card has the same structure: number, heading, reason, facts
        info += el("p", "card-why", esc(cap_first(reason)), ' data-c="the reason"')
    facts = [(k, el("p", "card-p", sentence(v))) for k, v in o.get("lines", [])]
    if o.get("score"):
        facts.append(("How it scores", el("p", "card-p", esc(score_sentence(o["score"])))))
    if o.get("sources"):  # every fact can show where it came from (his rule of 29 Oct)
        links = "".join(f'<a class="link" style="{S["link"]};display:block;font-size:14px;margin:0 0 4px" href="{esc(url)}" '
                        f'target="_blank" rel="noopener">{esc(label)}</a>' if url else el("span", "card-p", esc(label))
                        for label, url in o["sources"])
        facts.append(("Sources", links))
    if o.get("claims"):  # every claim in the draft, numbered as in the text, with its source
        facts.append(("Where each claim comes from", render_sources(o["claims"])))
    if o.get("hooks"):  # the other hook candidates, each scored on his course's five components
        items = []
        for h in o["hooks"]:
            meta = " · ".join(x for x in (f"{h['score']} of 5" if h.get("score") is not None else "",
                                          f"lacks {h['lacks']}" if h.get("lacks") else "") if x)
            items.append(el("li", "hk-li", el("p", "hk-text", esc(h["text"])) + _phrase_btn(f"{idx}, hook {h['label']}", f"Use hook {h['label']}")
                            + (el("p", "hk-meta", esc(meta)) if meta else ""), f' data-c="hook {esc(h["label"])}"'))
        facts.append(("Other hooks for this draft", el("ul", "hk", "".join(items))))
    about = [x.strip() for x in o.get("meta", "").split("·") if x.strip()]
    if o.get("text"):
        about.append(f"{len(o['text']):,} characters")
    if o.get("file"):
        about.append("Full size: " + o["file"])
    if about:
        pills = "".join(el("span", "pill", esc(cap_first(x))) for x in about)
        facts.append(("The carousel" if o.get("pages") else "The image" if o.get("image") else "The length" if o.get("text") and len(about) == 1 else "The post", el("div", "pills", pills)))
    if facts:
        cells = "".join(el("div", "card-fact" + (" card-fact-next" if i else ""), el("span", "card-fact-lab", esc(k)) + v,
                           f' data-c="{esc(k.lower())}"') for i, (k, v) in enumerate(facts))
        n = 1 if (o.get("text") or o.get("image") or o.get("pages")) else min(len(facts), 3)  # beside a post or image, facts stack
        info += f'<div class="card-facts" style="{S["card-facts"]};--n:{n}">{cells}</div>'
    if o.get("needs"):
        info += el("p", "card-needs", el("b", "b", "Needs from you") + " · " + esc(o["needs"]))
    media = ""
    if o.get("text"):
        media = li_post(author, o["text"], commentable=True, claims=o.get("claims")) + render_comments()  # under the post, where the preview leaves room
    elif o.get("pages"):
        media = page_viewer(o["pages"], f"option {idx}: {heading or 'carousel'}", full=o.get("open", ""))
    elif o.get("image"):
        alt = f"option {idx}: {heading or 'image'}"
        media = vx_wrap(f'<img class="card-img" style="{S["card-img"]}" alt="{esc(alt)}" src="{inline_image(o["image"])}">', o["image"])
        if o.get("open"):
            media = f'<div style="display:flex;flex-direction:column;align-items:center;min-height:0;height:100%">{media}{_open_link(o["open"])}</div>'
    if o.get("before") and Path(o["before"]).is_file():  # after a redraw: what it looked like before his comment
        media += el("p", "before", f'<img class="before-img" style="{S["before-img"]}" alt="before" src="{inline_image(o["before"])}">'
                    + esc(o.get("before_note", "Before your comment")))
    if media and not o.get("text"):  # a visual takes feedback too: one box, copied with its number
        info += render_comments(visual=True)
    kind = "split split-img" if (o.get("image") or o.get("pages")) else "split"
    body = el("div", kind, el("div", "split-info", info) + el("div", "split-media", media)) if media else info
    kind_name = "Draft" if o.get("text") else "Visual" if media else "Idea"
    target = f' data-draft="{kind_name} {idx}"' if media else ""
    return el("section", "card card-rec" if rec else "card", body, f' aria-label="option {idx}"{target} data-c="{kind_name} {idx}"')


ARROW_L = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>')
ARROW_R = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>')
# Inline handlers only: a page shown in a live preview or a sanitised viewer may not run <script> blocks.
_MOTION = "matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'"
_CURRENT = ("var m=t.scrollLeft+t.clientWidth/2,i=0,b=1e9;[].forEach.call(t.children,function(x,k){"
            "var q=Math.abs(x.offsetLeft+x.offsetWidth/2-m);if(q<b){b=q;i=k}});")
_SYNC = ("var n=t.children.length;[].forEach.call(t.children,function(x,k){x.classList.toggle('on',k===i)});"
         "c.querySelectorAll('.pdot').forEach(function(x,k){x.classList.toggle('on',k===i)});"
         "var f=+c.getAttribute('data-first');c.querySelector('.count').textContent=f===1?'Option '+(i+1)+' of '+n:'Option '+(f+i)+' · '+(i+1)+' of '+n+' here';"
         "c.querySelector('.prev').disabled=i===0;c.querySelector('.next').disabled=i===n-1;")


def _go(target: str) -> str:
    return (f"var c=this.closest('.car'),t=c.querySelector('.track');{_CURRENT}var j={target};"
            "j=Math.max(0,Math.min(t.children.length-1,j));var x=t.children[j];"
            f"t.scrollTo({{left:x.offsetLeft+x.offsetWidth/2-t.clientWidth/2,behavior:{_MOTION}}});")


def render_carousel(cards: list[str], first: int = 1) -> str:
    """The options as full slides: one card in focus, arrows on the sheet edges, dots and a count below.
    Without JavaScript the track still scrolls sideways; without the stylesheet its scrollbar shows."""
    n = len(cards)
    slides = "".join(
        c.replace('class="card', 'class="slide' + (" on" if k == 0 else "") + ' card', 1)
         .replace('style="', f'style="{S["slide"]};', 1) for k, c in enumerate(cards))
    on_scroll = f"var t=this,c=t.closest('.car');{_CURRENT}{_SYNC}"
    on_key = ("if(event.key==='ArrowRight'){this.closest('.car').querySelector('.next').click();event.preventDefault();}"
              "if(event.key==='ArrowLeft'){this.closest('.car').querySelector('.prev').click();event.preventDefault();}")
    prev = el("button", "arw prev", ARROW_L, f' type="button" aria-label="Previous option" disabled onclick="{esc(_go("i-1"))}"')
    nxt = el("button", "arw next", ARROW_R, f' type="button" aria-label="Next option" onclick="{esc(_go("i+1"))}"')
    track = el("div", "track", slides, f' tabindex="0" role="group" aria-label="The {n} options, one at a time"'
                                       f' onscroll="{esc(on_scroll)}" onkeydown="{esc(on_key)}"')
    dots = "".join(el("button", "pdot on" if k == 0 else "pdot", "", f' type="button" aria-label="Option {first + k}"'
                                                                   f' onclick="{esc(_go(str(k)))}"') for k in range(n))
    label = f"Option 1 of {n}" if first == 1 else f"Option {first} · 1 of {n} here"
    pager = el("div", "pager", el("div", "dots", dots) + el("span", "count", label, ' aria-live="polite"'))
    return el("div", "car", prev + nxt + track + pager, f' data-first="{first}"')


STAR_SVG = ('<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
            '<path d="m12 2.8 2.8 5.8 6.3.9-4.6 4.4 1.1 6.3L12 17.2l-5.6 3 1.1-6.3L2.9 9.5l6.3-.9L12 2.8Z"/></svg>')


def _send_js(text_js: str) -> str:
    """A button that answers: sent to Claude where the page can, copied for the chat where it cannot."""
    return (f"var b=this,t={text_js};if(window.PC&&PC.post){{PC.post(t,b);return;}}"
            "if(navigator.clipboard){navigator.clipboard.writeText(t).then(function(){"
            "var l=b.querySelector('.lbl')||b;l.textContent='Copied · paste it in the chat';b.classList.add('copied');},function(){});}")


def _phrase_btn(phrase: str, label: str, secondary: bool = False) -> str:
    js = _send_js(json.dumps(phrase))
    if secondary:
        return el("button", "go", el("span", "lbl", esc(label)), f' type="button" onclick="{esc(js)}"')
    return el("button", "go go-rec", esc(label), f' type="button" onclick="{esc(js)}"')


def render_formats(spec: dict, author: dict | None) -> str:
    """Visual assets: a tab per format, the recommended one first and open. A drawn format shows its variants
    in the carousel; the others say which word to type, because only the chat can ask for a drawing."""
    formats = sorted(spec["formats"], key=lambda f: not f.get("recommended"))
    by_fmt = {f["key"]: [o for o in spec.get("options", []) if o.get("format") == f["key"]] for f in formats}
    tabs, panels, number = [], [], 1
    on_js_tpl = ("var me=this,w=me.closest('.fmt'),k=+me.dataset.k;"
                 "w.querySelectorAll('.tab').forEach(function(x){{var on=x===me;x.style.cssText=on?{on}:{off};"
                 "x.setAttribute('aria-selected',on);}});"
                 "w.querySelectorAll('.fpanel').forEach(function(p,i){{p.style.display=i===k?'flex':'none';}});")
    on_js = on_js_tpl.format(on=json.dumps(S["tab-on"]), off=json.dumps(S["tab"]))
    for k, f in enumerate(formats):
        on = k == 0
        star = el("span", "tab-star", STAR_SVG) if f.get("recommended") else ""
        label = esc(f["label"]) + (f' <span style="font-weight:400;color:{INK3}">· recommended</span>' if f.get("recommended") else "")
        tabs.append(f'<button class="tab{" tab-on" if on else ""}" style="{S["tab-on" if on else "tab"]}" type="button" role="tab" '
                    f'aria-selected="{"true" if on else "false"}" data-k="{k}" onclick="{esc(on_js)}">{star}{label}</button>')
        opts = sorted(by_fmt[f["key"]], key=lambda o: not o.get("recommended"))
        inner = el("p", "fmt-why", esc(cap_first(f["reason"]))) if f.get("reason") else ""
        if opts:
            cards = [render_card(o, number + i, spec.get("why", ""), author) for i, o in enumerate(opts)]
            inner += render_carousel(cards, number)
            number += len(opts)
        elif f.get("none"):
            inner += el("div", "empty", el("h2", "empty-title", "Post it as text only")
                        + (el("p", "empty-p", esc(f["note"])) if f.get("note") else "")
                        + el("p", "empty-p", f"Type “{esc(f['phrase'])}” in the chat and the post goes out without a visual.")
                        + _phrase_btn(f["phrase"], f"Copy “{f['phrase']}”"))
        else:
            inner += el("div", "empty", el("h2", "empty-title", f"No {esc(f['label'].lower())} drawn yet")
                        + (el("p", "empty-p", esc(f["note"])) if f.get("note") else "")
                        + el("p", "empty-p", f"Type “{esc(f['phrase'])}” in the chat and I draw three, in your brand.")
                        + _phrase_btn(f["phrase"], f"Copy “{f['phrase']}”"))
        style = S["fpanel"] + ("" if on else ";display:none")
        panels.append(f'<div class="fpanel" style="{style}" role="tabpanel">{inner}</div>')
    return el("div", "fmt", el("div", "tabs", "".join(tabs), ' role="tablist" aria-label="Formats"') + "".join(panels))


COPY_SVG = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/>'
            '<path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>')
_COPY_BOX = ("var b=this,t=this.closest('.box').querySelector('.copy-src').textContent;if(navigator.clipboard){"
             "navigator.clipboard.writeText(t).then(function(){b.querySelector('.lbl').textContent='Copied';b.classList.add('copied');},"
             "function(){});}")


def _copy_box(title: str, text: str, label: str, meta: str = "", show: bool = True, blocked: bool = False) -> str:
    """A box with a copy button; the text is shown, or kept hidden when it is already in the preview."""
    btn = el("button", "copy-btn", COPY_SVG + el("span", "lbl", esc(label)), f' type="button" onclick="{esc(_COPY_BOX)}"')
    head = el("div", "box-head", el("h2", "box-title", esc(title)) + ("" if blocked else btn))
    src = el("div", "copy-src", esc(text)) if show else f'<div class="copy-src" hidden>{esc(text)}</div>'
    return el("section", "box", head + src + (el("p", "box-meta", esc(meta)) if meta else ""))


def _checks(checks: list, not_checked: str = "") -> str:
    pills = "".join(el("span", "check check-warn" if st == "warn" else "check", (CHECK_SVG if st == "ok" else "") + esc(t))
                    for t, st in checks)
    out = el("div", "checks", pills)
    if not_checked:
        out += el("p", "box-meta", el("b", "b", "Not checked") + " · " + esc(not_checked))
    return out


def _alert(ask_you: str = "", why: str = "") -> str:
    """The one open question, said plainly: what the post says, why it waits on him, then the question."""
    if not ask_you:
        return ""
    body = el("span", "pk-alert-title", "One question before you post")
    if why:
        body += el("span", "", esc(why))
    body += el("span", "pk-alert-q", esc(ask_you))
    return el("div", "pk-alert", body, ' role="note"')


COMMENT_SVG = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8.5 8.5 0 0 1-12.4 7.6L3 21l1.4-5.2A8.5 8.5 0 1 1 21 12Z"/></svg>')
_SELECT = ' onmouseup="window.LC&amp;&amp;LC.sel(this)" onkeyup="window.LC&amp;&amp;LC.sel(this)"'


def comment_lib() -> str:
    """The comment tool, defined once from the body's onload (inline handlers run where <script> blocks may not).
    Select words in a draft, click Comment, type; every comment names its draft and quotes the words, and one button
    copies them all for the chat. Comments are kept in the browser, per page and draft, until he clears them."""
    js = ("window.LC={pend:null,"
          "key:function(c){return 'lc:'+location.pathname+':'+c.getAttribute('data-draft');},"
          "sel:function(el){var s=window.getSelection(),q=s?s.toString().replace(/\\s+/g,' ').trim():'',b=document.getElementById('lc-pop');"
          "if(!b)return;if(!q||!s.rangeCount||!el.contains(s.anchorNode)){b.style.display='none';LC.pend=null;return;}"
          "var r=s.getRangeAt(0).getBoundingClientRect();b.style.display='inline-flex';"
          "b.style.left=Math.max(8,Math.min(innerWidth-170,r.left+r.width/2-60))+'px';"
          "b.style.top=(r.bottom+52<innerHeight?r.bottom+8:Math.max(8,r.top-48))+'px';"
          "LC.pend={q:q,c:el.closest('[data-draft]')};},"
          "add:function(){var p=LC.pend;if(!p)return;document.getElementById('lc-pop').style.display='none';"
          "window.getSelection().removeAllRanges();var tab=p.c.querySelector('[data-pane=comments]');if(tab)tab.click();"
          "var t=LC.item(p.c,p.q,'');LC.save(p.c);t.focus();LC.pend=null;},"
          "item:function(c,q,v){var l=c.querySelector('.lc-list'),d=document.createElement('div');d.className='lc-item';"
          f"d.style.cssText={json.dumps(S['lc-item'])};var p=document.createElement('p');p.className='lc-q';"
          f"p.style.cssText={json.dumps(S['lc-q'])};p.textContent='\\u201c'+(q.length>140?q.slice(0,137)+'\\u2026':q)+'\\u201d';p.setAttribute('data-q',q);"
          "var t=document.createElement('textarea');t.rows=2;t.placeholder='What should change here?';"
          f"t.style.cssText={json.dumps(S['lc-ta'])};t.value=v||'';t.oninput=function(){{LC.save(c);}};"
          "var x=document.createElement('button');x.type='button';x.className='lc-rm';x.textContent='Remove';"
          f"x.style.cssText={json.dumps(S['lc-rm'])};x.onclick=function(){{d.parentNode.removeChild(d);LC.save(c);}};"
          "d.appendChild(p);d.appendChild(t);d.appendChild(x);l.appendChild(d);return t;},"
          "data:function(c){return {items:[].map.call(c.querySelectorAll('.lc-item'),function(d){return {q:d.querySelector('.lc-q').getAttribute('data-q'),"
          "t:d.querySelector('textarea').value};}),all:(c.querySelector('.lc-all')||{value:''}).value};},"
          "save:function(c){try{localStorage.setItem(LC.key(c),JSON.stringify(LC.data(c)));}catch(e){}LC.count(c);},"
          "count:function(c){var d=LC.data(c),n=d.items.filter(function(it){return it.t.trim();}).length+(d.all.trim()?1:0),"
          "b=c.querySelector('.lc-copy'),e=c.querySelector('.lc-empty');"
          "if(e)e.style.display=d.items.length?'none':'block';"
          "if(window.PC&&PC.ready)PC.draw();"
          "if(b){b.classList.remove('copied');b.querySelector('.lbl').textContent=n?('Copy '+(n>1?'all '+n+' comments':'the comment')+' for the chat'):'Copy for the chat';b.disabled=!n;}},"
          "msg:function(c){var d=LC.data(c);if(!d.items.length&&!d.all.trim())return '';var m='My comments on '+c.getAttribute('data-draft')+':';"
          "d.items.forEach(function(it,i){m+='\\n'+(i+1)+'. On \\u201c'+it.q+'\\u201d: '+(it.t.trim()||'(see this)');});"
          "if(d.all.trim())m+='\\n'+(d.items.length?'Overall: ':'')+d.all.trim();return m;},"
          "mark:function(b,l){[].forEach.call(document.querySelectorAll('[data-orig]'),function(x){var t=x.querySelector('.lbl')||x;"
          "t.textContent=x.getAttribute('data-orig');x.classList.remove('copied');});var t=b.querySelector('.lbl')||b;"
          "if(!b.getAttribute('data-orig'))b.setAttribute('data-orig',t.textContent);t.textContent=l;b.classList.add('copied');},"
          "copy:function(b){var m=LC.msg(b.closest('[data-draft]'));if(!m)return;"
          "if(navigator.clipboard)navigator.clipboard.writeText(m).then(function(){LC.mark(b,'Copied · paste it in the chat');},function(){});},"
          "init:function(){[].forEach.call(document.querySelectorAll('[data-draft]'),function(c){var s=null;"
          "try{s=JSON.parse(localStorage.getItem(LC.key(c))||'null');}catch(e){}"
          "if(s){(s.items||[]).forEach(function(it){LC.item(c,it.q,it.t);});var a=c.querySelector('.lc-all');if(a)a.value=s.all||'';"
          "if((s.items||[]).length){var dt=c.querySelector('.li-details');if(dt)dt.open=true;}}LC.count(c);});"
          "document.addEventListener('mousedown',function(e){var b=document.getElementById('lc-pop');if(b&&!b.contains(e.target))b.style.display='none';});}};"
          "LC.init();")
    return js


def point_lib() -> str:
    """Point at anything to comment on it (his ask of 4 Nov 2026: like impeccable, few clicks).
    Hovering an element with a data-c label shows a Comment chip; selecting words anywhere shows the same; a click
    on an element of a visual opens the editor at once. Enter saves, Esc cancels. Every comment, his draft comments
    included, sits in one tray at the bottom right, and one button copies them all for the chat."""
    q = json.dumps
    js = ("window.PC={list:[],pend:null,cur:null,sq:null,ready:false,"
          "label:function(n){var a=[];while(n&&n.getAttribute){var c=n.getAttribute('data-c');if(c)a.unshift(c);n=n.parentNode;}return a.join(' · ');},"
          "ui:function(n){return n&&n.closest&&n.closest('#pc-chip,#pc-ed,#pc-tray,#pc-pop,#lc-pop');},"
          "hover:function(e){if(PC.pend||PC.ui(e.target))return;var t=e.target.closest?e.target.closest('[data-c]'):null,"
          "ch=document.getElementById('pc-chip');if(!t||t.classList.contains('vx-el')){ch.style.display='none';PC.cur=null;return;}"
          "PC.cur=t;var r=t.getBoundingClientRect();ch.style.display='inline-flex';"
          "ch.querySelector('.lbl').textContent='Comment on '+(t.getAttribute('data-c').length>22?'this':t.getAttribute('data-c'));PC.place(ch,r);},"
          # The chip never sits on a button, link or field: the first free spot of top right inside, above, below, top left inside.
          "place:function(ch,r){var w=ch.offsetWidth||130,h=ch.offsetHeight||30,cl=function(v,a,b){return Math.max(a,Math.min(b,v));},"
          "x=cl(r.right-w-6,8,innerWidth-w-8),spots=[[x,r.top+6],[x,r.top-h-2],[x,r.bottom+2],[cl(r.left+6,8,innerWidth-w-8),r.top+6]],"
          "cs=[].filter.call(document.querySelectorAll('button,a[href],input,textarea,select,summary'),function(c){return !PC.ui(c)&&c.offsetParent!==null;}),"
          "free=function(s){if(s[1]<8||s[1]>innerHeight-h-8)return false;return !cs.some(function(c){var q=c.getBoundingClientRect();"
          "return q.left<s[0]+w+4&&q.right>s[0]-4&&q.top<s[1]+h+4&&q.bottom>s[1]-4;});},"
          "p=spots.filter(free)[0]||[x,cl(r.top-h-2,8,innerHeight-h-8)];ch.style.left=p[0]+'px';ch.style.top=p[1]+'px';},"
          "open:function(n,qt,x,y){var ed=document.getElementById('pc-ed'),l=PC.label(n);PC.pend={l:l,q:qt||'',el:n};PC.check();"
          "ed.querySelector('.pc-lab').textContent=l+(qt?' · “'+(qt.length>90?qt.slice(0,87)+'…':qt)+'”':'');"
          "var ta=ed.querySelector('textarea');ta.value='';ed.style.display='flex';"
          "ed.style.left=Math.max(8,Math.min(innerWidth-336,x))+'px';ed.style.top=Math.max(8,Math.min(innerHeight-200,y))+'px';"
          "document.getElementById('pc-chip').style.display='none';ta.focus();},"
          "chip:function(){var t=PC.cur;if(!t)return;var r=t.getBoundingClientRect();PC.open(t,'',r.right-330,r.top+44);},"
          "sel:function(){if(PC.pend)return;var s=getSelection(),qt=s?s.toString().replace(/\\s+/g,' ').trim():'',p=document.getElementById('pc-pop');"
          "if(!qt||!s.rangeCount){p.style.display='none';return;}var n=s.anchorNode;n=n&&n.nodeType===3?n.parentNode:n;"
          "if(!n||!n.closest||PC.ui(n)||n.closest('[data-draft] .li-text,.rf-text'))return;var t=n.closest('[data-c]');if(!t)return;"
          "var r=s.getRangeAt(0).getBoundingClientRect();PC.sq={t:t,q:qt,x:r.left,y:r.bottom+10};p.style.display='inline-flex';"
          "p.style.left=Math.max(8,Math.min(innerWidth-170,r.left+r.width/2-60))+'px';p.style.top=(r.bottom+52<innerHeight?r.bottom+8:Math.max(8,r.top-48))+'px';},"
          "pop:function(){var v=PC.sq;if(!v)return;document.getElementById('pc-pop').style.display='none';getSelection().removeAllRanges();PC.open(v.t,v.q,v.x,v.y);PC.sq=null;},"
          "save:function(){var ed=document.getElementById('pc-ed'),t=ed.querySelector('textarea').value.trim();"
          "if(t&&PC.pend){PC.list.push({l:PC.pend.l,q:PC.pend.q,t:t});PC.store();}PC.close();},"
          # on a published artifact the page's comment can go straight to Claude (the comments capability); else the tray
          "line:function(c){return c.l+(c.q?' \u00b7 \u201c'+c.q+'\u201d':'')+': '+c.t;},"
          "check:function(){var c=PC.cm,b=document.getElementById('pc-send'),a=document.querySelector('#pc-tray .pc-sendall');"
          "if(!c||!c.canSendToClaude){if(b)b.style.display='none';return;}c.canSendToClaude().then(function(v){PC.can=v;"
          "if(b)b.style.display=v==='available'?'inline-flex':'none';PC.draw();},function(){PC.can='off';});},"
          "say:function(m){var h=document.querySelector('#pc-tray .pc-hint');h.textContent=m;h.style.display='inline';},"
          "send:function(){var ed=document.getElementById('pc-ed'),t=ed.querySelector('textarea').value.trim(),p=PC.pend;"
          "if(!t||!p)return;if(PC.can!=='available'||!PC.cm){PC.save();return;}var it={l:p.l,q:p.q,t:t},el=p.el;PC.close();"
          "PC.cm.anchorFor(el).then(function(a){return PC.cm.sendToClaude({anchor:a,text:PC.line(it).slice(0,3900)});})"
          ".then(function(){PC.say('Sent to Claude: '+it.l);},function(e){PC.list.push(it);PC.store();"
          "PC.say('Not sent ('+((e&&e.code)||'error')+'). Kept here: copy it for the chat.');});},"
          "post:function(t,b){var l=b?(b.querySelector('.lbl')||b):null,say=function(x){if(l)l.textContent=x;if(b)b.classList.add('copied');};"
          # never a silent button (Cowork test, 4 Nov 2026: a click before the page knew it could send did nothing visible)
          "var no=function(){say('Type \u201c'+t+'\u201d in the chat');},"
          "cp=function(){if(!navigator.clipboard){no();return;}navigator.clipboard.writeText(t).then(function(){say('Copied \u00b7 paste it in the chat');},no);};"
          "if(PC.can===undefined&&!(b&&b.dataset.waited)){if(b)b.dataset.waited='1';say('Sending\u2026');"
          "setTimeout(function(){PC.post(t,b);},PC.cm?1500:4000);return;}"
          "if(PC.can!=='available'||!PC.cm){cp();return;}var at=(b&&b.closest('[data-c]'))||document.querySelector('.sheet')||document.body;"
          "PC.cm.anchorFor(at).then(function(a){return PC.cm.sendToClaude({anchor:a,text:t.slice(0,3900)});})"
          ".then(function(){say('Sent to Claude');},function(){cp();});},"
          "sendAll:function(b){var m=PC.all();if(!m||!PC.cm)return;var sh=document.querySelector('.sheet')||document.body;"
          "PC.cm.anchorFor(sh).then(function(a){return PC.cm.sendToClaude({anchor:a,text:m.slice(0,3900)});}).then(function(){"
          "PC.list=[];PC.store();PC.say('Sent to Claude');},function(e){PC.say('Not sent ('+((e&&e.code)||'error')+'). Copy them for the chat.');});},"
          "close:function(){document.getElementById('pc-ed').style.display='none';PC.pend=null;},"
          "keys:function(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();if(PC.can==='available')PC.send();else PC.save();}else if(e.key==='Escape'){PC.close();}},"
          "store:function(){try{localStorage.setItem(PC.k,JSON.stringify(PC.list));}catch(e){}PC.draw();},"
          "lcn:function(){if(!window.LC)return 0;var n=0;[].forEach.call(document.querySelectorAll('[data-draft]'),function(c){"
          "var d=LC.data(c);n+=d.items.filter(function(it){return it.t.trim();}).length+(d.all.trim()?1:0);});return n;},"
          "draw:function(){var tr=document.getElementById('pc-tray');if(!tr)return;var n=PC.list.length+PC.lcn(),"
          "b=tr.querySelector('.pc-copy'),ul=tr.querySelector('.pc-items');"
          "tr.querySelector('.pc-n').textContent=n?(n+(n>1?' comments':' comment')):'';"
          "tr.querySelector('.pc-hint').style.display=n?'none':'inline';b.style.display=n?'inline-flex':'none';"
          "b.querySelector('.lbl').textContent='Copy '+(n>1?'all '+n:'it')+' for the chat';ul.innerHTML='';"
          "var sa=tr.querySelector('.pc-sendall');if(sa)sa.style.display=(n&&PC.can==='available')?'inline-flex':'none';"
          "PC.list.forEach(function(c,i){var li=document.createElement('li');li.textContent=c.l+(c.q?' · “'+c.q+'”':'')+': '+c.t;"
          f"var x=document.createElement('button');x.type='button';x.textContent='Remove';x.style.cssText={q(S['pc-x'])};"
          "x.onclick=function(){PC.list.splice(i,1);PC.store();};li.appendChild(x);ul.appendChild(li);});"
          "if(!n)ul.style.display='none';},"
          "toggle:function(){var ul=document.querySelector('#pc-tray .pc-items');ul.style.display=ul.style.display==='grid'?'none':'grid';},"
          "msg:function(only){var a=[];PC.list.forEach(function(c){if(only&&c.l!==only&&c.l.indexOf(only+' · ')!==0)return;"
          "a.push((a.length+1)+'. '+c.l+(c.q?', on “'+c.q+'”':'')+': '+c.t);});return a.join('\\n');},"
          "all:function(){var a=[],m=PC.msg();if(m)a.push(m);if(window.LC)[].forEach.call(document.querySelectorAll('[data-draft]'),function(c){"
          "var x=LC.msg(c);if(x)a.push(x);});return a.length?'My comments on '+document.title+':\\n'+a.join('\\n'):'';},"
          "copy:function(b){var m=PC.all();if(!m||!navigator.clipboard)return;navigator.clipboard.writeText(m).then(function(){"
          "b.querySelector('.lbl').textContent='Copied · paste it in the chat';},function(){});},"
          "init:function(){PC.k='pc:'+location.pathname;try{PC.list=JSON.parse(localStorage.getItem(PC.k)||'[]');}catch(e){PC.list=[];}"
          "document.addEventListener('mouseover',PC.hover);document.addEventListener('mouseup',function(){setTimeout(PC.sel,0);});"
          "document.addEventListener('mousedown',function(e){var p=document.getElementById('pc-pop');if(p&&!p.contains(e.target))p.style.display='none';"
          "var ed=document.getElementById('pc-ed');if(PC.pend&&ed&&!ed.contains(e.target)&&!PC.ui(e.target)&&!(e.target.classList&&e.target.classList.contains('vx-el')))PC.close();});"
          "PC.ready=true;PC.draw();"
          "try{if(window.claude&&claude.use)claude.use('comments').then(function(c){PC.cm=c;PC.check();},function(){});}catch(e){}}};PC.init();")
    return js


def point_ui(rail: bool = True) -> str:
    """The chip, the selection button, the editor and the tray the point tool uses; fixed, so they never move the page."""
    chip = (f'<button id="pc-chip" type="button" style="{S["pc-chip"]}" onmousedown="event.preventDefault()" '
            f'onclick="window.PC&amp;&amp;PC.chip()">{COMMENT_SVG}<span class="lbl">Comment</span></button>')
    pop = (f'<button id="pc-pop" type="button" style="{S["lc-pop"]}" onmousedown="event.preventDefault()" '
           f'onclick="window.PC&amp;&amp;PC.pop()">{COMMENT_SVG}Comment</button>')
    ed = (f'<div id="pc-ed" role="dialog" aria-label="Your comment" style="{S["pc-ed"]}">'
          f'<p class="pc-lab" style="{S["pc-lab"]}"></p>'
          f'<textarea rows="3" placeholder="What should change here? Enter saves, Esc cancels." style="{S["lc-ta"]}" '
          'onkeydown="window.PC&amp;&amp;PC.keys(event)"></textarea>'
          f'<div style="{S["pc-row"]}"><button type="button" style="{S["lc-rm"]}" onclick="window.PC&amp;&amp;PC.close()">Cancel</button>'
          f'<button type="button" class="go" style="{S["go-sm"]}" onclick="window.PC&amp;&amp;PC.save()">Add to my list</button>'
          f'<button id="pc-send" type="button" class="go go-rec" style="{S["go-sm"]};display:none" onclick="window.PC&amp;&amp;PC.send()">Send to Claude</button>'
          '</div></div>')
    where = "" if rail else ";left:auto;right:16px;width:auto;max-width:380px"  # under the rail, or bottom right without one
    tray = (f'<aside id="pc-tray" aria-label="Your comments on this page" style="{S["pc-tray"]}{where}">'
            f'<div style="{S["pc-head"]}">{COMMENT_SVG}'
            f'<button type="button" class="pc-n" style="{S["pc-n"]}" onclick="window.PC&amp;&amp;PC.toggle()"></button>'
            f'<span class="pc-hint" style="{S["pc-hint"]}">Point at anything, or select words, to comment</span>'
            f'<button type="button" class="copy-btn pc-copy" style="{S["copy-btn"]};display:none;margin-left:auto;font-size:14px;padding:6px 12px" '
            f'onclick="window.PC&amp;&amp;PC.copy(this)">{COPY_SVG}<span class="lbl">Copy for the chat</span></button>'
            f'<button type="button" class="go go-rec pc-sendall" style="{S["go-sm"]};display:none" '
            f'onclick="window.PC&amp;&amp;PC.sendAll(this)">Send all to Claude</button></div>'
            f'<ol class="pc-items" style="{S["pc-items"]}"></ol></aside>')
    return chip + pop + ed + tray


def render_comments(visual: bool = False) -> str:
    """The comment box beside a draft: the comments he made by selecting words, a line for anything else, one copy.
    On a visual there is nothing to select, so only the line: what to change in this image or carousel."""
    head = el("span", "card-fact-lab", "Your comments")
    empty = ("" if visual else
             el("p", "lc-empty", "Select any words in the post to comment on them. Open it with “…more” to see all of it."))
    hint = "What should change in this one? (a page, a word, the colours)" if visual else "Anything else about this one?"
    overall = (f'<textarea class="lc-all" rows="2" placeholder="{hint}" style="{S["lc-ta"]}" '
               'oninput="window.LC&amp;&amp;LC.save(this.closest(\'[data-draft]\'))"></textarea>')
    # kept for its count only: the tray copies every comment on the page at once, so one button, not one per card
    copy = el("button", "copy-btn lc-copy", COPY_SVG + el("span", "lbl", "Copy for the chat"),
              ' type="button" disabled hidden onclick="window.LC&amp;&amp;LC.copy(this)"')
    return el("div", "lc", head + empty + el("div", "lc-list", "") + overall + copy)


def _words(before: str, after: str) -> str:
    a, b = re.split(r"(\s+)", before), re.split(r"(\s+)", after)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(esc("".join(b[j1:j2])))
            continue
        if op in ("delete", "replace") and "".join(a[i1:i2]).strip():
            out.append(el("del", "df-del", esc("".join(a[i1:i2]))))
        if op in ("insert", "replace") and "".join(b[j1:j2]).strip():
            out.append(el("ins", "df-ins", esc("".join(b[j1:j2]))))
        elif op in ("insert", "replace"):
            out.append(esc("".join(b[j1:j2])))
    return "".join(out)


def word_diff(before: str, after: str) -> str:
    """The text after, with what was added marked and what was cut struck through. Lines are matched first; a line
    with small edits is marked word by word, a line rewritten more than that shows whole, old struck then new."""
    a, b = before.split("\n"), after.split("\n")
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out += [esc(x) for x in b[j1:j2]]
        elif op == "delete":
            out += [el("del", "df-del", esc(x)) for x in a[i1:i2] if x.strip()]
        elif op == "insert":
            out += [el("ins", "df-ins", esc(x)) if x.strip() else "" for x in b[j1:j2]]
        else:
            old, new = a[i1:i2], b[j1:j2]
            if len(old) == len(new) and all(difflib.SequenceMatcher(None, x, y).ratio() >= 0.6 for x, y in zip(old, new)):
                out += [_words(x, y) for x, y in zip(old, new)]
            else:
                out += [el("del", "df-del", esc(x)) for x in old if x.strip()]
                out += [el("ins", "df-ins", esc(x)) if x.strip() else "" for x in new]
    return "\n".join(out)


def render_reviews(reviews: list) -> str:
    """Who checked this post, and when: one line per review, from the review files' headers."""
    items = "".join(el("li", "rv-li", el("span", "rv-who", esc(r["who"])) + el("span", "rv-meta", esc(" · ".join(
        x for x in ("" if r.get("kind") == "separate call" else r.get("kind", ""), r.get("at", "")) if x))) + (el("span", "", esc(r["result"])) if r.get("result") else ""))
        for r in reviews)
    return el("section", "box", el("h2", "box-title", "Who checked this") + el("ul", "rv", items), ' data-c="who checked this"')


def render_refining(ref: dict, author: dict) -> str:
    """Refining: the text on the left (the refined text, what changed, or the LinkedIn view); on the right a bar
    with the rounds it went through, the humanizer among them, and his comments."""
    legend = el("p", "rf-legend", el("ins", "df-ins", "added") + " " + el("del", "df-del", "cut"))
    views = [("text", "Refined text", el("div", "rf-text", li_text(ref["after"], ref.get("claims")), _SELECT + ' data-c="the refined text"')),
             ("diff", "What changed", legend + el("div", "rf-text", word_diff(ref["before"], ref["after"]))),
             ("look", "As it will look", li_post(author, ref["after"]))]
    if ref.get("facts") or ref.get("first_comment") or ref.get("claims"):  # every line's source, and the first comment, before he says yes
        rows = "".join(el("div", "sf-row", el("p", "sf-claim", f"“{esc(c)}”") + el("p", "sf-src", esc(src))
                                          + el("span", "rd-chip rd-chip-warn" if st == "open" else "rd-chip", "open" if st == "open" else "checked"))
                       for c, src, st in ref.get("facts", []))
        fc = (el("span", "card-fact-lab", "The first comment, with the sources") + el("div", "rf-text", esc(ref["first_comment"]))
              if ref.get("first_comment") else "")
        numbered = (el("span", "card-fact-lab", "Each claim, numbered as in the text") + render_sources(ref["claims"])
                    if ref.get("claims") else "")
        views.append(("sources", "Sources", numbered + el("div", "sf", rows) + fc))
    seg_js = ("var me=this,w=me.closest('.rf-main'),k=me.getAttribute('data-view');"
              "w.querySelectorAll('.seg').forEach(function(x){var on=x===me;x.style.cssText=on?" + json.dumps(S["seg-on"]) + ":"
              + json.dumps(S["seg"]) + ";x.setAttribute('aria-pressed',on);});"
              "w.querySelectorAll('.rf-view').forEach(function(v){v.style.display=v.getAttribute('data-view')===k?'block':'none';});")
    segs = "".join(f'<button class="seg" type="button" style="{S["seg-on" if i == 0 else "seg"]}" data-view="{k}" '
                   f'aria-pressed="{"true" if i == 0 else "false"}" onclick="{esc(seg_js)}">{esc(label)}</button>'
                   for i, (k, label, _) in enumerate(views))
    panes = "".join(f'<div class="rf-view" data-view="{k}" style="{S["rf-view"]}{"" if i == 0 else ";display:none"}">{html}</div>'
                    for i, (k, _, html) in enumerate(views))
    hint = el("p", "rf-legend", "Select words in the refined text to comment on them.")
    main = el("div", "rf-main", el("div", "segs", segs) + hint + el("div", "rf-scroll", panes))
    rounds = []
    for i, r in enumerate(ref["rounds"], 1):
        chip = el("span", "rd-chip rd-chip-warn" if r.get("warn") else "rd-chip", esc(r["chip"])) if r.get("chip") else ""
        head = el("span", "rd-num", str(i)) + f'<span style="display:grid;gap:2px;min-width:0">{el("span", "rd-title", esc(r["title"]))}' \
               f'{el("span", "rd-result", esc(r.get("result", "")))}</span>' + chip
        body = ""
        if r.get("score"):
            body += el("p", "rd-p", esc(score_sentence(r["score"])))
        if r.get("notes"):
            body += el("ul", "rd-ul", "".join(f"<li>{sentence(n)}</li>" for n in r["notes"]))
        for before, after in r.get("changes", []):
            body += el("div", "rd-change", el("del", "df-del", esc(before)) + el("span", "rd-arrow", "became") + el("ins", "df-ins", esc(after)))
        rounds.append(el("details", "rd" + (" rd-key" if r.get("key") else ""), el("summary", "rd-sum", head) + el("div", "rd-body", body),
                         " open" if r.get("open") else ""))
    tab_js = ("var me=this,w=me.closest('.rf-side'),k=me.getAttribute('data-pane');"
              "w.querySelectorAll('.ptab').forEach(function(x){var on=x===me;x.style.cssText=on?" + json.dumps(S["tab-on"]) + ":"
              + json.dumps(S["tab"]) + ";x.setAttribute('aria-selected',on);});"
              "w.querySelectorAll('.rf-pane').forEach(function(v){v.style.display=v.getAttribute('data-pane')===k?'flex':'none';});")
    tabs = (f'<button class="ptab" type="button" role="tab" style="{S["tab-on"]}" data-pane="rounds" aria-selected="true" onclick="{esc(tab_js)}">'
            f'{len(ref["rounds"])} rounds</button>'
            f'<button class="ptab" type="button" role="tab" style="{S["tab"]}" data-pane="comments" aria-selected="false" onclick="{esc(tab_js)}">'
            'Your comments</button>')
    side = el("div", "rf-side", (render_reviews(ref["reviews"]) if ref.get("reviews") else "") + el("div", "tabs", tabs, ' role="tablist"')
              + f'<div class="rf-pane" data-pane="rounds" style="{S["rf-pane"]}">{"".join(rounds)}</div>'
              + f'<div class="rf-pane" data-pane="comments" style="{S["rf-pane"]};display:none">{render_comments()}</div>')
    return _alert(ref.get("ask_you", ""), ref.get("ask_why", "")) + el("div", "rf", main + side, ' data-draft="the refined post"')


def render_package(pk: dict, author: dict) -> str:
    """The finished post: the post as it will look on LinkedIn on one side; on the other, anything that blocks it,
    the copy buttons, the first comment, how to post it in order, and what was checked."""
    preview = li_post(author, pk["post"], pk.get("image", ""), "The image for this post", pages=pk.get("pages"),
                      doc_title=pk.get("doc_title", ""), claims=pk.get("claims"))
    side = _alert(pk.get("ask_you", ""), pk.get("ask_why", ""))
    reason = pk.get("_hold") or post_review.package_problem(pk)
    if reason and not pk.get("ask_you"):
        side += el("section", "box", el("h2", "box-title", "Where you approve it" if reason == post_review.EDITOR else "In review") + el("p", "box-meta", esc(reason)))
    fs = pk.get("final_score")
    if fs:  # one more score before he posts, on the text and the visual together
        line = f"{_num(fs['text'])} out of 10 for the text"
        if fs.get("visual_checks_total"):
            line += f", {fs['visual_checks_passed']} of {fs['visual_checks_total']} checks passed on the visual"
        line += f". Your bar is {_num(fs['bar'])}."
        if fs["text"] < fs["bar"] or (fs.get("visual_checks_total") and fs["visual_checks_passed"] < fs["visual_checks_total"]):
            line += " Under your bar: look at it once more before you post."
        side += el("section", "box", el("h2", "box-title", "Final score before you post") + el("p", "box-meta", esc(line)), ' data-c="the final score"')
    side += _copy_box("The post", pk["post"], "Copy the post", f"{len(pk['post']):,} characters. The text is in the preview.", show=False, blocked=bool(reason))
    if pk.get("hooks"):  # the hook can still be swapped at the very end
        items = []
        for h in pk["hooks"]:
            meta = " · ".join(x for x in (f"{h['score']} of 5" if h.get("score") is not None else "",
                                          f"lacks {h['lacks']}" if h.get("lacks") else "") if x)
            items.append(el("li", "hk-li", el("p", "hk-text", esc(h["text"])) + _phrase_btn(f"hook {h['label']}", f"Use hook {h['label']}")
                            + (el("p", "hk-meta", esc(meta)) if meta else ""), f' data-c="hook {esc(h["label"])}"'))
        side += el("section", "box", el("h2", "box-title", "Other hooks, until you post") + el("ul", "hk", "".join(items)), ' data-c="other hooks"')
    if pk.get("first_comment"):
        side += _copy_box("First comment", pk["first_comment"], "Copy the comment", blocked=bool(reason))
    if pk.get("claims"):
        side += el("section", "box", el("h2", "box-title", "Where each claim comes from") + render_sources(pk["claims"]), ' data-c="the sources"')
    if pk.get("reviews"):
        side += render_reviews(pk["reviews"])
    if pk.get("image") or pk.get("pages"):
        show = _open_link(pk["open"]).replace("Open full size", "Show the file") if pk.get("open") else ""
        side += el("section", "box", el("h2", "box-title", "Attach") + el("p", "box-meta", esc(pk.get("image_file", "the image in this post's folder"))) + show)
    if pk.get("steps"):
        items = "".join(f"<li>{sentence(x)}</li>" for x in pk["steps"])
        side += el("section", "box", el("h2", "box-title", "How to post it") + el("ol", "steps-ol", items))
    if pk.get("day") and not reason:  # after posting: the link, so the week knows it went out and the numbers can follow
        posted = render_form({"prefix": f"I posted {pk['day']}:", "send": "I posted it",
                              "fields": [{"key": "link", "label": "Link to the post", "kind": "text", "hint": "Paste the post's link (optional)"},
                                         {"key": "when", "label": "When", "kind": "choice", "choices": ["Just now", "Earlier today"]}]})
        side += el("section", "box", el("h2", "box-title", "After you post") + posted, ' data-c="after you post"')
    if pk.get("checks") or pk.get("not_checked"):
        side += el("section", "box", el("h2", "box-title", "What was checked") + _checks(pk.get("checks", []), pk.get("not_checked", "")))
    return el("div", "pk", el("div", "pk-col pk-preview", preview, ' data-c="the post"') + el("div", "pk-col pk-side", side))


WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four"}


STATUS_WORDS = {"direction set": "direction set, to pick", "planned": "planned", "texts shown": "drafts ready", "text picked": "draft picked", "visuals shown": "visuals ready",
                "ready": "ready to post", "published": "posted", "": "not planned"}


def render_board(bd: dict) -> str:
    """This week: one big next step, the days with their status, and the other things he can start."""
    nxt = bd["next"]
    head = el("p", "bd-next-t", esc(nxt.get("title") or nxt["label"]))
    head += el("button", "go go-rec", el("span", "lbl", esc(nxt["label"])), f' type="button" onclick="{esc(_send_js(json.dumps(nxt["phrase"])))}"')
    days = []
    for d in bd["days"]:
        st = d.get("status", "")
        word = STATUS_WORDS.get(st, st)
        cls = "bd-day bd-day-now" if d.get("now") else "bd-day"
        theme = d.get("theme") or d.get("label", "")
        inner = el("span", "bd-d", esc(d["day"])) + (el("span", "bd-th", f"<b>{esc(theme)}</b>") if theme else "")
        inner += (el("span", "bd-th", esc(d["idea"])) if d.get("idea") else "") + el("span", "bd-st", esc(word))
        days.append(el("div", cls, inner, f' data-c="{esc(d["day"])}"'))
    acts = "".join(_phrase_btn(a["phrase"], a["label"], secondary=True) for a in bd.get("actions", []))
    return el("div", "bd", el("div", "bd-next", head, ' data-c="next step"') + el("div", "bd-days", "".join(days))
              + (el("div", "bd-acts", acts) if acts else ""))


_FORM_SEND = ("var f=this.closest('.fm'),pre=f.getAttribute('data-prefix'),a=[];"
              "[].forEach.call(f.querySelectorAll('.fm-item'),function(it){var lab=it.getAttribute('data-label'),v='';"
              "var i=it.querySelector('.fm-in');if(i)v=i.value.trim();var c=it.querySelector('.fm-ch.on');if(c)v=c.getAttribute('data-v');"
              "if(v)a.push(lab+': '+v);});if(!a.length)return;var t=pre+'\\n'+a.join('\\n');"
              "if(window.PC&&PC.post){PC.post(t,this);return;}var b=this;if(navigator.clipboard)navigator.clipboard.writeText(t).then(function(){"
              "b.querySelector('.lbl').textContent='Copied \\u00b7 paste it in the chat';},function(){});")
_FORM_CHOICE = ("var it=this.closest('.fm-item');[].forEach.call(it.querySelectorAll('.fm-ch'),function(x){x.classList.remove('on');"
                "x.style.background='#fff';x.style.color='';});this.classList.add('on');this.style.background='{a}';this.style.color='#fff';")


def render_form(fm: dict) -> str:
    """One page of answers (setup, story questions, what to keep, the post link), sent to Claude in one go.
    Empty fields are left out of the message, so skipping is just leaving a field empty."""
    fields = fm["fields"]
    done = sum(1 for f in fields if f.get("kind") == "done")
    out = el("p", "fm-prog", esc(fm["progress"])) if fm.get("progress") else ""
    if fm.get("show_progress") and fields:
        out = el("p", "fm-prog", f"{done} of {len(fields)} done. Fill in what you can; an empty box is skipped.")
    for f in fields:
        kind = f.get("kind", "text")
        chip = (el("span", "bd-st", "done") if kind == "done"  # todo: a file he still has to save, no box to fill
                else f'<span class="bd-st" style="{S["bd-st"]};{S["rd-chip-warn"]}">to do</span>' if kind == "todo" else "")
        lab = el("span", "", esc(f["label"])) + chip
        inner = el("div", "fm-lab", lab)
        if f.get("question"):
            inner += el("p", "fm-q", esc(f["question"]))
        if kind == "text":
            inner += f'<input class="fm-in" style="{S["fm-in"]}" type="text" value="{esc(f.get("value", ""))}" placeholder="{esc(f.get("hint", ""))}">'
        elif kind == "long":
            inner += f'<textarea class="fm-in" style="{S["fm-in"]}" rows="4" placeholder="{esc(f.get("hint", "Type or dictate; leave empty to skip"))}">{esc(f.get("value", ""))}</textarea>'
        elif kind == "choice":
            js = _FORM_CHOICE.replace("{a}", ACCENT)
            inner += el("div", "bd-acts", "".join(f'<button type="button" class="fm-ch" style="{S["fm-ch"]}" data-v="{esc(c)}" onclick="{esc(js)}">{esc(c)}</button>'
                                                  for c in f["choices"]))
        cls = "fm-item fm-done" if kind == "done" else "fm-item"
        out += f'<div class="{cls}" style="{S["fm-item"]}{";" + S["fm-done"] if kind == "done" else ""}" data-label="{esc(f["label"])}" data-c="{esc(f["label"])}">{inner}</div>'
    send = el("button", "go go-rec", el("span", "lbl", esc(fm.get("send", "Send my answers"))), f' type="button" onclick="{esc(_FORM_SEND)}"')
    later = _phrase_btn(fm["later"], fm.get("later_label", "Later"), secondary=True) if fm.get("later") else ""
    out += el("div", "fm-foot", send + later)
    return el("div", "fm", out, f' data-prefix="{esc(fm.get("prefix", "My answers:"))}"')


def render_applied(spec: dict) -> str:
    """The notes box: one closed line that opens into a two-column ledger (rule, where it comes from)."""
    items = [(a, "") if isinstance(a, str) else (a[0], a[1] if len(a) > 1 else "") for a in spec["applied"]]
    n = len(items)
    what = spec.get("applied_what", "these ideas")
    summary = (el("span", "notes-badge", CHECK_SVG)
               + f"<span>{el('b', 'b', WORDS.get(n, str(n)) + ' of your notes')} shaped {esc(what)}.</span>"
               + el("span", "notes-chev", '<span class="notes-label">Show</span>' + CHEVRON_SVG))
    head = el("div", "notes-head", "<span>Rule applied</span><span>Where it comes from</span>")
    rows = "".join(el("div", "notes-row", el("span", "notes-rule", esc(r)) + el("span", "notes-src", esc(src))) for r, src in items)
    box = el("details", "notes-box", el("summary", "notes-sum", summary) + el("div", "notes-ledger", head + rows))
    cls = "applied" if spec.get("options") else "applied applied-plain"
    return el("div", cls, "\n" + box + "\n")  # the box on its own line, so tools can address it


def build_html(spec: dict) -> str:
    validate(spec)
    if pk := spec.get("package"):
        # A revision can reuse a previous page's rail and heading. Only its own review decides readiness.
        held = pk.get("_hold") or post_review.package_problem(pk)
        badge = "in review" if held else "ready"
        spec = dict(spec, steps=[dict(step, badge=badge) if step.get("state") == "now" else step
                                 for step in spec.get("steps", [])])
        if held == post_review.EDITOR:
            spec["sub"] = "The words and the picture together, as LinkedIn shows them."
        elif held:
            spec["title"] = re.sub(r"ready to post|finished post", "in review", spec["title"], flags=re.I)
            spec["sub"] = "Review the current version before posting."
        else:
            title = re.sub(r"(?i)(?:held as a draft|held in review|in review)[.]?$", "", spec["title"])
            spec["title"] = title.rstrip(" ·,") or "Ready to post"
            spec["sub"] = f"Ready to post. Reviewed score {_num(pk['final_score']['text'])} out of 10."
    author = spec.get("author")
    out = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
           f"<title>{esc(spec['title'])}</title>",
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<style>{his_text.read(FONTS) if FONTS.exists() else ''}\n{his_text.read(STYLE_SHEET)}</style></head>",
           f'<body class="body" style="{S["body"]}">']
    commands = spec.get("commands", [])
    if spec.get("options"):  # the numbers live on the cards
        commands = [c for c in commands if not re.fullmatch(r"(?:\w{3}\s)?\d", c["text"].strip())]  # "1" or "Mon 1"
    in_rail = bool(spec.get("steps") and commands)  # every page with a rail keeps its phrases there
    if spec.get("steps"):
        out.append(f'<main class="page" style="{S["page"]}">')
        extra = ""
        if in_rail:
            btns = "".join(
                el("button", "again", (REFRESH_SVG if re.match(r"(another|three new|three other|new ideas|other ideas)", c["text"].lower()) else "") + f'<span class="lbl">{esc(cap_first(c["text"]))}</span>',
                   f' type="button" data-copy="{esc(c["text"])}"') for c in commands)
            note = spec.get("ask_note", "A click sends it to Claude, or copies it for the chat.")
            extra = el("div", "rail-again", el("div", "rail-again-title", esc(spec.get("ask", "Not these three?"))) + btns
                       + el("p", "rail-again-note", esc(note)))
        out.append(render_rail(spec, extra))
    else:
        out.append(f'<main class="page page-norail" style="{S["page"]};{S["page-norail"]}">')
    out.append(f'<div class="page-col" style="{S["page-col"]}">')  # the stage bar sits above the sheet
    out.append(render_stages(spec))
    out.append(f'<article class="sheet" style="{S["sheet"]}">')
    out.append(el("h1", "h1", esc(spec["title"])))
    if spec.get("sub"):
        out.append(el("p", "sub", esc(spec["sub"])))
    out.append(f'<div class="fill" style="{S["fill"]}">')  # the one part that takes the rest of the window
    if spec.get("table"):
        t = spec["table"]
        head = "".join(el("th", "th", esc(h)) for h in t["head"])
        rows = []
        if t.get("change"):
            head += el("th", "th", "")
        links = t.get("links") or []
        for ri, r in enumerate(t["rows"]):
            cells = [el("td", "td td-first" if i == 0 else "td", esc(c)) for i, c in enumerate(r)]
            if ri < len(links) and links[ri]:  # the row's sources, under its last text cell
                srcs = " · ".join(f'<a class="link" style="{S["link"]};font-size:13px" href="{esc(u)}" target="_blank" rel="noopener">{esc(lb)}</a>'
                                  for lb, u in links[ri])
                cells[-1] = cells[-1].replace("</td>", f'<div style="margin-top:6px">{srcs}</div></td>')
            if t.get("change"):
                phrase = f"Change {r[0]}: "
                # with Send to Claude, Change opens the comment box on that row; without, it copies the phrase
                js = (f"var b=this,r=b.closest('[data-c]');if(window.PC&&PC.cm&&r){{var q=b.getBoundingClientRect();PC.open(r,'',q.left-330,q.bottom+6);return;}}"
                      f"if(navigator.clipboard){{navigator.clipboard.writeText({json.dumps(phrase)}).then(function(){{"
                      "b.textContent='Copied, add what you want';b.classList.add('copied');},function(){});}")
                cells.append(el("td", "td td-act", el("button", "go go-sm", "Change", f' type="button" onclick="{esc(js)}"')))
            rows.append(f'<tr data-c="{esc(r[0])}">' + "".join(cells) + "</tr>")
        out.append(el("div", "tablewrap", el("table", "table", f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody>")))
    if spec.get("board"):
        out.append(render_board(spec["board"]))
    if spec.get("form"):
        out.append(render_form(spec["form"]))
    if spec.get("refining"):
        out.append(render_refining(spec["refining"], author))
    if spec.get("package"):
        out.append(render_package(spec["package"], author))
    if spec.get("formats"):
        out.append(render_formats(spec, author))
    elif spec.get("options"):
        # The recommended option is shown first and numbered 1; numbers follow display order,
        # so the number he types is the number he sees.
        options = sorted(spec["options"], key=lambda o: not o.get("recommended"))
        out.append(render_carousel([render_card(o, idx, spec["why"], author) for idx, o in enumerate(options, 1)]))
    out.append("</div>")
    if spec.get("applied"):
        out.append(render_applied(spec))
    if commands and not in_rail:
        btns = []
        for c in commands:
            cls = "btn btn-primary" if c.get("primary") else "btn"
            btns.append(el("button", cls, esc(c["text"]), f' type="button" data-copy="{esc(c["text"])}"'))
        note = spec.get("ask_note", "Type one of these in the chat. A click copies it, where the viewer allows, so you can paste.")
        out.append(el("div", "ask", esc(spec.get("ask", "Answer in the chat:")) + "".join(btns)
                      + el("p", "ask-note", esc(note))))
    if commands:
        out.append("<script>document.querySelectorAll('[data-copy]').forEach(function(b){b.addEventListener('click',"
                   "function(){if(window.PC&&PC.post){PC.post(b.dataset.copy,b);return;}"
                   "if(!navigator.clipboard){return;}navigator.clipboard.writeText(b.dataset.copy).then(function(){"
                   "document.querySelectorAll('[data-copy]').forEach(function(x){var l=x.querySelector('.lbl')||x;"
                   "l.textContent=x.dataset.label||x.dataset.copy;x.classList.remove('copied');});"
                   "var l=b.querySelector('.lbl')||b;if(!b.dataset.label){b.dataset.label=l.textContent;}"
                   "l.textContent='Copied · paste it in the chat';b.classList.add('copied');},function(){});});});</script>")
    if spec.get("foot"):
        out.append(el("p", "foot", esc(spec["foot"])))
    out.append("</article>")
    out.append("</div>")
    out.append("</main>")
    onload = point_lib()
    if 'data-draft="' in "".join(out):  # one Comment button, shown over a selection
        out.append(f'<button id="lc-pop" class="lc-pop" type="button" style="{S["lc-pop"]}" onmousedown="event.preventDefault()" '
                   f'onclick="window.LC&amp;&amp;LC.add()">{COMMENT_SVG}Comment</button>')
        onload = comment_lib() + onload
    out.append(point_ui(bool(spec.get("steps"))))  # every page: point at anything, one tray, one copy
    out[out.index(f'<body class="body" style="{S["body"]}">')] = f'<body class="body" style="{S["body"]}" onload="{esc(onload)}">'
    out.append("</body></html>")
    return "\n".join(out)


def checked_html(spec: dict, directory: Path) -> tuple[str, str]:
    stamp = issue = ""
    if (pk := spec.get("package")) and (directory / "post.txt").is_file():
        validate(spec)
        issue = post_review.inspect(directory, pk) or post_review.checked_receipt(directory)
        if issue:
            pk["_hold"] = pk.get("_hold") or issue
        else:
            stamp = post_review.revision(directory)
    page = build_html(spec)
    if stamp:
        page = page.replace("<head>", f"<head><!--linkedin-revision:{stamp}-->", 1)
    return page, issue


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: pick_page.py <spec.json> <out.html>", file=sys.stderr)
        return 2
    spec_path, out_path = Path(argv[1]), Path(argv[2])
    try:
        spec = json.loads(his_text.read(spec_path))
        page, issue = checked_html(spec, out_path.parent)
        if issue:
            print("In review: " + issue)
    except (OSError, json.JSONDecodeError) as e:
        print(f"pick_page: cannot read spec: {e}", file=sys.stderr)
        return 1
    except SpecError as e:
        print(f"pick_page: {e}", file=sys.stderr)
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    print(f"pick page: {out_path}")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
