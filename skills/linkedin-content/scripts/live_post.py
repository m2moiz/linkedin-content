"""One post written together with him: what is saved, what Claude still has to do, and what the page shows.

A post is a plain dictionary. `needed` says which questions to Claude are open right now, `apply` takes one answer in,
`act` takes one click in, `view` is what the page draws. Nothing here reads a file, a clock or the network, so any
moment of a post can be built in a test. An answer that arrives for words he has changed since is dropped by its key.
"""
from __future__ import annotations

import copy
import datetime as dt
import difflib
import hashlib
import json
import re
from typing import Any

import board_state as state
import figures
import live_prompts as prompts
import source_pages as pages

SCHEMA = 1
BAR = 8
MUST = ("topic", "hook", "cta")
NAMED = {"topic": "Topic", "hook": "Hook", "middle": "Middle", "cta": "Ending", "copy": "Wording", "share": "Worth sharing"}
MARK = re.compile(r"\{([A-Z])(\d+)\|([^{}]*)\}")
NUMBER = re.compile(r"(?<![\w/.,])(?:[$€£]\s?)?\d+(?:[.,]\d+)*(?:%|[kKmMbB]\b)?(?![\w/])")
QUIET = 2.5  # seconds without a change before the whole post is scored again
HOOK, CLOSE = "the hook", "the ending"
AUTO = 6  # changes "Finish it for me" may make before it hands the post back
UNDO = 40
WHOLE = 700  # characters a story needs to be the first version of the post
LATE = 1.4  # a call this much slower than usual is said to be slow
SETTLE = 1.5  # seconds without a click before the rest of the text is made to agree with his hook or his line
WRITING = ("write",)
WHY = {"limit": "Your Claude usage limit is reached. Open Claude to see at what time you can go on.",
       "busy": "Claude is very busy right now. Try again in a few minutes.",
       "out": "Claude is signed out. Sign in to Claude again.",
       "old": "This version of Claude cannot do this. Update Claude, then open this page again.",
       "closed": "Claude is closed."}
SAVED = ("blocks", "choice", "done", "kept", "comment", "comment_his", "skipped", "mine_after", "fit", "wrote_for", "wrote_mine",
         "wishes", "most", "out", "shown", "pic_ok", "comment_first", "hidden", "moved")  # what Undo brings back
# seconds, measured with the real models on 23 Dec 2026; the times of this computer take over after the first post
EXPECT = {"openings": 9, "questions": 4, "write": 21, "fit": 10, "stronger": 15, "facts": 6, "score": 10, "line": 4, "more": 8,
          "picture": 12, "repair": 4, "look": 6, "image": 24, "carousel": 42, "infographic": 42}  # the last three from his click to the finished picture, with a second round where it needs one
PICTURE = ("picture", "repair", "look")  # the questions about its picture, which wait for nothing in the text
SECOND = ("second", "proof", "source")  # the questions about a better version, beside a post that is finished: nothing waits for them
GAIN = .2  # what a version must score more than his before he is asked to choose between two texts
SECONDS = 3  # how often this is begun for one post: his own changes end one and the next is for the new words
ROUNDS = 3  # versions Claude may write each time, each from what the critic said about the best one before it
ROUNDS_ALONE = 5  # the same while he has not opened the post yet: nobody waits, and he finds the best of them
FELL = .5  # what a change of his must cost the post before he is told
AGAIN = "Claude tries again for this one."
NO_BETTER = "Claude tried again, and nothing came out better than what you have."
COUNT = {w: n for n, w in enumerate(("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 2)}
PICTURES = {"post": "image", "carousel": "carousel", "infographic": "infographic"}


# ---------- words and marks ----------

def tidy(text: str) -> str:
    """Claude's text without the habits his rules forbid: dashes as punctuation, bold, stray braces."""
    text = re.sub(r"(?<=\d)\s?[–—]\s?(?=\d)", " to ", text)
    text = re.sub(r"\s*[—–]\s*", ", ", text).replace("**", "")
    text = re.sub(r"\{(?![A-Z]\d+\|)[^{}|]*\|([^{}]*)\}", r"\1", text)  # a mark with an address nobody gave out
    held = MARK.sub(lambda m: f"\ue000{m[1]}{m[2]}\ue001{m[3]}\ue002", text)  # real marks step aside while stray braces go
    text = re.sub(r"[{}]", "", held).replace("\ue000", "{").replace("\ue001", "|").replace("\ue002", "}")
    return "\n".join(" ".join(line.split()) for line in text.strip().splitlines())


def lead(text: str) -> str:
    """A hook of two lines breaks between two sentences. Where the second line only goes on with the first, it is one line."""
    return re.sub(r"(?<=[\w,;%€$£)\]}])\n(?=[a-zà-ÿ])", " ", text)


def plain(text: str) -> str:
    return MARK.sub(r"\3", text)


def soft(text: str) -> str:
    """Text that is still arriving: a mark that is not closed yet shows its words only."""
    return re.sub(r"\{[A-Z]?\d*$", "", re.sub(r"\{[A-Z]\d+\|([^{}]*)$", r"\1", plain(text)))


CODE = r"[FRWXYZ]\d{1,3}"


def unlabelled(said: str) -> str:
    """Claude's words to him without the addresses and labels that only Claude sees."""
    out = re.sub(rf"\s*[(\[]\s*(?:(?:see|in|from|paragraphs?|address(?:es)?)\s+)*{CODE}(?:\s*(?:,|;|&|and)\s*{CODE})*\s*[)\]]", "", plain(said))
    out = re.sub(rf"\b(?i:(?:the\s+)?(?:(?:source|paragraph|address|entry)s?\s+)?){CODE}\b(?:\s*(?:,|&|and)\s*{CODE}\b)*", "the source", out)
    out = re.sub(r"(?i)\b(?:un)?addressed (source|paragraph|fact|note)", r"\1", out)
    return out[:1].upper() + out[1:] if said[:1].isupper() else out


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def remark(text: str, before: str) -> str:
    """His own typing keeps the marks of the words he left alone."""
    found: dict[tuple[int, int], str] = {}
    for m in MARK.finditer(before):
        at = [h.span() for h in re.finditer(r"(?<![\w/])(?<!\d[.,])" + re.escape(m[3]) + r"(?!\w|[.,]\d)", text)] if m[3] else []
        if len(at) == 1 and not any(a < at[0][1] and at[0][0] < z for a, z in found):
            found[at[0]] = m[0]
    for a, z in sorted(found, reverse=True):
        text = text[:a] + found[a, z] + text[z:]
    return text


def numbers(text: str) -> list[re.Match]:
    return list(NUMBER.finditer(re.sub(r"(?m)^(\d+)[.)] ", lambda m: " " * len(m[0]), text)))


def span(text: str, quote: str) -> list[int] | None:
    """Where a quote stands in a paragraph, whatever quotes, dashes and spaces either side uses."""
    parts = [re.escape(w) for w in pages.normal(quote).split()]
    if not parts:
        return None
    pattern = r"\s+".join(parts).replace("'", "['’‘]").replace('"', '["“”„«»]').replace(r"\-", "[-‐-―]")
    m = re.search(pattern, text, re.I)
    return [m.start(), m.end()] if m else None


# ---------- a post ----------

def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def even(text: str) -> str:
    """The words of a file without the spaces and empty lines an editor such as Notepad adds."""
    return "\n\n".join("\n".join(line.rstrip() for line in p.splitlines()) for p in paragraphs(text))


SIZED = re.compile(r"(?i)\b(\d{1,3}|" + "|".join(["one", *COUNT]) + r")\s+(words?|lines?|sentences?)\b")
SHORT = re.compile(r"(?i)(?<!\bin )(?<!\btoo )\b(?:short|brief|tiny|kurz|court)\b(?=\s*(?:$|[,.;:!]|(?:and|one|post|text|please|with|about|on|this|for)\b))|\b(?:make|keep) (?:it|this|that|them) (?:very |really )?(?:short|brief)\b")
ABOUT_FORM = set("a an the and as with no not too more less but please one of them it this that these be is must should may can make keep do write want i for me in at most maximum max up to only just really very quite rather some little bit post text story "
                 "short shorter brief briefly tiny quick long longer words word lines line sentences sentence list listed bullets numbered checks steps question ending end ends simple plain easy read".split())


def room_for(wish: str) -> int:
    """The words a post may have when he says how long he wants it. 0 when he says nothing about that."""
    if m := SIZED.search(wish):
        n = int(m[1]) if m[1].isdigit() else COUNT.get(m[1].lower(), 1)
        return max(25, n * (1 if m[2].lower().startswith("word") else 14))
    return 90 if SHORT.search(wish) else 0


def only_form(wish: str) -> bool:
    """He says how the post should be and not what it should be about: "short", "a list", "one of them short and personal"."""
    said = re.findall(r"[^\W_]+", wish.lower())
    return bool(said) and all(w in ABOUT_FORM or w.isdigit() or w in COUNT for w in said)


ADDRESSED = re.compile(r"(?i)\b(?:claude|please|can you|could you|make|change|use|take|put|write|rewrite|turn|add|remove|replace|shorten|this post|the post|the text|this text|here is|here['’]s|my text|instead|i want|i would like|i['’]d like)\b")


def is_text(words: str) -> bool:
    """He pasted a whole post into the box for wishes: it is the post, and no wish about one."""
    return len(words.split()) >= 60 and len([x for x in words.splitlines() if x.strip()]) >= 3 and not ADDRESSED.search(" ".join(words.split()[:14]))


def whole(text: str) -> bool:
    """A story that is already a post: Claude improves it at once instead of writing it a second time."""
    return WHOLE <= len(text) <= state.TEXT_MAX and len(paragraphs(text)) > 3 and not state.unanswered(text)


def upgrade(s: dict) -> dict:
    """A post that was saved by an earlier version of this page."""
    for part in (s, *s["undo"], *s["redo"]):
        for k, v in (("fit", {}), ("wrote_for", ""), ("wrote_mine", ""), ("wishes", []), ("most", 0), ("out", []), ("shown", None), ("pic_ok", ""), ("hidden", []), ("moved", 0)):
            part.setdefault(k, copy.deepcopy(v))
        part.setdefault("comment_first", s["comment_first"])
    for k, v in (("log", []), ("later", []), ("steps", 0), ("dropped", False), ("draw", None), ("talk", []), ("before", None)):
        s.setdefault(k, v)
    s.setdefault("tried", False)
    s.setdefault("fits", [])
    s.setdefault("offered", [])
    s.setdefault("slips", {})
    s.setdefault("wants", "")
    s.setdefault("open_then", 0)
    for k, v in (("quiet", []), ("aside", {}), ("echo", []), ("around", []), ("knew", None), ("offers", []), ("lost", 0), ("pic_left", ""), ("pic_ask", ""), ("rule", ""), ("ruled", ""), ("promised", False), ("kept_out", ""), ("correct", None), ("corrected", [])):
        s.setdefault(k, copy.deepcopy(v))
    for k, v in (("second", None), ("offer", None), ("weighed", bool(s["blocks"])), ("begun", 0), ("no_better", ""), ("verdict", {}), ("seen", bool(s["blocks"]))):
        s.setdefault(k, v)
    if s["push"]:
        s["push"].setdefault("since", 0.0)
    if s.get("pic"):
        s["pic"].setdefault("better", "")
        s["pic"].setdefault("first", None)
        s["pic"].setdefault("old", None)
        s["pic"].setdefault("step", -1)
    return s


def is_notes(idea: dict) -> bool:
    """An idea of his own that Claude writes the post from. Without his word on it, one paragraph is an idea and more is a post."""
    return bool(idea.get("own")) and not idea.get("author_edit") and (idea.get("from_notes") or ("no" if idea.get("story") else "yes")) == "yes"


def new(date: str, week: str, day: str, idea: dict, now: float, sunday: bool = False) -> dict[str, Any]:
    """A post for the story he picked. His own finished words are the post at once; nobody rewrites them unasked."""
    notes = is_notes(idea)
    own = not notes and bool(idea.get("own") or idea.get("author_edit") and idea.get("story"))
    s: dict[str, Any] = {
        "schema": SCHEMA, "date": date, "week": week, "day": day, "idea_id": idea["id"], "own": own, "notes": notes, "sunday": sunday, "told": [], "raw": None,
        "story": {"hook": idea["hook"], "story": idea.get("story", ""), "alt": idea.get("alt_hook", ""), "why": idea.get("why", ""),
                  "needs": idea.get("needs", ""), "answer": idea.get("answer", ""), "note": idea.get("private_note", ""), "wish": idea.get("wish", "")},
        "began": now, "read_at": 0.0, "stopped": False, "failed": "", "trouble": "", "got": [], "versions": [], "fixes": [], "solved": [], "lag": 1.0,
        "openings": [] if notes else [t for t in dict.fromkeys((idea["hook"], "" if own else idea.get("alt_hook", ""))) if t], "best": 0, "best_why": "",
        "closings": [], "ask": idea.get("needs", "") if not idea.get("answer") else "", "options": [],
        "choice": {"open": None, "close": None, "mine": None}, "done": [], "mine_after": "", "blocks": [], "comment": idea.get("first_comment", ""),
        "comment_first": idea.get("first_comment", ""), "comment_his": False,
        "checks": {}, "groups": {}, "scores": {}, "kept": [], "skipped": [], "want_weak": False,
        "lines": {}, "more": {}, "push": None, "fit": {}, "tried": False, "undo": [], "redo": [], "early": False, "disk": [], "auto": 0, "took": [], "said": "", "count": 0,
        "changed": now, "times": {}, "approved": "", "decided": [], "wrote_for": "", "wrote_mine": "", "offered": [], "fits": [],
        "slips": {}, "wants": "", "open_then": 0,
        "second": None, "offer": None, "weighed": own, "begun": 0, "no_better": "", "seen": False, "verdict": {},
        "wishes": [], "most": 0 if own or notes else room_for(idea.get("wish", "")), "out": [], "log": [], "later": [], "dropped": False, "steps": 0,
        "echo": [],  # what another post of his says in the same words
        "around": [],  # the posts and stories of the days beside this one, which no version of Claude's borrows from
        "talk": [], "before": None,  # what he and Claude said about it last, and the score before his last change
        "hidden": [], "moved": 0, "aside": {}, "quiet": [], "offers": [], "lost": 0, "knew": None, "pic_left": "", "pic_ask": "", "rule": "", "ruled": "", "promised": False,  # hooks that go against a wish of his, better versions of earlier texts, what he knew when he approved, and whether he was told that a better version comes
        "kept_out": "",  # what Claude left out of his notes when it wrote the post, and why
        "correct": None, "corrected": [],  # a number of his facts that he put right in this post, and the ones he put right for every post
        "shown": None, "pic_ok": "", "draw": None,  # his picture: [format, page] when Undo has to know it, and one he asked for in words
    }
    if not own and not notes and whole(told_first := idea["hook"] + "\n\n" + idea.get("story", "")):
        s["versions"] = [told_first]
    if own:
        s["done"] = ["open", "mine", "close"]
        _build(s, paragraphs(idea["hook"] + "\n" + idea.get("story", "")), "you")  # the two halves of one text of his, line breaks and all
    return s


def outside(s: dict, post: str, comment: str, by: str, now: float) -> None:
    """His files were changed outside this page: those words are the post now. A line that is the same keeps its sources."""
    keep(s)
    old, before = list(s["blocks"]), list(s["blocks"])
    if even(post) != even(text(s)):
        _build(s, paragraphs(even(post)), by)
        for b in s["blocks"]:
            if same := next((o for o in old if even(plain(o["text"])) == b["text"]), None):
                old.remove(same)
                b.update({k: v for k, v in same.items() if k != "id"}, id="mine" if same["id"] == "mine" else b["id"])
            elif by == "you":  # he may have typed it, or Claude in the chat: nobody rewrites it, and a claim in it still needs a source or his word
                b["from"] = "file"
        _names(s, before)
        s["lines"], s["push"], s["auto"], s["fit"], s["weighed"] = {}, None, 0, {}, True
        s["news"] = s["said"] = "The text was changed outside this page. This is the new text."
    if comment != s["comment"]:
        s["comment"], s["comment_his"] = comment, True
        s["said"] = s["said"] or "The first comment was changed outside this page. This is the new one."
    s["changed"] = now
    settle(s, now)


def adopt(s: dict, post: str, comment: str, checked: list[dict] | None, score: dict | None, docs: dict) -> None:
    """A post that was finished before, with what its reviews found, so it opens like any other."""
    s.update(got=["openings", "questions"], done=["open", "mine", "close"], comment=comment, comment_his=True, ask="", openings=[], read_at=s["began"], times={"text": 0, "all": 0}, weighed=True, seen=True)
    _build(s, paragraphs(even(post)), "claude")
    s["openings"] = [s["blocks"][0]["text"]]
    s["choice"].update(open=0, close=0 if s["blocks"][-1]["id"] == "close" else None)
    s["closings"] = [s["blocks"][-1]["text"]] if s["blocks"][-1]["id"] == "close" else []
    if checked is not None:
        for b in s["blocks"]:
            s["checks"][digest(b["text"])] = check(b, checked, docs, s["date"])
    if score:
        s["scores"][digest(text(s))] = score


def approved(s: dict) -> bool:
    """His yes was to exactly the words that stand here now."""
    return bool(s["approved"]) and s["approved"] == digest(text(s))


def _page(url: str) -> tuple[str, str]:
    """The same page under another spelling: without the www, the place on the page and what newsletters hang on a link."""
    bare, _, query = re.sub(r"^https?://(?:www\.)?", "", url.split("#")[0].strip()).partition("?")
    kept = "&".join(sorted(q for q in query.split("&") if q and not re.match(r"(?:utm_|fbclid|gclid|mc_|ref=|trk)", q)))
    return bare.rstrip("/").lower(), kept


def credit(s: dict, docs: dict) -> None:
    """The first comment names the web pages his facts come from, with their links. It costs no question to Claude and it
    follows the text until he writes the comment himself. After his yes it may still come, and then it stays as it is."""
    checks = [s["checks"].get(digest(b["text"]), 0) for b in s["blocks"]]
    if not checks or s["comment_his"] or not all(isinstance(c, list) for c in checks) or approved(s) and s["comment"] != s["comment_first"]:
        return
    first = s["comment_first"].strip()
    there = {_page(u) for u in re.findall(r"https?://[^\s)>\]\"]+", first)}
    named = text(s) + "\n" + first
    used: list[dict] = []
    for d in (docs[k] for k in dict.fromkeys(r["at"][0] for rows in checks for r in rows if r["verdict"] == "found" and r["at"]) if k in docs):
        if d.get("url", "").startswith(("http://", "https://")) and _page(d["url"]) not in there:
            there.add(_page(d["url"]))
            used.append(d)
    for size, count in ((120, 9), (50, 9), (0, 9), (0, 2), (0, 1), (0, 0)):  # long names give way first, then the last pages
        lines = []
        for d in used[:count]:
            title = "" if d["title"].startswith(("http://", "https://")) else " ".join(tidy(d["title"]).split())
            title = title if len(title) <= size else (title[:size].rsplit(" ", 1)[0] + "…") if size else ""
            name = ", ".join(dict.fromkeys(x for x in (title, d.get("site", "").removeprefix("www."), "" if _other_day(d.get("date", ""), named) else d.get("date", "")) if x))
            lines.append((name + ": " if name else "") + d["url"])
        said = "\n\n".join(x for x in (first, "Source: " + lines[0] if len(lines) == 1 else "Sources:\n" + "\n".join(lines) if lines else "") if x)
        if len(said) <= 1250:
            s["comment"] = said
            return


def _other_day(date: str, said: str) -> bool:
    """The post gives another day of the same month: the day it happened, where the page has the day it was printed. Two dates for one thing only raise a question."""
    m = re.fullmatch(r"(\d{1,2}) ([A-Z][a-z]+) \d{4}", date.strip())
    days = {a or b for a, b in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? {m[2]}\b|\b{m[2]} (\d{{1,2}})\b(?!\d)", said)} if m else set()
    return bool(m) and bool(days) and m[1] not in days


def text(s: dict) -> str:
    return "\n\n".join(plain(b["text"]) for b in s["blocks"]).strip()


def _build(s: dict, parts: list[str], by: str) -> None:
    """The paragraphs of a text as lines he can click: an opening, the middle, his own line, a closing question."""
    blocks: list[dict] = []
    marker = ""
    for n, p in enumerate(parts):
        if "[[HIS LINE]]" in p:
            marker = blocks[-1]["id"] if blocks else ""
            p = p.replace("[[HIS LINE]]", "").strip()
            if not p:
                continue
        kind = "open" if not blocks else "close" if n == len(parts) - 1 and (plain(p).rstrip().endswith("?") or _calm(s) and len(p) < 260) else f"p{len(blocks)}"
        blocks.append({"id": kind, "text": p, "by": by, "was": ""})
    s["blocks"] = blocks
    middle = [b["id"] for b in blocks if b["id"] not in ("open", "close")]
    s["mine_after"] = marker or (middle[-1] if middle else "open")


def _calm(s: dict) -> bool:
    """The day of this post may end without a question. His own finished text ends the way he ended it."""
    return s["sunday"] or not s["own"] and not s.get("notes") and prompts.quiet(s["date"])


def _names(s: dict, old: list[dict]) -> None:
    """A line keeps its name in a new text, also when it moved or reads a little differently, so what he has open stays on the
    line he opened. A new line gets a name that no line of the text before had."""
    fixed = ("open", "close", "mine")
    was, now = [o for o in old if o["id"] not in fixed], [b for b in s["blocks"] if b["id"] not in fixed]
    pairs = sorted(((like, -abs(i - n), i, n) for i, o in enumerate(was) for n, b in enumerate(now) if (like := _alike(o["text"], b["text"])) >= .4), reverse=True)
    names: dict[int, str] = {}
    for _, _, i, n in pairs:
        if n not in names and was[i]["id"] not in names.values():
            names[n] = was[i]["id"]
    top, new = max([0, *(int(m[1]) for b in [*old, *s["blocks"]] if (m := re.fullmatch(r"p(\d+)", b["id"])))]), {}
    for n, b in enumerate(now):
        if n not in names:
            top += 1
            names[n] = b["id"] if b["id"] not in {o["id"] for o in old} and b["id"] not in names.values() else f"p{top}"
        new[b["id"]] = names[n]
    for n, b in enumerate(now):
        b["id"] = names[n]
    s["mine_after"] = new.get(s["mine_after"], s["mine_after"])


def _alike(a: str, b: str) -> float:
    """How much two lines say the same, whichever of them is longer."""
    if state.words(plain(a)) == state.words(plain(b)):
        return 2
    x, y = pages.terms(plain(a)), pages.terms(plain(b))
    return 2 * len(x & y) / max(1, len(x) + len(y))


def _block(s: dict, name: object) -> dict:
    found = next((b for b in s["blocks"] if b["id"] == name), None)
    if found is None:
        raise state.Refused("That line is no longer in the post.")
    return found


def _put_mine(s: dict) -> None:
    mine = s["choice"]["mine"]
    before = next((b["text"] for b in s["blocks"] if b["id"] == "mine"), "")
    s["blocks"] = [b for b in s["blocks"] if b["id"] != "mine"]
    was_new = s["fit"].pop("mine", None) is not None
    s["fit"].pop("answer", None)
    if isinstance(mine, dict) and mine.get("typed"):  # what he typed himself is read before anything of it goes in
        if s["blocks"]:
            s["fit"]["answer"] = mine["text"]
        return
    if not s["blocks"] or not isinstance(mine, dict):
        if s["blocks"] and before and not was_new:  # the rest was made to agree with it
            s["fit"]["gone"] = before
        return
    ids = [b["id"] for b in s["blocks"]]
    at = ids.index(s["mine_after"]) + 1 if s["mine_after"] in ids else len(ids) - (ids[-1] == "close")
    s["blocks"].insert(at, {"id": "mine", "text": mine["text"], "by": "you", "was": ""} | ({"from": "option"} if mine.get("option") else {}))
    if mine["text"] != s["wrote_mine"]:
        s["fit"]["mine"] = ""
    else:
        s["fit"].pop("gone", None)


def _answered(s: dict, parts: list[str], wants: str) -> tuple[list[str], bool]:
    """What became of the words he typed under a question: a line of his, a wish that was followed, or nothing. (the text, whether he asked for all of it)"""
    mine = s["choice"]["mine"]
    said = " ".join(mine["label"].split())
    at = next((n for n, p in enumerate(parts) if "[[HIS]]" in p), -1)
    parts = [p.replace("[[HIS]]", "").strip() for p in parts]
    mine.update(text="", typed=False)
    if wants:
        s["wants"] = mine["label"]
        return [b["text"] for b in s["blocks"]], False
    if at < 0:
        if even("\n\n".join(plain(p) for p in parts)) != text(s):
            s["told"].append(mine["label"])  # a wish: a fact in it is his word too
        return parts, True
    if _near(parts[at], said) >= .95 and len(plain(parts[at]).split()) <= len(said.split()) + 1:  # his own sentence, letter for letter
        parts[at] = said[:1].upper() + said[1:] + ("" if re.search(r"[.!?…:]['\"’”)]?$", said) else ".")
    mine["text"] = plain(parts[at])
    s["told"].append(f"{s['ask']} {mine['label']}".strip())
    return parts, False


def _seat(s: dict) -> None:
    """His answer is a line of his own from now on: nobody rewrites it unasked. What Claude added to it is checked like any other line."""
    line = s["choice"]["mine"]["text"]
    n = next((n for n, b in enumerate(s["blocks"]) if line and plain(b["text"]) == line), -1)
    if n > 0 and s["blocks"][n]["id"] != "close":
        s["blocks"][n].update({"id": "mine", "by": "you", "from": "answer"})
        s["mine_after"] = s["blocks"][n - 1]["id"]


def _open(s: dict) -> int:
    """The hook the post opens with: his choice, or the one on the story he picked."""
    n = s["choice"]["open"]
    return n if n is not None and n < len(s["openings"]) else 0


def his(s: dict) -> dict:
    """His decisions, for a text that is still being written. A hook he did not choose himself may still get better."""
    c = s["choice"]
    mine = c["mine"] if isinstance(c["mine"], dict) else None
    return {"open": s["openings"][_open(s)] if s["openings"] and c["open"] is not None else "",
            "close": s["closings"][c["close"]] if c["close"] is not None and c["close"] < len(s["closings"]) else "",
            "mine": mine["text"] if mine and not mine.get("typed") else "",
            "ask": (_ask(s) or True) if c["mine"] is None else ""}


# ---------- what Claude still has to do ----------

def needed(s: dict, now: float) -> dict[str, dict]:
    """Every open question to Claude, by a key that changes when the words it is about change."""
    pic = s.get("pic")  # it is planned from words he has left alone for a moment
    todo: dict[str, dict] = {f"{pic['phase']}:{pic['n']}": {"kind": pic["phase"]}} if pic and pic["phase"] in PICTURE and (
        pic["phase"] != "picture" or now >= pic["since"] and not s["lines"] and not s["push"] and not s["fit"]) else {}
    if s["stopped"] or s["failed"] or not s["read_at"]:
        return todo
    if not s["own"]:
        for kind in ("openings", "questions"):
            if kind not in s["got"] and (s["blocks"] or not _from_text(s, kind)):
                todo[kind] = {"kind": kind}
        if not s["blocks"]:
            todo["write"] = {"kind": "write"}
    if s["blocks"]:
        current = {digest(b["text"]): b for b in s["blocks"]}
        s["groups"] = {k: g for k, g in s["groups"].items() if any(d in current and d not in s["checks"] for d in g)}
        waiting = [d for d in current if d not in s["checks"] and not any(d in g for g in s["groups"].values())]
        if waiting and not (s["fit"] and now - s["changed"] < SETTLE):  # he is still looking at one hook after another
            s["groups"][digest("".join(waiting))] = waiting
        for key, group in s["groups"].items():
            todo["facts:" + key] = {"kind": "facts", "digests": group}
        whole = digest(text(s))
        first = not s["scores"]
        if s["fit"] and not s["lines"] and not s["push"]:
            if now - s["changed"] >= SETTLE:
                todo["fit:" + whole] = {"kind": "fit"}  # another click changes the text, and with it this question
        elif whole not in s["scores"] and not s["lines"] and not s["push"] and (first or s["auto"] or now - s["changed"] >= QUIET):
            todo["score:" + whole] = {"kind": "score", "digest": whole}
        second = s["second"]
        if second and second["of"] == whole and not (s["lines"] or s["push"] or s["fit"] or s["auto"] or approved(s)):
            trial = second.get("trial")
            if not trial:
                todo[f"second:{second['n']}"] = {"kind": "stronger", "beside": True}
            elif trial["score"] is None:
                todo[f"proof:{second['n']}"] = {"kind": "score", "trial": True, "beside": True}
            if trial and trial["checks"] is None:
                todo[f"source:{second['n']}"] = {"kind": "facts", "digests": trial["news"], "beside": True}
    for name, line in s["lines"].items():
        todo[f"line:{name}:{line['n']}"] = {"kind": "line", "p": name}
    for what, n in s["more"].items():
        todo[f"more:{what}:{n}"] = {"kind": "more", "what": what}
    push = s["push"]
    if push and not s["lines"] and now - push["since"] >= SETTLE:  # a line he sent first comes first, and so does what he is still doing
        todo[f"{'trial' if 'trial' in push else 'stronger'}:{push['n']}"] = {"kind": "score", "trial": True} if "trial" in push else {"kind": "stronger"}
    return todo


def _from_text(s: dict, kind: str) -> bool:
    """An idea of his own names a subject, and only the text decides what is said about it. Hooks written beside it are hooks for another
    post, and so are questions when he gave no more than a few words."""
    return bool(s.get("notes")) and (kind == "openings" or len(f"{s['story']['hook']} {s['story']['story']}".split()) < 15)


def told(s: dict) -> list[str]:
    """What he said to Claude himself about this post. A fact in it needs no other source."""
    story = s["story"]
    return [t for t in ("\n".join((story["hook"], story["story"])).strip() if s.get("notes") else "", story["note"],
                        f"{story['needs']} {story['answer']}".strip() if story["answer"] else "", *s["told"], *s.get("corrected", [])) if t]


def _counted(said: str) -> dict[tuple[str, str], str]:
    """Every figure of a text with the thing it counts, also when it is written as a word: {("12", "month"): "12 months"}."""
    out: dict[tuple[str, str], str] = {}
    for m in re.finditer(rf"(?i)(?<![\w/.,])(\d+(?:[.,]\d+)*%?|{'|'.join(COUNT)})(?:[\s-]+([a-z]+))?(?!\w)", plain(said)):
        unit = (m[2] or "").lower()
        unit = "" if len(unit) < 3 or unit in ("and", "but", "for", "the", "that", "with", "from", "are", "was", "were", "has", "have", "who", "which", "when", "than") else unit
        out.setdefault((str(COUNT.get(m[1].lower(), "")) or re.sub(r"\D", "", m[1]), unit.removesuffix("s")), m[1] + (f" {m[2]}" if unit else ""))
    return out


def _typed(blocks: list[dict]) -> list[str]:
    """The lines that are his, letter for letter."""
    return [plain(b["text"]) for b in blocks if b["by"] == "you" and not b.get("from")]


def _still_his(s: dict, before: list[str]) -> None:
    """A line he typed and Claude has rewritten is still his word: a fact in it is not asked about again."""
    here = _typed(s["blocks"])
    s["told"] += [t for t in dict.fromkeys(before) if t not in here and t not in s["told"]]


def own_figures(s: dict, words: str) -> dict[str, str]:
    """The figures of these words that came from him: {"12": "12 months"}."""
    his = {k for t in (*told(s), *_typed([*s["blocks"], *(s["undo"][-1]["blocks"] if s["undo"] else [])])) for k in _counted(t)}
    return {value: said for (value, unit), said in _counted(words).items() if (value, unit) in his}


BACK = re.compile(r"(?i)\b(?:(?:go|bring|put|take|get)\b.{0,20}\bback|back to|(?:how|as|like|what) it (?:was|read|stood)|the (?:earlier|first|old|previous) (?:text|version|one)|restore)\b")


def _went(s: dict, old: str, wish: str = "") -> str:
    """A figure of his own that a rewrite lost. He hears it at once, and not from a reader."""
    if BACK.search(wish):  # he wants an earlier text: what was not in it goes, and he knows
        return ""
    here, asked = {v for v, _ in _counted(text(s))}, {v for v, _ in _counted(wish)}
    gone = [said for value, said in own_figures(s, old).items() if value not in here | asked and (len(value) > 1 or " " in said)]  # "3" alone tells him nothing
    names = " and ".join(f"\"{g}\"" for g in gone[:2])
    return f"{names} came from you and {'are' if len(gone) > 1 else 'is'} no longer in the text. Say so if you want {'them' if len(gone) > 1 else 'it'} back." if gone else ""


def _gone(s: dict) -> list[str]:
    """Sentences of the last versions that stand in the text no more, for the day he says "put it back"."""
    here, out = {state.words(x) for x in _sentences(text(s))}, []
    for u in reversed(s["undo"][-6:]):
        out += [x for b in u["blocks"] for x in _sentences(plain(b["text"])) if state.words(x) not in here and x not in out]
    return list(dict.fromkeys(out))[:12]


def rows(s: dict, only: list[str] | None = None) -> list[dict]:
    return [{"id": b["id"] + (" (his)" if b["by"] == "you" and only is None else ""), "text": b["text"]}
            for b in s["blocks"] if only is None or digest(b["text"]) in only]


def task(s: dict, spec: dict, card: str, sunday: bool) -> str:
    """The words of one question to Claude."""
    kind, reads = spec["kind"], ""
    if spec.get("beside"):  # the same questions, about the version that stands beside his text
        trial = s["second"].get("trial")
        reads = text(s) if s["second"]["best"] and kind == "stronger" else ""
        s = dict(s, push=s["second"], blocks=(trial if trial and kind == "facts" else s["second"]["best"] or s)["blocks"])
    if kind == "write":
        decided = his(s)
        s["wrote_mine"] = decided["mine"]
        return prompts.write(s["versions"][-1] if s["versions"] else "", decided, sunday, spec.get("week", ""), bool(s.get("notes")))
    if kind == "openings":
        s["offered"] = list(s["openings"])
        return prompts.openings(s["openings"], spec.get("week", ""), s["story"].get("wish", ""), text(s) if s.get("notes") and s["blocks"] else "")
    if kind == "questions":
        return prompts.questions(s["ask"], sunday, prompts.quiet(s["date"]), text(s) if s.get("notes") and s["blocks"] else "")
    if kind == "facts":
        part = rows(s, spec["digests"])
        return prompts.facts(part, told(s), [b["id"] for b in s["blocks"] if b["by"] == "you" and b.get("from") != "option" and digest(b["text"]) in spec["digests"]], text(s) if len(part) < len(s["blocks"]) else "")
    if kind == "score":
        blocks = s["push"]["trial"]["blocks"] if spec.get("trial") else s["blocks"]
        return prompts.score(rows(dict(s, blocks=blocks)), card, sunday, advice(s), spec.get("week", ""), [w for w in (s["story"].get("wish"), *s["wishes"]) if w], bool(s.get("notes")),
                             None if spec.get("trial") or spec.get("beside") else _since(s))
    says = kind == "fit" and "answer" in s["fit"] or kind == "stronger" and bool(s["push"].get("wish")) or kind == "line" and s["lines"][spec["p"]]["how"] == "tell"  # he typed something just now
    marked = "\n\n".join(b["text"] for b in s["blocks"])
    before = "\n\n".join(x for x in (
        f"When you wrote this post from his notes you told him: {json.dumps(s['kept_out'], ensure_ascii=False)} What you left out for that reason stays out, unless he asks for it now." if s.get("kept_out") else "", spec.get("stands", ""), prompts.held(s["wishes"], s["most"], s["out"], says), prompts.between(s["talk"], _gone(s)) if says else "") if x)
    if kind == "more":
        have = s["openings"] if spec["what"] == "open" else s["closings"]
        return prompts.more(spec["what"], [plain(t) for t in have], marked, prompts.held(s["wishes"], 0, s["out"]), _calm(s))
    if kind == "fit":
        now_in = {"open": s["blocks"][0]["text"], "mine": next((b["text"] for b in s["blocks"] if b["id"] == "mine"), "")}
        news = {k: v or now_in[k] for k, v in s["fit"].items() if k != "answer"}
        return prompts.answer(marked, s["ask"], s["fit"]["answer"], news, before) if "answer" in s["fit"] else prompts.fit(marked, news, before, list(own_figures(s, marked).values()))
    if kind == "stronger":
        wish = bool(s["push"].get("wish"))
        own = "" if s["own"] else "\n\n".join(b["text"] for b in s["blocks"] if b["by"] == "you" and b["id"] != "open")
        keep = {} if wish or s["own"] else {"open": s["blocks"][0]["text"]} | ({"close": s["blocks"][-1]["text"]} if spec.get("beside") and _ends(s) else {})
        mine = [] if spec.get("beside") else [b["text"] for b in s["blocks"] if b["id"] in _meanwhile(s)]
        others = _others(s) if wish else []
        if wish:
            s["push"]["others"] = others
        return prompts.stronger(marked, s["push"]["why"], keep, wish, sunday, before, s["log"], spec.get("week", ""), marked_open(s) if wish else [], s["comment"] if wish else "", [plain(t) for t in others], reads) + (
            "\n\nHe changed these lines himself after he asked. They stay letter for letter, the rest agrees with them, and nothing beside them says the opposite. No FIX line is about them:\n" + "\n\n".join(mine) if mine else "") + (
            "\n\nThe author wrote this text himself and asks you to improve it. Change as little as you can and keep his voice." if s["own"] else
            f"\n\nThese paragraphs are the author's own words. Leave them exactly as they are, in place{', unless his wish is about them' if wish else ''}:\n" + own if own else "")
    line = s["lines"][spec["p"]]
    line["had"] = list(s["wishes"])
    if line.get("mine"):
        before = f"{before}\nThese words of the paragraph stand in the other post too, so they go: " + "; ".join(json.dumps(x, ensure_ascii=False) for x in line["mine"]) + (". Your last try still had them. Say the point from another side." if line.get("again") else ".")
    return prompts.line(marked, _block(s, spec["p"])["text"], line["how"], line["words"], before.strip())


def _since(s: dict) -> tuple[dict, list[str], list[str]] | None:
    """The marks of the last text that had some, the lines that went out since and the ones that came in. Nothing when most of the text is new: then it is read from zero."""
    was, now = s["before"] or {}, [plain(b["text"]) for b in s["blocks"]]
    if not was.get("marks"):
        return None
    out, came = [t for t in was["lines"] if t not in now], [t for t in now if t not in was["lines"]]
    return (was["marks"], out, came) if (out or came) and len(came) <= len(now) / 2 and len(out) <= len(was["lines"]) / 2 else None


def _tiny(old: str, new: str, most: int) -> bool:
    """Only spelling, a comma or a word or two: no number, no "not", nothing a critic would mark in another way."""
    a, b = old.split(), new.split()
    out, came = [], []
    for how, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if how != "equal":
            out += a[i:j]
            came += b[k:m]
    return max(len(out), len(came)) <= most and not re.search(r"(?i)\d|\b(?:not|no|never|none|without|only|nobody|nothing)\b|n['’]t\b", " ".join(out + came))


# ---------- Claude's answers ----------

def advice(s: dict) -> list[str]:
    """What the critic said about the last versions, so that he does not ask for a thing today and for its opposite tomorrow."""
    past = [x for x in s["scores"].values() if x][-3:]
    return list(dict.fromkeys(t for x in past for t in (x["holds"], (x["weak"] or {}).get("why", "")) if t))


# Claude speaking to him instead of writing: it belongs beside the post, and once it stood in it
ASIDE = re.compile(r"(?i)\(\s*(?:not added|left out|note\b)|\bnot added:|\bmy sources (?:hold|have|do)|\byour rules (?:bar|do not|don['’]t|keep)|\bif you meant\b|\btell me in a few words\b|"
                   r"\b(?:you asked|as you asked|as requested)\b|\bI (?:could not|couldn['’]t|cannot|can['’]t) (?:add|find|include|use) (?:this|that|a|any|your|the)\b|\blet me know if\b|\bNOTE:|\bPICTURE:|\bANSWER:|\bCOMMENT:|\bOVER:|\bDROP:|\bRULE:")


HIDDEN = re.compile(r"(?i)\b(?:no|an?|the|its|their|without) address(?:es)?\b|\b(?:nothing|not|is|are|was|were|left|stays?) (?:un)?marked\b|\bbraces?\b|\bJSON\b")  # how Claude marks a fact, which he never sees


def _aside(raw: str) -> tuple[str, str]:
    """(what Claude says to him, the rest of the answer)"""
    said = [" ".join(unlabelled(tidy(m)).split()) for m in re.findall(r"(?m)^\W*NOTE:[ \t]*(.+)$", raw)]
    said = [" ".join(p for p in re.split(r"(?<=[.!?])\s+", x) if not HIDDEN.search(p)) for x in said]
    return " ".join(x if x[-1:] in "?!" else x.rstrip(".") + "." for x in said if len(x.strip(" .-")) > 5)[:260], re.sub(r"(?m)^\W*NOTE:.*$\n?", "", raw)


def _reply(raw: str) -> tuple[str, str]:
    """An answer that is no text for the post: ("answer", what he reads) for a question of his, ("picture", what it shows) for a wish about it."""
    head = raw.partition("===")[0]
    if m := re.search(r"(?m)^\W*PICTURE:[ \t]*(.+)$", head):
        return "picture", " ".join(m[1].split())
    if m := re.search(r"(?ms)^\W*ANSWER:[ \t]*(.+?)(?:\n\s*\n|\Z)", head):
        return "answer", " ".join(unlabelled(tidy(m[1])).split())[:600]
    return "", ""


def _heads(raw: str) -> tuple[list[int], str, str]:
    """(the numbers of the older wishes that his words take back, a new first comment, the rest of the answer)"""
    over = [int(n) for m in re.findall(r"(?m)^[^\w\n]*OVER:(.*)$", raw) for n in re.findall(r"\d+", m)]
    block = r"(?ms)^[^\w\n]*COMMENT:[ \t]*(.+?)(?=\n\s*\n|\n[ \t]*===|\n[^\w\n]*(?:NOTE|FIX|OVER|ANSWER|PICTURE):|\Z)"
    comment = m[1].strip() if (m := re.search(block, raw)) else ""
    return over, comment, re.sub(r"(?m)^[^\w\n]*OVER:.*$\n?", "", re.sub(block, "", raw))


FOR_ALL = re.compile(r"(?i)\b(?:always|never|ever|every|each|all|any(?:where|thing|more)?|from now on|in (?:the )?future|again|in general|generally|as a rule|posts|(?:stop|quit) \w+ing|do(?:n['’]?t| not) (?:use|say|write|call|want)|hate|"
                     r"immer|nie|niemals|jede[mnrs]?|toujours|jamais|chaque|tous|toutes)\b")


def _asides(s: dict, raw: str) -> tuple[list[str], str, str]:
    """(the other hooks and endings that go against his wish, a rule he gave for all his posts, the rest of the answer)"""
    others = (s["push"] or {}).get("others") or []
    drop = [others[n - 1] for m in re.findall(r"(?m)^[^\w\n]*DROP:(.*)$", raw) for x in re.findall(r"\d+", m) if 0 < (n := int(x)) <= len(others)]
    rule = m[1] if (m := re.search(r"(?m)^[^\w\n]*RULE:[ \t]*(.+)$", raw)) and FOR_ALL.search((s["push"] or {}).get("why") or "") else ""  # "that was 2005" puts one fact right and is no rule
    return drop, " ".join(unlabelled(tidy(rule)).split())[:300], re.sub(r"(?m)^[^\w\n]*(?:DROP|RULE):.*$\n?", "", raw)


def _others(s: dict) -> list[str]:
    """The hooks and closing questions he can still choose, beside the ones in the text."""
    here = {state.words(plain(b["text"])) for b in s["blocks"]}
    return [t for t in (*s["openings"], *s["closings"]) if state.words(plain(t)) not in here]


def _ask(s: dict) -> str:
    """The question to him, unless the post is about something else by now."""
    return "" if s["moved"] else s["ask"]


def _shelf(s: dict, t: str) -> tuple[str, str]:
    """Where a line that was put away belongs: a quiet ending carries no question mark."""
    return ("closings" if t.rstrip().endswith("?") or t in s["quiet"] else "openings"), t


LISTS = ("openings", "closings", "best", "best_why")


def _exchange(s: dict, before: int) -> None:
    """Every subject this post had keeps its own openings and endings. The post is about another one now than `before`."""
    if s["moved"] == before:
        return
    s["aside"][str(before)] = {k: s[k] for k in LISTS}
    s.update(copy.deepcopy(s["aside"].get(str(s["moved"])) or {"openings": [], "closings": [], "best": -1, "best_why": ""}))
    s["got"] = [k for k in s["got"] if k.rstrip("+") not in s["more"]]  # those are still being written, for the other subject
    s["more"], s["new"] = {}, {}
    for b in s["blocks"]:
        if b["id"] in ("open", "close"):
            name = "openings" if b["id"] == "open" else "closings"
            if _at(s[name], b["text"]) < 0:
                s[name] = [b["text"], *s[name]]
            s["choice"][b["id"]] = _at(s[name], b["text"])


NOTHING = "Claude found nothing to change for this. Say it in other words, or name the line."


def _moved_on(s: dict, old: str) -> bool:
    """He wanted another subject, so hardly a word of the old text is left. The question to him, the other openings and endings and the
    first comment were made for that one: they go with it, new ones are written for this text, and Undo brings them back."""
    was, now = pages.terms(old), pages.terms(plain(text(s)))
    if _tongue(old) != _tongue(plain(text(s))) or len(was & now) >= .4 * min(len(was), len(now)) or any(
            _near(b["text"], p) >= .5 for b in s["blocks"] for p in paragraphs(old) if len(pages.terms(p)) > 3):
        return False
    here = [b["text"] for b in s["blocks"]]
    for name in ("openings", "closings"):  # the hook of this text came last, and it is none for the old subject
        s[name] = [t for t in s[name] if _at(here, t) < 0 or _at(paragraphs(old), t) >= 0]
    before, s["moved"] = s["moved"], max([s["moved"], *map(int, s["aside"])]) + 1
    _exchange(s, before)
    s["got"] = [*(k for k in s["got"] if k not in ("open+", "close+", "openings", "questions")), "openings", "questions"]  # what is still on its way is about the old one
    if not s["comment_his"]:
        s["comment"] = s["comment_first"] = ""
    return True


def _hide(s: dict, gone: list[str]) -> None:
    """They go against what he asked for, so nobody offers them again. Undo of that wish brings them back."""
    s["quiet"] = list(dict.fromkeys([*s["quiet"], *(t for t in gone if t in s["closings"] and not t.rstrip().endswith("?"))]))
    s["hidden"] = list(dict.fromkeys([*s["hidden"], *gone]))
    _shelve(s)


def _unwanted(s: dict, wish: str, old: str) -> list[str]:
    """The hooks and endings with a word he had taken out: it stands in his wish, stood in the text and is gone from it."""
    said = lambda t: {w for w in re.findall(r"[^\W_]+", t.lower()) if len(w) > 3}
    out = said(wish) & said(old) - said(text(s))
    return [t for t in _others(s) if out & said(plain(t))]


def _made_true(s: dict) -> None:
    """His last change took out or corrected something that was not right."""
    if s["before"]:
        s["before"]["true"] = True


def _shelve(s: dict, back: list[tuple[str, str]] | None = None) -> None:
    """The lists he chooses from, without what is hidden now. `back`: what was hidden a moment ago and is not any more."""
    here = [b["text"] for b in s["blocks"] if b["id"] in ("open", "close")]
    liked = s["openings"][s["best"]] if 0 <= s["best"] < len(s["openings"]) else ""
    for name, what in (("openings", "open"), ("closings", "close")):
        old = s[name]
        chosen = old[c] if isinstance(c := s["choice"][what], int) and 0 <= c < len(old) else ""
        s[name] = [t for t in old if t in here or t not in s["hidden"]]
        s[name] = _add(s[name], [t for k, t in back or [] if k == name and t not in s["hidden"]])[:MOST]
        s["choice"][what] = _at(s[name], chosen) if chosen and _at(s[name], chosen) >= 0 else 0 if chosen else c
    s["best"] = _at(s["openings"], liked) if liked else -1


def _set_comment(s: dict, said: str) -> None:
    """The first comment he asked Claude for. Links he put there himself stay, and `credit` adds the ones of the sources."""
    said = tidy(said)
    if s["comment_his"]:
        links = [x for x in s["comment"].splitlines() if (urls := re.findall(r"https?://[^\s)>\]\"]+", x)) and not all(u in said for u in urls)]
        s["comment"] = "\n".join([said, *links])[:1250]
    else:
        s["comment"] = s["comment_first"] = "\n".join(x for x in said.splitlines() if not re.match(r"(?i)\W*sources?:", x) and "://" not in x).strip()[:1250]


def _heard(s: dict, key: str) -> str:
    """His own words that an answer is for."""
    kind, _, rest = key.partition(":")
    if kind == "line":
        line = s["lines"].get(rest.partition(":")[0]) or {}
        return f"{line['words']} (about the line: {plain(_block(s, rest.partition(':')[0])['text'])[:90]})" if line.get("how") == "tell" else ""
    return str(s["fit"].get("answer") or "") if kind == "fit" else s["push"]["why"] if kind == "stronger" and (s["push"] or {}).get("wish") else ""


def _talked(s: dict, he: str, claude: str) -> None:
    """The last things he and Claude said, so that "yes, put it back" means what Claude has just offered."""
    s["talk"] = [*s["talk"], [he[:400], claude[:500]]][-6:]


def _picture(s: dict, wish: str) -> None:
    """He asked for a picture in words: it is made at once, in the kind he named or the one he has."""
    m = re.match(r"(?i)\W*(?:(?:an?|the)\s+)?(image|picture|photo|visual|carousel|infographic)s?\b\s*[:,.]?\s*", wish)
    named = m or re.search(r"(?i)\b(image|carousel|infographic)s?\b", wish)
    s["draw"] = {"format": {"carousel": "carousel", "infographic": "infographic", "image": "post"}.get(named[1].lower(), "") if named else "", "text": (wish[m.end():] if m and m[1].lower() != "photo" else wish).strip()[:500]}


def _clean(new: str, old: str) -> None:
    found = ASIDE.search(plain(new))
    if found and found[0].lower() not in plain(old).lower():
        raise ValueError("The answer speaks to him instead of the reader.")


def _brief(s: dict, parts: list[str]) -> None:
    """A rewrite he did not ask for is no way around his wish for a shorter text."""
    if s["most"] and len(plain("\n\n".join(parts)).split()) > s["most"] * 1.04:
        raise ValueError("The text is longer than he asked for.")


def _wished(s: dict, words: str, old: str, over: list[str] | None = None) -> None:
    """His wish is done. It holds for every rewrite after it, and so does the length when he made the text shorter.
    `over`: older wishes it takes back."""
    s["wishes"] = [*(w for w in s["wishes"] if w != words and w not in (over or [])), words][-8:]
    _took_out(s, old)
    now, before = len(text(s).split()), len(old.split())
    s["most"] = round(now * 1.08) if now < .92 * before else max(s["most"], round(now * 1.08)) if s["most"] else 0


GLUED = re.compile(r"(?<![\w.])([a-zà-ÿ’']{2,}[.!?])((?:[A-ZÀ-Ý][a-zà-ÿ]+|I|A)(?=[\s,’']))")  # "wonderful.On a report": no space after the end of a sentence
ENDED = re.compile(r"(?<=[.!?])\s+|\n+|(?<=[a-zà-ÿ][.!?])(?=(?:[A-ZÀ-Ý][a-zà-ÿ]+|I|A)[\s,’'])")


def _sentences(said: str) -> list[str]:
    return [x.strip() for x in ENDED.split(said) if len(x.split()) > 3]


def _took_out(s: dict, old: str) -> None:
    """He had something taken out. No rewrite after this brings it back, and what stood on it goes with it: a hook he can
    choose and the first comment do not go on with a number that he no longer wants in the post."""
    stands = [*_sentences(text(s)), *(plain(b["text"]) for b in s["blocks"])]
    gone = [x[:180] for x in _sentences(old) if all(_alike(x, y) < .4 for y in stands)]
    s["out"] = [*(x for x in s["out"] if x not in gone), *gone][-10:]
    figures_of = lambda t: {n for m in numbers(t) if len(n := re.sub(r"\D", "", m[0])) > 1}
    lost = figures_of(old) - figures_of(text(s))
    if not lost:
        return
    here = next((b["text"] for b in s["blocks"] if b["id"] == "open"), "")
    liked = s["openings"][s["best"]] if 0 <= s["best"] < len(s["openings"]) else ""
    s["openings"] = [t for t in s["openings"] if t == here or not lost & figures_of(plain(t))]
    s["best"] = _at(s["openings"], liked) if liked else -1
    s["choice"]["open"] = _at(s["openings"], here) if here else s["choice"]["open"]
    if not s["comment_his"]:
        s["comment_first"] = " ".join(x for x in re.split(r"(?<=[.!?])\s+", s["comment_first"]) if not lost & figures_of(x))


SECRET = re.compile(r"(?i)\bnot (?:yet )?(?:be )?(?:public|published|official|announced|out)\b|\b(?:confidential|under nda|keep (?:it|this|that) (?:private|secret|to (?:us|ourselves|myself)))\b|\b(?:nobody|no one) (?:may|should|must) know\b|\bnicht öffentlich\b|\bvertraulich\b|\bconfidentiel")


def _secret(s: dict, wish: str, old: str) -> None:
    """He says that something may not be public. It is out of this post, and the next one would bring it in again."""
    if s["rule"] or not SECRET.search(wish) or _asks(wish) and wish.rstrip().endswith("?"):
        return
    stands, has = _sentences(text(s)), {n[0] for n in numbers(text(s))}
    bare = lambda x: re.sub(r"[“”„\"]", "", x).strip().rstrip(".")
    lost = list(dict.fromkeys(_counts(x, n) for x in _sentences(old) for n in numbers(x) if n[0] not in has))
    if lost:  # the number is the secret, and the sentence may stand on without it
        about = next(x for x in _sentences(old) if any(n[0] not in has for n in numbers(x)))
        for n in numbers(about):
            about = about.replace(n[0], "…", 1) if n[0] not in has else about
        s["rule"] = f"Not public yet, so these stay out of every post: {', '.join(lost[:4])}. They stood in: “{_short(bare(about), 130)}”"
    elif gone := [x for x in _sentences(old) if all(_alike(x, y) < .75 for y in stands)]:
        s["rule"] = "Not public yet, so it goes into no post: “" + _short("; ".join(map(bare, gone)), 200) + "”"


def _counts(said: str, number: re.Match) -> str:
    """A number with the word it counts: "250 days"."""
    after = re.match(r"\s?(?:%|[A-Za-zÀ-ÿ]{3,})", said[number.end():])
    return " ".join((number[0] + (after[0] if after else "")).split())


TOOK = "The text is changed for this. Undo brings the old one back."


def _asks(words: str) -> bool:
    """It begins like a question or ends like one. "Can you make it shorter?" does too, so this alone decides nothing."""
    if re.match(r"(?i)\W*(?:but |and |so )?(?:who(?: the \w+)? cares|so what|what (?:an? |the )\w+)\W*$", words):  # that is what he thinks of it
        return False
    return bool(re.match(r"(?i)\W*(?:but |and |so |wait,? )?(?:who|what|why|where|when|which|how|is|are|was|were|does|do|did)\b", words)) or words.rstrip().endswith("?")


def _noted(s: dict, what: str) -> None:
    """What was changed so far, for the day he asks."""
    s["log"] = [*s["log"], " ".join(what.split())[:400]][-8:]


def _sets_size(s: dict) -> bool:
    """His own notes or a wish of his decide how long this post is: two sentences are a whole post when he wants two."""
    return bool(s.get("notes") or s["own"] or s["wishes"] or s["most"] or (s["push"] or {}).get("wish"))


def _version(raw: str, old: str = "", brief: bool = False) -> tuple[list[str], list[str]]:
    head, cut, body = raw.partition("===")
    if not cut:
        head, body = "", raw
    _clean(body, old)
    fixes = [unlabelled(tidy(m)).rstrip(".") for m in re.findall(r"(?m)^\W*FIX:\s*(.+)$", head)]
    body = re.sub(r"</?version>", "", re.sub(r"(?m)^\W*(?:FIX|LINE):.*$", "", body))
    parts = [tidy(p) for p in paragraphs(re.sub(r"(?m)^\s*(\[\[HIS LINE\]\])\s*$", r"\n\1\n", body.replace("===", "")))]
    paras, size = (1, 20) if brief else (3, 200)
    if len(parts) < paras or not size < len(plain("\n\n".join(parts))) <= state.TEXT_MAX or state.unanswered(plain(body)):
        raise ValueError("The text is not a complete post.")
    if not re.search(r"\n[a-zà-ÿ]", old):  # a text he broke like that himself stays as he broke it
        parts[0] = lead(parts[0])
    return parts, fixes[:3]


def _texts(values: object, size: int) -> list[str]:
    kept = [lead(tidy(v)) for v in values if isinstance(v, str)] if isinstance(values, list) else []
    return [v for v in kept if 3 < len(plain(v)) <= size and not state.unanswered(v)]


def _add(have: list[str], more: list[str]) -> list[str]:
    seen = {state.words(plain(t)) for t in have}
    return have + [t for t in more if state.words(plain(t)) not in seen and not seen.add(state.words(plain(t)))]  # type: ignore[func-returns-value]


def apply(s: dict, key: str, raw: str, docs: dict, now: float) -> None:
    """One answer from Claude. Raises ValueError when it cannot be used, and then nothing has changed."""
    heard, his = _heard(s, key), _typed(s["blocks"])
    _taken(s, key, raw, docs, now)
    if heard:
        _talked(s, heard, s["said"] or "It is done.")
    settle(s, now)
    _still_his(s, his)


def _taken(s: dict, key: str, raw: str, docs: dict, now: float) -> None:
    kind, _, rest = key.partition(":")
    if kind == "write":
        note, raw = _aside(raw)
        parts, fixes = _version(raw, "\n".join(told(s)), _sets_size(s))
        s["fixes"] = s["solved"] = fixes
        _arrive(s, parts, now)
        s["said"] = s["kept_out"] = note
    elif kind == "openings":
        data = prompts.read_json(raw)
        more = _texts(data.get("new"), 330)
        if not more:
            raise ValueError("No opening came back.")
        best, seen = data.get("best"), _add(s["offered"], more)  # the list may have a new first line since he asked
        s["openings"] = _add(s["openings"], more)[:HOOKS]
        s["best"] = _at(s["openings"], seen[best]) if isinstance(best, int) and 0 <= best < len(seen) else -1
        why = " ".join(tidy(str(data.get("why") or "")).split()).rstrip(".")
        s["best_why"] = why[:1].lower() + why[1:] if s["best"] >= 0 and len(why.split()) <= 11 else ""
        s["got"].append(kind)
    elif kind == "questions":
        data = prompts.read_json(raw)
        s["closings"] = _add(s["closings"], [t for t in _texts(data.get("closings"), 260) if t.endswith("?") or _calm(s)])[:4]
        options: list[Any] = data["options"] if isinstance(data.get("options"), list) else []
        s["options"] = [{"label": tidy(o["label"]), "line": tidy(o["line"])} for o in options
                        if isinstance(o, dict) and all(isinstance(o.get(k), str) and o[k].strip() for k in ("label", "line"))][:3]
        s["ask"] = s["ask"] or tidy(str(data.get("ask") or ""))[:220]
        if not s["closings"] and not s["options"]:
            raise ValueError("No question came back.")
        s["got"].append(kind)
    elif kind == "facts":
        checks, slips = _checked(s["blocks"], s["groups"].get(rest, []), raw, docs, s["date"])
        _found_before(s, checks, docs, s["blocks"])
        _differs_still(s, checks, s["blocks"])
        _of_that_day(s, checks, s["blocks"])
        s["checks"].update(checks)
        s["slips"].update(slips)
    elif kind == "score":
        s["scores"][rest] = _score(prompts.read_json(raw), s, docs)
        _fell(s)
    elif kind == "line":
        name = rest.partition(":")[0]
        block, how = _block(s, name), s["lines"][name]["how"]
        over, _, raw = _heads(raw) if how == "tell" else ([], "", raw)
        had = s["lines"][name].get("had", [])
        what, reply = _reply(raw) if how == "tell" else ("", "")
        if what == "answer":
            words = s["lines"].pop(name)["words"]
            s["told"] = [t for t in s["told"] if t != words]
            s["said"], s["said_at"] = reply, [name, reply]
            return
        rest_wish = " ".join(unlabelled(tidy(m[1])).split())[:600] if how == "tell" and (m := re.search(r"(?m)^[^\w\n]*REST:[ \t]*(.+)$", raw)) else ""
        note, raw = _aside(re.sub(r"(?m)^[^\w\n]*REST:.*$\n?", "", raw) if rest_wish else raw)
        raw = raw.rpartition("===")[2]
        answer = tidy(re.sub(r"(?i)\A(?:here(?: is|'s|’s)|sure|okay)\b[^\n]*:\s*\n+", "", re.sub(r"^```\w*|```$", "", raw.strip())))
        _clean(answer, block["text"])
        about = " ".join((plain(block["text"]), s["lines"][name]["words"], text(s))) if how in ("tell", "unclaim", "correct", "echo") else plain(block["text"])
        if answer.rstrip(".") != "CUT" and (not _speaks_of(answer, about) or how in ("unclaim", "correct") and REFUSES.match(plain(answer))):
            raise ValueError("The answer is not this line.")
        left = _still_shared(s, s["lines"][name], answer) if how == "echo" and answer.rstrip(".") != "CUT" else []
        if left and not s["lines"][name].get("again"):  # the words both posts have are still in it: once more, and this time they are named
            s["count"] += 1
            s["lines"][name].update(n=s["count"], again=True, mine=left)
            return
        line, before = s["lines"].pop(name), text(s)
        own = _sentences(plain(block["text"])) if how == "sharper" and block["by"] == "you" and not block.get("from") else []
        if answer.rstrip(".") == "CUT":
            _drop(s, block)
            _took_out(s, before)
        elif len(answer) < 1200 and plain(answer) != plain(block["text"]):
            keep(s)
            _noted(s, f"The line \"{plain(block['text'])[:120]}\" now reads \"{plain(answer)[:160]}\"" + (f", because he asked: {line['words']}" if how == "tell" else ", because no source has it" if how == "unclaim" else ""))
            block.update(was=plain(block["text"]), text=answer, by="claude", how=line["how"])
            block.pop("from", None)
            if how == "tell":
                _wished(s, f"{line['words']} (about the line that now reads: {plain(answer)[:90]})", before, _named(had, over))
                _hide(s, _unwanted(s, line["words"], before))
                _secret(s, line["words"], before)
                note = " ".join(x for x in (note or (TOOK if _asks(line["words"]) else ""), _went(s, before, line["words"])) if x)
            elif how == "unclaim":
                _made_true(s)
                _took_out(s, before)
                if not s["own"] and not s["auto"] and len(s["blocks"]) > 2:
                    s["fit"]["gone"] = line["words"]  # the line after it may have stood on what is gone
            elif how == "correct" and not s["own"] and not s["auto"] and len(s["blocks"]) > 2:
                _made_true(s)
                s["fit"]["line"] = answer  # what came after it may still stand on the old claim, or say the same now
        else:
            note = note or ("" if rest_wish else "Claude would leave this line as it is.")
        if left:  # he has pressed for this once, and the same question again would get the same answer
            s["kept"] += [f"echo|{line['on']}|{state.words(x)}" for x in left]
            note = f"\"{_short(left[0], 120)}\" is still close to your other post. Claude found no better way to say it, so it does not ask about it again."
        if own and (lost := [x for x in own if len(x.split()) > 3 and max((_near(x, y) for y in _sentences(plain(answer))), default=0) < .5]):
            note = f"This sentence of yours went out: \"{_short(lost[0], 140)}\" Undo brings it back."
        if rest_wish:  # he said something about the whole post in the box of one line: it is done too, and he need not say it twice
            s["later"] = [*s["later"], rest_wish][-4:]
            note = f"{note} Claude now does the rest of what you said, in the whole post.".strip()
        if note:
            s["said"] = note
            s["said_at"] = [name, note]
        s["changed"] = now - QUIET  # nobody is typing: the score need not wait for a pause
    elif kind == "more":
        found = _texts(prompts.read_json(raw).get("new"), 330)
        what = rest.partition(":")[0]
        if not found:
            raise ValueError("Nothing new came back.")
        name = "openings" if what == "open" else "closings"
        old = s[name]
        fresh = _add(old, found)[len(old):]
        if not fresh:
            raise ValueError("Nothing new came back.")
        stands = next((b["text"] for b in s["blocks"] if b["id"] == what), "")
        chosen = old[c] if isinstance(c := s["choice"][what], int) and 0 <= c < len(old) else ""
        lead = 1 if what == "open" and not s["blocks"] and s["choice"]["open"] is None else 0  # the first hook is the one the post is being written with
        s[name] = [*old[:lead], *fresh, *old[lead:]][:MOST]  # the new ones lead the list, and the one in the text never falls off its end
        for t in (stands, chosen):
            if t and _at(s[name], t) < 0 and _at(old, t) >= 0:
                s[name][-1 if s[name][-1] not in (stands, chosen) else -2] = old[_at(old, t)]
        if chosen:
            s["choice"][what] = _at(s[name], chosen)
        s["new"] = {what: list(range(lead, lead + len(fresh)))}
        s["more"].pop(what, None)
    elif kind == "fit":  # his change is one step back, and what follows from it belongs to that step
        over, _, raw = _heads(raw) if "answer" in s["fit"] else ([], "", raw)
        what, reply = _reply(raw) if "answer" in s["fit"] else ("", "")
        note, raw = _aside(raw)
        wants, answer, old = reply if what == "picture" else "", s["fit"].get("answer"), text(s)
        stay = {b["id"] for b in s["blocks"] if b["text"] == s["fit"].get("line")}
        if what:  # nothing for the text: it stays, letter for letter
            parts, fixes = [b["text"] for b in s["blocks"]], []
        else:
            parts, fixes = _version(raw, text(s) + "\n" + (answer or ""), _sets_size(s))
        before, stood = [state.words(plain(b["text"])) for b in s["blocks"]], copy.deepcopy(s["blocks"])
        if not what and answer is not None and note and len(re.findall(r"[^\W_]{2,}", answer)) < 3 and "[[HIS]]" not in raw and even("\n\n".join(plain(p) for p in parts)) == text(s):
            what, reply = "answer", note  # "?" is no answer: the question stays, and he reads what Claude makes of it
        without = copy.deepcopy({k: s[k] for k in SAVED})  # the post before his answer went in
        if set(s["fit"]) != {"open"}:  # more than the hook is new: the texts from before do not hold it
            s["fits"] = []
        if what == "answer":  # he asked back: his question is answered, and Claude's is still open
            last = s["undo"][-1] if s["undo"] else None
            if last and (last["choice"]["mine"] or {}) != s["choice"]["mine"] and [b["id"] for b in last["blocks"] if b["id"] != "mine"] == [b["id"] for b in s["blocks"]]:
                s.update(s["undo"].pop())
                s["steps"] -= 1
            s["choice"]["mine"] = s["choice"]["mine"] if isinstance(s["choice"]["mine"], dict) and s["choice"]["mine"]["label"] != answer else None
            s["done"] = [q for q in s["done"] if q != "mine" or s["choice"]["mine"]]
        elif answer is not None:
            parts, asked = _answered(s, parts, wants)
            fixes = _true(fixes, _whole(s, parts, asked, stay))
            _seat(s)
            if asked and [state.words(plain(b["text"])) for b in s["blocks"]] != before:
                _wished(s, answer, old, _named(s["wishes"], over))
        else:
            fixes = _true(fixes, _whole(s, parts, False, stay))
        fixes = _unmoved(fixes, stood, s["blocks"])
        _forget_fits(s)
        if answer is not None and not s["undo"] and what != "answer":  # he typed it before there was a text: Undo gives him the text without it, and asks again
            s["undo"] = [without | {"fit": {}, "done": [q for q in without["done"] if q != "mine"], "choice": without["choice"] | {"mine": None}}]
        s["wrote_for"], s["wrote_mine"], s["fit"], s["changed"] = s["blocks"][0]["text"], _his_line(s), {}, now - QUIET
        _list(s)
        _remember(s)
        changed = [state.words(plain(b["text"])) for b in s["blocks"]] != before
        if changed:
            _noted(s, (f"He answered \"{s['ask']}\" with: {answer}. " if answer is not None else "The rest was made to fit his change. ") + " ".join(f + "." for f in fixes))
        if what == "answer":
            s["said"] = reply
        elif wants:
            s["said"] = "That is a wish for the picture, so it did not go into the text."
        elif answer is not None:
            s["said"] = " ".join(x for x in (note, "".join(f"{f}. " for f in fixes[:2]).strip() if changed else "" if note else "Nothing in the post had to change.") if x)
        elif changed:
            s["said"] = "The rest of the text fits your change now." + "".join(f" {f}." for f in fixes[:2])
        if changed and not what and not wants and (lost := _went(s, old, answer or "")):
            s["said"] = f"{s['said']} {lost}".strip()
        if s["lost"] and what != "answer":
            s["said"] = f"{s['said']} {_lost(s)}".strip()
        if changed and not what and not wants:
            s["news"] = s["said"]
    elif kind == "stronger":
        over, comment, raw = _heads(raw) if s["push"].get("wish") else ([], "", raw)
        comment = _his_comment(s, comment) if comment else ""
        drop, rule, raw = _asides(s, raw) if s["push"].get("wish") else ([], "", raw)
        what, reply = _reply(raw) if s["push"].get("wish") else ("", "")
        if what and not comment:  # a question, or a wish for the picture: not a word of the text changes
            wish, s["push"], s["raw"], s["dropped"], s["rule"] = s["push"]["why"], None, None, False, rule
            s["told"] = [t for t in s["told"] if t != wish]
            s["said"] = reply if what == "answer" else "The text stays as it is."
            if what == "picture":
                _picture(s, reply)
            return
        note, raw = _aside(raw)
        if comment and "===" not in raw:  # only the first comment changes
            return _commented(s, comment, note)
        s["rule"] = rule
        parts, fixes = _version(raw, text(s) + "\n" + (s["push"]["why"] if s["push"].get("wish") else ""), _sets_size(s))
        if not s["push"].get("wish"):
            _brief(s, parts)
        asked = s["own"] or s["push"].get("wish")  # he asked for exactly this, so nothing is held back; Undo brings it back
        other = copy.deepcopy(s)
        held = _meanwhile(s)
        his_now = [b for b in _whole(other, parts, asked, held) if b["id"] in held]
        fixes = _true(fixes, his_now)
        if his_now:  # Claude wrote that line again all the same, and what it says about it would not be true
            about = pages.terms(" ".join(plain(b["text"]) for b in his_now))
            note, fixes = f"You changed \"{_short(plain(his_now[0]['text']), 70)}\" yourself in the meantime, so it stays as you wrote it.", [f for f in fixes if len(pages.terms(f) & about) < 2]
        same = even("\n\n".join(plain(b["text"]) for b in other["blocks"])) == text(s)
        if comment and same:
            _commented(s, comment, note)
        elif s["push"].get("wish") and same:  # nothing of it could be done
            s["push"] = s["raw"] = None
            s["said"] = note or NOTHING
            s["news"] = ""
        elif not s["push"].get("wish") and not s["own"] and (taken := borrowed(s, other["blocks"])):
            raise ValueError(f"It tells something that belongs to another day of his: \"{taken[:200]}\". Nothing of that comes in.")
        elif s["push"].get("wish") or not now_score(s):
            wish, old, again = s["push"]["why"] if s["push"].get("wish") else "", text(s), s["dropped"] and s["begun"] < SECONDS
            _changed(s, other, fixes, now, wish)
            if wish:
                _wished(s, wish, old, _named(s["wishes"], over))
                if not _moved_on(s, old):
                    _hide(s, [*drop, *_unwanted(s, wish, old)])
                _secret(s, wish, old)
                note = note or (TOOK if _asks(wish) else "")
            if comment:
                _set_comment(s, comment)
                s["said"] = f"{s['said']} The first comment is changed too.".strip()
            if again:
                s["weighed"], s["promised"] = False, True
            s["said"] = " ".join(x for x in (note, s["said"], "The better version was for the text before this. Claude tries again for the new one." if again else "") if x)
            s["news"] = s["said"]
        else:  # nobody sees it before the critic says that it is better
            s["push"]["trial"] = {"blocks": other["blocks"], "mine_after": other["mine_after"], "fixes": fixes}
    elif kind == "trial":
        trial, old = s["push"]["trial"], now_score(s)
        other = dict(s, blocks=trial["blocks"], mine_after=trial["mine_after"])
        new = _score(prompts.read_json(raw), other, docs)
        if old and _worth(new) <= _worth(old):
            s["push"] = s["raw"] = None
            s["said"] = "Claude tried another version and dropped it: it " + (f"scored {new['total']:g}, and yours has {old['total']:g}." if new["total"] < old["total"] else "was not better than yours.") + " Your text stays as it is."
        else:
            _changed(s, other, trial["fixes"], now)
            s["scores"][digest(text(s))] = new
            if old and new["total"] > old["total"]:
                s["said"] += f" The score went from {old['total']:g} to {new['total']:g}."
            if s["auto"]:
                _took(s, BETTER)
    elif kind == "second":
        best = s["second"]["best"] or s
        parts, fixes = _version(_aside(raw)[1], text(dict(s, blocks=best["blocks"])), _sets_size(s))
        _brief(s, parts)
        other = copy.deepcopy(dict(s, blocks=best["blocks"], mine_after=best["mine_after"]))
        fixes = _unmoved(_true(fixes, _whole(other, parts, False)), s["blocks"], other["blocks"])
        if taken := borrowed(s, other["blocks"]):  # nobody has to read or check that one
            return _elsewhere(s, taken, now)
        known = s["checks"] | (s["second"]["best"] or {}).get("checks", {})
        news = [d for b in other["blocks"] if (d := digest(b["text"])) not in known]
        s["second"]["trial"] = {"blocks": other["blocks"], "mine_after": other["mine_after"], "fixes": fixes, "score": None, "news": news, "known": known, "checks": None if news else known, "mended": False}
    elif kind == "proof":
        trial = s["second"]["trial"]
        trial["score"] = _score(prompts.read_json(raw), dict(s, blocks=trial["blocks"]), docs)
        _weigh(s, now)
    elif kind == "source":
        trial = s["second"]["trial"]
        fresh = _checked(trial["blocks"], trial["news"], raw, docs, s["date"])[0]
        _found_before(s, fresh, docs, trial["blocks"])
        _differs_still(s, fresh, trial["blocks"])
        trial["checks"] = trial["known"] | fresh
        _weigh(s, now)
    else:
        raise ValueError("Nobody asked for this.")


def _named(wishes: list[str], over: list[int]) -> list[str]:
    """The wishes Claude named by their numbers in its list."""
    return [wishes[n - 1] for n in over if 0 < n <= len(wishes)]


def _commented(s: dict, comment: str, note: str) -> None:
    """Only the first comment changes, and that is one step for Undo."""
    had = bool(s["comment"].strip())
    keep(s)
    _set_comment(s, comment)
    s["push"], s["raw"], s["dropped"] = None, None, False
    s["said"] = " ".join(x for x in (note, f"The first comment is {'changed' if had else 'written'}. The text stays as it is.") if x)


ADVICE = re.compile(r"(?i)\bI(?:['’]d| would| also)? (?:suggest|recommend|advise|propose|plead)\b")


def proven(comment: str, docs: dict) -> str:
    """The first comment that comes with a story. Nobody checks it, so it holds what one paragraph of his sources says, and questions to the reader.
    The board writes the line with the sources itself."""
    have = [b["x"] for d in docs.values() for b in d["blocks"] if not b.get("shut")]
    known = [(x, pages.terms(plain(x))) for x in have]

    def holds(x: str) -> bool:
        said = pages.terms(plain(x))
        return not re.match(r"(?i)\W*sources?\W*:", x) and (x.rstrip().endswith("?") or not (STANCE.search(x) or ADVICE.search(x)) and any(
            len(said & t) >= .5 * len(said) and not figures.unbacked(x, b, "") for b, t in known))

    every = [x for x in re.split(r"(?<=[.!?])\s+", comment.strip()) if x]
    kept = [x for x in every if holds(x)]
    return " ".join(kept) if kept == every or len(" ".join(kept).split()) >= 8 else ""  # "The original post is in German." says nothing without the rest


def _his_comment(s: dict, comment: str) -> str:
    """A first comment without what he would do or thinks, when he never said it. Nobody checks a comment, so nothing of that comes in."""
    if STANCE.search(s["push"]["why"]) or ADVICE.search(s["push"]["why"]):
        return comment
    known = [x for t in (*told(s), text(s), s["comment"], s["story"]["story"], s["story"]["answer"]) for x in _sentences(plain(t))]
    says = lambda x: not (STANCE.search(x) or ADVICE.search(x)) or any(_alike(plain(x), y) >= .55 for y in known)
    kept = [" ".join(x for x in re.split(r"(?<=[.!?])\s+", row) if says(x)) for row in comment.split("\n")]
    if not any(x.strip() for x in kept):
        raise ValueError("The comment says only what he would do, and he never said that. Write what the post or a source says.")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _forget_fits(s: dict) -> None:
    """A step from before the rest was made to fit would set Claude to work again, so Undo passes over it."""
    pic = s.get("pic")
    at = len(s["undo"]) - (s["steps"] - pic["step"]) if pic else 0
    gone = [n for n, u in enumerate(s["undo"]) if u["fit"]]
    s["undo"] = [u for u in s["undo"] if not u["fit"]]
    s["steps"] -= len(gone)
    if pic:
        pic["step"] -= sum(1 for n in gone if n < at)


def _at_rest(s: dict) -> None:
    """What was still to be made to fit is over. Undo brings words back and never writes new ones."""
    for u in s["undo"]:
        u["fit"] = {k: v for k, v in u["fit"].items() if k == "answer" and k in s["fit"]}


def _fell(s: dict) -> None:
    """His last change cost the post something. He reads that beside what was changed, and one press brings the one before back."""
    was, score = s["before"], now_score(s)
    if not was or not score or s["auto"]:
        return
    if was["steps"] > s["steps"]:  # he has undone it since
        s["before"] = None
        return
    several = s["steps"] > was["steps"]
    s["before"] = None
    if round(was["total"] - score["total"], 1) < (FELL - .2 if was["passes"] and not score["passes"] else FELL):  # the same text gets marks that differ by less
        return
    old = s["said"]
    since = "your last changes. Undo takes them back one by one." if several else "this change. Undo brings the one before back."
    if was.get("true"):  # what went out had no source or said something else: nobody is asked to put it back
        since = "this change. That line was not right, so leave it as it is now."
    s["said"] = f"{old} It scores {score['total']:g} now, and {was['total']:g} before {since}".strip()
    if old and s.get("news") == old:
        s["news"] = s["said"]
    if old and s.get("said_at", ["", ""])[1] == old:
        s["said_at"] = [s["said_at"][0], s["said"]]


def _checked(blocks: list[dict], digests: list[str], raw: str, docs: dict, date: str) -> tuple[dict, dict]:
    """What the fact check found in each of these lines, and the typing slips in his own."""
    data = prompts.read_json(raw)
    claims, slips = data.get("claims"), data.get("slips")
    if not isinstance(claims, list):
        raise ValueError("No checks came back.")
    about = {digest(b["text"]): b for b in blocks if digest(b["text"]) in digests}
    of = lambda found, b: [c for c in found if isinstance(c, dict) and str(c.get("p")).split(" ")[0].strip("[]") == b["id"]] if isinstance(found, list) else []
    return ({d: check(b, of(claims, b), docs, date, [str(n) for x in of(data.get("sums"), b) if isinstance(x.get("numbers"), list) for n in x["numbers"]]) for d, b in about.items()},
            {d: _slips(b, slips if isinstance(slips, list) else []) for d, b in about.items()})


def _found_before(s: dict, checks: dict[str, list], docs: dict, blocks: list[dict]) -> None:
    """Words that had a source a moment ago have it still, whatever else changed in their line. Also when this check passes over them."""
    stands = lambda r: r["at"][:1] in docs and int(r["at"][1:]) < len(docs[r["at"][:1]]["blocks"]) and r["quote"] in docs[r["at"][:1]]["blocks"][int(r["at"][1:])]["x"]
    had = [r for rows_ in s["checks"].values() for r in rows_ or [] if r["verdict"] == "found" and r["at"] and stands(r)]
    for row in (r for rows_ in checks.values() for r in rows_ if r["verdict"] == "missing"):
        want = pages.terms(row["words"])
        old = next((r for r in had if (state.words(row["words"]) in state.words(r["words"]) or len(want) > 1 and want <= pages.terms(r["words"])) and not figures.unbacked(row["words"], r["words"])), None)
        if old:
            row.update(verdict="found", at=old["at"], hit=old["hit"], quote=old["quote"], why=old["why"])
    for b in blocks:
        rows_, line = checks.get(digest(b["text"])), plain(b["text"])
        if rows_ is None:
            continue
        for r in sorted(had, key=lambda r: -len(r["words"])):
            where = span(line, r["words"])
            if where and not any(where[0] < o["to"] and o["from"] < where[1] for o in rows_):
                rows_.append(copy.deepcopy(r) | {"from": where[0], "to": where[1], "words": line[where[0]:where[1]]})  # the line changed, so its words stand elsewhere now
        rows_.sort(key=lambda o: o["from"])


def _differs_still(s: dict, checks: dict[str, list], blocks: list[dict]) -> None:
    """Two of his sources give two numbers, and he was told. The next check may quote the other one, and still nobody has settled it: it stays open until he does."""
    figures_in = lambda said: {re.sub(r"\D", "", m[0]) for m in numbers(plain(said))}
    settled = [figures_in(k.partition("|")[2]) for k in s["kept"] if not k.startswith(LATER)]
    his = figures_in("\n".join([*told(s), *_typed(s["blocks"])]))
    had = [(r, odd) for rows_ in s["checks"].values() for r in rows_ or [] if r["verdict"] == "differs" and r["fix"] and r["at"]
           and (odd := figures_in(r["words"]) - figures_in(r["quote"])) and not odd <= his and not any(odd <= x for x in settled)]
    for b in blocks:
        for row in checks.get(digest(b["text"])) or []:
            old = next(((r, odd) for r, odd in had if row["verdict"] == "found" and odd <= figures_in(row["words"]) and _near(r["words"], row["words"]) >= .5), None)
            if not old:
                continue
            was, odd = old
            wrong = [m[0] for m in numbers(plain(b["text"])) if re.sub(r"\D", "", m[0]) in odd]
            right = [m[0] for m in numbers(plain(was["fix"])) if re.sub(r"\D", "", m[0]) in figures_in(was["quote"]) - figures_in(b["text"])]
            fix = re.sub(rf"(?<![\w.,]){re.escape(wrong[0])}(?![\w]|[.,]\d)", right[0], b["text"]) if len(wrong) == 1 == len(set(right)) else ""
            row.update({k: was[k] for k in ("at", "hit", "quote", "why")}, verdict="differs", fix=fix)


OF_A_DAY = re.compile(r"(?i)\b(?:today|tonight|tomorrow|yesterday|this (?:morning|afternoon|evening|week)|(?:next|last|on|this) (?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:mon|tues|wednes|thurs|fri|satur|sun)day(?: at)?,? \d{1,2}[:.]\d\d|"
                      r"at \d{1,2}[:.]\d\d|\d{1,2}[:.]\d\d (?:CET|CEST|GMT|UTC|EST|h\b)|register(?: here| now| today)?\b|sign up|save (?:your|a) (?:seat|spot)|last (?:seats|spots)|join (?:us|me))\b")


def _of_that_day(s: dict, checks: dict[str, list], blocks: list[dict]) -> None:
    """He uses a post of an earlier day again. "Today at 17:00, register" was true then, and nobody would see it before it is out."""
    if not s.get("reused"):
        return
    for b in blocks:
        rows_, line = checks.get(digest(b["text"])), plain(b["text"])
        if rows_ is None:
            continue
        for said in (x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", line) if OF_A_DAY.search(x)):
            where = span(line, said)
            if where and not any(where[0] < o["to"] and o["from"] < where[1] and o["verdict"] == "missing" for o in rows_):
                rows_[:] = [o for o in rows_ if not (where[0] < o["to"] and o["from"] < where[1])]
                rows_.append({"from": where[0], "to": where[1], "words": line[where[0]:where[1]], "verdict": "missing", "at": "", "hit": None, "quote": "", "why": OVER, "fix": ""})
        rows_.sort(key=lambda o: o["from"])


OVER = "This was about the day the post first went out."
LEANS = re.compile(r"(?i)(?:that|this|these|those|it|they|so|and|but|then|which|because|otherwise|instead|nor|neither)\b")  # a sentence that stands on the one before it


# ---------- what Claude says in his name ----------

STANCE = re.compile(r"(?i)\b(?:I['’](?:d|ll)|I (?:would|will|won['’]t|wouldn['’]t|prefer|believe|think|hope|expect|(?:do not|don['’]t) (?:expect|believe|think|like|trust|want))|for me|if you ask me|my (?:own )?(?:rule|view|bet|advice|answer))\b")


SOFT = re.compile(r"(?i)\bI (?:think|believe|hope|expect)\b")  # a hedge before advice says less about him than "I would never"


def in_his_name(s: dict) -> list[dict]:
    """Sentences of Claude's that say what he would do or holds, and no source says it. In a post from his notes also what Claude added to them.
    Nothing asks him about them: they stand where he approves, and one press takes one out."""
    out: list[dict] = []
    said = [*told(s), s["story"]["answer"], *([s["story"]["hook"], s["story"]["story"]] if s.get("notes") or s["own"] else [])]
    his_words, known = [x for t in said for x in _sentences(plain(t))], pages.terms(" ".join(said))
    for b in s["blocks"]:
        rows_ = s["checks"].get(digest(b["text"]))
        if b["by"] == "you" or b.get("from") == "option" or rows_ is None or b["id"] in s["lines"]:
            continue
        line = plain(b["text"])
        for x in _sentences(line):
            where = span(line, x)
            if not where or x.endswith("?") or any(where[0] < r["to"] and r["from"] < where[1] for r in rows_) or f"name|{state.words(x)}" in s["kept"]:
                continue
            want = pages.terms(x)
            added = bool(s.get("notes")) and len(want) > 4 and len(want & known) < .34 * len(want)
            if (STANCE.search(x) or added) and all(_alike(x, y) < .55 for y in his_words):
                out.append({"p": b["id"], "words": x})
    strong = [x for x in out if not SOFT.search(x["words"])]
    return [x for x in out if x in (strong + [y for y in out if y not in strong])[:2]]  # more than two nobody reads


# ---------- a number of his facts that he puts right ----------

def corrects(s: dict, old: str, docs: dict) -> None:
    """He changed a number that his facts file has, and gave the new one himself. The file still says the old one, so he is asked once whether it holds for later posts too."""
    now = text(s)
    if s["correct"] and s["correct"]["now"] not in now:  # Undo took it back
        s["correct"] = None
    if now == old:
        return
    said, facts = "\n".join([*told(s), *(plain(b["text"]) for b in s["blocks"] if b["by"] == "you" and b.get("from") != "option")]), [b["x"] for b in (docs.get("F") or {}).get("blocks") or [] if not b.get("shut")]
    was, is_, his, unit = _counted(old), _counted(now), _counted(said), lambda k, words: "%" if "%" in words else k[1]
    out = [(k, words, fact) for k, words in was.items() if k not in is_ and unit(k, words) and len(k[0]) > 1 and (fact := next((x for f in facts if k in _counted(f) for x in _sentences(f) if k in _counted(x)), ""))]
    came = [(k, words) for k, words in is_.items() if k not in was and any(k[0] == v for v, _ in his) and not any(k in _counted(f) for f in facts)]
    if len(out) == 1 and len(new := [words for k, words in came if unit(k, words) == unit(*out[0][:2])]) == 1:
        s["correct"] = {"was": out[0][1], "now": new[0], "fact": _short(out[0][2], 200)}


def correction(x: dict) -> str:
    """The same as a rule for every post."""
    return f"Corrected fact: {x['now']}, not {x['was']}. His facts file still says: {x['fact']}"


# ---------- a second version, beside a post that is finished ----------

def _ends(s: dict) -> bool:
    """He has settled the closing question, so a better version keeps it."""
    return "close" in s["done"] and s["blocks"][-1]["id"] == "close"


def _begin_second(s: dict) -> None:
    """A post below his target gets one more try by itself, while he can read, change and approve the one he has."""
    whole = digest(text(s)) if s["blocks"] else ""
    if s["second"] and s["second"]["of"] != whole:
        s["second"] = None
    if s["offer"] and s["offer"]["of"] != whole:  # it was for the text before this one, and Undo brings both back
        gone, back = s["offer"], next((o for o in s["offers"] if o["of"] == whole), None) if not approved(s) else None  # the text he has again may have had one of its own
        s["lost"], again = gone["score"]["total"], not s["dropped"]
        s["offers"], s["offer"] = [*(o for o in s["offers"] if o["of"] not in (gone["of"], whole)), gone][-3:], back
        if back:
            s["lost"], s["promised"] = 0, False
        elif again:
            s["weighed"] = s["weighed"] and (s["own"] or s["begun"] >= SECONDS)
            s["said"] = f"{s['said']} {_lost(s)}".strip()
    elif not s["offer"] and s["offers"] and not approved(s):
        s["offer"] = next((o for o in s["offers"] if o["of"] == whole), None)
        s["offers"] = [o for o in s["offers"] if o["of"] != whole]
    score = now_score(s)
    if s["promised"] and score and not s["second"] and (score["passes"] or s["weighed"] or s["begun"] >= SECONDS):  # it does not come any more, and he waits for it
        s["promised"] = False
        if not score["passes"] and not s["offer"] and not approved(s):
            s["said"] = f"{s['said'].replace(AGAIN, '').strip()} Claude has stopped looking for a better version by itself. You can still ask for one.".strip()
    if (not score or score["passes"] or s["weighed"] or s["tried"] or s["second"] or s["begun"] >= SECONDS or s["own"] or s["raw"] is not None or s["stopped"] or s["failed"] or s["auto"]
            or s["lines"] or s["push"] or s["fit"] or s["more"] or approved(s) or any(s["checks"].get(digest(b["text"])) is None for b in s["blocks"])):
        return
    s["count"] += 1
    s["begun"] += 1
    s["second"] = {"n": s["count"], "of": whole, "why": _against(score), "round": 1, "best": None}


def _way_back(s: dict) -> str:
    """The button that leads to the text the better version was for. After an Undo that is Redo."""
    return "Redo" if s["redo"] and s["offers"] and digest(text(s["redo"][-1])) == s["offers"][-1]["of"] else "Undo"


def _lost(s: dict) -> str:
    """What became of the better version he had not taken, when the text under it changed."""
    if s["lost"] and not s["weighed"]:
        s["promised"] = True
    return (f"The version that scored {s['lost']:g} was for the text before this." + (" " + AGAIN if not s["weighed"] else "") + f" {_way_back(s)} brings both back.") if s["lost"] else ""


def _elsewhere(s: dict, taken: str, now: float) -> None:
    """The version took something from another day of his. It is not offered, and the next round knows why."""
    second = s["second"]
    if second["round"] >= (ROUNDS if s["seen"] else ROUNDS_ALONE):
        s["verdict"] = {"was": (now_score(s) or {}).get("total", 0), "scored": s["verdict"].get("scored", []), "more_open": 0}
        return _settled(s, now)
    s["count"] += 1
    second.update(n=s["count"], round=second["round"] + 1, trial=None, why=second["why"] + f"\nThe last try told something that belongs to another day of his: \"{taken[:200]}\". Nothing of that comes in.")


def _weigh(s: dict, now: float) -> None:
    """Both reviews of a version are in. It must score more and leave no more facts open, or he never hears of it. One that
    is still under his target is the start of the next round."""
    second, old = s["second"], now_score(s)
    trial, best = second["trial"], second["best"]
    if trial["score"] is None or trial["checks"] is None or not old:
        return
    found = problems(dict(s, blocks=trial["blocks"], checks=trial["checks"]))
    more_open = len(found) - len(problems(s))
    fixable = {p: r["fix"] for p, r in found if r["fix"]}
    if more_open > 0 and fixable and not trial["mended"] and _worth(trial["score"]) > _worth(old):  # it says more than its source: corrected, and read once more
        for b in trial["blocks"]:
            if b["id"] in fixable:
                b["text"] = fixable[b["id"]]
        trial.update(mended=True, known=trial["checks"], news=[d for b in trial["blocks"] if (d := digest(b["text"])) not in trial["checks"]], score=None, checks=None)
        if not trial["news"]:
            trial["checks"] = trial["known"]
        second.update(n=s["count"] + 1)
        s["count"] += 1
        return
    s["verdict"] = {"was": old["total"], "scored": [*(s["verdict"].get("scored", []) if second["round"] > 1 else []), trial["score"]["total"]], "more_open": more_open}
    if more_open <= 0 and _worth(trial["score"]) > _worth((best or {}).get("score") or old):
        best = second["best"] = {"of": second["of"], **{k: trial[k] for k in ("blocks", "mine_after", "score", "checks")},
                                 "fixes": trial["fixes"][:3]}  # each round tells them against the text he has, see `task`
    if second["round"] < (ROUNDS if s["seen"] else ROUNDS_ALONE) and not (best and best["score"]["passes"]):
        s["count"] += 1
        second.update(n=s["count"], round=second["round"] + 1, trial=None, why=_against(best["score"] if best else old))
        return
    _settled(s, now)


def _settled(s: dict, now: float) -> None:
    """The tries are over: the best version so far comes up when it is worth his while."""
    best, old, of = s["second"]["best"], now_score(s), s["second"]["of"]
    s["second"], s["weighed"], promised = None, True, s["promised"]
    s["promised"] = False
    if not old:
        return
    offer = best if best and (best["score"]["passes"] or round(best["score"]["total"] - old["total"], 1) >= GAIN) else None
    s["verdict"]["how"] = "no better" if not offer else "offered" if s["seen"] or s.get("pic") else "taken"
    if not offer:
        s["no_better"] = of
        if promised and s["seen"] and not s["offer"]:
            s["said"] = f"{s['said']} {NO_BETTER}".strip() if AGAIN not in s["said"] else NO_BETTER
    elif s["seen"] or s.get("pic"):  # he is reading the text he has: it changes when he says so
        s["offer"] = offer
    else:  # nobody has read a word of the first one
        _use(s, offer, now)
        s["undo"].pop()
        s["steps"] -= 1
        s["said"], s["before"] = "", None


def _use(s: dict, offer: dict, now: float) -> None:
    old, new = now_score(s), offer["score"]
    _changed(s, offer, offer["fixes"], now)
    s["checks"].update(offer["checks"])
    s["scores"][digest(text(s))] = new
    s["offers"], s["offer"] = [*(o for o in s["offers"] if o["of"] != offer["of"]), offer][-3:], None
    if old and new["total"] > old["total"]:
        s["news"] = s["said"] = (s["said"] + f" The score went from {old['total']:g} to {new['total']:g}.").strip()


def _worth(score: dict) -> tuple[bool, float]:
    return not score["gate"], sum(score["marks"].values())


def _near(a: str, b: str) -> float:
    """How much of two lines is the same: the share of their words both have."""
    x, y = pages.terms(plain(a)), pages.terms(plain(b))
    return len(x & y) / max(1, min(len(x), len(y)))


def _at(have: list[str], wanted: str) -> int:
    return next((n for n, t in enumerate(have) if state.words(plain(t)) == state.words(plain(wanted))), -1)


def _whole(s: dict, parts: list[str], asked: bool, stay: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """A new text for the whole post. Unless he asked for exactly this, his hook, the closing question he settled and his own lines come through untouched.
    `stay`: lines that come through whatever he asked, because he changed them after that. Returns the lines Claude had left out or changed and that stand there all the same."""
    old, after, came = list(s["blocks"]), s["mine_after"], {state.words(plain(re.sub(r"\[\[[^\]]*\]\]", "", p))) for p in parts}
    ends = "close" in stay or not asked and _ends(s) and (not s["auto"] or bool(s["choice"].get("his_end")))
    if not asked or "open" in stay:
        first = old[0]["text"]
        if len(parts) > 1 and state.words(plain(parts[0] + "\n" + parts[1])) == state.words(plain(first)):  # its two lines came back as two paragraphs
            parts = parts[1:]
        parts = [first, *parts[_near(parts[0], first) >= .4:]]
    _build(s, parts, "claude")
    if ends and s["blocks"][-1]["id"] == "close":
        s["blocks"][-1] = dict(old[-1])
    elif ends:
        s["blocks"].append(dict(old[-1]))
    same = {n: _at([b["text"] for b in s["blocks"]], o["text"]) for n, o in enumerate(old)}
    for n, o in enumerate(old):
        there = same[n]
        if there < 0 and (o["by"] == "you" and not asked or o["id"] in stay):  # his own lines are never lost, whatever came back
            there = next((k for k, b in enumerate(s["blocks"]) if k not in same.values() and _near(b["text"], o["text"]) >= .6), -1)
            if there < 0:
                there = min(n, len(s["blocks"]))
                s["blocks"].insert(there, {"id": _free(s, o["id"])})
                same = {k: v + (v >= there) for k, v in same.items()}
        if there >= 0:  # a line that came back word for word is still whose it was
            s["blocks"][there] = dict(o, id="mine" if o["id"] == "mine" else s["blocks"][there]["id"])
    _names(s, old)
    if after in {b["id"] for b in s["blocks"]}:
        s["mine_after"] = after
    return [b for b in s["blocks"] if state.words(plain(b["text"])) not in came]


TAKEN_OUT = re.compile(r"(?i)\b(?:gone|out|cut|removed|dropped|deleted|merged|shorter|no longer|left out)\b")


def _true(fixes: list[str], back: list[dict]) -> list[str]:
    """What Claude says it did, without what did not happen: it left out or changed a line of his, and that line came through as it was."""
    if not back:
        return fixes
    kept = pages.terms(" ".join(plain(b["text"]) for b in back))
    return [f for f in fixes if not TAKEN_OUT.search(f) and len(pages.terms(f) & kept) < 2]


LAST = re.compile(r"(?i)\b(?:(?:closing|last|final) (?:question|line|sentence|words|paragraph)|(?:the|a) (?:new )?(?:ending|question at the end))\b")
FIRST = re.compile(r"(?i)\b(?:(?:the|a) (?:new )?(?:opening|hook)|(?:first|opening) (?:line|sentence|paragraph))\b")


def _unmoved(fixes: list[str], was: list[dict], now: list[dict]) -> list[str]:
    """What Claude says it did, without what it says about a first or a last paragraph that reads as it did before."""
    same = lambda n: bool(was and now) and state.words(plain(was[n]["text"])) == state.words(plain(now[n]["text"]))
    return [f for f in fixes if not (same(-1) and LAST.search(f) or same(0) and FIRST.search(f))]


def _meanwhile(s: dict) -> set[str]:
    """The lines that changed after he asked for something about the whole post. What he did last counts."""
    had = (s["push"] or {}).get("from")
    return {b["id"] for b in s["blocks"] if digest(plain(b["text"])) not in had} if had else set()


def _changed(s: dict, other: dict, fixes: list[str], now: float, wish: str = "") -> None:
    """The new text takes the place of the one he sees. Undo brings that one back."""
    took, old, fixes = s["took"] if s["auto"] else [], text(s), _unmoved(fixes, s["blocks"], other["blocks"])
    keep(s)
    s.update(blocks=other["blocks"], mine_after=other["mine_after"], fixes=fixes, push=None, fit={k: v for k, v in s["fit"].items() if k == "answer"},  # words he typed meanwhile are still to be read
             changed=now - QUIET, raw=None, took=took)
    s["wrote_for"], s["wrote_mine"] = s["blocks"][0]["text"], _his_line(s)
    _list(s)
    _at_rest(s)
    s["news"] = s["said"] = " ".join(x for x in ("Claude changed this: " + " ".join(f + "." for f in fixes) if fixes else "", _went(s, old, wish)) if x)
    _noted(s, (f"He asked: {wish}. " if wish else "Claude wrote it again for a better score. ") + " ".join(f + "." for f in fixes))


def _list(s: dict) -> None:
    """The hook and the closing question of the text are always among those he can choose from."""
    for name, have in (("open", s["openings"]), ("close", s["closings"])):
        block = next((b for b in s["blocks"] if b["id"] == name), None)
        if block and _at(have, block["text"]) < 0:
            have.append(block["text"])
        if block:
            s["choice"][name] = _at(have, block["text"])


def _his_line(s: dict) -> str:
    return next((b["text"] for b in s["blocks"] if b["id"] == "mine"), "")


def _rest(blocks: list[dict]) -> str:
    return digest("\n\n".join(b["text"] for b in blocks[1:]))


def _remember(s: dict) -> None:
    """The text as it was made for this hook. He may look at another hook and come back, and then it is here at once."""
    s["fits"] = [f for f in s["fits"] if (f["open"], f["mine"]) != (s["blocks"][0]["text"], _his_line(s))][-5:]
    s["fits"].append({"open": s["blocks"][0]["text"], "mine": _his_line(s), "rest": _rest(s["blocks"]), "blocks": copy.deepcopy(s["blocks"]), "mine_after": s["mine_after"]})


def _made_for(s: dict, words: str) -> dict | None:
    """The text that was made for this hook, as long as he has changed nothing but hooks since."""
    if s["own"]:
        return None
    if _rest(s["blocks"]) not in (f["rest"] for f in s["fits"]):
        s["fits"] = []
        if not s["fit"]:
            _remember(s)  # he changed something himself, so this is the text he can come back to
    return next((f for f in s["fits"] if (f["open"], f["mine"]) == (words, _his_line(s))), None)


# Claude explaining itself where the new line should stand
REFUSES = re.compile(r"(?i)\W*(?:I (?:can(?:not|['’]t)|could(?: not|n['’]t)|am unable|removed|took|have (?:removed|taken))|there is no|sorry|the (?:claim|paragraph|line)\b|this (?:claim|paragraph|line)\b|nothing (?:remains|is left))")


def _drop(s: dict, block: dict) -> None:
    """A line goes out because nobody can prove it. What came after it may lean on it, so the rest is read once more."""
    keep(s)
    s["blocks"].remove(block)
    _made_true(s)
    _noted(s, f"The line \"{plain(block['text'])[:160]}\" went out, because no source has it.")
    if not s["own"] and len(s["blocks"]) > 2:
        s["fit"]["gone"] = plain(block["text"])


def _speaks_of(answer: str, about: str) -> bool:
    """A rewritten line has words of the line it came from. "I cannot do that" and "not an answer" have none."""
    return len(plain(answer).split()) > 1 and len(pages.terms(plain(answer)) & pages.terms(about)) >= (1 if len(plain(answer).split()) < 6 else 2)


def _free(s: dict, name: str) -> str:
    used = {b["id"] for b in s["blocks"]}
    while name in used:
        name = f"p{int(name[1:]) + 1}" if re.fullmatch(r"p\d+", name) else "p90"
    return name


def _arrive(s: dict, parts: list[str], now: float) -> None:
    """The text is good enough to show him. What he chose meanwhile goes in as he chose it."""
    decided = his(s)
    _first(s, parts)
    first = s["wrote_for"] = s["blocks"][0]["text"]
    if decided["open"]:
        s["blocks"][0]["text"] = decided["open"]
        if state.words(plain(first)) != state.words(plain(decided["open"])):
            s["fit"]["open"] = ""
    else:  # the hook that was written with the text leads the list, and the one from his story is still there
        liked = s["openings"][s["best"]] if s["best"] >= 0 and s["openings"] else ""
        s["openings"] = [first, *(t for t in s["openings"] if state.words(plain(t)) != state.words(plain(first)))][:HOOKS]
        s["best"], s["choice"]["open"] = _at(s["openings"], liked), 0
    last = s["blocks"][-1]
    if last["id"] == "close":
        if decided["close"]:
            last["text"] = decided["close"]
        else:  # the question this text ends on leads the list
            s["closings"] = _add([last["text"]], s["closings"])[:4]
            s["choice"]["close"] = 0
    elif decided["close"]:
        s["blocks"].append({"id": "close", "text": decided["close"], "by": "claude", "was": ""})
    _put_mine(s)
    if not s["fit"]:
        _remember(s)
    if s["decided"]:  # Undo asks him again what Claude decided for him
        took = s["took"]
        keep(s)
        s["took"], back = took, s["undo"][-1]
        back["done"] = [q for q in back["done"] if q not in s["decided"]]
        if "mine" in s["decided"]:
            back["choice"]["mine"] = None
    s["changed"] = now


def _first(s: dict, parts: list[str]) -> None:
    """The post is here. Undo starts from it, never from the moment before there was one."""
    _build(s, parts, "claude")
    s["undo"] = []


INVENTED = re.compile(r"\b(hypothetical|for example|imagine|suppose|say (?:you|your|an?|the|it|they|that|\d+)|if you|if your|(?:take|picture|give|think of) (?:an?|one|two|three|\d+))\b", re.I)  # the words that call an example made up


def check(block: dict, claims: list[dict], docs: dict, date: str, sums: list[str] | None = None) -> list[dict[str, Any]]:
    """Claude's verdicts, held against the stored source itself. A quote that is not there word for word finds nothing.
    `sums`: the numbers of an example the post itself calls made up. Nobody asks him whether they are right."""
    said = plain(block["text"])
    mine = block["by"] == "you" and block.get("from") in (None, "option")  # words from a file or around his answer need a source like Claude's own
    sunday, plan = dt.date.fromisoformat(date).weekday() == 6, {date[:4], str(int(date[:4]) + 1)}  # the year he plans for needs no source
    out: list[dict[str, Any]] = []
    plainly: list[list[int]] = []  # reasoning and examples somebody read before: nothing to prove, and no number to ask about
    for c in claims:
        where = span(said, str(c.get("words") or ""))
        if not where or any(where[0] < o["to"] and o["from"] < where[1] for o in out):
            continue
        if c.get("verdict") == "none":
            plainly.append(where)
            continue
        words = said[where[0]:where[1]]
        row: dict[str, Any] = {"from": where[0], "to": where[1], "words": words, "verdict": str(c.get("verdict")), "at": "", "hit": None, "quote": "",
               "why": _human(str(c.get("why") or "")), "fix": ""}
        found = _place(docs, str(c.get("at") or ""), str(c.get("quote") or ""))
        if found:
            row.update(at=found[0], hit=found[1], quote=found[2])
        if row["verdict"] == "found":
            if not found:
                row.update(verdict="missing", why="Claude could not find these words in the source.")
            elif odd := set(figures.unbacked(words, found[3], _around(docs, found[0]))) - plan:
                if (range_ := _within(odd, found[3])) and PICKED.search(said):
                    row.update(why=f"Your source says {range_}, and you take a number in between.")
                else:
                    row.update(verdict="differs", why="This number is not in the source.")
            elif (felt := FELT.search(words)) and not re.search(r"(?i)\b" + re.escape(felt[1][:4]), found[3]):
                row.update(verdict="missing", at="", hit=None, quote="", why="No source says that you felt this.")
        elif row["verdict"] == "differs":
            row["fix"] = tidy(str(c.get("fix") or ""))[:1200]
        else:
            row.update(verdict="missing", at="", hit=None)
        if found and row["verdict"] == "differs" and found[0][0] == "Y" and UNSURE.search(found[3]):  # "I think it was 200": that corrects nothing
            if not (own := _numbered(docs, words)):
                continue
            row.update(verdict="found", fix="", why="This is the number your source gives. The other one you were not sure of.", **own)
        if found and row["verdict"] in ("found", "differs") and _drafted(docs, found[0]) and (sunday or HIMSELF.search(said)):  # an assistant's draft is no witness of his life
            if own := _backed(docs, words):
                row.update(verdict="found", fix="", why="This is in your own facts.", **own)
            else:
                row.update(verdict="missing", fix="", why="Only a draft in your Radar says this, and you have not confirmed it.")
        if row["verdict"] == "missing" and (own := _told(docs, words)):  # he said so himself, and is not asked again
            row.update(verdict="found", why="You told Claude this.", **own)
        elif row["verdict"] == "missing" and not row["at"] and (own := _backed(docs, words, "draft")):  # the page and the chat both name the draft, and he sees it beside the line
            row.update(why="Only a draft in your Radar says this, and you have not confirmed it.", **own)
        out.append(row)
    at = 0
    for m in MARK.finditer(block["text"]):  # a position of his the checker passed over as advice still shows where it stands
        start = said.find(m[3], at)
        at = start + len(m[3]) if start >= 0 else at
        doc, n = docs.get(m[1]), int(m[2])
        if start < 0 or not doc or n >= len(doc["blocks"]) or any(o["from"] < at and start < o["to"] for o in out):
            continue
        whole = doc["blocks"][n]["x"]
        want = pages.terms(m[3])
        hit = span(whole, m[3]) or ([0, len(whole)] if want and len(want & pages.terms(whole)) >= .7 * len(want) else None)
        if hit and not figures.unbacked(m[3], whole, _around(docs, m[1] + m[2])):
            out.append({"from": start, "to": at, "words": m[3], "verdict": "found", "at": m[1] + m[2], "hit": hit, "quote": whole[hit[0]:hit[1]],
                        "why": "This is where the line comes from.", "fix": ""})
    guess = INVENTED.search(said)
    made_up = {m for x in sums or [] for m in re.findall(r"\d(?:[\d.,]*\d)?%?", x)}
    for n in numbers(said):
        if re.sub(r"[^\d.,%]", "", n[0]).strip(".,") in made_up:
            continue
        year = re.fullmatch(r"20\d\d", n[0]) and int(n[0]) in (int(date[:4]), int(date[:4]) + 1)
        if not year and not guess and not any(o["from"] <= n.start() < o["to"] for o in out) and not any(a <= n.start() < z for a, z in plainly):
            after = re.match(r"[\s-]*([^\W\d_]+)", said[n.end():])
            if own := _told(docs, n[0], after[1] if after else ""):
                out.append({"from": n.start(), "to": n.end(), "words": n[0], "verdict": "found", "why": "You told Claude this.", "fix": ""} | own)
                continue
            out.append({"from": n.start(), "to": n.end(), "words": n[0], "verdict": "missing", "at": "", "hit": None, "quote": "",
                        "why": "Claude found no source for this number.", "fix": ""})
    for row in out:
        if mine and row["verdict"] == "missing":
            row.update(verdict="yours", at="", hit=None, quote="", why="You wrote this line yourself.")
    return sorted(out, key=lambda o: o["from"])


PICKED = re.compile(r"(?i)\b(?:middle|between|halfway|I (?:took|take|picked|chose|use|used|put)|say|roughly in)\b")
RANGE = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s?(?:%|percent)?\s?(?:to|-|–|and)\s?(\d+(?:[.,]\d+)?)\s?(%|percent|days|years|months)?")


def _within(odd: set[str], source: str) -> str:
    """The range of the source that holds each of these numbers, as the source writes it."""
    value = lambda t: float(re.sub(r"[^\d.]", "", t.replace(",", ".")).strip(".") or 0)
    for m in RANGE.finditer(source):
        if value(m[1]) < value(m[2]) and all(value(m[1]) <= value(n) <= value(m[2]) and ("%" in n) <= (m[3] in ("%", "percent")) for n in odd):
            return m[0].strip()
    return ""


FELT = re.compile(r"(?i)\bI(?: was| had| always| never| just| only| really| still| also)*\s+(wanted|wished|felt|feared|hoped|loved|hated|missed|dreamed|dreamt|longed|worried|regretted|afraid|scared|proud|happy|sad|lonely|relieved|nervous|homesick|ashamed|grateful)\b")
INSIDE = re.compile(r"(?i)\b(?:un)?address(?:ed|es)?\b|\bpicked story\b")


def _human(why: str) -> str:
    """The checker's reason, unless it speaks of what only Claude sees."""
    said = re.sub(r"(?i)^(?:unstated|missing|added|wrong|wider|narrower|overstated)[\w -]{0,24}[.:]\s+(?=[A-Z“\"])", "", " ".join(unlabelled(why).split()))  # "Unstated condition." says nothing to him
    return "" if INSIDE.search(said) else said if len(said) <= 240 else said[:240].rsplit(" ", 1)[0] + "…"


HIMSELF = re.compile(r"\b(?:I|I['’](?:m|d|ve|ll)|my|me|mine|myself)\b")


def _drafted(docs: dict, at: str) -> bool:
    return bool(docs[at[0]]["blocks"][int(at[1:])].get("draft"))


def _backed(docs: dict, words: str, where: str = "F") -> dict | None:
    """The paragraph of his own facts that has every word of this. `where` "draft": of what an assistant wrote for him."""
    want = pages.terms(words)
    for name, doc in docs.items():
        for n, b in enumerate(doc.get("blocks") or [] if name == where or where == "draft" else []):
            if len(want) > (where == "draft") and not b.get("shut") and (where == "F" or b.get("draft")) and want <= pages.terms(b["x"]) and not figures.unbacked(words, b["x"], ""):
                return {"at": f"{name}{n}", "hit": span(b["x"], words) or [0, len(b["x"])], "quote": b["x"][:320]}
    return None


UNSURE = re.compile(r"(?i)\b(?:I (?:think|guess|believe|suppose)|maybe|perhaps|probably|not sure|if I remember|from memory|something like|or so|glaube ich|vielleicht|ungefähr|peut-être|je crois|environ)\b")


def _numbered(docs: dict, words: str) -> dict | None:
    """The paragraph of a source that has every number of these words, and says the most of the rest. Never what he told Claude, and no draft."""
    if not numbers(words):
        return None
    want = pages.terms(words)
    fit = [(len(want & pages.terms(b["x"])), name, n, b["x"]) for name, doc in docs.items() if name != "Y" for n, b in enumerate(doc.get("blocks") or [])
           if not b.get("shut") and not b.get("draft") and not figures.unbacked(words, b["x"], "")]
    if not fit:
        return None
    _, name, n, said = max(fit, key=lambda x: x[0])
    return {"at": f"{name}{n}", "hit": span(said, words) or [0, len(said)], "quote": said[:320]}


def _told(docs: dict, words: str, unit: str = "") -> dict | None:
    """The place in what he told Claude that holds these words. A number alone must stand beside the same thing there."""
    if not unit and (alone := re.fullmatch(r"(\d[\d.,]*%?)[\s-]+([^\W\d_]+)", words.strip())):  # "12 months"
        return _told(docs, alone[1], alone[2])
    want = pages.terms(words)
    for n, b in enumerate((docs.get("Y") or {}).get("blocks") or []):
        said = b["x"]
        if not unit and len(want) > 1 and want <= pages.terms(said) and not figures.unbacked(words, said, ""):
            hit = span(said, words) or [0, len(said)]
        else:
            m = re.search(r"(?<![\d.,])" + re.escape(words) + r"(?![\d]|[.,]\d)[\s-]*(?:[^\W\d_]+[\s-]+){0,2}?" + re.escape(unit), said, re.I) if unit else None
            if not m:
                continue
            hit = [m.start(), m.end()]
        return {"at": f"Y{n}", "hit": hit, "quote": said[hit[0]:hit[1]]}
    return None


def _slips(block: dict, found: list) -> list[dict[str, str]]:
    """Spelling he may want corrected in a line he typed himself: small, plain, and really there."""
    said, out = plain(block["text"]), []
    pairs = [pair for x in found if isinstance(x, dict) and str(x.get("p")).split(" ")[0].strip("[]") == block["id"]
             for pair in _smallest(*(" ".join(tidy(str(x.get(k) or "")).split()) for k in ("wrong", "right")))] if block["by"] == "you" and block.get("from") != "option" else []
    if block["by"] == "you" and block.get("from") != "option":
        pairs += [(m[0], f"{m[1]} {m[2]}") for m in GLUED.finditer(said)]
    for wrong, right in pairs:
        if any(wrong == x["wrong"] for x in out):
            continue
        if (not wrong or not right or wrong == right or len(re.findall(r"(?<!\w)" + re.escape(wrong) + r"(?!\w)", said)) != 1
                or len(wrong) > 80 or len(right) > len(wrong) + 14 or difflib.SequenceMatcher(None, wrong.lower(), right.lower()).ratio() < .5 or numbers(wrong) and [m[0] for m in numbers(wrong)] != [m[0] for m in numbers(right)]):
            continue
        out.append({"wrong": wrong, "right": right})
    return out[:6]


def _smallest(wrong: str, right: str) -> list[tuple[str, str]]:
    """The few words that differ. A checker that repeats a whole sentence to correct one word would show him the sentence."""
    if len(wrong) <= 24:
        return [(wrong, right)]
    a, b, out = wrong.split(" "), right.split(" "), []
    for how, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if how != "equal":
            before = 1 if i == j or k == m else 0  # a word that is missing or too many is shown with the one in front of it
            out.append((" ".join(a[max(0, i - before):j]), " ".join(b[max(0, k - before):m])))
    return out or [(wrong, right)]


def _around(docs: dict, at: str) -> str:
    """What stands around a paragraph and belongs to its numbers: the head of its table, its heading, the title and the date."""
    doc = docs[at[0]]
    blocks, n = doc["blocks"], int(at[1:])
    out = [str(doc.get("title") or ""), str(doc.get("date") or "")]
    if blocks[n]["t"] == "row":
        first = n
        while first and blocks[first - 1]["t"] == "row":
            first -= 1
        out += [b["x"] for b in blocks[max(0, first - 2):first + 2]]
    out += [next((b["x"] for b in reversed(blocks[:n]) if b["t"] == "h"), "")]
    return " \n ".join(out)


def _place(docs: dict, at: str, quote: str) -> tuple[str, list[int], str, str] | None:
    """(address, place in the paragraph, the words there, the whole paragraph)"""
    m = re.search(r"([A-Z])(\d+)", at)
    keys = ([m[1]] if m and m[1] in docs else []) + [k for k in docs if not m or k != m[1]]
    near = int(m[2]) if m else None
    for key in keys:
        blocks = docs[key]["blocks"]
        n = pages.locate(blocks, quote, near if m and key == m[1] else None)
        if n is not None and (hit := span(blocks[n]["x"], quote)):
            return f"{key}{n}", hit, blocks[n]["x"][hit[0]:hit[1]], blocks[n]["x"]
    parts = [p for p in re.split(r"(?<=[.!?…])\s+|\s*\n+\s*|\s*(?:\.\.\.|…)\s*", quote) if len(p) > 24]
    if len(parts) > 1:  # a quote that runs over two paragraphs: the first sentence that stands somewhere shows the place
        return next((f for p in parts if (f := _place(docs, at, p))), None)
    if m and m[1] in docs and near is not None and near < len(docs[m[1]]["blocks"]):
        whole = docs[m[1]]["blocks"][near]["x"]  # most of the words are there, in another order: the paragraph itself is shown
        want = pages.terms(quote)
        if want and len(want & pages.terms(whole)) >= .8 * len(want):
            return f"{m[1]}{near}", [0, len(whole)], whole, whole
    return None


def _readable(said: object, blocks: list[dict], length: int) -> str:
    """A remark of the critic without the ids of the lines: a person counts paragraphs."""
    at = {b["id"]: n for n, b in enumerate(blocks, 1)}
    names = {"open": "the opening", "close": "the ending", "mine": "the author's line"}
    text = re.sub(r"\[(open|close|mine|p\d+)\]|\b(p\d+)\b", lambda m: names.get(i := m[1] or m[2]) or (f"paragraph {at[i]}" if i in at else "a paragraph"), " ".join(str(said or "").split()))
    text = re.sub(r"(?i)\b(?:un)?addressed (?=source|paragraph|fact)", "", unlabelled(text))
    return (text[:1].upper() + text[1:])[:length]


def _known(line: str, s: dict, docs: dict) -> bool:
    """Whether every number of a line the critic suggests stands in the post, in a source, or in what he said."""
    odd = {re.sub(r"\D", "", m[0]) for m in numbers(plain(line))} - {re.sub(r"\D", "", m[0]) for m in numbers("\n".join([text(s), *told(s)]))}
    return not odd or odd <= {re.sub(r"\D", "", m[0]) for d in docs.values() for b in d["blocks"] if not b.get("shut") for m in numbers(str(b.get("x", "")))}


def _score(data: dict[str, Any], s: dict, docs: dict | None = None) -> dict:
    marks: dict[str, Any] = data["marks"] if isinstance(data.get("marks"), dict) else {}
    marks = {k: float(v) for k, v in marks.items() if k in prompts.editorial.PARTS and type(v) in (int, float) and 0 <= v <= 10}
    if set(marks) != prompts.editorial.PARTS:
        raise ValueError("The score is not complete.")
    weak: dict[str, Any] = data["weak"] if isinstance(data.get("weak"), dict) else {}
    line = next((b for b in s["blocks"] if b["id"] == str(weak.get("p", "")).split(" ")[0].strip("[]") and b["by"] != "you"), None)
    gate = _readable(data.get("gate"), s["blocks"], 200)
    total = round(sum(marks.values()) / len(marks), 1)
    return {"total": total, "marks": marks, "gate": gate, "holds": _readable(data.get("holds"), s["blocks"], 240),
            "passes": sum(marks.values()) / len(marks) >= BAR and all(marks[k] >= BAR for k in MUST) and not gate,
            "weak": {"p": line["id"], "line": digest(line["text"]), "why": _readable(weak.get("why"), s["blocks"], 260),
                     "better": [t for t in _texts(weak.get("better"), 900) if docs is None or _known(t, s, docs)][:2]} if line else None}


def give_up(s: dict, key: str, why: str, now: float) -> None:
    """A question Claude could not answer after several tries. The post goes on without it wherever that is possible, and
    he reads why: `why` is one of WHY, or nothing when Claude simply gave no usable answer."""
    kind, _, rest = key.partition(":")
    reason = WHY.get(why, "")
    if kind == "write" and s["versions"]:  # the story he picked is a whole text: it stands
        s["trouble"] = s["raw"] = reason
        _arrive(s, paragraphs(s["versions"][-1]), now)
    elif kind == "write":
        s["failed"] = "Claude is very busy right now. Wait a few minutes, then press Try again." if why == "busy" else (
            reason + " Then press Try again." if reason else "Claude did not finish. Press Try again.")
    elif kind in ("openings", "questions"):
        s["got"].append(kind)
    elif kind == "facts":
        for b in s["blocks"]:
            if digest(b["text"]) in s["groups"].get(rest, []):
                s["checks"][digest(b["text"])] = None
        s["trouble"] = reason
    elif kind == "score":
        s["scores"][rest] = None
        s["trouble"] = reason
    elif kind == "line":
        line, name = s["lines"].pop(rest.partition(":")[0], {}), rest.partition(":")[0]
        block = next((b for b in s["blocks"] if b["id"] == name), None)
        if s["auto"] and not reason and line.get("how") == "unclaim" and block and name not in ("open", "close") and len(s["blocks"]) > 3:  # he left it to Claude: what nobody can prove does not stay
            _drop(s, block)
            return settle(s, now)
        s["said"] = (reason or "Claude could not change that line.") + " Your line is as it was."
        s["said_at"] = [rest.partition(":")[0], s["said"]]  # shown at his line as long as these are the last words said
    elif kind == "more":
        s["more"].pop(rest.partition(":")[0], None)
        s["said"] = reason or "Claude found nothing better this time."
    elif kind == "fit":
        mine = s["choice"]["mine"]
        if "answer" in s["fit"] and isinstance(mine, dict):  # nobody could read it, so it goes in as he typed it, and he is told so
            said = " ".join(mine["label"].split())
            mine.update(typed=False, text=said[:1].upper() + said[1:] + ("" if re.search(r"[.!?…:]['\"’”)]?$", said) else "."))
            s["told"].append(f"{s['ask']} {said}".strip())
            _put_mine(s)
        s["fit"] = {}
        _at_rest(s)
        s["said"] = "Your change is in. " + (reason or "Claude could not read the rest again.") + " Read the text once: another line may not fit it."
    elif kind in ("stronger", "trial"):
        s["push"] = None
        if s["raw"] is not None:
            s["raw"] = reason
        s["said"] = "" if s["raw"] is not None else (reason or "Claude could not improve the post this time.") + " Your text is as it was."
    elif kind in SECOND:  # he never asked for it
        if s["second"] and s["second"]["best"]:  # the round before brought a better one already
            _settled(s, now)
        s["second"], s["weighed"] = None, True
    settle(s, now)


# ---------- his clicks ----------

WAITING = re.compile(r"\s*(?:One line waits|\d+ lines wait) for your yes, because only you can know (?:it|them)\.")


def keep(s: dict, still: bool = False) -> None:
    """One step for Undo. `still`: the text stays as it is, so what Claude said about it still holds, except that a line waits for his answer."""
    said = WAITING.sub("", s["said"]).strip() if still else ""
    s["undo"].append(copy.deepcopy({k: s[k] for k in SAVED}))
    del s["undo"][:-UNDO]
    s["redo"] = []
    s["steps"] += 1
    if was := now_score(s):  # a second change before the first one has its marks: both are held against the last text that had some
        s["before"] = {"total": was["total"], "passes": was["passes"], "steps": s["steps"], "marks": dict(was["marks"]), "lines": [plain(b["text"]) for b in s["blocks"]]}
    s["said"], s["took"], s["wants"], s["new"], s["lost"] = said, s["took"] if s["auto"] else [], "", {}, 0  # with "Finish it for me" he is told everything it did, not only the last step


def _which(body: dict, have: list[str]) -> int:
    """The option he clicked. Its words count, for the list may have moved while his click was on its way."""
    said = body.get("text")
    if isinstance(said, str) and (at := next((n for n, t in enumerate(have) if plain(t) == said), None)) is not None:
        return at
    if isinstance(said, str):
        raise state.Refused("That choice is no longer there.")
    return _number(body, "n", len(have))


def _number(body: dict, name: str, size: int) -> int:
    n = body.get(name)
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < size:
        raise state.Refused("That choice is no longer there.")
    return n


def _words(body: dict, size: int = state.TEXT_MAX) -> str:
    t = body.get("text")
    if not isinstance(t, str) or len(t) > size:
        raise state.Refused(f"Keep it under {size:,} characters.")
    return "\n".join(line.rstrip() for line in t.replace("\r\n", "\n").replace("{", "(").replace("}", ")").strip().splitlines())


def _same_marks(s: dict, marks: dict) -> None:
    """The critic would read the same post. Its marks stay, and no other reading of the same words makes them wander."""
    s["scores"].setdefault(digest(text(s)), copy.deepcopy(marks))
    s["before"] = None


def same_post(s: dict, words: str) -> bool:
    """Whether a text he pastes is this post with his own changes in it, and not another one."""
    mine, his_ = [plain(b["text"]) for b in s["blocks"]], paragraphs(words)
    return len(his_) > 1 and len(mine) > 1 and sum(1 for p in his_ if any(_alike(p, m) >= .6 for m in mine)) >= len(his_) / 2


def _done(s: dict, name: str) -> None:
    if name not in s["done"]:
        s["done"].append(name)


def act(s: dict, body: dict, now: float) -> None:
    """One click in the editor. A refusal leaves the post as it was."""
    do = body.get("do")
    c = s["choice"]
    s["seen"] = True
    if do in ("opening", "closing"):
        have, do = (s["openings"], "open") if do == "opening" else (s["closings"], "close")
        n = _which(body, have)
        block = next((b for b in s["blocks"] if b["id"] == do), None)
        if c[do] == n and (not block or block["text"] == have[n]):
            return
        was = plain(block["text"]) if block else ""
        keep(s)
        _choose(s, do, n, now)
        if was:
            _noted(s, f"He chose another {'opening' if do == 'open' else 'ending'} himself. It was \"{was[:140]}\" and is \"{plain(have[n])[:140]}\" now.")
        if do == "close":
            c["his_end"] = True
    elif do == "mine":
        if "n" in body:
            option = s["options"][_which(body, [o["label"] for o in s["options"]])]
            line, label, typed = option["line"], option["label"], False
        else:
            line = label = _words(body, 600)
            typed = True
        if not line:
            raise state.Refused("Type your line first.")
        keep(s)
        c["mine"], s["stopped"] = {"text": line, "label": label, "typed": typed} | ({} if typed else {"option": True}), False
        if not typed:  # his tap makes it true
            s["told"].append(f"{s['ask']} {line}".strip())
        _put_mine(s)
        _done(s, "mine")
        s["changed"] = now
    elif do == "quiet":  # no more questions: everything has an answer already, and nothing in the text changes
        keep(s, True)
        for name in ("open", "mine", "close"):
            if name == "mine" and c["mine"] is None:
                c["mine"] = "skip"
            _done(s, name)
        s["kept"] += [LATER + k for b in s["blocks"] for r in s["checks"].get(digest(b["text"])) or [] if r["verdict"] in ("missing", "differs") for k in _claim_keys(b, r)]
        s["kept"] += [LATER + "slip|" + digest(b["text"]) for b in s["blocks"] if s["slips"].get(digest(b["text"]))]
        s["early"] = False
    elif do == "claims":  # what he put aside with the other questions
        s["kept"] = [k for k in s["kept"] if not k.startswith(LATER)]
    elif do == "slips":
        found = [(b, x) for b in s["blocks"] if "slip|" + digest(b["text"]) not in s["kept"] for x in s["slips"].get(digest(b["text"])) or []]
        if not found and not (body.get("how") == "fix" and twice(s)) or body.get("how") not in ("fix", "keep"):
            raise state.Refused("This line has changed. Read it, then choose again.")
        marks, repeats = now_score(s), twice(s)
        keep(s)
        if body["how"] == "keep":
            s["kept"] += ["slip|" + digest(b["text"]) for b, _ in found]
        else:
            _spelled(s)
            s["changed"] = now - QUIET
            if marks and not repeats:  # the same post without its typing slips: nobody scores it again
                _same_marks(s, marks)
    elif do in ("next", "skip", "back"):
        name = body.get("q")
        if name not in ("open", "mine", "close"):
            raise state.Refused("That question is no longer open.")
        if do == "back":
            s["done"] = [x for x in s["done"] if x != name]
            if s["blocks"] and name in ("open", "close") and not s["own"] and len(s["openings" if name == "open" else "closings"]) < 2 and name not in s["more"]:  # one hook is no choice
                s["count"] += 1
                s["more"][name] = s["count"]
            s["early"] = s["early"] and name != "open"
        else:
            if name not in s["done"]:  # his answer is a step of its own: Undo takes back this one and nothing before it
                keep(s)
            if name == "mine" and do == "skip":
                if isinstance(c["mine"], dict):
                    s["changed"] = now
                c["mine"] = "skip"
                _put_mine(s)
            if do == "next" and name in ("open", "close") and c[name] is None and s["openings" if name == "open" else "closings"]:
                _choose(s, name, _open(s) if name == "open" else 0, now)
            if do == "next" and name == "close":
                c["his_end"] = True
            if name == "open" and "openings" not in s["got"]:
                s["early"] = True  # two more hooks are on their way, and he has not seen them
            _done(s, name)
    elif do == "weak":
        weak = open_weak(s)
        if not weak:
            raise state.Refused("This line has changed. Read it, then choose again.")
        if body.get("n") is None:
            keep(s)
            s["skipped"].append(weak["line"])
        else:
            n = _which(body, weak["better"])
            keep(s)
            _take(s, weak["p"], weak["better"][n])
            s["changed"] = now
        s["want_weak"] = False
    elif do == "weakest":
        s["want_weak"] = True  # also a line he kept before: he asks to see it now
        s["skipped"] = [d for d in s["skipped"] if d != (open_weak(s) or {}).get("line")]
    elif do == "claim":
        how = body.get("how")
        more = body.get("also")
        also: list = more if how == "keep" and isinstance(more, list) else []  # several lines, one yes
        found: list[tuple[dict, dict]] = []
        for x in [body, *(x for x in also if isinstance(x, dict))]:
            block = _block(s, x.get("p"))
            row = next((r for r in s["checks"].get(digest(block["text"])) or [] if r["words"] == x.get("words")), None)
            if not row or how not in ("keep", "out", "fix"):
                raise state.Refused("This line has changed. Read it, then choose again.")
            found.append((block, row))
        block, row = found[0]
        if how == "keep":
            keep(s, True)
            s["kept"] += [k for b, r in found for k in _claim_keys(b, r)]
            s["told"] += [t for b, r in found if (t := "This is right as it stands: " + _vouched(plain(b["text"]), r["words"])) not in s["told"]]  # asked once, also after a rewrite
        elif how == "fix" and row["fix"]:
            keep(s)
            _made_true(s)
            _take(s, block["id"], row["fix"])
            if not s["own"] and len(s["blocks"]) > 2:
                s["fit"]["line"] = row["fix"]
            s["changed"] = now
        elif how == "fix":
            _ask_line(s, block, "correct", _against_source(row), True)
        else:
            _ask_line(s, block, "unclaim", row["words"], True)
    elif do == "name":
        mine = next((x for x in in_his_name(s) if x["words"] == body.get("words")), None)
        if not mine or body.get("how") not in ("keep", "out"):
            raise state.Refused("This line has changed. Read it, then choose again.")
        if body["how"] == "keep":
            s["kept"].append(f"name|{state.words(mine['words'])}")
            s["told"].append("This is right as it stands: " + mine["words"])
        else:  # a whole sentence goes at once: there is nothing to write
            block, old = _block(s, mine["p"]), text(s)
            after = old.partition(mine["words"])[2].strip()
            left = [p.strip() for p in ENDED.split(block["text"]) if plain(p).strip() != mine["words"]]
            keep(s)
            s["lines"].pop(block["id"], None)
            if left:
                _take(s, block["id"], " ".join(left))
            elif len(s["blocks"]) > 1:
                s["blocks"].remove(block)
            _took_out(s, old)
            if LEANS.match(after) and len(s["blocks"]) > 2:
                s["fit"]["gone"] = mine["words"]
            _noted(s, f"He took this sentence out: \"{mine['words'][:160]}\". Nothing says what he would do or thinks when no source has it.")
            s["changed"] = now
    elif do == "echo":
        same = next((e for e in echoed(s) if e["on"] == body.get("on") and e["words"] == body.get("words")), None)
        if not same or body.get("how") not in ("leave", "other"):
            raise state.Refused("This line has changed. Read it, then choose again.")
        if body["how"] == "leave":
            keep(s)
            s["kept"].append(_echo_key(same))
        else:
            _ask_line(s, _block(s, same["p"]), "echo", same["said"], True)
            s["lines"][same["p"]].update(on=same["on"], mine=[same["words"]])
    elif do == "line":
        how = body.get("how")
        if how not in ("shorter", "sharper", "tell"):
            raise state.Refused("Choose what should change in this line.")
        words = _words(body, 600) if how == "tell" else ""
        if how == "tell" and not words:
            raise state.Refused("First write what Claude should change.")
        if words:
            s["told"].append(words)
        _ask_line(s, _block(s, body.get("p")), how, words, True)
    elif do == "type":
        was = body.get("was")
        block = next((b for b in s["blocks"] if b["id"] == body.get("p") and (not isinstance(was, str) or plain(b["text"]) == was)), None) or next(
            (b for b in s["blocks"] if plain(b["text"]) == was), None)  # the line he began with, wherever it stands now
        said = _words(body)
        if block is None and isinstance(was, str):
            if any(b["id"] == body.get("p") for b in s["blocks"]):
                raise state.Refused("This line changed while you were typing. Your words are still here. Press Save again to use them.")
            raise state.Refused("This line went out while you were typing. Your words are still here.")
        block = block or _block(s, body.get("p"))
        if said == plain(block["text"]):
            return
        marks = now_score(s)
        keep(s)
        s["lines"].pop(block["id"], None)
        at = s["blocks"].index(block)
        parts = paragraphs(said)
        tiny = len(parts) == 1 and _tiny(plain(block["text"]), parts[0], 1 if block["id"] in ("open", "close") else 2)
        if not parts:
            if len(s["blocks"]) < 2:
                raise state.Refused("This is the only line left.")
            s["blocks"].remove(block)
        else:
            block.update(was=plain(block["text"]), text=remark(parts[0], block["text"]), by="you")
            block.pop("how", None)
            block.pop("from", None)
            if body.get("chat"):  # it came through the chat: maybe his words, maybe Claude's, so a claim in it still needs a source
                block["from"] = "chat"
            for k, extra in enumerate(parts[1:], 1):
                s["blocks"].insert(at + k, {"id": _free(s, f"p{at + k + 20}"), "text": extra, "by": "you", "was": ""})
        if len(text(s)) > state.TEXT_MAX:
            s.update(s["undo"].pop())
            raise state.Refused(f"This is over LinkedIn's limit of {state.TEXT_MAX:,} characters. It is not saved yet: make it shorter.")
        if marks and tiny:
            _same_marks(s, marks)
        _noted(s, f"He typed a line himself: \"{said[:200]}\"" if parts else "He deleted a line himself.")
        s["changed"] = now
    elif do == "text":  # the whole post, as he has it now: what he left alone stays what it was, with its sources
        said = _words(body)
        parts = paragraphs(said)
        if not parts:
            raise state.Refused("Type the text first.")
        if even(said) == text(s):
            return
        keep(s)
        old, s["lines"], s["push"], s["fit"], s["later"] = list(s["blocks"]), {}, None, {}, []
        _build(s, parts, "you")
        left = list(old)
        for b in s["blocks"]:
            like = next((o for o in left if plain(o["text"]) == b["text"]), None)
            near = like or max(left, key=lambda o: _alike(o["text"], b["text"]), default=None)
            if like:
                left.remove(like)
                b.update({k: v for k, v in like.items() if k != "id" or v == "mine" and b["id"] not in ("open", "close")})
                for k in ("from", "how"):
                    if k not in like:
                        b.pop(k, None)
            elif near and _alike(near["text"], b["text"]) >= .4:
                left.remove(near)
                b.update(was=plain(near["text"]), text=remark(b["text"], near["text"]))
            if not like and body.get("chat"):
                b["from"] = "chat"
        _names(s, old)
        _list(s)
        s["wrote_for"], s["wrote_mine"] = s["blocks"][0]["text"], _his_line(s)
        s["done"] = list(dict.fromkeys([*s["done"], "open", "mine", "close"]))  # his text is finished: no question about its parts
        _noted(s, "He put in the whole post as he has changed it himself.")
        s["changed"] = now
    elif do == "correct":  # a number he put right here: for later posts too, or only here
        s["correct"] = None
        return
    elif do == "put":  # words he typed for a line that is no longer there: they stand where it stood
        said, was, after = _words(body), body.get("was"), -1
        if not said:
            raise state.Refused("Type your line first.")
        for before in reversed(s["undo"]):
            at = next((n for n, b in enumerate(before["blocks"]) if plain(b["text"]) == was), -1)
            if at >= 0:
                above = {b["id"] for b in before["blocks"][:at]}
                after = max((n for n, b in enumerate(s["blocks"]) if b["id"] in above), default=0)
                break
        keep(s)
        ends = bool(s["blocks"]) and s["blocks"][-1]["id"] == "close"
        s["blocks"].insert(after + 1 if after >= 0 else len(s["blocks"]) - ends, {"id": _free(s, "p1"), "text": said, "by": "you", "was": ""})
        s["changed"] = now
    elif do == "cut":
        block, old = _block(s, body.get("p")), text(s)
        if len(s["blocks"]) < 2:
            raise state.Refused("This is the only line left.")
        keep(s)
        s["lines"].pop(block["id"], None)
        s["blocks"].remove(block)
        _took_out(s, old)
        _noted(s, f"He deleted this line himself: \"{plain(block['text'])[:160]}\"")
        s["changed"] = now
    elif do == "comment":
        said = _words(body, 1250)
        if isinstance(body.get("was"), str) and body["was"] != s["comment"] and said != s["comment"]:
            raise state.Refused("The first comment changed while you were typing. Your words are still here. Press Save again to use them.")
        if said != s["comment"]:
            keep(s, True)
            s["comment"], s["comment_his"] = said, True
    elif do == "more":
        what = body.get("what")
        if what not in ("open", "close"):
            raise state.Refused("Choose hooks or endings.")
        s["count"] += 1
        s["more"].setdefault(what, s["count"])
        s["said"], s["new"] = "", {}
    elif do in ("undo", "redo"):
        _undo(s) if do == "undo" else _redo(s)
        s["changed"] = now
    elif do == "version":
        _bring(s, body.get("of"))
        s["changed"] = now
    elif do == "auto":
        keep(s)
        s["auto"], s["tried"] = AUTO, False
        s["took"], s["decided"] = [], []
        for name in ("open", "close", "mine"):
            if name not in s["done"]:
                if name == "mine" and c["mine"] is None:
                    c["mine"] = "skip"
                elif name != "mine" and c[name] is None and not s["blocks"]:  # in a text that is here nothing of this changes
                    _took(s, HOOK if name == "open" else CLOSE)
                if not s["blocks"]:
                    s["decided"].append(name)
                _done(s, name)
    elif do == "stronger":
        score, wish = now_score(s), _words(body) if "text" in body else ""
        if "text" in body and not wish:
            raise state.Refused("First write what Claude should change.")
        if wish and s["blocks"] and is_text(wish):
            act(s, {"do": "text", "text": str(body["text"])}, now)
            s["said"] = "Your text is in, word for word. Undo brings the old one back."
            return
        if wish and not s["blocks"]:  # he need not wait for the text to say what he wants of it
            s["later"], s["stopped"], s["failed"], s["said"] = [*s["later"], wish][-4:], False, "", "Claude does this as soon as the text is here."
            return settle(s, now)
        if wish and (s["push"] or s["lines"] or s["fit"]):  # one after the other, and he need not wait to say it
            s["later"], s["said"], s["stopped"] = [*s["later"], wish][-4:], "Claude does this right after the change it is working on.", False
            return settle(s, now)
        if not s["blocks"] or s["push"] or s["lines"] or s["fit"]:
            raise state.Refused(CHANGING)
        if not wish and not score and s["raw"] is None:
            raise state.Refused("Wait until Claude has scored this text.")
        _push(s, wish)
    elif do in ("use", "leave"):  # the better version Claude has ready
        offer = s["offer"]
        if not offer or offer["of"] != digest(text(s)):
            raise state.Refused("The text has changed since, so that version is gone.")
        if s["push"] or s["lines"] or s["fit"]:
            raise state.Refused(CHANGING)
        if do == "use":
            his = _typed(s["blocks"])
            _use(s, offer, now)
            _still_his(s, his)
        s["offer"] = None
    elif do == "stop":
        change = bool(s["blocks"]) and bool(s["push"] or s["lines"] or s["fit"] or s["later"] or s["second"] or s["more"] or s["auto"])
        if s["second"]:  # Continue begins it once more
            s["begun"] -= 1
        unread = str(s["fit"].get("answer") or "") if s["blocks"] else ""
        s["stopped"], s["trouble"], s["second"] = True, "", None
        s["lines"], s["more"], s["push"], s["auto"], s["fit"], s["later"], s["dropped"] = {}, {}, None, 0, {}, [], False
        _at_rest(s)
        if unread:  # his words had not gone in yet, and the question they answer is open again
            c["mine"], s["done"] = None, [q for q in s["done"] if q != "mine"]
            s["said"] = f"Your words did not go in: \"{_short(unread, 160)}\" Say them again if you want them in the post."
        elif change:
            s["said"] = "Claude stopped. The text stays as it is now."
        if change:  # only what was asked for ends. The post he has is as ready as it was, and nothing begins again by itself
            s["stopped"], s["weighed"], s["promised"] = False, True, False
    elif do == "go":
        s["stopped"], s["failed"], s["said"], s["trouble"] = False, "", "", ""
        s["checks"] = {k: v for k, v in s["checks"].items() if v is not None}
        s["scores"] = {k: v for k, v in s["scores"].items() if v is not None}
        s["changed"] = now - QUIET
    elif do == "story":
        if s["blocks"]:
            raise state.Refused("The post is already here.")
        _first(s, paragraphs(s["story"]["hook"] + "\n\n" + s["story"]["story"]) if s.get("notes") else [*paragraphs(s["openings"][_open(s)]), *paragraphs(s["story"]["story"])])
        s["wrote_for"] = s["blocks"][0]["text"]
        s["got"], s["stopped"], s["failed"], s["changed"] = ["openings", "questions"], False, "", now
        s["done"] = ["open", "mine", "close"]
    else:
        raise state.Refused("Something went wrong. Reload this page. Your post is saved.")
    settle(s, now)


def _push(s: dict, wish: str = "") -> None:
    """Claude goes over the whole post: for his wish, or for what the critic holds against it."""
    s["count"] += 1
    s["push"] = {"n": s["count"], "wish": bool(wish), "why": wish or _against(now_score(s) or {}), "of": digest(text(s)), "from": [digest(plain(b["text"])) for b in s["blocks"]], "since": 0.0}
    s["dropped"] = bool(wish) and bool(s["offer"] or (s["second"] or {}).get("best"))
    s["second"], s["weighed"] = None, s["weighed"] or not wish
    if wish:
        s["told"].append(wish)
    s["said"], s["stopped"] = "", False


def reasons(score: dict | None) -> str:
    """Why it has the mark it has, as the critic said it, for the one who answers his question about it."""
    if not score:
        return ""
    weak = score.get("weak") or {}
    marks = ", ".join(f"{k} {v:g}" for k, v in sorted((score.get("marks") or {}).items(), key=lambda m: m[1]))
    return "\n".join("  " + x for x in (marks and f"Its marks, the lowest first: {marks}.", score.get("gate"), score.get("holds"), weak.get("why")) if x)


def _against(score: dict) -> str:
    """What the critic holds against the text, for the one who writes it again."""
    weak = score.get("weak") or {}
    marks = ", ".join(f"{k} {v:g}" for k, v in sorted((score.get("marks") or {}).items(), key=lambda m: m[1]))
    return "\n".join(x for x in (marks and f"His marks, the lowest first: {marks}.", score.get("gate"), score.get("holds"), weak.get("why"),
                                 "Two ways he would write the line he likes least:\n" + "\n".join("- " + b for b in weak["better"]) if weak.get("better") else "") if x) or "It could be more useful to the reader."


def _choose(s: dict, name: str, n: int, now: float) -> None:
    """A hook or a closing question goes in."""
    have = s["openings" if name == "open" else "closings"]
    block, words = next((b for b in s["blocks"] if b["id"] == name), None), have[n]
    if block and block["by"] == "you" and _at(have, block["text"]) < 0:
        have.append(block["text"])  # the one he wrote himself stays in the list, so he can come back to it
    s["choice"][name] = n
    s["lines"].pop(name, None)  # what Claude was doing to the one before is no longer wanted
    s["early"] = s["early"] and name != "open"
    if name == "open" and block and block["text"] != words and (made := _made_for(s, words)):
        s.update(blocks=copy.deepcopy(made["blocks"]), mine_after=made["mine_after"], wrote_for=words, wrote_mine=made["mine"], fit={})
    elif block and block["text"] != words:
        block.update(text=words, by="claude", was="")
        block.pop("how", None)
        if name == "open":
            s["fit"].pop("open", None)
            if not s["own"] and state.words(plain(words)) != state.words(plain(s["wrote_for"])):  # back at the hook it was written with, nothing has to change
                s["fit"]["open"] = ""
    elif s["blocks"] and not block and name == "close":
        s["blocks"].append({"id": "close", "text": words, "by": "claude", "was": ""})
    s["changed"] = now


def _take(s: dict, name: str, words: str) -> None:
    block = _block(s, name)
    block.update(was=plain(block["text"]), text=words, by="claude")
    block.pop("how", None)
    block.pop("from", None)


def _ask_line(s: dict, block: dict, how: str, words: str, asked: bool = False) -> None:
    """`asked`: he pressed a button for exactly this, so Undo takes back the question and nothing before it."""
    s["count"] += 1
    if (now := s["lines"].get(block["id"])) and now["how"] == how == "tell":  # he says one more thing about the same line
        words = f"{now['words'].rstrip('.')}. {words}"
    s["lines"][block["id"]] = {"how": how, "words": words, "n": s["count"], "asked": asked, "of": digest(block["text"])}
    s["said"], s["stopped"] = "", False


def asked_for(s: dict) -> bool:
    return bool(s["push"]) or any(line["asked"] for line in s["lines"].values())


def drawing(s: dict) -> bool:
    """A picture he asked for is being made, and nothing came after that: it is the last thing he did."""
    return bool(s.get("pic")) and s["pic"].get("step") == s["steps"]


def _undo(s: dict) -> None:
    if s["later"] and s["blocks"]:  # the last thing he asked for has not begun yet
        s["later"].pop()
        s["said"] = "Claude leaves out what you asked for last."
        return
    if asked_for(s):  # Claude is at work on something he asked for: that is the last step, and nothing has changed yet
        s["lines"], s["push"] = {k: line for k, line in s["lines"].items() if not line["asked"]}, None
        s["said"] = "Claude stopped. The text is as it was."
        return
    if not s["undo"]:
        raise state.Refused("There is nothing to undo.")
    _swap(s, "undo", "redo")


def _redo(s: dict) -> None:
    if not s["redo"]:
        raise state.Refused("There is nothing to redo.")
    _swap(s, "redo", "undo")


def versions(s: dict) -> list[dict]:
    """The texts this post had before the one it has now, the last one first, each with the time it stood there."""
    out: list[dict] = []
    since, now = s["began"], text(s)
    for u in s["undo"]:
        said, end = text(u), u.get("at") or since
        if u["blocks"] and not u["fit"] and said != now:  # with a "fit" it was on its way to the next one
            if out and out[-1]["text"] == said:
                out[-1]["to"] = end
            else:
                out.append({"text": said, "from": since, "to": end})
        since = end
    return out[::-1]


def _bring(s: dict, of: object) -> None:
    """An earlier text, word for word and in one step. The picture stays the one he has now."""
    have = next((u for u in reversed(s["undo"]) if u["blocks"] and not u["fit"] and digest(text(u)) == of), None)
    if have is None:
        raise state.Refused("That version is not kept any more.")
    have = copy.deepcopy({k: have[k] for k in SAVED if k not in ("shown", "pic_ok")})
    keep(s)
    hidden, subject = s["hidden"], s["moved"]
    s.update(have)
    _exchange(s, subject)
    if s["hidden"] != hidden:
        _shelve(s, [_shelf(s, t) for t in hidden])
    s["lines"], s["push"], s["auto"], s["later"], s["said"] = {}, None, 0, [], "The earlier text is back."
    _noted(s, "He brought an earlier text of this post back.")
    if not s["own"] and any(b["id"] in ("open", "close") and b["by"] != "you" for b in s["blocks"]):
        _list(s)


def _swap(s: dict, take: str, give: str) -> None:
    s[give].append(copy.deepcopy({k: s[k] for k in SAVED}))
    said, shown, comment, hidden, subject = text(s), s["shown"], s["comment"], s["hidden"], s["moved"]
    s.update(s[take].pop())
    _exchange(s, subject)
    if s["hidden"] != hidden:
        _shelve(s, [_shelf(s, t) for t in hidden])
    s["lost"], s["dropped"] = 0, False
    s["steps"] += 1 if take == "redo" else -1
    s["lines"], s["push"], s["auto"], s["took"], s["before"], s["said"] = {}, None, 0, [], None, ""
    if text(s) != said:
        _noted(s, "He pressed Undo, so the text from before that is back." if take == "undo" else "He pressed Redo, so the change is in the text again.")
        if s["talk"]:
            _talked(s, "(he pressed Undo)" if take == "undo" else "(he pressed Redo)", "The text from before that is back." if take == "undo" else "The change is in the text again.")
    elif s["shown"] != shown:  # no word changed, so he reads what did
        out, back = (PICTURES.get((x or [""])[0], "") for x in (shown, s["shown"]))
        s["said"] = (f"You have the {back} from before again." if back else f"The {out} is out again. The post has no picture.") if out else f"The {back} is back." if back else ""
    if not s["own"] and any(b["id"] in ("open", "close") and b["by"] != "you" for b in s["blocks"]):
        _list(s)  # the hook of that text is among his choices again
    if text(s) == said and s["shown"] == shown and s["comment"] != comment:
        s["said"] = "The first comment is as it was before." if take == "undo" else "The first comment is changed again."


def pictured(s: dict, old: list[str], new: list[str], step: int) -> None:
    """His picture is here: one step for Undo at the moment he asked for it. What he changed after that is still his last step."""
    n = max(0, len(s["undo"]) - max(0, s["steps"] - step))
    if n == len(s["undo"]):  # "Claude is making the carousel." was the last word, and it is done
        s["said"] = ""
    before = copy.deepcopy(s["undo"][n] if n < len(s["undo"]) else {k: s[k] for k in SAVED})
    for x in (*s["undo"][n:], *s["redo"], s):
        x["shown"] = list(new)
    s["undo"].insert(n, before | {"shown": list(old)})
    del s["undo"][:-UNDO]
    s["steps"] += 1
    if s["before"]:
        s["before"]["steps"] = s["steps"]


def _claim_keys(block: dict, row: dict) -> list[str]:
    """What he kept, in this line only: under the line's place, and under its words for when the place moves."""
    return [f"{name}|{state.words(row['words'])}" for name in (block["id"], digest(plain(block["text"])))]


def is_kept(s: dict, block: dict, row: dict) -> bool:
    return any(k in s["kept"] for k in _claim_keys(block, row))


def _sentence(said: str, words: str) -> str:
    """The whole sentence these words stand in."""
    return next((x for x in re.split(r"(?<=[.!?])\s+|\n+", said) if words in x), words).strip()


LISTED = "checks|questions|steps|tests|points|things|answers|rules|lines|signs|reasons"


def _off(closing: str, said: str) -> bool:
    """An ending that counts what the text does not have: "Which of the four checks failed?" under a post with three."""
    n = len(re.findall(r"(?m)^\s*\d+[.)] ", said))
    for m in re.finditer(rf"\b(?:of (?:the|these|those|your) (\w+)\b(?: ({LISTED}))?|(\w+) ({LISTED}))\b", closing.lower()):
        word = m[1] or m[3]
        many = COUNT.get(word) or (int(word) if word.isdigit() else 0)
        if many and many != n and not re.search(rf"\b(?:{word}|{many})\b", said.lower()):
            return True
    return False


TONGUES = {k: frozenset(v.split()) for k, v in {
    "en": "the and is are of to that it you your with for not they have has was what", "de": "der die das und ist sind nicht ich sie mit für ein eine einen auf den dem wir haben wenn dass",
    "fr": "le la les et est des une vous pas pour dans que nous avec sur qui au ce", "es": "el los las y es una con por para que no se del su más", "nl": "de het een en is niet ik je met voor van dat op ze zijn"}.items()}


def _tongue(said: str) -> str:
    """The language of a text, by its small words. "" when a line is too short to tell."""
    have = re.findall(r"[^\W\d_]+", said.lower())
    seen = sorted(((sum(w in small for w in have), k) for k, small in TONGUES.items()), reverse=True)
    return seen[0][1] if seen[0][0] > 1 and seen[0][0] > seen[1][0] else ""


def _sorted_out(s: dict) -> None:
    """The hooks and endings he can choose: none twice in nearly the same words, and none that speaks of what the text no longer has."""
    said = text(s)
    mine = _tongue(plain(said))
    for name, what in (("openings", "open"), ("closings", "close")):
        here = next((b["text"] for b in s["blocks"] if b["id"] == what), "")
        old, keeps = s[name], [here] if here else []
        out = []
        for t in old:
            if state.words(plain(t)) == state.words(plain(here)):
                continue
            if (tongue := _tongue(plain(t))) and tongue != mine and mine:  # he had the post in another language for a while
                s["hidden"].append(t)
                if what == "close" and t not in s["quiet"]:
                    s["quiet"].append(t)
                out.append(t)
            elif any(_near(t, k) >= .85 and _alike(t, k) >= .8 for k in keeps) or what == "close" and _off(plain(t), said):
                out.append(t)
            else:
                keeps.append(t)
        if not out:
            continue
        liked = s["openings"][s["best"]] if what == "open" and 0 <= s["best"] < len(old) else ""
        chosen = old[c] if isinstance(c := s["choice"][what], int) and 0 <= c < len(old) else ""
        s[name], s["new"] = [t for t in old if t not in out], {}
        if chosen:
            s["choice"][what] = max(0, _at(s[name], chosen))
        if what == "open":
            s["best"] = _at(s[name], liked) if liked else -1


def _enough(s: dict) -> None:
    """One hook or one ending is no choice: the question about it gets more by itself, once."""
    for name, what, got in (("openings", "open", "openings"), ("closings", "close", "questions")):
        if got in s["got"] and what + "+" not in s["got"] and what not in s["more"] and len(s[name]) < 2 and any(q["q"] == what for q in queue(s)):
            s["count"] += 1
            s["more"][what] = s["count"]
            s["got"].append(what + "+")


def settle(s: dict, now: float) -> None:
    """After every change."""
    _newer(s)
    if s["blocks"] and not s["own"] and not (s["push"] or s["fit"] or s["lines"]):
        _sorted_out(s)
        if not s["stopped"] and not s["failed"] and not approved(s):
            _enough(s)
    if s["later"] and s["blocks"] and not (s["push"] or s["lines"] or s["fit"] or s["stopped"]):  # what he said while it was being written
        wish, s["later"] = " ".join(w.rstrip(".") + "." for w in s["later"]), []
        _push(s, wish)
    _finish(s, now)
    _begin_second(s)


def _newer(s: dict) -> None:
    """He changed the text while Claude was at work on it. Nothing he did is lost: his wish is asked again for the text as it
    stands now, and a better version he did not describe begins again when the new text has its score."""
    blocks = {b["id"]: b for b in s["blocks"]}
    for name, line in list(s["lines"].items()):
        if name not in blocks:
            del s["lines"][name]
        elif line.get("of", digest(blocks[name]["text"])) != digest(blocks[name]["text"]):
            s["count"] += 1
            line.update(n=s["count"], of=digest(blocks[name]["text"]))
    push, whole = s["push"], digest(text(s))
    if not push or push.get("of", whole) == whole:
        return
    if push["wish"]:
        s["count"] += 1
        push.update(n=s["count"], of=whole, since=s["changed"])
        return
    s["push"], s["weighed"], s["tried"], s["raw"] = None, False, False, None
    s["promised"] = not s["own"] and s["begun"] < SECONDS
    s["said"] = " ".join(x for x in (s["said"], "You changed the text, so Claude stopped the version for the old one." + (" It begins again for the new one." if not s["own"] and s["begun"] < SECONDS else "")) if x)


def _vouched(said: str, words: str) -> str:
    """What "It is right" is about: these words with the sentence around them, up to the next figure on each side. He was not asked about that one."""
    whole = _sentence(said, words)
    at = whole.find(words)
    others = [m for m in numbers(whole) if m.end() <= at or m.start() >= at + len(words)]
    start = max((m.end() for m in others if m.end() <= at), default=0)
    return whole[start:min((m.start() for m in others if m.start() > at), default=len(whole))].strip(" ,;:") if at >= 0 else words


def marked_open(s: dict) -> list[str]:
    """The words that are dashed on his screen, for the day he says "fix the two orange ones"."""
    return [f"\"{r['words']}\": {r['why'] or 'no source has this'}" for _, r in problems(s)]


def _against_source(row: dict) -> str:
    return f"{row['words']}\" The source: \"{row['quote'] or row['why']}"


def _finish(s: dict, now: float) -> None:
    """With "Finish it for me" Claude takes its own advice, and says what it took."""
    while s["auto"] and s["blocks"] and not s["lines"] and not s["push"] and not s["fit"]:
        if s["auto"] > 1 and (slips := open_slips(s, False)):
            _spelled(s)
            _took(s, " and ".join(f"\"{x['wrong']}\" is now \"{x['right']}\"" for x in slips[:2]))
            s["auto"] -= 1
            s["changed"] = now - QUIET
            return
        open_now = problems(s)
        fixable = next(((p, r) for p, r in open_now if r["verdict"] == "differs" and r["fix"]), None)
        wider = next(((p, r) for p, r in open_now if r["verdict"] == "differs" and not r["fix"]), None)
        bare = next(((p, r) for p, r in open_now if r["verdict"] == "missing" and not r["at"] and not of_him(s, p, r) and not _picked(s, p, r)), None)  # what a source speaks about is his to decide, and so is what he does or thinks
        if fixable and s["auto"] > 1:
            _take(s, fixable[0], fixable[1]["fix"])
            _took(s, "one line corrected to match its source")
        elif wider and s["auto"] > 1:
            p, row = wider
            _ask_line(s, _block(s, p), "correct", _against_source(row))
            _took(s, "one line corrected to match its source")
            s["auto"] -= 1
            return
        elif bare and s["auto"] > 1:
            p, row = bare
            _ask_line(s, _block(s, p), "unclaim", row["words"])
            _took(s, f"\"{_short(row['words'])}\" is out, because no source has it")
            s["auto"] -= 1
            return
        else:
            score = now_score(s)
            if digest(text(s)) not in s["scores"] or any(digest(b["text"]) not in s["checks"] for b in s["blocks"]):
                return  # the score or a check is on its way
            if not score or score["passes"] or s["auto"] == 1 or s["tried"]:
                s["auto"] = 0
                if left := len(problems(s)):
                    s["said"] = " ".join(x for x in (s["said"], "One line waits for your yes, because only you can know it." if left == 1 else f"{left} lines wait for your yes, because only you can know them.") if x)
                elif not s["took"] and not s["said"]:
                    s["said"] = "Nothing was left to decide. Read it once, then approve it."
                return
            s["tried"] = True
            if s["offer"] and s["offer"]["of"] == digest(text(s)):  # it is here already
                _use(s, s["offer"], now)
                _took(s, BETTER)
            else:
                _push(s)
        s["auto"] -= 1
        s["changed"] = now - QUIET


BETTER = "a better version of the text"
LATER = "later|"  # a claim he skipped with all the questions: still marked in the text, and not asked about again
HOOKS = 5  # hooks he can choose from before he asks for more
MOST = 8  # and after that
CHANGING = "Claude is still changing the text. Try again in a few seconds."


def of_him(s: dict, p: str, row: dict) -> bool:
    """It says what he does, thinks or has lived. No source can settle that, and nobody takes it out for him."""
    return bool(HIMSELF.search(_sentence(plain(_block(s, p)["text"]), row["words"])))


def _picked(s: dict, p: str, row: dict) -> bool:
    """It stands in the opening or comes from the story he picked. Without it the post is another one, so it goes out only when he says so."""
    want = pages.terms(row["words"])
    return p == s["blocks"][0]["id"] or bool(want) and want <= pages.terms(f"{s['story']['hook']} {s['story']['story']}")


def _short(said: str, size: int = 90) -> str:
    said = " ".join(said.split())
    return said if len(said) <= size else said[:size].rsplit(" ", 1)[0] + "…"


def _took(s: dict, what: str) -> None:
    s["took"] = list(dict.fromkeys([*s["took"], what]))


# ---------- what is open, and what the page shows ----------

def now_score(s: dict) -> dict | None:
    return s["scores"].get(digest(text(s))) if s["blocks"] else None


def open_weak(s: dict) -> dict | None:
    score = now_score(s)
    weak = score and score["weak"]
    if not weak:
        return None
    line = next((b for b in s["blocks"] if b["id"] == weak["p"] and digest(b["text"]) == weak["line"]), None)
    better = [t for t in weak["better"] if plain(t) != plain(line["text"])] if line else []
    return dict(weak, better=better) if better else None


def open_slips(s: dict, asked: bool = True) -> list[dict]:
    """`asked`: only those he has not put aside with the other questions. Before he approves he sees the rest once more."""
    out = lambda b: any(k + digest(b["text"]) in s["kept"] for k in ("slip|", *((LATER + "slip|",) if asked else ())))
    return [{"p": b["id"], **x} for b in s["blocks"] if b["id"] not in s["lines"] and not out(b) for x in s["slips"].get(digest(b["text"])) or []]


def _spelled(s: dict) -> None:
    """The typing slips are corrected, and a sentence that stands there twice stays once."""
    for b in {x["p"]: _block(s, x["p"]) for x in open_slips(s, False)}.values():
        new = b["text"]
        for x in s["slips"][digest(b["text"])]:
            new = re.sub(r"(?<!\w)" + re.escape(x["wrong"]) + r"(?!\w)", lambda _m, r=x["right"]: r, new, count=1)
        b.update(was=plain(b["text"]), text=new)
    _once(s)
    _list(s)


def twice(s: dict) -> list[str]:
    """Sentences that stand in the text two times, or nearly. It happens to him when he pastes, and nobody sees it in his own text."""
    out: list[str] = []
    seen: list[str] = []
    for x in (x for b in s["blocks"] for x in _sentences(plain(b["text"])) if len(x.split()) > 5):
        if any(_alike(x, y) >= (.85 if len(x.split()) > 7 else 1) for y in seen):
            out.append(x)
        seen.append(x)
    return list(dict.fromkeys(out))[:3]


def _once(s: dict) -> None:
    """A sentence that stands in the text twice stays where it stood first."""
    for x in twice(s):
        for b in reversed(s["blocks"]):
            parts = ENDED.split(b["text"])
            at = next((n for n in range(len(parts) - 1, -1, -1) if plain(parts[n]).strip() == x), -1)
            if at < 0:
                continue
            left = [p for n, p in enumerate(parts) if n != at]
            if left:
                b.update(was=plain(b["text"]), text=" ".join(p.strip() for p in left))
            elif len(s["blocks"]) > 1:
                s["blocks"].remove(b)
            break


TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*%?")
SPAN = 7  # words in a row that two posts do not share by accident
SHARED = 4  # names and dates of a story that two posts do not share by accident either


def _runs(mine: str, other: str) -> list[tuple[int, str, str]]:
    """Every run of words that stands in both: (its length, as it reads here, as it reads there)."""
    a, b = ([(m[0].lower().replace("’", "'"), m.start(), m.end(), m[0][:1].isupper()) for m in TOKEN.finditer(t)] for t in (mine, other))
    where: dict[tuple, list[int]] = {}
    for j in range(len(b) - 2):
        where.setdefault(tuple(x[0] for x in b[j:j + 3]), []).append(j)
    out, i = [], 0
    while i < len(a) - 2:
        best = at = 0
        for j in where.get(tuple(x[0] for x in a[i:i + 3]), []):
            n = 3
            while i + n < len(a) and j + n < len(b) and a[i + n][0] == b[j + n][0]:
                n += 1
            if n > best:
                best, at = n, j
        if not best:
            i += 1
            continue
        names = sum(1 for x, y in zip(a[i:i + best], a[i + 1:i + best]) if x[3] and y[3])  # "Chief Partner Officer Karl Fahrbach" is one name
        out.append((best - names, mine[a[i][1]:a[i + best - 1][2]], other[b[at][1]:b[at + best - 1][2]]))
        i += best
    return out


COUNTED = re.compile(r"(?i)\b(?:three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty|hundred)\b")


def _fact(run: str) -> bool:
    """A few words with a figure that means something: two of them, or one with a thing it is about. A year alone is no fact."""
    bare = re.sub(r"\b(?:19|20)\d\d\b", "", run)
    if len(COUNTED.findall(bare)) > 1:  # "three days and three nights"
        return True
    return bool(found := re.findall(r"\d[\d.,]*", bare)) and (len(found) > 1 or len(re.sub(r"\D", "", found[0])) > 1 and len([w for w in pages.terms(bare) if not re.search(r"\d", w)]) > 1)


def _marks(said: str) -> set[str]:
    """The names, years and figures of a text: what a story is known by. A man with his title is one name, and it is his last word."""
    return {m[1] for m in re.finditer(r"(?<![.!?:\n])[ (“\"](?:[A-ZÀ-Þ][\w&’'-]* )*([A-ZÀ-Þ][\w&]+)", said)} | set(re.findall(r"\d[\d.,]*\d%?|\d%|\b[A-Z]/\d", said))


def echoes(s: dict, others: list[tuple[str, str]], old: list[tuple[str, str]] = []) -> list[dict]:
    """What this post says in nearly the same words as another one, or a story it tells once more. `others`: (date, text) of the posts around
    this day. `old`: posts from long before, which a reader only remembers by their story and their first line."""
    return _echoes(s, others, old)[:3]


def borrowed(s: dict, blocks: list[dict]) -> str:
    """What a version he did not ask for takes from another day: from a post of his, or from a story he has read there. "" when it stays with its own.
    What the text he has or its own story says already may come back."""
    others = [(str(n), t) for n, t in enumerate(s["around"])]
    own = [{"id": f"o{n}", "text": t} for n, t in enumerate((s["story"]["hook"], *paragraphs(s["story"]["story"]), *told(s))) if t.strip()]
    had = {e["on"] for have in (s["blocks"], own) if have for e in _echoes(dict(s, blocks=have), others)}
    return next((e["words"] for e in _echoes(dict(s, blocks=blocks), others) if e["on"] not in had), "")


def _echoes(s: dict, others: list[tuple[str, str]], old: list[tuple[str, str]] = []) -> list[dict]:
    everything = [_marks(t) for _, t in (*others, *old)] + [_marks(text(s))]
    rare = {w for w in everything[-1] if sum(w in m for m in everything) <= max(2, len(everything) // 4)}
    first = plain(s["blocks"][0]["text"]) if s["blocks"] else ""
    out: list[dict] = []
    for near, (on, said) in [*((True, x) for x in others), *((False, x) for x in old)]:
        if len(rare & _marks(said)) >= SHARED:
            out.append({"on": on, "p": s["blocks"][0]["id"], "words": first, "said": " ".join(paragraphs(said)[0].split())[:320], "story": True})
            continue
        found = []
        for b in s["blocks"] if near else s["blocks"][:1]:
            here = plain(b["text"])
            for n, mine, theirs in _runs(here, said if near else paragraphs(said)[0]):
                if n >= SPAN or near and _fact(mine) and not INVENTED.search(_sentence(here, mine)):
                    found.append((n, {"on": on, "p": b["id"], "words": mine, "said": _sentence(said, theirs)[:320], "story": False}))
        if found:
            out.append(max(found, key=lambda x: x[0])[1])
    return out


def _still_shared(s: dict, line: dict, answer: str) -> list[str]:
    """What a paragraph that was written again still has in the same words as the other post."""
    here, other = plain(answer), next((t for t in s["around"] if line["words"][:60] in " ".join(t.split())), line["words"])
    return [mine for n, mine, _ in _runs(here, other) if n >= SPAN or _fact(mine) and not INVENTED.search(_sentence(here, mine))]


def _echo_key(e: dict) -> str:
    return f"echo|{e['on']}|" + ("story" if e["story"] else state.words(e["words"]))


def echoed(s: dict) -> list[dict]:
    """Those he has not settled, where the words still stand."""
    at = {b["id"]: plain(b["text"]) for b in s["blocks"]}
    return [e for e in s["echo"] if e["p"] in at and e["p"] not in s["lines"] and e["words"] in at[e["p"]] and _echo_key(e) not in s["kept"]]


def since_yes(s: dict) -> list[str]:
    """What came to light after he had approved these words. He pressed before the check was done, and nobody else would tell him."""
    knew = s["knew"]
    if not knew or not approved(s):
        return []
    score = now_score(s)
    return [*(f"\"{x['wrong']}\" looks like a typing slip for \"{x['right']}\"." for x in open_slips(s, False) if x["wrong"] not in knew["slips"]),
            *([score["gate"] or score["holds"]] if score and not score["passes"] and not knew["scored"] and (score["gate"] or score["holds"]) else [])]


def problems(s: dict) -> list[tuple[str, dict]]:
    """Claims without a source, or that say more than it, that he has not settled."""
    return [(b["id"], r) for b in s["blocks"] for r in s["checks"].get(digest(b["text"])) or []
            if r["verdict"] in ("missing", "differs") and not is_kept(s, b, r)]


def queue(s: dict) -> list[dict]:
    """What Claude would like to know, first things first. Everything has an answer already."""
    if s["auto"]:
        return []
    came = "questions" in s["got"]  # a question Claude could not come up with is not asked
    at = {b["id"]: b for b in s["blocks"]}
    open_now = [(p, r) for p, r in problems(s) if p not in s["lines"] and not any(LATER + k in s["kept"] for k in _claim_keys(at[p], r))]
    twice_told = [{"q": "echo", **e} for e in echoed(s) if e["story"]]  # the whole post is in question, so no line of it comes first
    out: list[dict] = twice_told + [{"q": "claim", "p": p, "words": r["words"]} for p, r in sorted(open_now, key=lambda x: x[1]["verdict"] != "differs")]  # what his own files contradict comes before everything, then what nobody can prove
    if slips := open_slips(s):
        out.append({"q": "slips", "all": slips})
    out += [{"q": "echo", **e} for e in echoed(s) if not e["story"]]
    out += [{"q": q} for q in ("open", "mine", "close") if q not in s["done"] and not (
        came and (q == "mine" and not _ask(s) or q == "close" and (not s["closings"] or bool(s.get("notes")) and 0 < len(s["blocks"]) < 4 and s["blocks"][-1]["id"] != "close")) or q == "open" and not s["openings"] and ("openings" in s["got"] or _from_text(s, "openings")))]
    if s["blocks"]:
        weak = open_weak(s)
        score = now_score(s)
        if weak and score and weak["line"] not in s["skipped"] and weak["p"] not in s["lines"] and s["want_weak"]:  # only when he asks: a better line lifted no score
            out.append({"q": "weak", "p": weak["p"], "why": weak["why"], "better": [plain(t) for t in weak["better"]]})
    return out


def steps(s: dict, pace: dict, running: dict[str, float], now: float) -> dict:
    """How far it is, and how long the rest takes by the last runs on this computer. One slow answer makes the rest slow too."""
    usual = lambda kind: float(pace.get(kind) or EXPECT[kind])
    late = max((now - t) / usual(k) for k, t in running.items()) if running else 0.0
    lag = 1.0 if "all" in s["times"] else max(1.0, s["lag"])
    took = lambda kind: usual(kind) * max(lag, late)

    def left(kind: str, done: bool) -> float:
        if done:
            return 0.0
        began = running.get(kind)
        return took(kind) if began is None else max(usual(kind) * lag - (now - began), .2 * (now - began), 1.0)

    here = bool(s["blocks"])
    writing = left("write", here)
    until = 0.0 if here else (0 if s["read_at"] else 1.5) + writing
    facts_done = here and all(digest(b["text"]) in s["checks"] for b in s["blocks"])
    score_done = here and digest(text(s)) in s["scores"]
    facts, score = left("facts", facts_done), left("score", score_done)
    push = s["push"] or {}
    held = bool(push) and not push.get("wish") and now_score(s) is not None  # he sees the new text when the critic has read it too
    change = 0.0 if not push else left("score", False) if "trial" in push else left("stronger", False) + (took("score") if held else 0.0)
    if push or s["fit"]:  # the text that comes is checked and scored like the first one
        facts, score = took("facts"), 0.0 if held else took("score")
    if s["lines"]:  # one line, and what has to follow from it
        follows = not s["own"] and len(s["blocks"]) > 2 and any(x["how"] in ("correct", "unclaim") for x in s["lines"].values())
        change += left("line", False) + (SETTLE + took("fit") if follows else 0.0)
        facts, score = took("facts"), took("score")
    marks = now_score(s)
    if s["auto"] > 1 and not (push or s["tried"] or s["offer"] or (marks or s["before"] or {}).get("passes")):  # "Finish it for me" asks for a better version when the critic is not content: that time is told at once, not added later
        change += (score if marks is None else 0.0) + took("stronger") + took("score")
        facts, score = took("facts"), 0.0
    change += left("fit", not s["fit"]) + (SETTLE if s["fit"] and "fit" not in running else 0.0)
    share = lambda gone, rest: 1.0 if rest <= 0 else round(min(.96, gone / (gone + rest)), 3) if gone > 0 else 0.0
    gone = lambda kind: now - running[kind] + .01 if kind in running else 0.0
    again = "all" in s["times"]  # a later change is checked beside a post that was finished once: its bars stay full
    done = facts_done and score_done and not push and not s["fit"] and not s["lines"]
    return {"text": round(until), "change": round(change), "all": 0 if done else max(1, round(until + change + max(facts, score))), "slow": late > LATE,
            "doing": "" if not here else "score" if facts_done and not score_done else "" if facts_done else "facts",
            "bars": [["Write", 0.0 if not s["read_at"] else share(gone("write"), writing)],
                     ["Check the facts", 1.0 if again else share(gone("facts"), facts) if here else 0.0],
                     ["Score", 1.0 if again else share(gone("score"), score) if here else 0.0]]}


def _stands(s: dict, name: str, have: list[str], chosen: int | None) -> int | None:
    """Which of the choices the text has now. -1 when it has another one, as after he typed his own."""
    block = next((b for b in s["blocks"] if b["id"] == name), None)
    return chosen if not block else _at(have, block["text"])


def _origin(docs: dict, at: str) -> str:
    """What a source paragraph itself says about where it comes from: the last cell of a row, or who said it."""
    blocks = (docs.get(at[:1]) or {}).get("blocks") or []
    b = blocks[int(at[1:])] if at and int(at[1:]) < len(blocks) else {}
    cells = b.get("cells") or []
    said = str(cells[-1] if len(cells) > 1 else b.get("who") or "")
    return said[:160] if re.search(r"[^\W\d_]{2}", said) else ""  # a cell with a bare number names no place


def segments(s: dict, block: dict, docs: dict) -> list[dict[str, Any]]:
    """A line cut where its sources begin and end: {x} for plain words, {x, c} for words a claim stands behind."""
    said, d = plain(block["text"]), digest(block["text"])
    rows = s["checks"].get(d)
    if rows is None:
        parts: list[dict[str, Any]] = []
        at = 0
        for m in MARK.finditer(block["text"]):  # the writer's own marks, until the check is back
            before = block["text"][at:m.start()]
            if before:
                parts.append({"x": before})
            parts.append({"x": m[3], "c": {"state": "unread" if d in s["checks"] else "wait", "at": m[1] + m[2]}})
            at = m.end()
        tail = block["text"][at:]
        return parts + ([{"x": tail}] if tail else [])
    out: list[dict[str, Any]] = []
    at = 0
    for r in sorted(rows, key=lambda r: int(r["from"])):
        start, end = int(r["from"]), int(r["to"])
        if start < at or said[start:end] != r["words"]:  # a mark in the wrong place may go missing. His text never does, and never stands there twice
            continue
        kept = r["verdict"] in ("missing", "differs") and is_kept(s, block, r)
        verdict, why = str(r["verdict"]), r["why"]
        if kept:
            verdict, why = "view", "You kept this. The source says it differently." if r["at"] else "You confirmed this."
        mine = verdict == "missing" and bool(HIMSELF.search(_sentence(said, r["words"])))
        if start > at:
            out.append({"x": said[at:start]})
        out.append({"x": said[start:end], "c": {"state": verdict, "at": r["at"], "hit": r["hit"], "why": why, "fix": plain(r["fix"]), "quote": r["quote"][:320] if verdict == "differs" else "", "from": _origin(docs, r["at"]), **({"his": True} if mine else {})}})
        at = end
    return out + ([{"x": said[at:]}] if at < len(said) else [])


def view(s: dict, docs: dict, partial: dict[str, str], clock: dict) -> dict:
    """Everything the page draws, in one object. `partial` holds the text of the calls that are running."""
    here = bool(s["blocks"])
    arriving: list[str] = []
    own_words = told(s)
    if not here and (raw := partial.get("write")):
        head, cut, body = raw.partition("===")
        arriving = [soft(p) for p in paragraphs(body) if "[[" not in p] if cut else []
        if arriving and his(s)["open"]:
            arriving[0] = plain(his(s)["open"])
    fixes = [tidy(f).rstrip(".") for f in re.findall(r"(?m)^\W*FIX:\s*(.+)\n", partial.get("write") or partial.get("stronger") or "")] or s["fixes"]
    fixing = [f for f in fixes if f not in s["solved"]] if partial.get("write") else []
    lines = {k.split(":")[1]: soft(tidy(v)) for k, v in partial.items() if k.startswith("line:") and v.strip()}
    score = now_score(s)
    c = s["choice"]
    return {
        "date": s["date"], "idea": s["idea_id"], "own": s["own"], "notes": bool(s.get("notes")), "raw": s.get("raw") if here else None, "here": here,
        "state": "failed" if s["failed"] else "stopped" if s["stopped"] else "ready" if here and clock["all"] == 0 and not s["lines"] and not s["push"] and not s["fit"] else "writing",
        "why": s["failed"], "trouble": s["trouble"], "clock": clock, "fixes": fixes[:3], "work": [[f, True] for f in s["solved"]] + [[f, False] for f in fixing[:3]],
        "early": s["early"] and "openings" in s["got"] and len(s["openings"]) > 1 and not s["auto"], "improving": bool(s["push"]), "fitting": bool(s["fit"]), "auto": bool(s["auto"]),
        "story": {"hook": s["story"]["hook"], "body": paragraphs(s["story"]["story"])},
        "arriving": arriving,
        "lines": [{"id": b["id"], "by": b["by"], "picked": b.get("from") == "option", "was": b["was"], "how": b.get("how", ""), "segs": segments(s, b, docs),
                   "busy": s["lines"].get(b["id"], {}).get("how", ""), "soft": lines.get(b["id"], "")} for b in s["blocks"]],
        "length": len(text(s)), "comment": s["comment"], "queue": queue(s),
        "openings": [plain(t) for t in s["openings"]], "best": -1 if here else s["best"], "reason": s.get("best_why", ""), "from_story": _at(s["openings"], s["story"]["hook"]) if here else -1, "closings": [plain(t) for t in s["closings"]],
        "ask": _ask(s), "options": [] if s["moved"] else s["options"], "choice": {"open": _stands(s, "open", s["openings"], _open(s)), "close": _stands(s, "close", s["closings"], c["close"]),
                                                            "mine": c["mine"]["label"] if isinstance(c["mine"], dict) else c["mine"],
                                                            "said": plain(c["mine"]["text"]) if isinstance(c["mine"], dict) else ""},
        "new": s.get("new") or {}, "wants": s["wants"], "answering": "answer" in s["fit"], "open_then": s["open_then"],
        "asked": {"open": "openings" in s["got"] or s["own"], "questions": "questions" in s["got"] or s["own"]}, "more": list(s["more"]),
        "score": None if not score else {k: score[k] for k in ("total", "passes", "holds", "gate")} | {
            "weak": bool(open_weak(s)), "marks": [[NAMED[k], score["marks"][k]] for k in NAMED if k in score["marks"]]},
        "second": "trying" if s["second"] and not approved(s) else "no" if here and s["no_better"] == digest(text(s)) else "",
        "offer": {"total": s["offer"]["score"]["total"], "passes": s["offer"]["score"]["passes"], "fixes": s["offer"]["fixes"],
                  "text": [[plain(b["text"]), digest(plain(b["text"])) not in {digest(plain(x["text"])) for x in s["blocks"]}] for b in s["offer"]["blocks"]]} if s["offer"] and not approved(s) and not (s["push"] or s["lines"] or s["fit"] or s["auto"]) else None,
        "ruled": s["ruled"] if here and s["ruled"] and s["ruled"] in s["said"] else "", "names": in_his_name(s) if here and not approved(s) else [], "slips": open_slips(s, False) if here else [], "twice": twice(s) if here else [], "after": since_yes(s) if here else [], "pic_left": s["pic_left"], "pic_ask": s["pic_ask"] if s["pic_ask"] == s["said"] and not drawing(s) else "", "correct": s["correct"] if here and s["correct"] else None,
        "later": list(s["later"]) if here else [], "late": len(problems(s)), "wish": bool((s["push"] or {}).get("wish")), "asks": bool((s["push"] or {}).get("wish")) and _asks(s["push"]["why"]),
        "unscored": here and digest(text(s)) in s["scores"] and score is None,
        "unchecked": here and any(s["checks"].get(digest(b["text"]), 0) is None for b in s["blocks"]),
        "docs": {k: {x: d.get(x, "") for x in ("kind", "short", "title", "site", "by", "date", "url", "closed")} for k, d in docs.items()},
        "told": own_words, "undo": bool(s["undo"]) or asked_for(s) or drawing(s), "redo": bool(s["redo"]), "took": s["took"], "said": " ".join(x for x in re.split(r"(?<=[.!?])\s+", s["said"]) if "Undo" not in x) if approved(s) else s["said"], "changed": bool(s["said"]) and s.get("news") == s["said"], "said_at": s["said_at"][0] if s["said"] and s.get("said_at", ["", ""])[1] == s["said"] else "", "bar": BAR, "again": "all" in s["times"],
    }
