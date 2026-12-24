"""The picture of a finished post, made with single questions to Claude instead of an agent.

Claude says what stands on each page, this computer draws it, and Claude looks at the drawing once at the size of a
phone. `ask` holds the questions, `take` turns an answer into pages, `faults` finds what no reader may see. Nothing
here waits, draws or saves: that is live_desk.py.
"""
from __future__ import annotations

import base64
import colorsys
import copy
import difflib
import json
import re
from pathlib import Path
from typing import Any

import check_post
import figures
import live_post as live
import live_prompts as prompts
import preferences
import render

NAMES = {"post": "image", "carousel": "carousel", "infographic": "infographic"}
SIGN = re.compile(r"^(?:watch (?:out )?for|red flag|warning|flag|sign)\s*:\s*", re.I)
CHECKS = ("focal point", "hierarchy", "phone legibility", "contrast", "alignment", "density", "brand", "data")
KEEP = ("layout", "title", "accent", "subtitle", "strong", "kicker", "footer", "source", "caps", "items", "columns", "tiles", "flow", "chart", "action", "tone", "mark")
TRIES = 3  # whole plans of the pages before the agent takes over
REPAIRS = 2  # times a text that does not fit is asked for again in one plan
SHAPE = {
    "post": """One image: one statement a reader takes in at a glance. Choose one layout:
- "cover": one big statement as "title", one line under it as "subtitle". For a belief that is broken or a moment.
- "stats": 1 to 4 "tiles" and no "flow", when the numbers are the point.
- "chart": when the sources give two to eight numbers of the same kind.
- "compare": two ways side by side, at most 3 rows.
- "list": 3 rows and an "action" box, when he should do something with it on Monday.""",
    "infographic": """One infographic on one page that a reader saves because it carries the method. It teaches the how. A reader who keeps only this page still gets it. Choose one layout:
- "checklist": 4 or 5 rows, never more, because it is read on a phone. No "subtitle". Each row is a complete instruction: "title" is the verb and the thing, "body" (at most 52 characters) the number, test or example that makes it usable. A "flag" is the sign that it goes wrong: give it to the one, two or three rows where a reader would miss that sign, and leave it out where it only says the row again the other way round.
- "list": 4 rows and an "action" box with the first steps.
- "compare": 4 to 6 rows, two ways side by side, one column with "on": true.
- "stats": 2 to 4 "tiles" with labels of at most 28 characters, and a "flow" of 3 to 5 steps above them when the steps say something the tiles do not. When the post is about a sum, this is the layout.
- "chart": one chart, only when the sources give the numbers.""",
    "carousel": """One carousel of 6 to 8 pages that teaches the how. The first page is a "cover": a statement that opens a question, and a "subtitle" that says what the reader gets. It never gives the answer away. The last page is a "closing": the closing question of the post, shorter. Between them one idea per page:
- "list" or "checklist": one row with "title" and "body" (and in a checklist a "flag") gets large type. A page with one row needs its number, its example or its consequence in it, so it is never one thin sentence. At most two pages of the carousel have one row; the others have 2 to 4.
- "compare", "stats" or "chart" when a page holds two sides or real numbers. Use one of these at least once, so the pages do not all look the same.
Each page title makes the reader want the lines under it. When numbered steps or checks run over several pages, every row starts with its number, "3. The scope", and the drawing counts on.""",
}
FIELDS = """The fields of a page, in this order:
"layout"; "title" (at most 60 characters, 4 to 9 words: a problem he knows, a goal reached or a belief broken, never only a topic); "accent" (the one word or number of the title that carries the tension, letter for letter as in the title); "subtitle" (at most 90 characters, or leave it out); "kicker" (two or three public words such as 2027 PLAN, or leave it out); "footer" (the line in the dark bar at the bottom, at most 60 characters, on every page but a cover: what this page leaves the reader with, or the question the next page answers. On an infographic it is the closing question of the post, shorter. On the last page of a carousel it says when to use the pages); "source" (name and date of the source, at most 60 characters, on every page that shows its number, date or quote; what comes from the author himself has none, so leave it out: never "My post" or a date you did not read as the date of a source).
"items" for list and checklist: [{"title": at most 40 characters, "body": at most 70 characters, "flag": at most 45 characters, checklist only}]. The page prints RED FLAG in front of a flag, so it starts with the sign itself. With one row on the page: title 70, body 150, flag 70.
"columns" and "items" for compare: [{"title": at most 18 characters, "on": true for the better one}] twice, and [{"label": at most 20 characters, "left": at most 45, "right": at most 45}].
"tiles" for stats: [{"value": at most 9 characters, "label": at most 40, in words he would say ("at most, at other firms", never "others' max"), "on": true for one of them, "big": 1 only for a number he wants larger than the others}]. "flow" for stats: ["at most 30 characters", ...].
"chart": {"type": "bar" or "column", "unit": "%", "series": [{"label": at most 18 characters, "value": 12, "on": true for the one the post is about}], "source": "..."}.
"action" for a list on a single image: {"title": "YOUR MONDAY", "items": [{"label": at most 10 characters, "text": at most 48}]}, 2 to 4 items."""


COUNT = r"(?:\d{1,2}|" + "|".join(["one", *live.COUNT]) + ")"
PAGES = re.compile(rf"(?i)(?:\b({COUNT})\s*(?:-|–|to|or)\s*)?\b({COUNT})(\s+(?:more|extra|fewer|less))?[\s-]+(?:pages?|slides?)\b(\s+(?:per\b|each\b|more\b|extra\b|fewer\b|less\b|or less|or fewer|at most|at the most|max(?:imum)?\b|tops\b))?")
ONE_MORE = re.compile(r"(?i)\b(?:add|put in|insert|give (?:it|me|us))\s+(?:a|one|another|an extra|one more)\s+(?:\w+\s+)?(?:page|slide)\b|\banother (?:page|slide)\b|\b(?:a|one) (?:page|slide) more\b")
LIGHTER = re.compile(r"(?i)\b(?:too|very|so|less|not (?:so|as|that)) (?:dark|black|heavy)\b|\b(?:lighter|brighter)\b|\blight (?:background|bar|box|colou?rs?|version|look|one|footer)\b|\btrop (?:sombre|foncé|noir)|\bplus clair")
DARKER = re.compile(r"(?i)\bdarker\b|\btoo (?:light|bright|pale|white)\b|\bdark (?:bar|box|version|look|footer)\b.{0,20}\b(?:back|again)\b|\bplus (?:sombre|foncé)")
ONE_LESS = re.compile(r"(?i)\b(?:remove|drop|delete|take out|cut|leave out|without|lose)\s+(?:the\s+)?(?:(?!from\b|on\b|in\b|of\b|to\b)\w+\s+)?(?:page|slide)\b(?!s)")


ONE_PAGE = re.compile(rf"(?i)\b(?:page|slide)\s+(\d{{1,2}}|{'|'.join(['one', *live.COUNT])})\b")
MORE_PAGES = re.compile(r"(?i)\b(?:pages|slides|every(?:where| page)?|all|each|both|others?|whole|order|move|swap|merge|split|before|after|between|carousel|colou?rs?|side by side|add|insert|remove|delete|drop|take out|new page|new slide)\b")
BESIDE_IT = re.compile(r"(?i)\b(?:pages|slides|every(?:where| page)|all|whole|carousel|colou?rs?|(?:new|another|other|next|previous) (?:page|slide))\b")


def only_page(pic: dict) -> int:
    """The one page his words are about, counted from 1, or 0. Its neighbours stay as they are, to the letter."""
    named = {m[1].lower() for m in ONE_PAGE.finditer(pic["wish"])}
    others = BESIDE_IT if re.match(r"On page \d+: ", pic["wish"]) else MORE_PAGES  # he pressed "Change this page" on it
    if not pic["base"] or pic["format"] != "carousel" or pic.get("better") or len(named) != 1 or others.search(ONE_PAGE.sub("", pic["wish"])) or pages_asked(pic["wish"], len(pic["base"]["slides"])):
        return 0
    n = next(iter(named))
    page = int(n) if n.isdigit() else {"one": 1, **live.COUNT}[n]
    return page if 1 <= page <= len(pic["base"]["slides"]) else 0


def in_place(raw: str, pic: dict, page: int) -> str:
    """The answer about one page, put where that page stands. Every other page is the one he has."""
    got = prompts.read_json(raw)
    new = got.get("slides")
    if not isinstance(new, list) or not new or not all(isinstance(s, dict) for s in new):
        raise ValueError("The answer holds no page.")
    slides = copy.deepcopy(pic["base"]["slides"])
    was, slides[page - 1] = slides[page - 1], new[0] if len(new) == 1 else new[min(page, len(new)) - 1]
    if page > 1 and slides[page - 2].get("footer") == f"Next: {was.get('title', '')}":  # it names this page, so it is written again
        del slides[page - 2]["footer"]
    return json.dumps(dict(got, slides=slides), ensure_ascii=False)


def pages_asked(wish: str, have: int = 0) -> tuple[int, int] | None:
    """How many pages he wants, as (least, most). None when he says nothing about it. `have`: what it has now, for "two pages more"."""
    n = lambda w: int(w) if w.isdigit() else {"one": 1, **live.COUNT}[w.lower()]
    fits = lambda a, b: (max(2, min(12, a)), max(2, min(12, b)))
    for m in PAGES.finditer(wish):
        before, after, count = wish[:m.start()].lower(), (m[4] or "").lower().strip(), n(m[2])
        last = (re.findall(r"[a-z']+", before[-30:]) or [""])[-1]
        change = 1 if re.search("more|extra", f"{m[3] or ''} {after}") or last in ("add", "plus", "another", "extra") else -1 if re.search("fewer|less", f"{m[3] or ''} {after.replace('or less', '').replace('or fewer', '')}") or last in ("remove", "drop", "cut", "delete", "minus", "out") else 0
        if change:
            if have:
                return fits(have + change * count, have + change * count)
            continue
        if after in ("per", "each") or count < 2 or last in ("the", "first", "last", "other", "these", "those", "both", "next", "all", "my", "its", "every", "page", "slide"):
            continue
        if m[1]:
            return fits(min(n(m[1]), count), max(n(m[1]), count))
        if re.search(r"(?:under|less than|fewer than|below)\s+$", before):
            return fits(2, count - 1)
        if after or re.search(r"(?:at most|max\.?|maximum(?: of)?|up to|(?:no|not) more than|at the most)\s+$", before):
            return fits(2, count)
        return fits(count, count)
    if have and (step := 1 if ONE_MORE.search(wish) else -1 if ONE_LESS.search(wish) else 0):
        return fits(have + step, have + step)
    return None


def wanted(pic: dict) -> tuple[int, int] | None:
    """The number of pages of this carousel, as he said it now or for the one he has."""
    if pic["format"] != "carousel":
        return None
    base = pic["base"] or {}
    have = len(base.get("slides") or [])
    if now := pages_asked(pic["wish"], have):
        return now
    return (have, have) if have > 1 and any(pages_asked(w, have) for w in base.get("wishes") or []) else None


def toned(pic: dict) -> str:
    """"light" when he finds the dark bar and the dark box of his brand too heavy, now or on the picture this one comes from."""
    if DARKER.search(pic["wish"]):
        return ""
    return "light" if LIGHTER.search(pic["wish"]) or any(s.get("tone") == "light" for s in (pic["base"] or {}).get("slides") or []) else ""


COLOURS = {"green": "#2e8b57", "blue": "#2f6fde", "red": "#d43c3c", "purple": "#7a4bc8", "pink": "#d6568f", "yellow": "#e0b000", "teal": "#128f8b", "brown": "#8a5a34", "grey": "#5b6472", "black": "#1c1c1c", "navy": "#1f3b73", "gold": "#b8892b", "olive": "#6b7a2b", "burgundy": "#7d1f3a", "magenta": "#c0288f", "beige": "#a5834f", "mint": "#3aa682", "orange": ""}
CALLED = {"vert": "green", "grün": "green", "gruen": "green", "bleu": "blue", "blau": "blue", "rouge": "red", "rot": "red", "violet": "purple", "lila": "purple", "rose": "pink", "rosa": "pink", "jaune": "yellow", "gelb": "yellow", "turquoise": "teal",
          "türkis": "teal", "brun": "brown", "braun": "brown", "gray": "grey", "gris": "grey", "grau": "grey", "noir": "black", "schwarz": "black", "petrol": "teal", "maroon": "burgundy", "bordeaux": "burgundy", "cream": "beige", "sand": "beige"}
_SHADE = r"(?:dark(?:er)?|deep(?:er)?|forest|bottle|royal|dunkel|light(?:er)?|bright(?:er)?|paler?|soft(?:er)?|hell)"
_COLOUR = r"(?:" + "|".join([*COLOURS, *CALLED]) + r")"
TINT = re.compile(rf"(?i)(#[0-9a-f]{{6}})(?![0-9a-f])|(?<![\w-])(?:({_SHADE})[\s-]*)?({_COLOUR})e?s?(?:[\s-]+(foncé|sombre|clair))?(?![\w-])(?!\s+(?:flags?|friday|field|list|sheet|carpet|tape|line\s+item|ocean|tech|energy|deal|it\b))")
MEANT = re.compile(r"(?i)\b(?:colou?rs?|couleurs?|farben?|make|turn|paint|use|take|pick|choose|try|go for|nimm|prends|want|prefer|like|give|change|replace|put|have|instead|rather|statt|again|back|(?:in|to|into|with)(?=\s+(?:an?\s+)?\S+(?:\s\S+)?\W*$))\b")
LEFT = re.compile(r"(?i)\b(?:instead of|not|no|no more|rather than|without|statt|kein|au lieu (?:de|du)|pas de|(?:do(?:n['’]?t| not)|never) (?:really |much )?(?:like|want|love|need)|hate|dislike|tired of|get rid of|away with|lose|remove|drop)\s+(?:the\s+|this\s+|that\s+|your\s+|an?\s+|so much\s+)?$")
COLOUR_TALK = set("colour color colours colors coloured colored couleur farbe make turn paint use want prefer like give put have instead rather accent orange brand once time now my i me you post for this today please would shade tone background bars bar numbers lines "
                  "everywhere can could in with but really pages slides take pick choose try go makes".split())
MOOD = set("anywhere still said say told asked hate awful ugly horrible terrible hideous bad wrong boring dull loud strong garish off ugh yuck no not don dont doesn do does t love need much very too just never any some at here there these those are were was looks "
           "look feels feel nice nicer better great something else other another different new maybe perhaps think could okay ok yes yeah hmm oh sorry actually thanks more little bit little anymore longer again back usual normal original own our old fan "
           "remove drop lose get rid away out tired sick of fed up dislike stand cant should be nicht keine kein nein lieber doch pas de du plutôt non bitte merci".split())
_BAD = (r"(?:awful|ugly|horrible|terrible|hideous|bad|wrong|boring|dull|loud|garish|gross|off|no good|too \w+|not (?:so |very |really )?(?:nice|good|right|great|pretty|it|my \w+)|"
        r"(?:do(?:es)?n['’]?t|does not|do not) (?:work|fit|look (?:good|right|nice))|schrecklich|hässlich|furchtbar|moche|affreu(?:x|se))")
PAINS = re.compile(rf"(?i)^\W*(?:colou?r\W+)?(?:(?:is|are|looks?|feels?|seems?|ist|est|['’]s)\s+)?(?:just |so |really |very |a bit |kind of |still |simply )*{_BAD}\b")
UNWELCOME = re.compile(r"(?i)\b(?:ugh|yuck|hate|can['’]?t stand|sick of|fed up with)\W+(?:\w+\s+){0,2}$")
HUE = re.compile(r"(?i)\b(?:colou?rs?|couleurs?|farben?)\b")
SICK = re.compile(rf"(?i)\b(?:{_BAD}|hate|dislike|tired of|(?:do(?:es)?n['’]?t|do not|not) (?:really |much )?(?:like|love|want)|not a fan|another|different|other|change|new|nicer|better|something else|andere|autre)\b")
HIS_OWN = re.compile(r"(?i)\b(?:my|our|the|your)\s+(?:own |usual |normal |old |original |real |first )*(?:brand|usual|normal|original|own|old|first) colou?rs?\b|\bcolou?rs? (?:back|(?:it|you|we) had (?:before|first))\b")
GREYED = re.compile(r"(?i)\b(?:no|without(?: any)?) colou?rs?\b|\bblack (?:and|&) white\b|\bmonochrome\b")
SIDE = re.compile(r"(?i)\b(?:side[- ]by[- ]side|(?:next to|beside) (?:each other|one another|it)|nebeneinander|côte à côte|cote a cote|in one row)\b")
STACK = re.compile(r"(?i)\b(?:one (?:under|below|above) the other|(?:under|below|on top of) each other|stacked|untereinander|l['’]un (?:sous|sur) l['’]autre)\b")


def colour(wish: str) -> tuple[str | None, str]:
    """(the colour he wants in place of the orange, his words without it). "" is his own orange again, None: he names no colour. A "red flag" is none."""
    if (own := HIS_OWN.search(wish)) or (own := GREYED.search(wish)):
        return "" if HIS_OWN.search(wish) else COLOURS["black"], wish.replace(own[0], " ", 1)
    found, rest = [], wish
    bare = only_colour(wish)
    for m in TINT.finditer(wish):
        before, after = re.split(r"[.!?;\n]", wish[:m.start()])[-1], re.split(r"[.!?;\n]", wish[m.end():])[0]
        alone = re.search(r"(?:^|[,:])\s*$", before) and re.fullmatch(r"(?i)\W*(?:please|bitte|s['’]il (?:te|vous) pla[iî]t|then|instead)?\W*", after)  # "too loud, blue please"
        out = bool(LEFT.search(before) or UNWELCOME.search(before) or PAINS.search(after))
        if not (out and bare) and not (m[1] or alone or bare or MEANT.search(before + m[0]) or MEANT.search(after) or not (before + after).strip(" ,")) or not (out and bare) and re.search(r"(?i)\bin the $", before) or not (out and bare) and (
                re.search(r"(?i)\b(?:the|this|that)\s$", before) and re.match(r"\s+(?!and\b|instead\b|again\b|back\b|please\b|for\b|into\b|to\b)[a-z]", after) and not TINT.match(after.strip())):  # "the red one bigger" speaks about something that is there
            continue
        name, shade = "" if m[1] else CALLED.get(m[3].lower(), m[3].lower()), f"{m[2] or ''}{m[4] or ''}".lower()
        value = m[1] or COLOURS[name]
        if value and re.match("dark|deep|forest|bottle|dunkel|foncé|sombre", shade):
            value = render._mix(value, "#000000", .62)
        elif value and re.match("light|bright|pale|soft|hell|clair", shade):
            value = render._mix(value, "#ffffff", .75)
        found.append((value, name == "orange", out))
        rest = rest.replace(m[0], " ", 1)
    meant = [(value, orange) for value, orange, out in found if not out]
    if not meant:  # "no green, please": his own colour is back
        return ("", rest) if any(not orange for _, orange, _ in found) else (None, wish)
    return next((value for value, orange in reversed(meant) if not orange), ""), rest  # "make the orange dark green": the orange is what goes


def only_colour(wish: str) -> bool:
    """He speaks about the colour and nothing else. "Not green but dark blue" is that, "the red one bigger" is not."""
    left = [w for w in re.findall(r"[^\W\d_]+", TINT.sub(" ", wish).lower()) if w not in FILLER | COLOUR_TALK | MOOD]
    return not left and bool(HUE.search(wish) or TINT.search(wish))


def unsaid(pic: dict) -> str:
    """He finds the colour wrong among other things, and the drawing cannot guess which one he wants."""
    wish = pic["wish"]
    return "For another colour, say which one, for example dark green." if HUE.search(wish) and any(HUE.search(x) and SICK.search(x) for x in re.split(r"[.!?;,\n]|\band\b", wish)) and colour(wish)[0] is None and not LIGHTER.search(wish) and not DARKER.search(wish) else ""


def no_colour(wish: str, base: dict | None = None) -> bool:
    """He does not want the colour that is on it, and does not say which one he wants. `base`: the picture as it is, with what he said about it before."""
    if any(w for w in (HIS_OWN, GREYED, LIGHTER, DARKER) if w.search(wish)):
        return False
    said = [m for m in TINT.finditer(wish) if m[3]]
    out = [m for m in said if LEFT.search(before := re.split(r"[.!?;\n]", wish[:m.start()])[-1]) or UNWELCOME.search(before) or PAINS.search(re.split(r"[.!?;\n]", wish[m.end():])[0])]
    if said:
        if len(out) < len(said):
            return all(m[3].lower() == "orange" for m in said) and not re.search(r"(?i)\b(?:back|again)\b", wish) and bool(re.search(r"(?i)\b(?:change|replace|another|different)\b", wish))
        had = {"base": base, "wish": ""}
        tired = any(LEFT.search(w[:m.start()]) or PAINS.search(w[m.end():]) for w in wishes_of(had) for m in TINT.finditer(w) if (m[3] or "").lower() == "orange")
        return any(m[3].lower() == "orange" for m in out) or only_colour(wish) and (tired or not any(_on_it(m[3], tinted(had)) for m in out))  # "no green please" brings his orange back, when that is what he had before
    return only_colour(wish) and bool(SICK.search(wish))


def _on_it(name: str, tint: str) -> bool:
    """Whether a colour he names is the one on the picture. "" is his orange. Two shades of one colour are the same to him."""
    if not tint or not (code := colour(name)[0]):
        return not tint and name.lower() == "orange"
    a, b = (colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in (tint, code))
    grey = min(a[2], b[2]) < .15
    return max(a[2], b[2]) < .15 if grey else min(abs(a[0] - b[0]), 1 - abs(a[0] - b[0])) < .08


def which_colour(wish: str, base: dict) -> str:
    """What he hears when nothing is drawn yet, because he said which colour he does not want, or named the one that is there."""
    on, out = tinted({"base": base, "wish": ""}), [m[3].lower() for m in TINT.finditer(wish) if m[3]]
    offer = [c for c in ("blue", "dark green", "teal", "dark red", "purple", "brown", "grey") if not _on_it(c, on) and not any(o in c or (o, c) == ("green", "teal") for o in out)][:3]
    say = f"for example: {offer[0]}, {offer[1]}, or {offer[2]}."
    if out and no_colour(wish, base) and not any(_on_it(o, on) for o in out):
        return f"There is no {' and no '.join(dict.fromkeys(out))} on this picture. For another colour, say which one, {say}"
    if same_colour(wish, base):
        return f"The picture has this colour already. Say another one, {say}"
    return f"Which colour do you want in place of {'this one' if on else 'the orange'}? Say {say}"


def same_colour(wish: str, base: dict) -> bool:
    """He names the colour that is on it already, and says nothing else."""
    return only_colour(wish) and (c := colour(wish)[0]) is not None and all((page.get("tint") or "") == c for page in base["slides"])


def tinted(pic: dict) -> str:
    """The colour on this picture in place of his orange, by the last thing he said about it. His mark stays as it is."""
    for w in reversed(wishes_of(pic)):
        if (c := colour(w)[0]) is not None:
            return c
    return next((str(s["tint"]) for s in (pic.get("base") or {}).get("slides") or [] if s.get("tint")), "")


def sided(pic: dict) -> bool:
    """He wants the numbers next to each other and not one under the other."""
    return next((bool(SIDE.search(w)) for w in reversed(wishes_of(pic)) if SIDE.search(w) or STACK.search(w)), False)


def dressed(spec: dict, tint: str, side: bool) -> dict:
    """The colour and the order he asked for, on every page they fit."""
    for page in spec["slides"]:
        for k, v in (("tint", tint), ("side", side and 2 <= len(page.get("tiles") or []) <= 3)):
            page.pop(k, None)
            if v:
                page[k] = v
    return spec


LOGO = r"(?:logo|name|brand|signature|company)"
OFTEN = r"(?:twice|two times|double|too (?:often|much|many)|repeat(?:s|ed)?|again and again|only once|just once|(?:on|at) the top|top (?:left|corner))"
ONCE = re.compile(rf"(?i)\b{LOGO}\b[^.!?\n]{{0,60}}\b{OFTEN}\b|\b{OFTEN}\b[^.!?\n]{{0,40}}\b{LOGO}\b")
SINGLE = re.compile(r"(?i)\b(?:one|a single|1|only one|just one) (?:big |large |main |key )?(?:number|figure)s?(?: only)? (?:a|per|on each|on every|on a|for each|for every|each) (?:page|slide)\b|\beach (?:page|slide) (?:has |gets |shows )?(?:only |just )?(?:one|a single) (?:number|figure)\b")


ONLY = re.compile(r"(?i)\b(?:(?:only|just) (?:the|my|these|those) (?:\w+ )?(?:numbers?|figures?)|nur die \w*\s?zahlen|(?:juste|seulement) les (?:\w+ )?chiffres)\b")
ALONE = re.compile(r"(?i)\b(?:nothing else|and (?:that|this)(?:['’]s| is) it|no other (?:words|text)|(?:sonst|weiter) nichts|rien d['’]autre)\b")
CHANGE = re.compile(r"(?i)\b(?:change|replace|fix|swap|correct|rename|reword|ändere?|ersetze?|changer?|remplacer?)\b(?!\s+(?:it|this|that|everything|(?:the|my) (?:whole )?(?:picture|image|carousel|infographic))\b)|\b(?:must|should|has to|needs to|ought to) (?:be|say|read)\b|\binstead of\b")  # one thing on the picture he has, and not another picture
FEW = re.compile(r"(?i)\b(?:few(?:er)? words|less text|(?:too|so) (?:many words|much text|wordy)|(?:not|less) (?:so |as |that )?wordy|hardly any (?:words|text)|(?:zu viel|weniger|wenig) text|(?:zu viele|weniger|wenige) w(?:ö|oe)rter|(?:moins|trop) de (?:texte|mots)|peu de (?:texte|mots))\b")
DRAWN = re.compile(r"(?i)(?<!no )(?<!not a )(?<!without a )(?<!without )(?<!instead of a )\b(?:drawings?|sketch(?:es)?|cartoons?|comics?|illustrations?|photo(?:graph|s|graphs)?|zeichnung|foto|dessin|(?:draw|paint)(?: me| us)? (?:a|an|the|it))\b")
CANNOT = "Claude puts words and numbers on a picture. It cannot draw or make a photo, so this shows your idea in words. A photo of your own you add on LinkedIn."
FEWEST = {"post": 22, "infographic": 45, "carousel": 20}  # words a page may carry when he wants few, without the bar at the bottom


def of_all(pic: dict) -> list[str]:
    """What he asked for that holds for every page of the next plan. What he said about one page stays with that page."""
    return [pic["wish"]] if only_page(pic) else [w for w in wishes_of(pic) if w == pic.get("wish") or not ONE_PAGE.search(w)]


BIG = re.compile(r"(?i)\b(?:one|a|a single|1|the|just the) (?:very |really )?(?:big|large|huge|giant|single) (?:number|figure)\b")


def sparse(pic: dict) -> str:
    """"alone": the thing he names and nothing beside it. "few": few words on every page."""
    said = of_all(pic)
    alone = lambda w: ONLY.search(w) or ALONE.search(w) and not (pic.get("base") and CHANGE.search(w))  # "change that word, nothing else" leaves the rest where it is
    return "alone" if any(alone(w) for w in said[-2:]) else "few" if any(FEW.search(w) for w in said) else ""


QUOTED = r"""(?:["“”„«]\s*([^"“”„«»\n]{1,90}?)\s*["“”»]|(?<!\w)['‘]([^"“”\n]{1,90}?)['’](?!\w))"""
BECOMES = r"(?:(?:must|should|has to|needs to|ought to)(?: now)? (?:be|say|read)|into|to|with|by|becomes?|->|→|=>)"
SWAPS = (re.compile(rf"(?i){QUOTED}\s*,?\s*{BECOMES}\s*:?\s*{QUOTED}"),
         re.compile(r"(?i)\b(?:change|replace|swap|correct|rename)\s+(?:(?:only|just)\s+)?(?:the (?:word|words|title|line|label|name|number)s?\s+)?(.{2,80}?)()\s+(?:to|with|by|into)\s+(.{1,80}?)()(?=\s*(?:[,;!?\n]|\.(?:\s|$)|$|\bon (?:page|slide)\b))"))
TURNED = re.compile(rf"(?i){QUOTED}\s*,?\s*(?:instead of|and not|not)\s*{QUOTED}")
WRITE = re.compile(r"(?i)\b(?:write|say|put|use|print)\s+(\S(?:[^.,;!?\n]|[.,](?=\d)){0,40}?)()\s*,?\s+(?:instead of|and not|not|rather than)\s+(\S(?:[^.,;!?\n]|[.,](?=\d)){0,40}?)()(?=\s*(?:[,;!?\n]|\.(?:\s|$)|$))")  # "write 95% and not 100%"
FILLER = set("a an the only just change replace fix swap correct rename one two word words title line label name number text please pls nothing else thats that is it its s on in of page slide picture image carousel infographic "
             "everything rest stays stay same keep leave and as thanks typo there mistake wrong but here has have must should be to read say so all other others".split())


def swapped(wish: str, spec: dict, kind: str) -> tuple[dict, str] | None:
    """He names the words and what they must be: they are replaced where they stand and nothing else moves. Nobody plans the picture again for that.
    (the pages, what he is told), or None when the wish is more than that or the words are not on it."""
    tint, rest = colour(wish)
    beside = next((v for v, find in ((True, SIDE), (False, STACK)) if find.search(rest)), None)
    looks, pairs = tint is not None or beside is not None, []
    rest = STACK.sub(" ", SIDE.sub(" ", rest))
    for find, old, new in ((SWAPS[0], 0, 2), (TURNED, 2, 0), (WRITE, 2, 0), (SWAPS[1], 0, 2)):
        hits = [] if pairs and find in (SWAPS[1], WRITE) else list(find.finditer(rest))
        named = [(m[old + 1] or m[old + 2], m[new + 1] or m[new + 2]) for m in hits]
        pairs += [(a, b) for a, b in named if find in (SWAPS[0], TURNED) or set(re.findall(r"\w+", a.lower())) - FILLER - (COLOUR_TALK if tint is not None else set())]  # "change the orange to blue on all pages" leaves "the" to "on all pages", and that is no word of the picture
        rest = find.sub(" ", rest) if hits else rest
    page = re.search(r"(?i)\b(?:page|slide) (\d{1,2})\b", rest)
    if not (pairs or looks) or len([w for w in re.findall(r"[^\W\d_]+", rest.lower()) if w not in FILLER and not (looks and w in COLOUR_TALK | MOOD)]) > 1:
        return None
    if beside and not any(2 <= len(s.get("tiles") or []) <= 3 for s in spec["slides"]):  # there are no numbers to stand beside each other, so it is another picture
        return None
    out = {"format": "carousel" if kind == "carousel" else "image", "slides": json.loads(json.dumps(spec["slides"]))}
    for old, new in pairs:
        old, new, found = " ".join(old.split()), _words(new), False
        there = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, old.split())) + r"(?!\w)", re.I)
        into = lambda m, new=new: new[:1].upper() + new[1:] if m[0][:1].isupper() and (m.start() == 0 or m[0].isupper()) else new
        for n, slide in enumerate(out["slides"], 1):
            if page and int(page[1]) != n:
                continue
            marks = {k: there.sub(into, slide[k]) for k in ("accent", "strong") if isinstance(slide.get(k), str)}
            for field, text in texts(slide).items():
                if there.search(text):
                    put(out, n, field, there.sub(into, text))
                    found = True
            for k, whole in (("accent", "title"), ("strong", "subtitle")):  # the orange word stays orange under its new name
                if marks.get(k) and marks[k] in str(slide.get(whole) or ""):
                    slide[k] = marks[k]
        if not found:
            return None
    now = {"wish": wish, "base": spec}
    dressed(out, tinted(now), sided(now) if beside is not None else any(s.get("side") for s in spec["slides"]))
    if out["slides"] == spec["slides"]:
        return None
    done = [f"\"{old}\" reads \"{new}\" now." for old, new in pairs[:2]] + ([COLOURED if tint else "It has your orange again."] if tint is not None else []) + (["They stand side by side now." if beside else "They stand one under the other now."] if beside is not None else [])
    return out, " ".join([*done, "Everything else on it stayed."])


def enlarged(wish: str, spec: dict, kind: str) -> tuple[dict, str] | None:
    """"Make the 250 bigger": the number he names is drawn larger where it stands, and no word on the picture moves.
    (the pages, what he is told), or None when he means something else or the number has no box of its own."""
    if not LARGER.search(wish) or HUE.search(wish) or TINT.search(wish):
        return None
    rest, bare = LARGER.sub(" ", wish), lambda t: re.sub(r"\D", "", t)
    page = re.search(r"(?i)\b(?:page|slide) (\d{1,2})\b", rest)
    rest = rest.replace(page[0], " ") if page else rest
    his = {bare(n) for n in figures_on([rest])} | {bare(n) for n in re.findall(r"\d[\d.,]*", rest)} | {str(COUNTS[w]) for w in re.findall(r"[a-z]+", rest.lower()) if w in COUNTS and w not in ("one", "first", "second", "third")}
    out, hits, said = {"format": "carousel" if kind == "carousel" else "image", "slides": json.loads(json.dumps(spec["slides"]))}, [], set()
    for n, slide in enumerate(out["slides"], 1):
        tiles = slide.get("tiles") or []
        mine = [t for t in tiles if bare(str(t.get("value"))) in his and his] if (not page or int(page[1]) == n) and 2 <= len(tiles) <= 3 else []
        for t in mine if len(mine) < len(tiles) else []:
            hits.append((t, min(2, render.big(t) + 1)))
            said |= set(re.findall(r"[^\W\d_]+", f"{t.get('value')} {t.get('label')}".lower()))
    left = [w for w in re.findall(r"[^\W\d_]+", rest.lower()) if w not in FILLER | said | set(COUNTS) | set("make draw show put want i my number figure numbers figures much lot bit even still little more can could you we get than smaller on".split())]
    if not hits or left or {bare(str(t["value"])) for t, _ in hits} != his:
        return None
    names = " and ".join(dict.fromkeys(str(t["value"]) for t, _ in hits))
    if all(render.big(t) == size for t, size in hits):
        return out, f"{names} is as large as this picture lets it be. On a picture of its own it can fill the page: ask for one big number."
    for t, size in hits:
        t["big"] = size
    return out, f"{names} {'is' if len(set(str(t['value']) for t, _ in hits)) == 1 else 'are'} larger now. Everything else on it stayed."


COLOURED = "This picture has your colour now, and your mark keeps its orange."
COUNTS = live.COUNT | {"one": 1, "once": 1, "single": 1, "first": 1, "twice": 2, "both": 2, "double": 2, "second": 2, "third": 3, "triple": 3, "fourth": 4, "fifth": 5}  # "three times" in the post and a large 3 on the picture say the same
LARGER = re.compile(r"(?i)\b(?:bigger|larger|huger|stands? out|more prominent|louder|bolder|bold|größer|plus (?:grand|gros)e?s?)\b")


def strays(pic: dict, post: str) -> str:
    """A number he wanted on the picture that his post does not have. He hears it with every drawing, for a reader sees both."""
    held = lambda text: {re.sub(r"\D", "", n) for n in figures_on([text])} | {str(COUNTS[w]) for w in re.findall(r"[a-z]+", text.lower()) if w in COUNTS}
    on = [n for page in pic["spec"]["slides"] for n in figures_on(list(texts(page).values()))]
    odd = list(dict.fromkeys(n for n in on if re.sub(r"\D", "", n) in {d for w in wishes_of(pic) for d in held(w)} - held(post)))
    return f"The post does not say {' or '.join(odd[:2])}, and this picture does. Change one of the two before you post." if odd else ""


def wishes_of(pic: dict) -> list[str]:
    """Everything he asked for about this picture, oldest first."""
    return list(dict.fromkeys(w for w in (*((pic.get("base") or {}).get("wishes") or []), pic.get("wish")) if w))


def marked(pic: dict) -> str:
    """"once" when he does not want his name and mark at the top of a page that carries them in the bar below."""
    return "once" if any(ONCE.search(w) for w in wishes_of(pic)) else ""


def single(pic: dict) -> bool:
    """He wants one number on a page, and two plans in a row have not managed to break it."""
    return pic["format"] == "carousel" and pic.get("tries", 0) < TRIES - 1 and any(SINGLE.search(w) for w in of_all(pic))


def figures_on(texts_: list[str]) -> list[str]:
    """The numbers a reader sees on a page, each once. A year is a date."""
    return list(dict.fromkeys(n for t in texts_ for m in live.numbers(live.plain(t)) if (n := m[0].strip()) and not re.fullmatch(r"(?:19|20)\d\d", n)))


def _size(limits: tuple[int, int] | None) -> str:
    return "6 to 8 pages" if not limits else f"exactly {limits[0]} pages, as he asked," if limits[0] == limits[1] else f"at most {limits[1]} pages, as he asked," if limits[0] == 2 else f"{limits[0]} to {limits[1]} pages, as he asked,"


def ask(kind: str, folder: Path, s: dict, his: dict, theme: str = "") -> str:
    """The words of the question that is open in `s["pic"]`. `his` is the text and the first comment as they stand."""
    pic, name = s["pic"], NAMES[s["pic"]["format"]]
    page = only_page(pic) if kind == "picture" else 0
    if kind == "repair":
        return ("These texts are on the pages of a " + name + ". Each one has to change.\n\n" +
                "\n".join(f"{n}. Page {p}, {field}: {json.dumps(text, ensure_ascii=False)}\n   {why}" for n, (p, field, text, why) in enumerate(pic["faults"], 1)) +
                "\n\nWrite each one again, same meaning, plain words, no dash as punctuation, no fact that is not in the sources. "
                "Answer as JSON, one new text for each number, in the same order: {\"new\": [\"...\"]}")
    if kind == "look":
        return (f"This is the {name} of a LinkedIn post. A reader sees it at this size on a phone{', page after page' if len(pic['spec']['slides']) > 1 else ''}. "
                "You did not make it. Look at the picture first, then compare it with the texts on it:\n\n" + _listed(pic["spec"]) +
                ("\n\nThe author asked for this picture in these words: " + "; ".join(json.dumps(w, ensure_ascii=False) for w in wishes_of(pic)) + "\nWhat he asked for is right, also when it is unusual, leaves things out or could be said another way. "
                 "It is never a fault, and no change of yours takes it away: a number he wants stays the number, a short line he wants stays short.\n" if wishes_of(pic) else "") +
                "\n\nAnswer each check with true or false, by what you see:\n"
                "focal point: one element wins the first second. hierarchy: title, then evidence, then footer. phone legibility: every word that carries meaning can be read. "
                "contrast: text clears its background. alignment: left edges line up, nothing is cut off or floats. density: no row is crammed and no page is one thin sentence. "
                "brand: the look is the same on every page. data: units and sources stand where numbers stand, and bars start at zero.\n"
                "Then \"change\": at most three texts a reader would stumble over or learn nothing from, each with a better one of the same length or shorter. No fact that is not on the pages. "
                "Leave it empty when the pages are good: a change costs the author time.\n"
                + (f"The post it belongs to:\n<post>\n{his['post']}\n</post>\nFirst of all change a title that says something else than this post, or that makes a loss, a cost or a warning sound like good news. Who reads only the picture comes away with the same message.\n" if his.get("post") else "") +
                "\"note\": a fault a reader would stumble over, such as a word that is cut off, too small to read, or a number without its unit, in one plain sentence to the author of at most 20 words. "
                "Empty space, colours, taste and what could be added are no faults. Without a fault it is \"\".\n"
                "Answer as JSON: {\"checks\": {" + ", ".join(f'"{c}": true' for c in CHECKS) + "}, \"change\": [{\"page\": 1, \"field\": \"title\", \"text\": \"...\"}], \"note\": \"\"}")
    method = {"carousel": ("skills/carousel/playbook-copywriting.md",), "infographic": ("skills/infographic/titre.md", "skills/infographic/formats.md")}.get(pic["format"], ())
    parts = [
        f"The post is finished and stays as it is. Now plan its {name}. You choose what stands on it; the plugin draws it in his brand.\n\n<post>\n{his['post']}\n</post>",
        f"His first comment, with the sources:\n{his['comment']}" if his["comment"].strip() else "",
        SHAPE[pic["format"]].replace("6 to 8 pages", _size(limits := wanted(pic))) + (" With so few pages every page carries content, the first and the last one too, and the closing question goes into the footer." if limits and limits[1] <= 3 else "") + (" This is his Sunday post: quiet, one line from the moment itself, no method, no plan." if s["sunday"] else ""),
        FIELDS,
        "Rules: the title says what the post says. A reader who sees only the picture takes away the same message: what costs his firm money in the post never sounds like a gain on the picture, and a number in the title comes with who wins or loses by it. "
        "The title is correct English that a stranger understands without the post, and the subtitle adds something: it never says the title again. "
        "Everything on it is about that one subject: numbers and steps on one page belong together, or one of the two stays away. "
        "The same words for the same things as in the post, but never its sentences again: the picture adds the structure or the example the text has no room for. Every number, name and date comes from the "
        "post or the sources, word for word, and is written the same way everywhere: €800,000 in the title is never €800K below it. The picture claims nothing the post does not say: no \"I did\" and no name of a person that is not in the post or its first comment. No emoji, no hashtags, no dash as punctuation, no braces. Leave a field out when it has nothing to say."
        + (f" The name of his weekday series stays off the picture: {theme}." if theme else ""),
        "What he said about his pictures:\n" + prompts._cut(preferences.read(folder, "guidance/visuals.md"), 2600),
        *(f"His own method, from his course. Follow it for titles and structure:\n{text}" for f in method if (text := prompts._cut(preferences.read(folder, f), 5200)).strip()),
        "He has this one now:\n" + json.dumps({"slides": pic["base"]["slides"]}, ensure_ascii=False) + (
            "" if pic.get("better") else f"\nHe speaks about page {page} and no other page. Plan that one page again: everything on it he does not speak about stays, and what it teaches still leads from the page before it to the page after it." if page else "\nChange what he asks for and keep the rest of it, word for word, as long as the post still says it. What the post no longer says goes." if pic["wish"] else
            "\nHis text has changed since. Keep its layout and every text on it that still fits, word for word. Change only what the post now says differently.") if pic["base"] else "",
        f"He asks for this. It is his wish, so follow it: {json.dumps(pic['wish'], ensure_ascii=False)}\n" + ("He wants one thing on it larger. Everything else stays where it is, word for word: the same layout, the same rows, the same tiles. What he wants larger gets \"big\": 1 when it is a tile, and becomes the \"accent\" of the title when it stands in the title. No part of the page goes for it. " if pic["base"] and LARGER.search(pic["wish"]) else
         "When he names numbers, or says \"the two numbers\", they are the whole picture: the tiles or the chart hold those numbers and no others, and the title says what they show together. ") +
        "When he wants things side by side, take the layout stats with two or three tiles, and no flow; they are drawn next to each other. With several rows on each side take the layout compare. A number that should stand out is written in figures: \"3x\" or \"3\", never \"Three\". A colour he names is put on by the drawing itself." + (" What he names here leads: it is the title of the first page, and page 2 opens with it. It never waits for a later page." if pic["format"] == "carousel" and not pic["base"] else "") if pic["wish"] else "",
        "He wants one number large: take the layout stats with one tile, that number as its value and what it counts as its label, and no other number on that page. It is a number the post or a source gives. When there is none that fits, count something the post names (\"3\" with \"checks before January\")." if pic["wish"] and BIG.search(pic["wish"]) and not SINGLE.search(pic["wish"]) else "",
        "He wants one number on a page. So every page between the first and the last shows exactly one number, as the accent of its title or in the title of its only row, and every other word on that page does without numbers. "
        "No table, no chart and no tiles, for they show several. A sum becomes one page for each step: the price, then the cost, then what is left." if single(pic) else "",
        {"alone": "He wants nothing beside what he names. The title says in 2 to 6 words what the reader looks at, with every word that gives a number its sense (\"AI training completion rate\", never \"AI completion rate\"), and there is no \"subtitle\", no \"kicker\", no \"footer\" and no \"source\".",
         "few": f"He wants few words: at most {FEWEST[pic['format']]} on a page, with the title. No table, no \"kicker\", no \"flag\", one short thought on a page." + ("" if page else " What he wants it to be about stands on every page, not only on the first.")}.get(sparse(pic), ""),
        "He said this about the text. It holds for the words on the picture too:\n" + "\n".join("- " + json.dumps(w, ensure_ascii=False) for w in s["wishes"]) if s.get("wishes") else "",
        "What happened to the text. What he had taken out of it stays off the picture too:\n" + "\n".join("- " + line[:260] for line in s["log"][-6:]) if s.get("log") else "",
        "He asked for this when it was made, and it still holds: " + json.dumps(old, ensure_ascii=False) if (old := [w for w in (pic["base"] or {}).get("wishes") or [] if w != pic["wish"]]) else "",
        f"Somebody saw this drawing on a phone and says: {pic['better']} Plan it again so that this is solved. Another layout is fine. Few words, large, and nothing that repeats itself." if pic.get("better") else "",
        f"The plan before this one could not be used: {pic['problem']}" if pic["problem"] else "",
        "Answer with one JSON object and nothing else" + (f", with page {page} alone in it" if page else "") + ": {\"slides\": [{\"layout\": \"...\", \"title\": \"...\"}]" + (
            ", \"note\": \"\"}. \"note\" stays empty when his wish is done. When a part of it cannot be done, such as a photo or a fact no source has, do the rest and say in \"note\" what is missing and why, "
            "in one plain sentence to him of at most 25 words. Never ask him in it for something you have solved already, and never say plugin, layout, page plan, field or JSON: he does not know them. "
            "His name and his mark come from his brand file. The mark at the top goes away by itself when he finds it too much, and the one in the bar below stays, so that needs no note. A colour and the place of the numbers need none either: the drawing does both." if pic["wish"] and not pic.get("better") else "}"),
    ]
    return "\n\n".join(p for p in parts if p.strip())


def seen(words: str, png: Path) -> list[dict]:
    """The same question with the drawing beside it."""
    data = base64.b64encode(png.read_bytes()).decode()
    return [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}, {"type": "text", "text": words}]}]


# ---------- the texts on a page, each under the name the drawing gives it ----------

def places(slide: dict) -> dict[str, tuple[Any, Any]]:
    """Every text of a page: its field name, and where it is kept."""
    out: dict[str, tuple[Any, Any]] = {k: (slide, k) for k in ("title", "subtitle", "kicker", "footer", "source")}
    for prefix, rows, keys in (("row", slide.get("items"), ("title", "body", "flag", "label", "left", "right")), ("col", slide.get("columns"), ("title",)),
                               ("tile", slide.get("tiles"), ("value", "label"))):
        for n, row in enumerate(rows or [], 1):
            out.update({f"{prefix}{n}-{k}": (row, k) for k in keys})
    out.update({f"step{n}": (slide["flow"], n - 1) for n in range(1, len(slide.get("flow") or []) + 1)})
    if action := slide.get("action"):
        out["action-title"] = (action, "title")
        out.update({f"action{n}-{k}": (row, k) for n, row in enumerate(action["items"], 1) for k in ("label", "text")})
    if chart := slide.get("chart"):
        out["chart-source"] = (chart, "source")
        out.update({f"bar{n}": (row, "label") for n, row in enumerate(chart["series"], 1)})
    return {k: at for k, at in out.items() if _get(at)}


def _get(at: tuple[Any, Any]) -> str:
    held, key = at
    value = held[key] if isinstance(held, list) else held.get(key)
    return value if isinstance(value, str) else ""


def texts(slide: dict) -> dict[str, str]:
    return {k: _get(at) for k, at in places(slide).items()}


def _listed(spec: dict) -> str:
    return "\n".join(f"Page {n} ({s['layout']}): " + "; ".join(f"{k}: {json.dumps(t, ensure_ascii=False)}" for k, t in texts(s).items()) for n, s in enumerate(spec["slides"], 1))


def put(spec: dict, page: int, field: str, text: str) -> bool:
    """A new text in its place. The orange word of a title goes when the title no longer has it."""
    slides = spec["slides"]
    if not 1 <= page <= len(slides) or field not in (at := places(slides[page - 1])):
        return False
    held, key = at[field]
    held[key] = text
    for mark, whole in (("accent", "title"), ("strong", "subtitle")):
        if slides[page - 1].get(mark) and slides[page - 1][mark] not in slides[page - 1].get(whole, ""):
            del slides[page - 1][mark]
    return True


# ---------- from an answer to pages ----------

def _words(value: object) -> Any:
    """Every text in an answer without marks, dashes and stray braces; numbers and yes or no stay as they are."""
    if isinstance(value, str):
        return " ".join(live.plain(live.tidy(value)).split())
    if isinstance(value, list):
        return [_words(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _words(v) for k, v in value.items()}
    return value


def says(raw: str) -> str:
    """What Claude tells him about a wish it could not do whole."""
    note = prompts.read_json(raw).get("note")
    said = " ".join(live.unlabelled(live.tidy(note)).split()) if isinstance(note, str) else ""
    said = " ".join(x for x in re.split(r"(?<=[.!?])\s+", said) if not re.search(r"(?i)\b(?:plugin|page plan|layouts?|JSON|slide spec|field)\b", x))  # words he has never seen
    return said[:240] if len(said.split()) > 3 else ""


def told(raw: str, wish: str) -> str:
    """The same, and what he can never get from here is said also when the answer keeps quiet about it."""
    note = says(raw)
    return CANNOT if DRAWN.search(wish) and not re.search(r"(?i)\b(?:draw|photo|sketch|cartoon|illustrat)", note) else note


ORDINAL = re.compile(r"^(\d{1,2})[.)]\s+(?=\S)")


def _ordered(rows: list[Any], alone: bool) -> None:
    """The drawing puts the number in front of a row. "3. The scope" gives it the 3, so a row never has two, and four checks on two pages count to four."""
    given = []
    for row in rows:
        old = row.pop("n", None) if isinstance(row, dict) else None
        key = next((k for k in ("title", "label") if isinstance(row, dict) and isinstance(row.get(k), str)), "")
        m = ORDINAL.match(row[key]) if key else None
        if m:
            row[key] = row[key][m.end():]
        given.append(int(m[1]) if m else old if type(old) is int and old > 0 else 0)
    if not alone and given and given[0] > 1 and given == list(range(given[0], given[0] + len(given))):
        for row, n in zip(rows, given):
            row["n"] = n


def take(raw: str, kind: str, post: str = "", limits: tuple[int, int] | None = None, tone: str = "", linked: bool = False, once: str = "", one: bool = False, few: str = "", only: int = 0) -> dict:
    """The pages of an answer as the drawing takes them. Raises ValueError in words Claude can act on. `limits`: the pages he asked for.
    `tone`: "light" when he asked for it. `linked`: his first comment holds the sources. `once`: his mark stands on a page once. `one`: he wants one number on a page.
    `few`: "alone" or "few", see `sparse`. `only`: the one page he spoke about, and what he wants of it is asked of no other page."""
    asked = next((q.strip() for q in reversed(re.findall(r"[^.!?\n]+\?", post)) if len(q.strip()) <= 90), "")
    slides = prompts.read_json(raw).get("slides")
    if not isinstance(slides, list) or not slides or not all(isinstance(s, dict) for s in slides):
        raise ValueError("The answer holds no pages.")
    many = kind == "carousel"
    pages = [{k: v for k, v in _words({k: s[k] for k in KEEP if s.get(k) not in (None, "", [], {})}).items()} for s in (slides if many else slides[:1])]
    low, high = limits or (4, 10)
    if many and not low <= len(pages) <= high:
        raise ValueError(f"It has {len(pages)} page{'s' if len(pages) > 1 else ''}. Plan {_size(limits).rstrip(',')}.")
    if many:
        pages[0]["layout"] = "cover"
        if len(pages) > 3 or pages[-1].get("layout") == "cover":  # with two or three pages the last one may carry content
            pages[-1]["layout"] = "closing"
    alone: list[int] = []  # pages with one point each
    for n, page in enumerate(pages):
        page.pop("tone", None)
        page.pop("mark", None)
        if tone:
            page["tone"] = tone
        if once and many:
            page["mark"] = once
        if page.get("layout") in ("cover", "closing"):
            for k in ("items", "columns", "tiles", "flow", "chart", "action"):
                page.pop(k, None)
        if page.get("accent") and page["accent"] not in str(page.get("title") or ""):
            del page["accent"]
        if page.get("strong") and page["strong"] not in str(page.get("subtitle") or ""):
            del page["strong"]
        rows: list[Any] = page["items"] if isinstance(page.get("items"), list) else []
        if page.get("layout") == "checklist" and len(rows) > 4:  # the rows need the room, and a phone needs the size
            page.pop("subtitle", None)
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("flag"), str):
                sign = SIGN.sub("", row["flag"])
                row["flag"] = sign[:1].upper() + sign[1:]
        _ordered(rows, len(rows) == 1)
        if few == "alone" and not many and len(str(page.get("title") or "").split()) > 8:
            raise ValueError("He wants nothing beside what he names, and the title is a whole sentence. Give the title 2 to 6 words")
        if few and only in (0, n + 1):
            for k in ("kicker", *(("subtitle", "footer", "source") if few == "alone" and not many else ())):
                page.pop(k, None)
        _numbers(page, post, linked)
        if kind == "post" and page.get("tiles"):  # on one image the numbers have the page to themselves
            page.pop("flow", None)
        if kind == "infographic" and page.get("layout") in ("list", "checklist") and len(rows) < 3:
            raise ValueError(f"It has {len(rows) or 'no'} row{'s' if len(rows) != 1 else ''}, and a list on an infographic needs 4. Find the steps, the tests or the differences behind the post, or take the layout compare or stats")
        if many and len(rows) == 1 and isinstance(rows[0], dict):
            alone.append(n)
        if page.get("layout") == "cover" and many:
            page["footer"] = f"{len(pages)} pages to save"
        elif page.get("layout") == "cover":
            page.pop("kicker", None)
            page.pop("footer", None)
        elif not page.get("footer") and (many or few != "alone"):  # with nothing to say here, his name signs the page without the dark bar
            page["footer"] = f"Next: {pages[n + 1].get('title', '')}" if n + 1 < len(pages) else f"{len(pages)} pages to save" if many else asked
    count = len(alone) > 2 and alone[-1] - alone[0] == len(alone) - 1  # page after page they are one numbered row; a number that stands alone belongs to nothing
    for turn, n in enumerate(alone, 1):
        pages[n]["items"][0]["n"] = turn if count else 0
    spec: dict[str, Any] = {"format": "carousel" if many else "image", "slides": pages}
    try:
        wrong = render.validate(spec)
    except (TypeError, AttributeError, KeyError, ValueError):
        wrong = ["a field has the wrong shape"]
    if wrong:
        raise ValueError(wrong[0] + ".")
    for n, page in enumerate(pages[1:-1] if one else [], 2):
        several = figures_on([t for k, t in texts(page).items() if k != "footer"] + [f"{b['value']:g}" for b in (page.get("chart") or {}).get("series", [])])
        if len(several) > 1 and only in (0, n):
            raise ValueError(f"Page {n} shows {', '.join(several[:5])}. He wants one number on a page: keep the one this page is about, say the rest without numbers, and give another number its own page")
    for n, page in enumerate(pages if few and not one else [], 1):
        count = len(" ".join(t for k, t in texts(page).items() if k != "footer" and "source" not in k).split())
        if count > FEWEST[kind] * 1.25 and only in (0, n):
            raise ValueError(f"He wants few words, and page {n} has {count}. Use at most {FEWEST[kind]} on a page")
    for page in pages:
        if page.get("subtitle") and page.get("items") and _full(page, spec["format"]):  # the rows matter more than the line above them
            del page["subtitle"]
    return spec


MINE = re.compile(r"(?i)\b(?:my|his|your)\s+(?:own\s+)?(?:posts?|notes?|facts?|radar|experience|files?|digest)\b|\b(?:radar|facts) (?:digest|file)\b")  # a reader cannot look any of these up
OWN = re.compile(r"(?i)^(?:source:\s*)?(?:see )?(?:an? |the |this )?(?:own |simple |open |made-up |illustrative |hypothetical )*(?:example|sum|calculation|firm|numbers|case|post)\b.*$")


SHORT = re.compile(r"([€$£]?)\s?(\d+(?:\.\d+)?)\s?([KkMm])")


def _in_full(value: str, post: str) -> str:
    """€800K when the post says €800,000: the same number has one form. Returns "" when there is nothing to change."""
    m = SHORT.fullmatch(value.strip())
    if not m or re.search(rf"(?<!\d){re.escape(value.strip())}(?!\w)", post):
        return ""
    whole = m[1] + f"{round(float(m[2]) * (1000 if m[3] in 'Kk' else 1000000)):,}"
    return whole if len(whole) <= 9 and re.search(rf"(?<![\d,]){re.escape(whole)}(?![\d,]*\d)", post) else ""


def _numbers(page: dict, post: str, linked: bool = False) -> None:
    """Small habits of an answer that would show: the number said again in its label, and a source line that is missing or speaks of itself."""
    chart = page.get("chart") if isinstance(page.get("chart"), dict) else None
    unit = str((chart or {}).get("unit") or "")
    for row, value in [(r, f"{r['value']:g}") for r in (chart or {}).get("series") or [] if isinstance(r, dict) and type(r.get("value")) in (int, float)] + [
            (t, str(t.get("value") or "")) for t in page.get("tiles") or [] if isinstance(t, dict)]:
        label = str(row.get("label") or "")
        rest = re.sub(rf"(?i)^{re.escape(value)}\s*(?:{re.escape(unit.strip())}\b)?\s*[:,]?\s*", "", label) if value else label
        if rest != label and len(rest) > 2:
            row["label"] = rest[:1].upper() + rest[1:] if chart is not None else rest
    for t in page.get("tiles") or []:
        if isinstance(t, dict) and (whole := _in_full(str(t.get("value") or ""), post)):
            t["value"] = whole
    example = "A made-up example" if live.INVENTED.search(post) else "Sources in the first comment" if linked else ""
    if chart is not None and len(str(chart.get("source") or "").strip()) < 4:
        chart["source"] = page.get("source") or example or "Figures from this post"
    for held in (page, chart or {}):
        if held.get("source") and MINE.search(str(held["source"])):
            held["source"] = ("" if held is page and not page.get("tiles") else example) or ("Figures from this post" if held is chart else "")
        if held.get("source") and OWN.match(str(held["source"])) and not re.search(r"\d", str(held["source"])):
            held["source"] = example or ("Figures from this post" if held is chart else "")
        if held.get("source") == "":
            del held["source"]


def _full(page: dict, form: str) -> bool:
    """More on the page than it holds, by the sizes of the letters. No browser needed."""
    return bool(render.overlaps(render.build_html(page, 0, 1, render.LAYOUT_DIR, render.FONT_DIR, form), form))


EMPTY = re.compile(r"(?i)^\W*(?:(?:no|not|without)\s+(?:an?\s+)?(?:\w+\s+){0,2}(?:figures?|numbers?|data|sources?|values?|information)(?:\s+(?:to compare|available|given|found|here|yet|stated|provided|in (?:the|this) (?:posts?|sources?)))?"
                   r"|(?:not|none|nothing)\s+(?:stated|given|available|known|provided|applicable|mentioned|to compare)\b.{0,25}|n/?a|none|tbd|unknown|\?+|-+|…)\W*$")  # an answer to the form instead of words for a reader


DID = re.compile(r"\bI(?:['’](?:ve|d))?\s+(?:(?:have|had|also|always|never|still|then|once|only|just|first)\s+)*([a-z]{3,})")
CUE = r"(?:said|says|told|wrote|warns|argues|explains|CEO|CFO|CTO|CIO|COO|president|chairman|chairwoman|chief|founder|director|analyst|executive)"


def _stranger(text: str, post: str, known: str) -> str:
    """Somebody the sources quote and the post does not name."""
    for name in re.findall(r"\b[A-Z][a-zà-ÿ'’-]+ [A-Z][a-zà-ÿ'’-]+\b", text):
        if name not in post and re.search(rf"{re.escape(name)}(?:,? (?:said|says|told|wrote|warns|argues|explains)\b|, [^.,\n]{{0,40}}\b{CUE}\b)|\b{CUE}(?: officer)? {re.escape(name)}", known):
            return name
    return ""


def faults(spec: dict, known: str, date: str, post: str = "") -> list[list]:
    """What must not stand on a picture: a number nobody gave, words he never uses, a claim the post does not make, more than a page holds.
    [page, field, text, why]. `post`: the text and its first comment."""
    out = []
    has = live.pages.terms(post)
    years = {date[:4], str(int(date[:4]) + 1)}
    for n, page in enumerate(spec["slides"], 1):
        for field, text in texts(page).items():
            odd = [x for x in figures.unbacked(text, known) if x not in years and not re.fullmatch(r"\d|10", x)]
            bad = next((w for w in check_post.AI_WORDS if re.search(rf"\b{re.escape(w)}\b", text, re.I)), "")
            if odd:
                out.append([n, field, text, f"No source gives the number {odd[0]}. Say it without a number, or with one the post gives."])
            elif bad:
                out.append([n, field, text, f"He never uses the word \"{bad}\"."])
            elif EMPTY.match(text):
                out.append([n, field, text, "This says that something is missing, and a reader learns nothing from it. Say in words what the post says at this place."])
            elif post and (did := next((m for m in DID.finditer(text) if not live.pages.terms(m[1]) <= has), None)):
                out.append([n, field, text, f"The post does not say \"{did[0]}\". Claim nothing about him that the post does not say."])
            elif post and "source" not in field and (name := _stranger(text, post, known)):
                out.append([n, field, text, f"The post does not name {name}. Say it without the name."])
        if _full(page, spec["format"]):
            done = {f for p, f, *_ in out if p == n}
            rows = {f: t for f, t in texts(page).items() if f.startswith("row") and len(t) > 40 and f not in done}
            if not rows:
                raise ValueError(f"Page {n} holds too much. Give it fewer rows, or no action box.")
            out += [[n, f, t, "The page holds too much, so this line must be shorter. Use at most 40 characters."] for f, t in rows.items()]
        for bar in (page.get("chart") or {}).get("series", []):
            if figures.unbacked(f"{bar['value']:g}", known):
                raise ValueError(f"The chart shows {bar['value']:g} for {bar['label']}, and no source gives that number. Use only numbers from the sources, or another layout.")
    return out


def too_long(spec: dict, spills: list[tuple[int, str]]) -> list[list]:
    """The texts that run out of their boxes, as `render.draw` names them."""
    out = []
    for page, field in spills:
        said = texts(spec["slides"][page - 1])
        field = field if field in said else "chart-source" if field == "source" and "chart-source" in said else "title"
        if not any(o[:2] == [page, field] for o in out):
            text = said.get(field, "")
            out.append([page, field, text, f"It has {len(text)} characters and does not fit its box. Use at most {max(8, int(len(text) * .72))}."])
    return out


def repaired(raw: str, pic: dict) -> None:
    new = prompts.read_json(raw).get("new")
    if not isinstance(new, list) or len(new) < len(pic["faults"]) or not all(isinstance(t, str) and t.strip() for t in new):
        raise ValueError("Not every text came back.")
    for (page, field, _old, _why), text in zip(pic["faults"], new):
        put(pic["spec"], page, field, _words(text))


def looked(raw: str, pic: dict, known: str, date: str, post: str = "") -> list[list]:
    """What the look found. The changes that are safe go in; returns them as [page, field]."""
    data = prompts.read_json(raw)
    checks = data["checks"] if isinstance(data.get("checks"), dict) else {}
    if set(CHECKS) - set(checks):
        raise ValueError("Not every check has an answer.")
    pic["passed"] = sum(1 for c in CHECKS if checks[c] is True)
    pic["note"] = " ".join(_words(str(data.get("note") or "")).split())[:200] if pic["passed"] < len(CHECKS) else ""  # when every check is fine there is nothing he has to do
    done = []
    seen = {t for p in (pic["base"] or {}).get("slides") or [] for t in texts(p).values()} if pic["wish"] and not pic.get("better") else set()  # he has seen these and spoke about something else
    for c in (data["change"] if isinstance(data.get("change"), list) else [])[:3]:
        if not isinstance(c, dict) or not isinstance(c.get("page"), int) or not isinstance(c.get("text"), str):
            continue
        said = texts(pic["spec"]["slides"][c["page"] - 1]) if 1 <= c["page"] <= len(pic["spec"]["slides"]) else {}
        old, text = said.get(str(c.get("field")), ""), _words(c["text"])
        if not old or not text or text == old or old in seen or len(text) > max(24, len(old) * 1.15):
            continue
        his = {re.sub(r"\D", "", n) for n in figures_on(wishes_of(pic))}
        lost = {re.sub(r"\D", "", n) for n in figures_on([old])} - {re.sub(r"\D", "", n) for n in figures_on([text])}
        if lost & his or lost and c["field"] == "title":  # the number he asked for stays, and so does the one a title stands on
            continue
        trial = json.loads(json.dumps(pic["spec"]))
        if put(trial, c["page"], c["field"], text) and len(faults(trial, known, date, post)) <= len(faults(pic["spec"], known, date, post)):
            pic["spec"] = trial
            done.append([c["page"], c["field"]])
    at = re.search(r"(?i)\bpage (\d+)\b", pic["note"])
    if at and any(p == int(at[1]) for p, _ in done):  # that page has just been changed, so what was seen on it is no longer so
        pic["note"] = ""
    return done


def _swapped(old: str, new: str) -> set[str]:
    """The words that went out of a sentence which is otherwise the same: "evenings" that are weekends now."""
    said = [x for x in re.split(r"(?<=[.!?])\s+|\n+", new) if x.strip()]
    out: set[str] = set()
    for line in re.split(r"(?<=[.!?])\s+|\n+", old):
        a = line.lower().split()
        if len(a) > 3 and line not in said and any(difflib.SequenceMatcher(None, a, x.lower().split(), autojunk=False).ratio() >= .75 for x in said):
            out |= live.pages.terms(line)
    return out - live.pages.terms(new)


def touched(spec: dict, old: str, new: str) -> bool:
    """Whether the text no longer says what stands on the pages: a number it gave is gone, or the words of a line are."""
    before, now, gone = live.pages.terms(old), live.pages.terms(new), _swapped(old, new)
    for page in spec["slides"]:
        said = list(texts(page).values()) + [f"{b['value']:g}" for b in (page.get("chart") or {}).get("series", [])]
        for text in said:
            if set(figures.unbacked(text, new)) - set(figures.unbacked(text, old)):
                return True
            words = live.pages.terms(text)
            lost = words & before - now
            if words & gone or len(lost) > 1 and len(lost) > .34 * len(words):
                return True
    return False


def titles(raw: str) -> list[str]:
    """The page titles an answer has so far, while it is being written."""
    found = re.findall(r'"layout"\s*:\s*"\w+"\s*,\s*"title"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
    return [_words(json.loads(f'"{t}"')) for t in found]
