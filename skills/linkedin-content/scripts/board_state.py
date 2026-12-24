#!/usr/bin/env python3
"""The rules of the week board. Pure functions: no files, no network, no clock.

  apply(board, action, now="", shown=None) -> board     one action from the page, or Refused("plain words")
  apply_settings(settings, action, today="") -> settings
  put_ideas(board, batch, now="") -> board               Claude's ideas, checked whole before anything changes
  set_status / set_doing / take_journal                  Claude's other ways in
  view(board, settings, today, which) -> dict            what the page draws

Every refusal is a sentence he can read. The caller supplies the time, so the same input gives the same output.
"""
from __future__ import annotations

import copy
import datetime as dt
from difflib import SequenceMatcher
import re

VERSION = "3.6.0"
SCHEMA = 1
KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday",
         "sat": "Saturday", "sun": "Sunday"}
STATUSES = ["empty", "ideas", "picked", "writing", "draft_ready", "text_approved", "visual_ready", "ready", "posted"]
AFTER_WRITING = STATUSES[4:]
FUNNELS = ("top", "middle", "bottom")
WEEK_STARTS = ("sun", "mon", "sat")
TEXT_MAX = 3000  # what LinkedIn takes in one post
STALE_MINUTES = 45

# Action type -> the fields it may carry besides "type" and the optional "week".
ACTIONS: dict[str, tuple[str, ...]] = {
    "save_idea": ("day", "text"), "restore": ("key",), "revise_story": ("idea_id", "text"),
    "save_note": ("idea_id", "text"), "choose_format": ("idea_id", "text"), "swap_hook": ("idea_id",),
    "refresh_stories": ("day",), "prepare_day": ("day", "idea_id"),
    "fix_post": ("day", "idea_id"),
    "pick": ("day", "idea_id"), "unpick": ("day",), "move": ("idea_id", "to_day"), "own_idea": ("day", "text"),
    "answer": ("idea_id", "text"), "change_idea": ("idea_id", "text"), "more_ideas": ("day",),
    "pick_recommended": (), "put_back": ("index",), "set_days": ("days", "week_start"), "radar_ok": (),
    "plan_week": ("week",), "write_drafts": (), "posted": ("day",), "not_posted": ("day",), "link_folder": (),
    "retry_job": ("id",), "cancel_job": ("id",),
}
# Actions that become an event for Claude.
EVENT_KINDS = ("plan_week", "more_ideas", "change_idea", "write_drafts", "page_says", "link_folder")
SETTINGS_ACTIONS = ("set_days", "radar_ok")
IDEA_TEXT = ("hook", "why", "why_now", "you_add", "from", "source_url", "format", "funnel", "needs", "answer",
             "moved_from", "changed", "story", "source_date", "locator", "alt_hook", "hook_reason",
             "first_comment", "visual_brief", "private_note", "author_edit", "format_edit", "digest_ref", "topic", "optional_note")
IDEA_FIELDS = ("id",) + IDEA_TEXT + ("state", "recommended", "own", "from_notes", "wish")


class Refused(Exception):
    """An action the rules do not allow. The message is shown to him as it is."""


def default_settings() -> dict:
    return {"schema": 1, "week_start": "sun",
            "days": {"mon": True, "tue": True, "wed": True, "thu": True, "fri": True, "sat": False, "sun": True},
            "radar_ok_until": ""}


# ---------- dates ----------

def unanswered(*parts: str) -> bool:
    """A private question may be displayed alongside a draft, never inside finished copy."""
    return any(re.search(r"\[\s*(?:ask\s+(?!(?:for|about|if|whether|an?|the|your)\b)\w+|needs?\s+from\s+you|[aà]\s+confirmer|confirm|tbd|todo|insert|add\s+(?:the\s+)?(?:links?|url|source)|placeholder)\b", part or "", re.I)
               for part in parts)


FILLER = frozenset("""who whom whose what why where when which how is are was were am be been do does did done can could will would shall should may might must have has had
the a an it its this that these those and or but so if then than i you he she we they me him her us them my your his our their of to in on at for from by with about into not no yes ok okay
hi hello hey test testing asdf qwerty bla blah foo bar please thanks thank something anything nothing everything stuff thing things idea ideas post posts write writing text linkedin one some any more
me again now today tomorrow here there really just maybe hm hmm um uh aha""".split())


def says_nothing(text: str) -> bool:
    """"why?" or "write something": words that name no subject, so nobody could know what the post is about."""
    return not re.search(r"\d", text) and not [w for w in re.findall(r"[^\W\d_]{2,}", text.lower()) if w not in FILLER]


def words(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def private_passages(digest: str) -> list[str]:
    warnings = []
    for line in digest.splitlines():
        if re.search(r"\[[aà] confirmer\]|confirm before posting|confidentiality:", line, re.I):
            warnings.extend(words(q) for q in re.findall(r'["“]([^"”]+)["”]', line) if len(words(q).split()) >= 5)
    return warnings


def flagged(idea: dict, passages: list[str]) -> bool:
    if not passages:
        return False
    copy_text = words(" ".join(idea.get(k, "") for k in ("hook", "story", "alt_hook", "first_comment", "visual_brief")))
    return any(phrase in copy_text for phrase in passages)


def check_stories(ideas: list[dict], digest: str, filename: str) -> None:
    """Check the fresh writer response only. Never rewrite a saved opening or an author's edit."""
    source = words(digest)
    warnings = private_passages(digest)
    bodies = []
    seen = set()
    for label, item in zip("ABC", ideas):
        primary, alternate = item["hook"], item.get("alt_hook", "")
        for opening in (primary, alternate):
            normal = words(opening)
            if not normal or normal in seen:
                raise Refused(f"{label}: write a distinct opening and an alternative.")
            if re.match(r"^[^.!?\n]*\?", opening) or re.match(
                    r"^(?:most partners\b|in today s\b|here s the thing\b|after \d+ years i ve noticed\b)", normal):
                raise Refused(f"{label}: open on a specific decision or cost. Avoid questions and stock phrases.")
            if unanswered(opening):
                raise Refused(f"{label}: resolve the placeholder in the opening.")
            seen.add(normal)
            first = words(opening.strip().splitlines()[0])
            if any(len(part.split()) >= 6 and part in source for part in (first, normal)):
                raise Refused(f"{label}: this opening repeats Radar. Use a consequence from the finished story.")
        optional = item.get("optional_note", "")
        if re.search(r"\b(?:check|confirm|verify)\b.{0,45}\b(?:wording|permission|consent|quote|attribution)\b|before (?:posting|publishing)", optional, re.I):
            raise Refused(f"{label}: keep unverified quotes and permissions out of the story. Remove them or ask in needs.")
        if not item.get("hook_reason", "").strip():
            raise Refused(f"{label}: explain what the reader learns in the opening and the next line.")
        if filename and item.get("digest_ref") != filename:
            raise Refused(f"{label}: name the current Radar file exactly in digest_ref: {filename}.")
        loc = words(item.get("locator", ""))
        if not item.get("source_url", "").startswith(("http://", "https://")) and (len(loc.split()) < 2 or loc in ("your radar", "radar digest", "my notes", "own files")):
            raise Refused(f"{label}: give the file and section or the source URL.")
        if flagged(item, warnings):
            raise Refused(f"{label}: Radar flags this passage for confirmation. Omit it or use a clearly hypothetical example.")
        if unanswered(item.get("visual_brief", "")):
            raise Refused(f"{label}: resolve the unfinished visual before saving.")
        body = words(item.get("story", "")).split()
        if body and any(SequenceMatcher(None, old, body, autojunk=False).ratio() >= .85 for old in bodies):
            raise Refused(f"{label}: this repeats another story. Change the example and decision.")
        if body:
            bodies.append(body)


def parse_date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(text))
    except ValueError:
        raise Refused(f"\"{text}\" is not a date like 2026-11-09.") from None


def week_shift(week_start: str) -> int:
    """How many days before its Monday a week begins: Sunday start 1, Saturday start 2."""
    o = KEYS.index(week_start) if week_start in KEYS else 0
    return 7 - o if o else 0


HOLIDAYS = {"01-01": "New Year's Day", "12-25": "Christmas Day", "12-26": "Boxing Day"}  # the page names the same three (reading.js)


def rests(day: dict, date: str) -> bool:
    """A public holiday on which nothing is planned yet: it is no posting day until he says so."""
    return date[5:] in HOLIDAYS and not day["ideas"]


def monday_for(today: str, week_start: str, which: str = "this") -> str:
    """The Monday that names the week holding today ("this"), the one after ("next"), or a given Monday."""
    if which not in ("this", "next"):
        d = parse_date(which)
        if d.weekday() != 0:
            raise Refused(f"{which} is not a Monday. A week is named by its Monday.")
        return d.isoformat()
    d = parse_date(today) + dt.timedelta(week_shift(week_start))
    monday = d - dt.timedelta(d.weekday())
    return (monday + dt.timedelta(7 if which == "next" else 0)).isoformat()


def day_date(monday: str, key: str, week_start: str) -> str:
    o, s = KEYS.index(key), KEYS.index(week_start)
    return (parse_date(monday) + dt.timedelta(o - (7 if s > 0 and o >= s else 0))).isoformat()


def day_order(week_start: str) -> list[str]:
    s = KEYS.index(week_start)
    return [KEYS[(s + n) % 7] for n in range(7)]


# ---------- shapes ----------

def new_day(monday: str, key: str) -> dict:
    return {"key": key, "date": day_date(monday, key, "mon"), "theme": "", "status": "empty", "post_dir": None,
            "note": "", "ideas": []}


def empty_board(monday: str) -> dict:
    return {"schema": SCHEMA, "week": monday, "settings_ref": ".linkedin-content/settings.json",
            "days": [new_day(monday, k) for k in KEYS], "not_picked": [], "journal_queue": [],
            "doing": {"kind": "", "day": "", "n": 0, "total": 0, "since": ""}, "saved_at": "", "version": VERSION}


def clean_idea(raw: object, where: str) -> dict:
    """One idea in the fixed shape, or Refused naming what is wrong."""
    if not isinstance(raw, dict):
        raise Refused(f"{where}: an idea must be an object with a hook.")
    unknown = sorted(set(raw) - set(IDEA_FIELDS))
    if unknown:
        raise Refused(f"{where}: unknown field \"{unknown[0]}\" in an idea.")
    idea: dict = {"id": ""}
    for f in IDEA_TEXT:
        v = raw.get(f, "")
        if not isinstance(v, str):
            raise Refused(f"{where}: \"{f}\" must be text.")
        if len(v) > TEXT_MAX:
            raise Refused(f"{where}: \"{f}\" is longer than {TEXT_MAX:,} characters.")
        idea[f] = v
    if idea["source_date"]:
        try:
            dt.date.fromisoformat(idea["source_date"])
        except ValueError:
            raise Refused(f"{where}: source_date must be an ISO date.")
    if not idea["hook"].strip():
        raise Refused(f"{where}: an idea needs a hook.")
    if idea["funnel"] not in FUNNELS + ("",):
        raise Refused(f"{where}: funnel must be top, middle or bottom, not \"{idea['funnel']}\".")
    if not isinstance(raw.get("id", ""), str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,40}", raw.get("id", "")):
        raise Refused(f"{where}: an idea id is letters, digits and dashes.")
    idea["id"] = raw.get("id", "")
    idea["state"] = raw.get("state", "open")
    if idea["state"] not in ("open", "picked"):
        raise Refused(f"{where}: state must be open or picked.")
    for f in ("recommended", "own"):
        if not isinstance(raw.get(f, False), bool):
            raise Refused(f"{where}: \"{f}\" must be true or false.")
        idea[f] = raw.get(f, False)
    if raw.get("from_notes"):  # an idea of his own: "yes" when Claude writes the post from it, "no" when it is the post
        if raw["from_notes"] not in ("yes", "no"):
            raise Refused(f"{where}: from_notes must be yes or no.")
        idea["from_notes"] = raw["from_notes"]  # only when he said so, for an approval covers every field of its story
    if raw.get("wish"):  # what he asked for when these stories were looked for: the post answers it too
        if not isinstance(raw["wish"], str) or len(raw["wish"]) > 500:
            raise Refused(f"{where}: wish must be a short text.")
        idea["wish"] = raw["wish"]
    return idea


def _day(board: dict, key: object) -> dict:
    if key not in KEYS:
        raise Refused(f"\"{key}\" is not a day. Use mon, tue, wed, thu, fri, sat or sun.")
    for d in board["days"]:
        if d["key"] == key:
            return d
    d = new_day(board["week"], str(key))
    board["days"].append(d)
    board["days"].sort(key=lambda x: KEYS.index(x["key"]))
    return d


def _find(board: dict, idea_id: object) -> tuple[dict, dict]:
    for d in board["days"]:
        for i in d["ideas"]:
            if i["id"] == idea_id:
                return d, i
    raise Refused("That idea is no longer on the board. Reload the page.")


def pick_of(day: dict) -> dict | None:
    for i in day["ideas"]:
        if i["state"] == "picked":
            return i
    return None


def _settle(day: dict) -> None:
    """Bring a day's status in line with its ideas after a pick, a move or new ideas."""
    if day["status"] == "writing":
        return
    if pick_of(day) is None:
        day["status"] = "ideas" if day["ideas"] else "empty"
        day["post_dir"], day["note"] = None, ""
    elif day["status"] in ("empty", "ideas"):
        day["status"] = "picked"


def _back_to_picked(day: dict) -> None:
    """The pick changed, so a draft written for the old pick no longer counts."""
    day["status"], day["post_dir"], day["note"] = "picked", None, ""


def _not_writing(day: dict) -> None:
    if day["status"] == "writing":
        raise Refused(f"Claude is writing {NAMES[day['key']]} now. Wait until it has finished that day.")


def _text(action: dict, what: str) -> str:
    t = action.get("text")
    if not isinstance(t, str) or not t.strip():
        raise Refused(f"Type {what} first.")
    if len(t) > TEXT_MAX:
        raise Refused(f"That is longer than {TEXT_MAX:,} characters. Shorten it and try again.")
    return t


def _next_id(board: dict, key: str) -> str:
    used = {i["id"] for d in board["days"] for i in d["ideas"]} | {x["idea"].get("id", "") for x in board["not_picked"]}
    n = 1
    while f"{key}-{n}" in used:
        n += 1
    return f"{key}-{n}"


def _journal(board: dict, now: str, what: str, day: str = "", idea_id: str = "", text: str = "") -> None:
    board["journal_queue"].append({"at": now, "what": what, "day": day, "idea_id": idea_id, "text": text})
    del board["journal_queue"][:-300]  # weeks of picking with no draft run: the newest 300 are kept


def check_action(action: object) -> dict:
    """The shape of an action: a known type and only its own fields."""
    if not isinstance(action, dict) or not isinstance(action.get("type"), str):
        raise Refused("That request has no type. Reload the page.")
    kind = action["type"]
    if kind not in ACTIONS:
        raise Refused(f"The board does not know the action \"{kind}\". Reload the page.")
    optional = {"revise_story": {"original", "review_key"}, "save_idea": {"first_comment", "write", "again"}, "refresh_stories": {"text", "write"}, "pick": {"first"}}.get(kind, set())
    unknown = sorted(set(action) - {"type", "week"} - set(ACTIONS[kind]) - optional)
    if unknown:
        raise Refused(f"The action \"{kind}\" has no field \"{unknown[0]}\". Reload the page.")
    missing = [f for f in ACTIONS[kind] if f not in action and f != "week"]
    if missing:
        raise Refused(f"The action \"{kind}\" needs \"{missing[0]}\". Reload the page.")
    return action


# ---------- actions from the page ----------

def apply(board: dict, action: dict, now: str = "", shown: list[str] | None = None) -> dict:
    """One action on a copy of the board. `shown` is the days on screen, for the actions that cover the week."""
    a = check_action(action)
    b = copy.deepcopy(board)
    kind = a["type"]
    days_on = [d for d in b["days"] if shown is None or d["key"] in shown]

    if kind in ("save_idea", "refresh_stories", "prepare_day", "fix_post"):
        day = _day(b, a["day"])
        if kind != "save_idea":  # an idea of his own joins the day and leaves the post being written alone
            _not_writing(day)
        if day["status"] == "posted":
            raise Refused("This post is already marked as posted.")
        if kind == "save_idea":
            text = _text(a, "your idea")
            if a.get("write") == "yes" and says_nothing(text):
                raise Refused("Claude needs a little more to write from. Say in a few words what the post is about.")
            title, _, story = text.partition("\n")
            before = parse_date(a["again"]) if a.get("again") else None  # a post of an earlier day that he uses once more
            idea = clean_idea({"hook": title, "story": story, "from": f"Your post of {before.day} {before:%B}" if before else "Your idea", "own": True,
                               "first_comment": a.get("first_comment", ""), "from_notes": a.get("write", ""), "id": _next_id(b, day["key"])}, "Your idea")
            day["ideas"].append(idea)
            _settle(day)
            _journal(b, now, "own idea", day["key"], idea["id"], text)
        elif kind == "prepare_day":
            chosen = pick_of(day)
            if chosen is None or chosen["id"] != a["idea_id"] or day["status"] != "picked":
                raise Refused("The pick has changed. Check this day again.")
            if unanswered(chosen["hook"], chosen.get("story"), chosen.get("first_comment")):
                raise Refused("Resolve the question in this draft before preparing the post.")
            if chosen.get("needs") and not chosen.get("answer"):
                raise Refused("Answer the question on this story before preparing the post.")
            _journal(b, now, "asked for the drafts", text=day["key"])
        elif kind == "fix_post":
            chosen = pick_of(day)
            if chosen is None or chosen["id"] != a["idea_id"] or not day["post_dir"]:
                raise Refused("The pick has changed. Check this day again.")
            _journal(b, now, "asked Claude to fix the post", day["key"], chosen["id"])
        else:
            _journal(b, now, "asked for three readable stories", day["key"])

    elif kind in ("revise_story", "save_note", "choose_format", "swap_hook"):
        day, idea = _find(b, a["idea_id"])
        _not_writing(day)
        if day["status"] == "posted":
            raise Refused("This post is already marked as posted.")
        text = "" if kind == "swap_hook" else _text(a, "your changes")
        if kind == "swap_hook":  # the other opening takes its place, and the one that stood there is the other one now
            if not idea.get("alt_hook", "").strip():
                raise Refused("This story has no other hook. Reload the page.")
            if day["post_dir"] and idea["state"] == "picked":
                remember(b, day, idea, "Before the other hook")
            idea.update(hook=idea["alt_hook"], alt_hook=idea["hook"], hook_reason="")
        elif kind == "revise_story":
            current = idea["hook"] + ("\n" + idea["story"] if idea.get("story") else "")
            if "original" in a and a["original"] != current:
                raise Refused("This story changed while you were editing. Copy your edits before reloading.")
            title, _, body = text.partition("\n")
            if not title.strip():
                raise Refused("Put the opening line first.")
            remember(b, day, idea, "Before edit")
            idea.update(hook=title, story=body, author_edit="yes")
        elif kind == "save_note":
            if day["post_dir"] and idea["state"] == "picked":
                remember(b, day, idea, "Before note")
            idea["private_note"] = text
        else:
            if text not in ("carousel", "infographic", "post", "text"):
                raise Refused("Choose text only, an image, a carousel or an infographic.")
            if day["post_dir"] and idea["state"] == "picked":
                remember(b, day, idea, "Before format change")
            idea["format"] = text
            idea["format_edit"] = "yes"
        if idea["state"] == "picked":
            _back_to_picked(day)
        _journal(b, now, kind, day["key"], idea["id"])

    elif kind == "restore":
        row = next((r for r in b.get("history", []) if r.get("key") and r["key"] == a["key"]), None)
        if row is None:
            raise Refused("That version is no longer in Saved stories. Reload the page.")
        day = _day(b, row["day"])
        if not any(same_story(i, row["idea"]) for i in day["ideas"]):
            idea = copy.deepcopy(row["idea"])
            idea.update(id=_next_id(b, day["key"]), state="open", recommended=False, moved_from="")
            day["ideas"].append(idea)
            _settle(day)
            _journal(b, now, "restored", day["key"], idea["id"], idea["hook"])

    elif kind == "pick":
        day = _day(b, a["day"])
        _not_writing(day)
        idea = next((i for i in day["ideas"] if i["id"] == a["idea_id"]), None)
        if idea is None:
            raise Refused(f"That idea is not on {NAMES[day['key']]} any more. Reload the page.")
        if a.get("first") and pick_of(day):  # "Let Claude pick", and he has told his own story for this day in the meantime
            raise Refused(f"{NAMES[day['key']]} got its story a moment ago, so it stays as it is.")
        if idea["state"] != "picked":
            previous = pick_of(day)
            if previous:
                remember(b, day, previous, "Previous pick")
            for i in day["ideas"]:
                i["state"] = "open"
            idea["state"] = "picked"
            _back_to_picked(day)
        _journal(b, now, "picked", day["key"], idea["id"], idea["hook"])

    elif kind == "unpick":
        day = _day(b, a["day"])
        _not_writing(day)
        idea = pick_of(day)
        if idea is None:
            raise Refused(f"Nothing is picked on {NAMES[day['key']]}.")
        remember(b, day, idea, "Pick removed")
        idea["state"] = "open"
        _settle(day)
        _journal(b, now, "pick removed", day["key"], idea["id"], idea["hook"])

    elif kind == "move":
        src, idea = _find(b, a["idea_id"])
        dst = _day(b, a["to_day"])
        if src["key"] == dst["key"]:
            raise Refused(f"It is already on {NAMES[dst['key']]}.")
        _not_writing(src)
        _not_writing(dst)
        src["ideas"].remove(idea)
        origin = idea["moved_from"] or src["key"]
        idea["moved_from"] = "" if origin == dst["key"] else origin
        if idea["state"] == "picked":
            if pick_of(dst) is not None:
                idea["state"] = "open"
            elif src["status"] in AFTER_WRITING and src["status"] != "posted":
                # What was written for this pick goes with it: a draft stays usable on its new day.
                dst["status"], dst["post_dir"], dst["note"] = src["status"], src["post_dir"], src["note"]
            else:
                _back_to_picked(dst)
        dst["ideas"].insert(0, idea)
        _settle(src)
        _settle(dst)
        _journal(b, now, "moved", dst["key"], idea["id"], f"{src['key']} to {dst['key']}")

    elif kind == "own_idea":
        day = _day(b, a["day"])
        _not_writing(day)
        if day["status"] == "posted":
            raise Refused(f"{NAMES[day['key']]} is marked as posted. Press \"Not posted after all\" first, then add your idea.")
        text = _text(a, "your idea")
        for i in day["ideas"]:
            i["state"] = "open"
        idea = clean_idea({"hook": text, "from": "you", "why": "Your own idea. It wins over the suggestions.",
                           "why_now": "You added it.", "you_add": "Everything: it is yours."}, "Your idea")
        idea.update({"id": _next_id(b, day["key"]), "state": "picked", "own": True})
        day["ideas"].insert(0, idea)
        _back_to_picked(day)
        _journal(b, now, "own idea", day["key"], idea["id"], text)

    elif kind == "answer":
        day, idea = _find(b, a["idea_id"])
        idea["answer"] = _text(a, "your answer")
        _journal(b, now, "answered", day["key"], idea["id"], idea["answer"])

    elif kind == "change_idea":
        day, idea = _find(b, a["idea_id"])
        _not_writing(day)
        _journal(b, now, "asked to change an idea", day["key"], idea["id"], _text(a, "how to change it"))

    elif kind == "more_ideas":
        day = _day(b, a["day"])
        _not_writing(day)
        # The ideas he has stay on the day until the new ones arrive; put_ideas sets them aside then.
        _journal(b, now, "asked for three other ideas", day["key"])

    elif kind == "pick_recommended":
        done = []
        for day in days_on:
            if day["status"] == "writing" or pick_of(day) is not None or not day["ideas"]:
                continue
            idea = next((i for i in day["ideas"] if i["recommended"] and not i["moved_from"]), day["ideas"][0])
            idea["state"] = "picked"
            _back_to_picked(day)
            done.append(day["key"])
        if not done:
            raise Refused("Every day with ideas already has a pick.")
        _journal(b, now, "picked the recommended ideas", text=", ".join(done))

    elif kind == "put_back":
        n = a["index"]
        if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(b["not_picked"]):
            raise Refused("That idea is no longer in the list. Reload the page.")
        day = _day(b, b["not_picked"][n]["day"])
        _not_writing(day)
        idea = b["not_picked"].pop(n)["idea"]
        idea["state"], idea["recommended"] = "open", False
        day["ideas"].append(idea)
        _settle(day)
        _journal(b, now, "put back", day["key"], idea["id"], idea["hook"])

    elif kind == "set_days":
        check_days(a["days"], a["week_start"])
        _journal(b, now, "posting days changed", text=" ".join(k for k in KEYS if a["days"][k]) + f", week starts {a['week_start']}")

    elif kind == "radar_ok":
        _journal(b, now, "carried on with an older Radar digest")

    elif kind == "plan_week":
        if not isinstance(a["week"], str):
            raise Refused("Plan my week needs the week. Reload the page.")
        _journal(b, now, "asked to plan the week", text=a["week"])

    elif kind == "write_drafts":
        # One day may be written while another is asked for: each day is its own job.
        todo = [d["key"] for d in days_on if d["status"] == "picked"]
        if not todo:
            raise Refused("Pick an idea first.")
        _journal(b, now, "asked for the drafts", text=", ".join(todo))

    elif kind == "posted":
        day = _day(b, a["day"])
        _not_writing(day)
        if pick_of(day) is None:
            raise Refused(f"{NAMES[day['key']]} has no picked post to mark as posted.")
        if day["status"] == "posted":
            raise Refused(f"{NAMES[day['key']]} is already marked as posted.")
        day["status"] = "posted"
        _journal(b, now, "posted", day["key"], pick_of(day)["id"])

    elif kind == "not_posted":
        day = _day(b, a["day"])
        if day["status"] != "posted":
            raise Refused(f"{NAMES[day['key']]} is not marked as posted.")
        day["status"] = "ready" if day["post_dir"] else "picked"
        _journal(b, now, "not posted after all", day["key"])

    elif kind == "link_folder":
        _journal(b, now, "asked to link a folder")

    elif kind in ("retry_job", "cancel_job"):
        if not isinstance(a["id"], int) or isinstance(a["id"], bool):
            raise Refused("That request names no job. Reload the page.")

    b["saved_at"], b["version"] = now, VERSION
    return b


def _first_day(idea: dict, key: str, dest: str) -> str:
    """The weekday a story was found for, when it stands on another one now."""
    first = idea.get("moved_from") or key
    home = first == dest and (dest != key or idea.get("moved_from"))  # the same weekday of another week and back again
    return "" if home else first


def swap_picks(board: dict, key: str, other: dict, dest: str, idea_id: str, partner_id: str, now: str):
    """Swap exactly the two visible picks, preserving the unchosen cards on both days."""
    left = copy.deepcopy(board)
    right = left if board is other else copy.deepcopy(other)
    a, b = _day(left, key), _day(right, dest)
    x, y = pick_of(a), pick_of(b)
    if a is b or not x or not y or x["id"] != idea_id or y["id"] != partner_id:
        raise Refused("The picks changed. Check both dates before swapping.")
    for day in (a, b):
        _not_writing(day)
        if day["status"] == "posted":
            raise Refused("An already posted story must stay on its original date.")
    if left is not right:
        x["id"], y["id"] = _next_id(right, dest), _next_id(left, key)
    x["moved_from"], y["moved_from"] = _first_day(x, key, dest), _first_day(y, dest, key)
    a["ideas"][a["ideas"].index(x)], b["ideas"][b["ideas"].index(y)] = y, x
    for field in ("status", "post_dir", "note"):
        a[field], b[field] = b[field], a[field]
    for changed, day, pick in ((left, key, y), (right, dest, x)):
        changed.update(saved_at=now, version=VERSION)
        _journal(changed, now, "swapped", day, pick["id"])
    return left, right


def move_between(board: dict, key: str, other: dict, dest: str, idea_id: str, now: str) -> tuple[dict, dict]:
    src, dst = _day(board, key), _day(other, dest)
    pick = pick_of(src)
    if not pick or pick["id"] != idea_id or pick_of(dst) or src["status"] == "posted":
        raise Refused("Choose a current pick and a day without a pick.")
    _not_writing(src)
    _not_writing(dst)
    if board is other:
        moved = apply(board, {"type": "move", "idea_id": idea_id, "to_day": dest}, now)
        return moved, moved
    left, right = copy.deepcopy(board), copy.deepcopy(other)
    a, b = _day(left, key), _day(right, dest)
    idea = a["ideas"].pop(a["ideas"].index(pick))
    idea.update(id=_next_id(right, dest), moved_from=_first_day(idea, key, dest))
    b["ideas"].insert(0, idea)
    b.update(status=a["status"], post_dir=a["post_dir"], note=a["note"])
    _settle(a)
    for changed in (left, right):
        changed.update(saved_at=now, version=VERSION)
    _journal(left, now, "moved out", key, idea_id, right["week"])
    _journal(right, now, "moved in", dest, idea["id"], left["week"])
    return left, right


def remember(board: dict, day: dict, idea: dict, label: str) -> None:
    history = board.setdefault("history", [])
    history.append({"day": day["key"], "idea": copy.deepcopy(idea), "label": label, "status": day["status"], "note": day.get("note", ""),
                    "post_dir": day.get("post_dir") if idea["state"] == "picked" else None})
    del history[:-100]


def same_story(one: dict, two: dict) -> bool:
    """The same words, notes and format. Where a card stands on the board does not count."""
    place = ("id", "state", "recommended", "moved_from")
    return {k: v for k, v in one.items() if k not in place} == {k: v for k, v in two.items() if k not in place}


def bring_back(board: dict, key: str, intact) -> None:
    """A story picked again, unchanged since its post was written, gets that post back instead of a new writing job.
    intact(row) says whether the post folder still holds the post that was saved with that version."""
    day = _day(board, key)
    idea = pick_of(day)
    if not idea or day["status"] != "picked":
        return
    for row in reversed(board.get("history", [])):
        if row["day"] == key and row.get("post_dir") and row.get("status") in AFTER_WRITING and same_story(row["idea"], idea) and intact(row):
            day["status"], day["post_dir"], day["note"] = row["status"], row["post_dir"], row.get("note", "")
            return


def _set_aside(board: dict, day: dict) -> None:
    """Ideas he did not pick and did not write leave the day; they stay in the list under the board."""
    keep = [i for i in day["ideas"] if i["state"] == "picked" or i["own"] or i.get("author_edit") or i.get("format_edit") or i.get("private_note") or i.get("answer")]
    for i in day["ideas"]:
        if i not in keep:
            board["not_picked"].append({"day": day["key"], "idea": i})
    day["ideas"] = keep


def check_days(days: object, week_start: object) -> None:
    if not isinstance(days, dict) or set(days) != set(KEYS) or not all(isinstance(v, bool) for v in days.values()):
        raise Refused("The posting days must say yes or no for each of the seven days.")
    if not any(days.values()):
        raise Refused("Keep at least one posting day.")
    if week_start not in WEEK_STARTS:
        raise Refused("The week starts on Sunday, Monday or Saturday.")


def apply_settings(settings: dict, action: dict, today: str = "") -> dict:
    """The two actions that change his settings and not the week."""
    a = check_action(action)
    s = copy.deepcopy(settings)
    if a["type"] == "set_days":
        check_days(a["days"], a["week_start"])
        s["days"] = {k: a["days"][k] for k in KEYS}
        s["week_start"] = a["week_start"]
    elif a["type"] == "radar_ok":
        s["radar_ok_until"] = (parse_date(today) + dt.timedelta(7)).isoformat() if today else ""
    return s


def clean_settings(raw: object) -> dict:
    """Settings read from disk, with anything odd replaced by the default."""
    s = default_settings()
    if isinstance(raw, dict):
        if raw.get("week_start") in WEEK_STARTS:
            s["week_start"] = raw["week_start"]
        if isinstance(raw.get("days"), dict):
            for k in KEYS:
                if isinstance(raw["days"].get(k), bool):
                    s["days"][k] = raw["days"][k]
        if isinstance(raw.get("radar_ok_until"), str):
            s["radar_ok_until"] = raw["radar_ok_until"]
    return s


# ---------- Claude's way in ----------

def put_ideas(board: dict, batch: object, now: str = "", refresh: frozenset[str] = frozenset()) -> dict:
    """An IdeasBatch, checked whole. An idea whose id is already on the board replaces that idea where it is
    (that is how "change this idea" is answered). Otherwise the day's unpicked ideas are set aside and the
    new ones take their place."""
    if not isinstance(batch, dict) or set(batch) - {"week", "days"}:
        raise Refused("The batch must be {\"week\": \"<monday>\", \"days\": {...}} and nothing else.")
    if batch.get("week") != board["week"]:
        raise Refused(f"The batch is for week {batch.get('week')!r}, the board is for {board['week']}.")
    if not isinstance(batch.get("days"), dict) or not batch["days"]:
        raise Refused("The batch has no days.")
    b = copy.deepcopy(board)
    for key, entry in batch["days"].items():
        if key not in KEYS:
            raise Refused(f"\"{key}\" is not a day. Use mon, tue, wed, thu, fri, sat or sun.")
        if not isinstance(entry, dict) or set(entry) - {"theme", "ideas"}:
            raise Refused(f"{key}: a day is {{\"theme\": \"...\", \"ideas\": [...]}} and nothing else.")
        if not isinstance(entry.get("theme", ""), str) or len(entry.get("theme", "")) > 200:
            raise Refused(f"{key}: the theme must be a short text.")
        ideas = entry.get("ideas")
        if not isinstance(ideas, list) or not 1 <= len(ideas) <= 6:
            raise Refused(f"{key}: give one to six ideas, three for a planned day.")
        day = _day(b, key)
        if day["status"] == "writing":
            raise Refused(f"{key}: Claude is writing {NAMES[key]} now; its ideas cannot change.")
        cleaned = [clean_idea(raw, f"{key}, idea {n + 1}") for n, raw in enumerate(ideas)]
        if day["status"] == "posted":
            raise Refused("This post is already marked as posted.")
        if key in refresh:
            if len(cleaned) != 3 or len({i["hook"].strip().casefold() for i in cleaned}) != 3:
                raise Refused("Give three distinct stories for this date.")
            bodies = [" ".join(i["story"].casefold().split()) for i in cleaned if i["story"].strip()]
            if len(bodies) != len(set(bodies)):
                raise Refused("Each story needs its own text, not just a different opening.")
            for idea in cleaned:
                if unanswered(idea["hook"], idea["story"], idea["first_comment"]):
                    raise Refused("Leave the question in needs and keep it out of the story.")
                if len(idea["story"]) + len(idea["hook"]) + 1 > TEXT_MAX:
                    raise Refused("The opening and story must fit in the editor.")
                if len(idea["story"].strip()) < 100 and not idea["needs"].strip():
                    raise Refused("Write the story before asking for a pick, or flag the missing detail.")
                if not idea["from"].strip() or not (idea["source_url"].startswith(("https://", "http://")) or idea["locator"].strip()):
                    raise Refused("Name the source and give its URL or exact location.")
                # A refreshed suggestion must never act like an edit to a saved pick.
                idea["id"] = ""
                idea["author_edit"] = idea["format_edit"] = idea["private_note"] = idea["answer"] = ""
        on_board = {i["id"]: (d, i) for d in b["days"] for i in d["ideas"]}
        fresh = [i for i in cleaned if not (i["id"] and i["id"] in on_board)]
        for i in cleaned:
            if i["id"] and i["id"] in on_board:
                home, old = on_board[i["id"]]
                if home["key"] != key:
                    raise Refused("That idea belongs to a different day.")
                if old.get("author_edit") or old.get("format_edit") or old.get("private_note"):
                    raise Refused("Preserve the author’s version. Add a new idea without an id.")
                i["state"], i["own"], i["moved_from"] = old["state"], old["own"], old["moved_from"]
                i["answer"] = i["answer"] or old["answer"]
                home["ideas"][home["ideas"].index(old)] = i
        if fresh:
            _set_aside(b, day)
            if not any(i["recommended"] for i in fresh):
                fresh[0]["recommended"] = True
            for i in fresh:
                i["state"], i["own"] = "open", False
                if not i["id"] or i["id"] in on_board:
                    i["id"] = ""
                day["ideas"].append(i)
                i["id"] = i["id"] or _next_id(b, key)
        if "theme" in entry and entry["theme"]:
            day["theme"] = entry["theme"]
        _settle(day)
    ids = [i["id"] for d in b["days"] for i in d["ideas"]]
    if len(ids) != len(set(ids)):
        raise Refused("Two ideas in the batch share an id.")
    b["saved_at"], b["version"] = now, VERSION
    return b


def set_status(board: dict, day_key: str, status: str, post_dir: str | None = None, note: str | None = None,
               now: str = "") -> dict:
    if status not in STATUSES:
        raise Refused(f"\"{status}\" is not a status. Use one of: {', '.join(STATUSES)}.")
    b = copy.deepcopy(board)
    day = _day(b, day_key)
    if status not in ("empty", "ideas") and pick_of(day) is None:
        raise Refused(f"{NAMES[day['key']]} has no picked idea, so it cannot be \"{status}\".")
    if status == "ready":
        chosen = pick_of(day)
        if ((chosen.get("needs") and not chosen.get("answer")) or
                unanswered(chosen["hook"], chosen.get("story"), chosen.get("first_comment"))):
            raise Refused("Resolve the question in this draft before marking it ready.")
    if post_dir is not None:
        parts = post_dir.replace("\\", "/").strip("/").split("/")
        if parts[0] != "posts" or len(parts) < 2 or any(p in ("", ".", "..") for p in parts):
            raise Refused("The post folder must be inside posts/, for example posts/2026-11-09-slug.")
        day["post_dir"] = "/".join(parts)
    if note is not None:
        if len(note) > 200:
            raise Refused("The note must be short.")
        day["note"] = note
    elif status != "picked":
        day["note"] = ""
    day["status"] = status
    b["saved_at"], b["version"] = now, VERSION
    return b


def set_doing(board: dict, kind: str, day: str = "", n: int = 0, total: int = 0, now: str = "") -> dict:
    if not re.fullmatch(r"[a-z][a-z_ -]{0,39}", kind or ""):
        raise Refused("Say what Claude is doing in one or two plain lowercase words, or \"idle\".")
    if day and day not in KEYS:
        raise Refused(f"\"{day}\" is not a day. Use mon, tue, wed, thu, fri, sat or sun.")
    if not (isinstance(n, int) and isinstance(total, int) and 0 <= n <= 99 and 0 <= total <= 99):
        raise Refused("The counts must be small whole numbers.")
    b = copy.deepcopy(board)
    if kind == "idle":
        b["doing"] = {"kind": "", "day": "", "n": 0, "total": 0, "since": ""}
    else:
        b["doing"] = {"kind": kind, "day": day, "n": n, "total": total, "since": now}
    b["saved_at"], b["version"] = now, VERSION
    return b


def take_journal(board: dict, now: str = "") -> tuple[dict, list]:
    b = copy.deepcopy(board)
    lines, b["journal_queue"] = b["journal_queue"], []
    b["saved_at"] = now
    return b, lines


def recover(board: dict, now: str, live: tuple[str, ...] | set[str] = ()) -> dict:
    """A day left "writing" by a run that stopped goes back to picked, marked "not finished". A day in `live`
    has a job that is still in work, so it is left alone."""
    writing = [d for d in board["days"] if d["status"] == "writing" and d["key"] not in live]
    doing = board["doing"]
    if not writing and not doing["kind"]:
        return board
    # With no day being written, a "doing" that nobody has renewed for a long time is a run that stopped
    # (planning, new ideas): it is cleared, so the board offers its buttons again.
    stale = not doing["kind"]
    if not stale and doing["since"] and now:
        try:
            # both are local clock times; as moments in time they differ by what really passed, clock change or not
            age = dt.datetime.fromisoformat(now).astimezone() - dt.datetime.fromisoformat(doing["since"]).astimezone()
            stale = age > dt.timedelta(minutes=STALE_MINUTES)
        except ValueError:
            stale = True
    if not stale:
        return board
    b = copy.deepcopy(board)
    for d in b["days"]:
        if d["status"] == "writing" and d["key"] not in live:
            d["status"], d["note"] = "picked", "not finished"
    b["doing"] = {"kind": "", "day": "", "n": 0, "total": 0, "since": ""}
    return b


# ---------- the 1.8.0 week file ----------

OLD_STATUS = {"planned": "picked", "texts shown": "draft_ready", "text picked": "text_approved",
              "visuals shown": "visual_ready", "ready": "ready", "published": "posted"}


def _old_hook(cell: str) -> tuple[str, bool]:
    """The line to show for a 1.8.0 idea cell, and whether it was still "(to pick)"."""
    text = cell.strip()
    to_pick = text.lower().startswith("(to pick)")
    if to_pick:
        text = text[9:].strip()
    m = re.search(r"Hook:\s*\"([^\"]+)\"", text) or re.match(r"\"([^\"]+)\"", text)
    return (m.group(1) if m else text)[:TEXT_MAX], to_pick


def from_old_week(monday: str, rows: list[dict], not_picked: list[dict], post_dirs: dict[str, str]) -> dict:
    """A board built from a 1.8.0 week table. rows: {day, label, idea, funnel, format, status}."""
    b = empty_board(monday)
    for r in rows:
        key = str(r.get("day", ""))[:3].lower()
        if key not in KEYS or not str(r.get("idea", "")).strip():
            continue
        day = _day(b, key)
        hook, to_pick = _old_hook(str(r["idea"]))
        low = str(r.get("status", "")).lower()
        status = next((new for old, new in OLD_STATUS.items() if low.startswith(old)), "picked")
        funnel = str(r.get("funnel", "")).strip().lower()
        idea = clean_idea({"hook": hook, "why": str(r["idea"]).strip()[:TEXT_MAX], "from": "your 1.8.0 week plan",
                           "format": str(r.get("format", "")).strip()[:TEXT_MAX],
                           "funnel": funnel if funnel in FUNNELS else ""}, key)
        idea.update({"id": _next_id(b, key), "state": "open" if to_pick else "picked", "recommended": True})
        day["theme"] = str(r.get("label", "")).strip()[:200]
        day["ideas"].append(idea)
        day["status"] = "ideas" if to_pick else status
        if not to_pick and status != "picked":
            day["post_dir"] = post_dirs.get(day["date"])
    for x in not_picked:
        key = str(x.get("day", ""))[:3].lower()
        if key not in KEYS or not str(x.get("idea", "")).strip():
            continue
        day = _day(b, key)
        hook, _ = _old_hook(str(x["idea"]))
        idea = clean_idea({"hook": hook, "why": str(x["idea"]).strip()[:TEXT_MAX], "from": "your 1.8.0 week plan"}, key)
        idea["id"] = _next_id(b, key)
        day["ideas"].append(idea)
        _settle(day)
    return b


# ---------- what the page draws ----------

def view(board: dict, settings: dict, today: str, which: str) -> dict:
    """The board as the page shows it: his posting days in his order, and mid-week only the days left."""
    v = copy.deepcopy(board)
    start = settings["week_start"]
    by_key = {d["key"]: d for d in v["days"]}
    days = []
    for key in day_order(start):
        if not settings["days"].get(key):
            continue
        d = by_key.get(key) or new_day(v["week"], key)
        d["date"] = day_date(v["week"], key, start)
        d["today"] = d["date"] == today
        if which == "this" and d["date"] < today:
            continue  # a day that has gone by; today stays, it may still be posted
        days.append(d)
    v["days"] = days
    mix = {f: 0 for f in FUNNELS}
    for d in days:
        p = pick_of(d)
        if p and p["funnel"] in mix:
            mix[p["funnel"]] += 1
    v.update({"settings": settings, "mix": mix, "today": today, "which": which})
    return v
