"""The same post, worked on from the chat: "make line 3 shorter", "take the second hook", "undo that", "move it to Monday".

One command does what a button on the page does, through the same rules, so the page and the chat never hold two
versions. `chat_post` runs one command and answers with the post as it stands. Printing and waiting is board_cli.py.
Approving is not here: only he does that, on the page.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import math
import re
from difflib import get_close_matches
from typing import Any

import board_state as state
import board_store as store
import live_desk
import live_post as live

WEEKS = {"week": "this", "this week": "this", "next": "next", "next week": "next"}
DAYS = {name: key for key, full in state.NAMES.items() for name in (key, full.lower(), full.lower()[:4], full.lower()[:5])}
DAYS |= dict(zip(("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"), ("mon", "tue", "wed", "thu", "fri", "sat", "sun")))
NEAR = {"today": 0, "tomorrow": 1, "yesterday": -1, "tmrw": 1, "aujourd'hui": 0, "demain": 1, "hier": -1}
WRITTEN = [*(full.lower() for full in state.NAMES.values()), "today", "tomorrow", "yesterday"]  # "thrusday" is one of these
KINDS = {"image": "post", "picture": "post", "single": "post", "post": "post", "carousel": "carousel", "infographic": "infographic", "none": "text", "no": "text", "keep": "keep", "stop": "stop", "better": "better"}
EDITS = ("tell", "words", "add", "cut", "hooks", "hook", "endings", "ending", "undo", "redo", "version", "picture", "comment", "better", "stop")
VERBS = ("show", "texts", "versions", "past", "stories", "prepare", "write", "pick", "own", "move", "posted", "notposted", "remove", "off", "rule", "norule", *EDITS)
NO_LINK = ("Claude's link to the board is not open in this session, so the board cannot ask for the change. Write the new words yourself, "
           "inside his rules and with facts from his sources only, and put them in with: post {day} words --line N \"<the whole new line>\"")
FRESH = ("tell", "add", "better", "undo", "redo", "version", "stop")  # what these say about the post is new, also when the words are the same as before
QUESTION = re.compile(r"(?i)\W*(?:and |so |but |ok(?:ay)?,? )?(?!(?:how|what) about\b|why not\b|when(?:ever)? (?:it|you|I|we|there)\b|where(?:ver)? (?:it|you|I|we|there) (?!\w+ from)[^?]*$|who(?: the \w+)? cares\b)(?:which|who|whose|what|where|when|why|how)\b")
ALIKE = re.compile(r"(?i)\b(?:less|not so|too|so) (?:alike|similar|close)\b|\bmore different\b")
HOLIDAYS = state.HOLIDAYS
NAMED = re.compile(r"(?i)(?<![\w])(" + "|".join(x for full in state.NAMES.values() for x in (full,)) + r"|christmas(?: day| eve)?|boxing day|new year(?:'s|’s)?(?: day| eve)?|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|weihnachten|"
                   r"lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|no[eë]l)s?(?![\w])")
MONTHS = {"jan": 1, "feb": 2, "fev": 2, "mar": 3, "apr": 4, "avr": 4, "may": 5, "mai": 5, "jun": 6, "juin": 6, "jul": 7, "juil": 7, "aug": 8, "aou": 8, "sep": 9, "oct": 10, "okt": 10, "nov": 11, "dec": 12, "dez": 12}
MONTH = (r"(january|januar|janvier|jan|february|februar|février|fevrier|feb|march|mars|märz|mar|april|avril|apr|may|mai|june|juni|juin|jun|july|juli|juillet|jul|august|août|aout|aug|"
         r"september|septembre|sept|sep|october|oktober|octobre|oct|okt|november|novembre|nov|december|dezember|décembre|decembre|dec|dez|déc)")
DATED = re.compile(r"(?i)(?<![\w.,/-])(?:(\d{1,2})(?:st|nd|rd|th)?\.? (?:of )?" + MONTH + r"(?!\w)|" + MONTH + r"\.? (\d{1,2})(?:st|nd|rd|th)?(?![\w%]|[.,]\d)|(\d{1,2})(?:st|nd|rd|th)(?!\w)|(?:le|am|den|vom) (\d{1,2})(?![\w%]|[.,]\d)|(\d{4}-\d\d-\d\d)(?!\d))")
JOINED = re.compile(r"(?i)\b(?:(?:in)?to (?:one|a single)(?: post)?(?! \w)|(?:in|as) (?:one|a single) post|merge|combine)\b")
ONE = re.compile(r"(?i)\b(?:(?:one|two|three|half|some|a couple) (?:of (?:them|these|those|the (?:posts|days|week))|posts?|should|must|has to|have to|can be|could be|as an?)|make one|have one|one of which)\b")
LAPSED = {"text": "He approved it before the words changed, so his approval is gone. He approves it again on the page.",
          "image": "He approved it before its picture changed, so his approval is gone. He approves it again on the page.",
          "other": "He approved an earlier version, so his approval is gone. He approves it again on the page."}


def month(word: str) -> int:
    """The number of a month from its name in English, French or German, or 0."""
    said = word.lower().replace("é", "e").replace("û", "u").replace("ä", "a")
    return next((MONTHS[said[:n]] for n in (4, 3) if said[:n] in MONTHS), 0) if re.fullmatch(MONTH, word.lower()) else 0


def dated(text: str, days: list[str]) -> list[str]:
    """The days of a list that a text names by their date: "the 24th", "24 December", "Dec 24"."""
    out = []
    for m in DATED.finditer(text):
        day, which = int(m[1] or m[4] or m[5] or m[6] or 0), month(m[2] or m[3] or "")
        out += [d for d in days if d == m[7] or int(d[8:]) == day and which in (0, int(d[5:7]))]
    return list(dict.fromkeys(out))


CODES = re.compile(r"\bpost-\d|\bC c\d|\bprofile rule\b")  # where a row of his facts file comes from: nothing he reads


class ChatDesk:
    """Mixed into board_server.Desk beside LiveDesk."""

    def _chat_start(self) -> None:
        self.chat_told: dict[str, str] = {}  # date -> what the chat was told last about its post, so it is not told again
        self.chat_marks: dict[tuple[str, str], tuple[str, float]] = {}  # (date, the story of its post) -> the last text the chat knew a mark of, and that mark
        self.chat_run, self.chat_hints = 0, {}  # the commands so far, and in which of them each reminder was given: nobody says the same thing to him after every change
        self.chat_on = ""  # the day of the post the chat worked on last, for "undo" without a day
        self.chat_off: dict[str, str] = {}  # a day on which he posts nothing, by his word in the chat -> the story that was picked there
        self.chat_last: dict | None = None  # the last pick, drop, move or "posted" from the chat, for "undo that"

    def chat_post(self, cmd: dict) -> dict:
        do, words, line = str(cmd.get("do") or "show"), str(cmd.get("words") or "").strip(), cmd.get("line")
        if do in ("approve", "approved", "post", "publish"):
            raise state.Refused("Only he approves a post, with the button on its page. Nothing here posts on LinkedIn.")
        if do not in VERBS:
            raise state.Refused(f"There is no \"{do}\". Use one of: {', '.join(VERBS)}.")
        self.chat_run += not (cmd.get("poll") or cmd.get("glance"))
        self.noted = None if not cmd.get("poll") and not cmd.get("glance") else self.noted
        if do in ("rule", "norule"):
            return {"rule": self._chat_rule(do, words)}
        if do == "past":
            return {"past": self._chat_gone(words)}
        said = " ".join(str(cmd.get("day") or "").lower().split())
        many = "," in said or said in WEEKS
        out_ = str(cmd.get("without") or "").strip()
        if out_ and not many:
            raise state.Refused("--without leaves days out of a week. This is one day.")
        if do == "off":
            if said in WEEKS:
                raise state.Refused("Name the days on which he posts nothing, like: post thu,fri off. A week keeps at least one day on the page.")
            days = [self._chat_day(w, "off") for w in said.split(",") if w.strip()]
            return {"days": [dict(self._chat_off(d), why="") for d in dict.fromkeys(days)]}
        empty = self._chat_out(said, out_) if out_ else set()
        if many and do == "tell" and JOINED.search(words):
            days = [d for d in self._chat_days(said, empty=empty) if self._chat_pick(d)]
            if len(days) != 2:
                raise state.Refused("Two posts become one, and no word says which two. Ask him, then run this with those two days, like: post tue,thu tell \"put them into one post\"")
            stays = self._chat_strongest(days) or days[0]
            goes = next(d for d in days if d != stays)
            raise state.Refused(f"Two posts become one in two steps. {self._chat_name(stays)} stays, unless he wants the other day. First read both: post {said}. "
                                f"Then: post {stays} tell \"bring in this point as well: <the point of the other post, in one sentence>\". Show him the result, and ask whether {self._chat_name(goes)} gets another story. "
                                f"When he says yes: post {goes} stories \"another subject\". When he posts nothing there: post {goes} off")
        mine = many and words and not cmd.get("all") and do in ("prepare", "stories", "tell")
        if mine and (single := list(dict.fromkeys([*(m[1].capitalize() for m in NAMED.finditer(words)), *(self._chat_name(d) for d in dated(words, self._chat_span(said)))]))):
            raise state.Refused(f"His words name {' and '.join(single)}, and every day of the week would get them. Give each day its own command, with only what he said about it: post <that day> {do} \"...\". "
                                f"The other days: post {chr(34) + said + chr(34) if ' ' in said else said} {do} --without fri,mon. A day on which he posts nothing goes into --without and gets no command. "
                                "Only when the name of the day belongs to what the posts are about, add --all.")
        if mine and (few := ONE.search(words)):
            where = f'"{said}"' if " " in said else said
            raise state.Refused(f"He says \"{few[0]}\", and every one of these posts would get his words. Choose the day that suits it best yourself and give that one its own command, with only what he said about it: post <that day> {do} \"...\". "
                                f"The others, with whatever he said about all of them: post {where} {do} --without <that day>. Tell him which day it is. Only when his words are about every post, add --all.")
        for d in sorted(empty) if do in ("prepare", "stories") else []:
            self._chat_empty(d)
        if do == "prepare":
            return {"days": [self._chat_prepare(d, words) for d in self._chat_days(said, empty=empty)]}
        if many and do == "stories":
            return {"days": [self._chat_three(d, words) for d in self._chat_days(said, empty=empty)]}
        if many and do == "tell" and not line:
            if not words:
                raise state.Refused("Give the words in quotes.")
            if QUESTION.match(words):  # every post would answer it alone, and each one something else
                raise state.Refused(f"That is a question about several posts, and none of them can answer it alone. Read them with: post {said if ' ' not in said else chr(34) + said + chr(34)}. Then answer him yourself. "
                                    "When he wants something changed in all of them, say what: tell \"less stiff\"")
            days = self._chat_days(said, empty=empty)
            stays = self._chat_strongest(days) if ALIKE.search(words) else ""  # one moves away from the other. When both do, what they shared is in neither
            for d in days:
                self._chat_mark(d)  # what each of them scores before the change
            self.noted = set()
            out = {"days": [self._chat_each(d, words) if d != stays else dict(self._chat_show(d), why="It stays as it is, as the stronger one, so the other moves away from it.") for d in days]}
            self.noted = None
            return out
        if do == "texts":  # "send me all the texts for next week"
            return {"days": [dict(self._chat_show(d, read=True), why="", stale="") for d in self._chat_days(said, "show", empty)]}  # he reads them here, so none of them changes by itself any more
        if many and do == "show":
            return {"days": [dict(self._chat_show(d), why="", stale=self.chat_told.get(d, "")) for d in self._chat_days(said, "show", empty)]}
        if many and do in ("undo", "redo", "versions", "version"):
            rows = [f"{self._chat_name(d)}: post {d} undo takes back its last change, post {d} versions lists every earlier text" for d in self._chat_days(said, "show", empty) if self._chat_texts(d)]
            raise state.Refused("Undo works on one post at a time. " + ("Ask him which one he means, or go through them one by one when he wants all of it back:\n" + "\n".join(rows) if rows else "No post of these days has an earlier text."))
        if many:
            raise state.Refused("One day at a time for this. Several days or a week work with show, texts, stories, prepare and tell.")
        date = self._chat_day(cmd.get("day"), do)
        if not cmd.get("poll") and not cmd.get("glance"):
            self.chat_on = date
        if do == "versions" or do == "version" and not words:
            return dict(self._chat_show(date, brief=True), head=self._chat_versions(date), lines=[], foot=[], wait=[], stale="")
        if do == "show" and (mine := cmd.get("pick")) and (self._chat_pick(date) or {}).get("id") != mine:
            return self._chat_other(date, str(mine))
        if do == "show" and (old := self._chat_old(date)):
            return dict(self._chat_show(date), **old)
        if do == "show":  # `poll`: a command that is still running asks how far it is
            out, told = self._chat_show(date, read=not cmd.get("glance")), self.chat_told.get(date, "")
            fell = "" if cmd.get("glance") or cmd.get("poll") and out["wait"] else self._chat_mark(date)
            out["head"] += [fell] if fell else []
            self.chat_told[date] = out["said"]
            return dict(out, stale="" if cmd.get("poll") else told)
        fell = self._chat_mark(date)
        was, before, note, off = self._chat_show(date, brief=True)["lines"], self._chat_said(date), "", do == "own" and date in self.chat_off
        end = back = self._chat_back(date) if do == "undo" else ""
        if end:
            note = "Taken back. This is how it was before."
        else:
            if do == "posted" and not cmd.get("sure"):
                self._chat_sure(date)
            if do == "move" and self._chat_day(words, "move") >= (soon := (dt.date.fromisoformat(state.monday_for(self.today(), "mon", "next")) + dt.timedelta(7)).isoformat()):  # type: ignore[attr-defined]
                note = f"The page shows that week from {self._chat_name((dt.date.fromisoformat(soon) - dt.timedelta(7)).isoformat())}. Tell him."
            room = self._live_room(self._on_board(date)) if do == "undo" and self._chat_pick(date) else None  # type: ignore[attr-defined]
            if room and room.s["blocks"] and not (room.s["undo"] or live.asked_for(room.s) or live.drawing(room.s)):
                rows = [f"{self._chat_name(d)}: post {d} undo" for d in [*self._chat_week("this")[0], *self._chat_week("next")[0]] if d != date and self._chat_texts(d)]
                raise state.Refused(f"{self._chat_name(date)} is back where it began, so nothing is left to take back there." + (" Tell him that, and ask whether he means one of these:\n" + "\n".join(rows[:6]) if rows else " No other post has a change to take back either."))
            self._chat_do(date, do, words, line if isinstance(line, int) and not isinstance(line, bool) else 0, bool(cmd.get("replace")), bool(cmd.get("swap")), bool(cmd.get("finished")))
            end = self._chat_day(words, "move") if do == "move" else date
        if do in ("undo", "redo", "version"):  # he has an older text again, so its older mark is no news and no loss
            self.chat_marks.pop((date, (self._chat_pick(date) or {}).get("id", "")), None)
            self._chat_mark(date)
        if do == "remove":
            note = f"Its text is kept. To bring it back: post {date} undo. The day stays open for another story. When he posts nothing that day: post {date} off"
        if off:
            self.chat_off.pop(date, None)
            note = f"He had said that he posts nothing on {self._chat_name(date)}. It has this post now. Tell him in one line; to empty the day again: post {date} off"
        self.chat_on = end
        out = self._chat_show(end, read=True)
        out["head"] += [x for x in (note, fell.replace("The last change", "The change before this one") if do not in ("undo", "remove", "own", "pick", "posted", "notposted", "off") else "") if x]
        self.chat_told[end] = out["said"]
        same = back or do in ("move", "posted", "notposted", "remove", "pick", "write")  # no word of the text is new, so an older remark about it is not news
        return dict(out, pick=(self._chat_pick(end) or {}).get("id", ""), was=was if end == date and not note else [], stale=out["said"] if same else "" if do in FRESH else before)

    def _chat_other(self, date: str, mine: str) -> dict:
        """The story a command was about is no longer the one of its day: he clicked on the page while it ran. Nobody tells him that his post is done."""
        name, day = self._chat_name(date), self._on_board(date)  # type: ignore[attr-defined]
        ideas = day["ideas"] if day else []
        n = next((n for n, i in enumerate(ideas, 1) if i["id"] == mine), 0)
        now = state.pick_of(day) if day else None
        head = (f"{name}: another story was picked on the page at the same time, \"{self._chat_title(day)}\". " if now and day else f"{name}: the story was taken off this day on the page at the same time. ") + (
            f"The one this command was about is kept as story {n}, \"{_first(ideas[n - 1]['hook'])}\". Ask him which one he wants. For that one: post {date} pick {n}{' --replace' if now else ''}" if n else "Ask him what he wants.")
        return {"date": date, "name": name, "head": [head], "lines": [], "foot": [], "wait": [], "away": False, "said": "", "drawing": False, "secs": 0, "stories": [], "looking": "", "lost": "", "other": True, "stale": ""}

    def _chat_named(self, words: str, days: list[str]) -> list[str]:
        return dated(words, days)

    def _chat_old(self, date: str) -> dict | None:
        """A post of a day behind him that this board has no pick for: its text, as its folder keeps it."""
        x = next((x for x in self.earlier()["posts"] if x["date"] == date), None) if date < self.today() and not self._chat_pick(date) else None  # type: ignore[attr-defined]
        if x is None:
            return None
        return {"head": [f"{self._chat_name(date)}: an earlier post of his" + (", posted." if x["posted"] else ". He never said here whether he posted it.") + " It can be told again for another day, in new words: post <that day> own \"<what it is about>\""],
                "lines": [{"id": str(n), "text": t, "his": False, "notes": []} for n, t in enumerate(live.paragraphs(x["post"]))], "foot": [f"First comment: {x['comment']}"] if x.get("comment") else [], "wait": [], "stale": ""}

    def _chat_mark(self, date: str) -> str:
        """The mark of a post fell with a change from the chat, and nobody has told him yet: the score comes seconds after the text."""
        day = self._on_board(date)  # type: ignore[attr-defined]
        room = self._live_room(day) if day and state.pick_of(day) and day["status"] != "posted" else None  # type: ignore[attr-defined]
        score = live.now_score(room.s) if room and room.s["blocks"] else None
        if not room or not score:
            return ""
        mine = (date, (self._chat_pick(date) or {}).get("id", ""))  # another post on this day has a mark of its own
        words, last = live.digest(live.text(room.s)), self.chat_marks.get(mine)
        if last and last[0] == words:
            return ""
        self.chat_marks[mine] = (words, score["total"])
        if not last or round(last[1] - score["total"], 1) < .2 or re.search(r"\bnow, and \d[\d.]* before\b", room.s["said"]):
            return ""
        return f"The last change took its score from {last[1]:g} to {score['total']:g}. Tell him in one line. `undo` brings the text before back."

    def _chat_texts(self, date: str) -> list[dict]:
        day = self._on_board(date)  # type: ignore[attr-defined]
        room = self._live_room(day) if day and state.pick_of(day) else None  # type: ignore[attr-defined]
        return live.versions(room.s)[:12] if room and room.s["blocks"] else []

    def _chat_versions(self, date: str) -> list[str]:
        """What the post said before, with the times, so that "how it was this morning" is one of these."""
        name, have, today, day = self._chat_name(date), self._chat_texts(date), dt.date.today(), self._on_board(date)  # type: ignore[attr-defined]
        room = self._live_room(day) if day and state.pick_of(day) else None  # type: ignore[attr-defined]
        ahead = [f"He took something back a moment ago. The text from before that Undo: post {date} redo"] if room and room.s["redo"] else []
        if not have:
            return [f"{name}: there is no earlier text of this post.", *ahead]
        now = {b for b in live.paragraphs(live.text(room.s))} if room else set()
        clock = lambda t: (lambda at: at.strftime("%H:%M" if at.date() == today else "%a %d %b %H:%M"))(dt.datetime.fromtimestamp(t))
        out = [f"{name}: what this post said before, the last one first. The text of now stands since {clock(have[0]['to'])}."]
        for n, x in enumerate(have, 1):
            lines = live.paragraphs(x["text"])
            other = [t for t in lines if t not in now]
            out.append(f"{n}. {clock(x['from'])} to {clock(x['to'])}, {len(lines)} lines, {len(other)} of them not in the text of now" + (f", the first of these: \"{_first(other[0], 120)}\"" if other else ""))
        return [*out, *ahead, f"To bring one back word for word: post {date} version N. `undo` takes that back."]

    def _chat_empty(self, date: str) -> None:
        """He posts nothing on this day, so the page does not wait for a story there. A day that has something stays in sight."""
        day = self._on_board(date)  # type: ignore[attr-defined]
        if day and (day["ideas"] or day["status"] not in ("empty", "ideas")):
            return
        for which in ("this", "next"):
            days, shown = self._chat_week(which)
            if date in shown and len(shown) > 1:
                store.save_selection(self.folder, state.monday_for(self.today(), "mon", which), [d for d in shown if d != date])  # type: ignore[attr-defined]

    def _chat_off(self, date: str) -> dict:
        """He posts nothing on this day. What is there is kept, and the page no longer waits for it."""
        name, day, idea = self._chat_name(date), self._on_board(date), self._chat_pick(date)  # type: ignore[attr-defined]
        if day and day["status"] == "posted":
            raise state.Refused(f"The post of {name} is out already. When he did not post it after all: post {date} notposted")
        if date < self.today():  # type: ignore[attr-defined]
            raise state.Refused(f"{name} has passed.")
        which = next((w for w in ("this", "next") if date in self._chat_week(w)[0]), "")
        if not which:
            raise state.Refused(f"{name} is not in this week or the next one, and nothing is planned there.")
        shown = self._chat_week(which)[1]
        if shown == [date]:
            raise state.Refused(f"{name} is the only day of that week on the page, so it stays there. Nothing is written on it before he picks a story." + (f" To take its story off: post {date} remove" if idea else ""))
        for job in [e for e in self.waiting if e["kind"] == "more_ideas" and e.get("date") == date]:  # type: ignore[attr-defined]
            self.act({"type": "cancel_job", "id": job["id"], "week": job["week"]})  # type: ignore[attr-defined]
        if idea:
            self.act({"type": "unpick", "day": state.KEYS[dt.date.fromisoformat(date).weekday()], "week": state.monday_for(date, self.settings()["week_start"])})  # type: ignore[attr-defined]
        if date in shown:
            store.save_selection(self.folder, state.monday_for(self.today(), "mon", which), [d for d in shown if d != date])  # type: ignore[attr-defined]
        if idea or date in shown:
            self.chat_off[date], self.chat_last = idea["id"] if idea else "", None
        self.chat_on = date
        return dict(self._chat_show(date), head=[f"{name}: no post on this day." + (f" \"{_first(idea['hook'])}\" is kept with its text." if idea else "") + f" To take that back: post {date} undo"], foot=[], lines=[], stale="")

    def _chat_free(self, date: str) -> str:
        """The nearest day that he uses and that has no post yet, or nothing."""
        days = [d for w in ("this", "next") for d in self._chat_week(w)[1] if d >= self.today() and d != date and d[5:] not in HOLIDAYS and not self._chat_pick(d)]  # type: ignore[attr-defined]
        gap = lambda d: (dt.date.fromisoformat(d) - dt.date.fromisoformat(date)).days
        return min(days, key=lambda d: (abs(gap(d)), gap(d) < 0), default="")

    def _chat_gone(self, words: str) -> str:
        """What he posted before, the newest first: the posts of the days behind him, and the ones his facts file names."""
        rows: dict[str, list[tuple[str, str]]] = {}
        whole = {x["date"]: x["post"].lower() for x in self.earlier()["posts"]}  # type: ignore[attr-defined]
        for x in self.earlier()["posts"]:  # type: ignore[attr-defined]
            rows.setdefault(x["date"], []).append((_first(live.paragraphs(x["post"])[0], 160), "" if x["posted"] else "written for that day, and he never said that he posted it"))
        for on, d in self._live_around(self.today())[0]:  # type: ignore[attr-defined]
            if d["status"] == "posted" and on not in rows:
                rows[on] = [(self._chat_title(self._on_board(on)), "")]  # type: ignore[attr-defined]
        for where, when in self._stories_book().items():  # type: ignore[attr-defined]
            on = dt.datetime.strptime(when, "%d %B %Y").date().isoformat()
            if all(how for _, how in rows.get(on, [])) and len(rows.get(on, [])) < 3 and not any(how == "" for _, how in rows.get(on, [])):
                rows.setdefault(on, []).append((_first(" · ".join(x for x in where.split(" · ") if not CODES.search(x)) or where, 160), "a fact in it, from his facts file"))
        asked = [w for w in re.findall(r"[\w&'-]+", words.lower()) if w not in ("in", "on", "of", "the", "a", "about", "my", "i", "post", "posts", "posted", "did", "what", "all")]
        months, years = {month(w) for w in asked} - {0}, {w for w in asked if re.fullmatch(r"20\d\d", w)}
        rest = [w for w in asked if not month(w) and w not in years]
        if rest == ["last", "month"]:
            back = dt.date.fromisoformat(self.today()).replace(day=1) - dt.timedelta(1)  # type: ignore[attr-defined]
            months, years, rest = {back.month}, {str(back.year)}, []
        rest_in = lambda post: sum(w in post for w in rest) >= max(1, len(rest) - 1)
        out = [(on, text, how) for on in sorted(rows, reverse=True) if (not months or int(on[5:7]) in months) and (not years or on[:4] in years) for text, how in rows[on] if not rest or (rest_in(whole.get(on, "")) if whole.get(on) else any(w in text.lower() for w in rest))]
        if not rows:
            return "No earlier post is known here, on this board or in his facts file."
        if not out:
            return f"Nothing about that is known here. What is known goes from {live_desk.spoken(min(rows))} to {live_desk.spoken(max(rows))}: post past"
        return "\n".join([*(f"{live_desk.spoken(on)}: \"{text}\"" + (f" ({how})" if how else "") for on, text, how in out[:25]),
                          *([f"{len(out) - 25} older ones are not listed. Name a month: post past october"] if len(out) > 25 else []), "Posts from before this folder was kept are not known here. The whole text of one of them, where this folder has it: post <its date>"])

    def _chat_rule(self, do: str, words: str) -> str:
        """A rule for all his posts, in or out."""
        if not words:
            raise state.Refused("Give the rule in quotes, as one plain instruction.")
        if do == "norule":
            return "No longer a rule: " + self.drop_rule(words)[2:].partition(" · source:")[0]  # type: ignore[attr-defined]
        name = self.keep_rule(words, words, "in the chat")  # type: ignore[attr-defined]
        return (f"Kept as {name} in his rules, for every post from now on." if name else "This stands in his rules already.") + " " + (self._live_against(words) or "The posts that are written stay as they are.")  # type: ignore[attr-defined]

    def _chat_yes(self) -> list[tuple[str, str]]:
        """The posts he approved and has not marked as posted, the one he approved last first."""
        out = [(str(yes.get("saved") or ""), on) for on, d in self._live_around(self.today())[0] if d["status"] != "posted" and state.pick_of(d) and (yes := self._live_receipt(self._on_board(on)))]  # type: ignore[attr-defined]
        return sorted(out, reverse=True)

    def _chat_sure(self, date: str) -> None:
        """He says "I posted it" and names no day. A post he never approved is a guess when another one has his yes."""
        day = self._on_board(date)  # type: ignore[attr-defined]
        if not day or not state.pick_of(day) or day["status"] == "posted" or self._live_receipt(day):  # type: ignore[attr-defined]
            return
        if other := next((on for _, on in self._chat_yes() if on != date), ""):
            raise state.Refused(f"He has not approved the post of {self._chat_name(date)}, and he has approved the one of {self._chat_name(other)}: \"{self._chat_title(self._on_board(other))}\". Ask him which one he posted, "  # type: ignore[attr-defined]
                                f"then: post {other} posted, or post {date} posted --sure")

    def _chat_said(self, date: str) -> str:
        day = self._on_board(date)  # type: ignore[attr-defined]
        room = self._live_room(day) if day and state.pick_of(day) and day["status"] != "posted" else None  # type: ignore[attr-defined]
        return room.s["said"] if room else ""

    # ----- "undo that", when the last thing was no change of words (live_act forgets it when he changes the post after that) -----
    def _chat_keep(self, how: str, date: str, was: str = "", to: str = "", swap: bool = False) -> None:
        self.chat_last = {"how": how, "day": date, "to": to, "was": was, "swap": swap, "now": (self._chat_pick(to or date) or {}).get("id", "")}

    def _chat_back(self, date: str) -> str:
        """Takes back the last pick, drop, move or "posted" from the chat. Returns the day to show, or "" when a change of the words came after it."""
        if date in self.chat_off and not self._chat_pick(date):  # two days can go off in one command, and each comes back alone
            self._chat_visible(date)
            if was := self.chat_off.pop(date):
                self.act({"type": "pick", "day": state.KEYS[dt.date.fromisoformat(date).weekday()], "idea_id": was, "week": state.monday_for(date, self.settings()["week_start"])})  # type: ignore[attr-defined]
                with contextlib.suppress(state.Refused):
                    self._chat_open(date)
            return date
        last = self.chat_last
        if not last or date not in (last["day"], last["to"]):
            return ""
        at, day = last["to"] or last["day"], last["day"]
        if (self._chat_pick(at) or {}).get("id", "") != last["now"]:
            return ""
        start = self.settings()["week_start"]  # type: ignore[attr-defined]
        act = lambda kind, **more: self.act({"type": kind, "day": state.KEYS[dt.date.fromisoformat(day).weekday()], "week": state.monday_for(day, start), **more})  # type: ignore[attr-defined]
        if last["how"] == "move":
            other = self._chat_pick(day) if last["swap"] else None
            if last["swap"] and not other:
                return ""
            self.move_pick({"from": at, "to": day, "idea_id": last["now"], **({"swap_id": other["id"]} if other else {})})  # type: ignore[attr-defined]
        elif last["how"] == "pick" and not last["was"]:
            act("unpick")
        elif last["how"] in ("pick", "remove"):
            act("pick", idea_id=last["was"])
            with contextlib.suppress(state.Refused):  # a post from before the editor has nothing to open
                self._chat_open(day)
        else:
            act("not_posted" if last["how"] == "posted" else "posted")
        self.chat_last = None
        return day

    # ----- which day he means -----
    def _chat_span(self, said: str) -> list[str]:
        """The days he speaks about when he names several: all seven of a week, or the ones he lists."""
        return self._chat_week(WEEKS[said])[0] if said in WEEKS else self._chat_days(said)

    def _chat_out(self, said: str, left: str) -> set[str]:
        """The days he leaves out, read inside the days he speaks about: with "next week", "thu" is the Thursday of that week and never the one of this week."""
        days, out = self._chat_span(said), set()
        for word in filter(None, (" ".join(w.lower().split()).strip(" .'\"") for w in left.split(","))):
            key = DAYS.get(_near(word))
            on = next((d for d in days if key and state.KEYS[dt.date.fromisoformat(d).weekday()] == key or HOLIDAYS.get(d[5:], "").lower() == word), "") or next(iter(dated(word, days)), "") or self._chat_day(word, "prepare")
            if on not in days:
                raise state.Refused(f"{self._chat_name(on)} is none of the days he speaks about, so nothing was started. Those are {', '.join(live_desk.spoken(d) for d in days)}. Give the day by its date: --without {days[0]}")
            out.add(on)
        return out

    def _chat_dated(self, said: str, do: str) -> str:
        """"24 Dec", "the 24th", "24.12.": the nearest such day, and one ahead of him unless he speaks about what he posted. "" when it is no date."""
        today = dt.date.fromisoformat(self.today())  # type: ignore[attr-defined]
        days = [(today + dt.timedelta(n)).isoformat() for n in (sorted(range(-60, 61), key=abs) if do in ("posted", "notposted", "show", "versions", "version") else [*range(61), *range(-1, -61, -1)])]
        if m := re.fullmatch(r"(?:on )?(?:the )?(\d{1,2})(?:[./](\d{1,2})[./]?|\.)?", said):
            day, which = int(m[1]), int(m[2] or 0)
            day, which = (which, day) if which > 12 >= day else (day, which)  # 12/24
            return next((d for d in days if int(d[8:]) == day and which in (0, int(d[5:7]))), "")
        bare = re.sub(r"^(?:on )?(?:the )?|,? 20\d\d$", "", said)
        return next(iter(sorted(dated(bare, days), key=days.index)), "") if DATED.fullmatch(bare) else ""

    def _chat_day(self, word: object, do: str) -> str:
        said, today = " ".join(str(word or "").lower().split()).strip(" ,.'\""), self.today()  # type: ignore[attr-defined]
        if re.fullmatch(r"\d{4}-\d\d-\d\d", said):
            state.parse_date(said)
            return said
        if said in ("last", "latest", "my last post", "last post") and do == "show":  # "what was my last post?"
            gone = [on for on, d in self._live_around(today)[0] if d["status"] == "posted"]  # type: ignore[attr-defined]
            past = [on for on in self._chat_past() if on > max(gone, default="")]  # their day has passed, and he never said whether he posted them
            if not gone:
                last = self._chat_last_told()
                raise state.Refused("No post is marked as posted on this board." + (" The newest ones whose day has passed: " + "; ".join(f"{self._chat_name(on)}, \"{self._chat_title(self._on_board(on))}\" (post {on} posted)" for on in past[:3]) + ". Ask him whether he posted one of them." if past else "") +  # type: ignore[attr-defined]
                                    (f" The last one his facts name is of {last}." if last else "") + ("" if past else " When he posted one: post last posted"))
            return max(gone)
        if said == "it" and do not in ("posted", "notposted"):  # "undo that", with no day named
            if not self.chat_on:
                raise state.Refused("Say which day, like fri or tomorrow.")
            return self.chat_on
        if said in ("last", "it", "latest"):  # "I posted it"
            if do not in ("posted", "notposted"):
                raise state.Refused("Say which day, like fri or tomorrow.")
            gone = sorted((on for on, d in self._live_around(today)[0] if d["status"] == "posted"), reverse=True)  # type: ignore[attr-defined]
            yes = [on for _, on in self._chat_yes()] if do == "posted" else gone
            if not yes and do == "posted" and self._chat_pick(today):
                yes = [today]
            if not yes:
                raise state.Refused("No approved post is waiting. Ask him which day he means." if do == "posted" else "No post is marked as posted.")
            return yes[0]
        if said.endswith(" prochain"):
            said = "next " + said.removesuffix(" prochain")
        way, _, name = said.rpartition(" ")
        name = _near(name)
        if on := self._chat_dated(said, do):
            return on
        if not way and name in NEAR:
            return (dt.date.fromisoformat(today) + dt.timedelta(NEAR[name])).isoformat()
        key = DAYS.get(name)
        if not key or way not in ("", "this", "next", "last"):
            raise state.Refused(f"\"{word}\" is no day. Say it like fri, today, tomorrow, next mon, 18 dec or 2026-12-18.")
        this, after = (state.day_date(state.monday_for(today, "mon", w), key, "mon") for w in ("this", "next"))  # the weeks as the page shows them
        if way == "next":
            return after
        if way == "last" and this >= today:
            return (dt.date.fromisoformat(this) - dt.timedelta(7)).isoformat()
        gone = this < today and way == ""
        return after if gone and (do not in ("posted", "notposted", "show") or do == "show" and not self._chat_pick(this)) else this  # what he posted lies behind him

    def _chat_past(self) -> list[str]:
        """The written posts whose day has passed and that he never marked as posted, the newest first."""
        today = self.today()  # type: ignore[attr-defined]
        return sorted((on for on, d in self._live_around(today)[0] if on < today and d["status"] != "posted" and state.pick_of(d) and self._written(d.get("post_dir"))["post"]), reverse=True)  # type: ignore[attr-defined]

    def _chat_strongest(self, days: list[str]) -> str:
        """Of posts that say too much the same, the one that keeps its text. Nobody when one of them is approved or posted, for that one stays anyway."""
        marks = {}
        for on in days:
            day = self._on_board(on)  # type: ignore[attr-defined]
            if not day or not state.pick_of(day):
                continue
            if day["status"] == "posted" or self._live_receipt(day):  # type: ignore[attr-defined]
                return ""
            if self._live_room(day) is None and day.get("post_dir"):  # type: ignore[attr-defined]
                with contextlib.suppress(state.Refused):  # it was made before he had the editor, and its mark counts too
                    self._chat_open(on)
            room = self._live_room(self._on_board(on))  # type: ignore[attr-defined]
            if room and room.s["blocks"]:
                marks[on] = (live.now_score(room.s) or room.s["before"] or {}).get("total") or 0
        return max(marks, key=lambda on: marks[on]) if len(marks) > 1 else ""

    def _chat_last_told(self) -> str:
        """The day of the last post that his facts file names, like "29 October 2026"."""
        return max(self._stories_book().values(), key=lambda d: dt.datetime.strptime(d, "%d %B %Y"), default="")  # type: ignore[attr-defined]

    def _chat_days(self, said: str, do: str = "prepare", empty: set[str] | frozenset[str] = frozenset()) -> list[str]:
        """One day, several with a comma between them, or a week as the page shows it: its posting days from today on, and to look at also the posts of the days before."""
        which = WEEKS.get(said)
        if not which:
            return [d for d in dict.fromkeys(self._chat_day(w, do) for w in said.split(",") if w.strip()) if d not in empty]
        today, (days, shown) = self.today(), self._chat_week(which)  # type: ignore[attr-defined]
        out = [d for d in days if (d in shown or self._chat_pick(d)) and d not in empty and (d >= today or do == "show" and self._chat_pick(d))]
        if not out:
            raise state.Refused("No posting day is left when these days stay out." if empty else "No posting day of this week is left. Say: next week")
        return out

    def _chat_week(self, which: str) -> tuple[list[str], list[str]]:
        """The dates of a week, and the ones he wants to see: his own choice of days, or his posting days."""
        cfg, week = self.settings(), state.monday_for(self.today(), "mon", which)  # type: ignore[attr-defined]
        days = {k: state.day_date(week, k, "mon") for k in state.KEYS}
        chosen = [d for d in store.read_selection(self.folder, week) if d >= self.today()]  # type: ignore[attr-defined]
        return list(days.values()), chosen or [d for k, d in days.items() if cfg["days"][k] and not state.rests(self._on_board(d) or {"ideas": []}, d)]  # type: ignore[attr-defined]

    def _chat_visible(self, date: str) -> None:
        """He asked for something on this day, so the page shows it from now on."""
        for which in ("this", "next"):
            days, shown = self._chat_week(which)
            if date in days and date not in shown:
                store.save_selection(self.folder, state.monday_for(self.today(), "mon", which), sorted([*shown, date]))  # type: ignore[attr-defined]

    def _chat_prepare(self, date: str, wish: str = "") -> dict:
        """The whole way to a written post for one day, without a question. What he has already stays as it is.
        `wish`: what he said with it. It is never lost: a post that is there is changed for it, and any other day gets new stories."""
        key, week = state.KEYS[dt.date.fromisoformat(date).weekday()], state.monday_for(date, self.settings()["week_start"])  # type: ignore[attr-defined]
        day, why = self._on_board(date), ""  # type: ignore[attr-defined]
        idea = state.pick_of(day) if day else None
        same = lambda text: " ".join(text.lower().split()).strip(" .!")
        if wish and idea and day and day["status"] != "posted" and same(wish) in map(same, [idea.get("wish", ""), *(room.s["wishes"] if (room := self._live_room(day)) else [])]):  # type: ignore[attr-defined]
            wish, why = "", "His wish is in it already, so it stayed as it is."
        if date < self.today():  # type: ignore[attr-defined]
            why = "This day has passed."
        elif day and day["status"] == "posted":
            why = ""
        elif wish and idea and day and self._live_receipt(day):  # type: ignore[attr-defined]
            why = f"He approved it, so it stayed as it is. When he wants it here too: post {date} tell \"...\""
        else:
            try:
                if wish and idea:
                    if self._live_room(self._live_day(date)) is None and not (day and day.get("post_dir")):  # type: ignore[attr-defined]
                        self._chat_open(date, True)
                    self._chat_edit(date, "tell", wish, 0)
                    out = self._chat_show(date)
                    return dict(out, why="" if out["wait"] or wish.rstrip().endswith("?") else "His wish is in.")
                if wish:
                    self._chat_stories(date, wish, "write")
                    return dict(self._chat_show(date), why="")
                if not idea and day and day["ideas"] and self._stories_used(date, day["ideas"]):  # type: ignore[attr-defined]
                    self._chat_stories(date, "", "write")
                    return dict(self._chat_show(date), why="Every story there is told in another post of his already, so Claude looks for another one and writes that.")
                if not idea and day and day["ideas"]:
                    idea = self._stories_best(date, day["ideas"])  # type: ignore[attr-defined]
                    first = next((i for i in day["ideas"] if i.get("recommended")), idea)
                    why = f"Claude took the story \"{_first(idea['hook'])}\"." + (f" The recommended one, \"{_first(first['hook'], 60)}\", stands on the same source as {self._stories_twin(date, first)}'s post." if first is not idea and self._stories_twin(date, first) else "")  # type: ignore[attr-defined]
                    self.act({"type": "pick", "day": key, "idea_id": idea["id"], "week": week})  # type: ignore[attr-defined]
                if not idea:
                    self._chat_stories(date, "", "write")
                elif self._live_room(self._live_day(date)) or not (day and day.get("post_dir")):  # type: ignore[attr-defined]
                    self._chat_open(date, True)
            except state.Refused as e:
                why = str(e)
        return dict(self._chat_show(date), why=why)

    def _chat_three(self, date: str, wish: str) -> dict:
        """Stories for one of several days. A day that has some keeps them, unless he says what should be different."""
        day, why = self._on_board(date), ""  # type: ignore[attr-defined]
        try:
            if date < self.today():  # type: ignore[attr-defined]
                why = "This day has passed."
            elif not (day and (state.pick_of(day) or day["status"] == "posted" or day["ideas"] and not wish)):
                self._chat_stories(date, wish)
        except state.Refused as e:
            why = str(e)
        return dict(self._chat_show(date), why=why)

    def _chat_each(self, date: str, words: str) -> dict:
        """One wish for several posts. One he approved keeps his yes, and is changed only when he names it."""
        name, day, why = self._chat_name(date), self._on_board(date), ""  # type: ignore[attr-defined]
        if day and state.pick_of(day) and day["status"] != "posted":
            if self._live_receipt(day):  # type: ignore[attr-defined]
                why = f"He approved it, so it stayed as it is. When he wants it here too: post {date} tell \"...\""
            else:
                try:
                    self._chat_edit(date, "tell", words, 0)
                    why = "" if self._chat_show(date)["wait"] or words.rstrip().endswith("?") else "His wish is in."
                except state.Refused as e:
                    why = str(e)
        elif not day or day["status"] != "posted":
            why = f"No post on {name.split(' ')[0]}, so nothing changed there."
        return dict(self._chat_show(date), why=why)

    def _chat_stories(self, date: str, wish: str, then: str = "") -> None:
        job = next((e for e in self.waiting if e["kind"] == "more_ideas" and e.get("date") == date), None)  # type: ignore[attr-defined]
        if job is None:
            key, week = state.KEYS[dt.date.fromisoformat(date).weekday()], state.monday_for(date, self.settings()["week_start"])  # type: ignore[attr-defined]
            out = self.act({"type": "refresh_stories", "day": key, "week": week, **({"text": wish} if wish else {})})  # type: ignore[attr-defined]
            job = next(e for e in self.events if e["id"] == out["event_id"])  # type: ignore[attr-defined]
            self._chat_visible(date)
        elif wish and wish != job.get("wish"):  # it starts again, from what he says now
            self.act({"type": "cancel_job", "id": job["id"], "week": job["week"]})  # type: ignore[attr-defined]
            return self._chat_stories(date, wish, then or job.get("then", ""))
        if then:
            job["then"] = then
            self._save_jobs()  # type: ignore[attr-defined]

    def _chat_title(self, day: dict) -> str:
        """The first line of a day's post as it reads now, or of the story it is written from."""
        said = live.paragraphs(self._written(day.get("post_dir"))["post"])  # type: ignore[attr-defined]
        return _first(said[0] if said else (state.pick_of(day) or {}).get("hook", ""))

    def _chat_pick(self, date: str) -> dict | None:
        day = self._on_board(date)  # type: ignore[attr-defined]
        return state.pick_of(day) if day else None

    @staticmethod
    def _chat_name(date: str) -> str:
        d = dt.date.fromisoformat(date)
        return f"{state.NAMES[state.KEYS[d.weekday()]]} {live_desk.spoken(date)}" + (f" ({HOLIDAYS[date[5:]]})" if date[5:] in HOLIDAYS else "")

    # ----- one command -----
    def _chat_do(self, date: str, do: str, words: str, line: int, replace: bool, swap: bool, finished: bool) -> None:
        start, key = self.settings()["week_start"], state.KEYS[dt.date.fromisoformat(date).weekday()]  # type: ignore[attr-defined]
        week, name = state.monday_for(date, start), self._chat_name(date).split(" ")[0]
        day = self._on_board(date)  # type: ignore[attr-defined]
        idea = state.pick_of(day) if day else None

        def must_ask(new: str = "") -> None:
            if day and idea and not replace and idea["id"] != new and do == "own" and (free := self._chat_free(date)):
                raise state.Refused(f"{name} already has \"{self._chat_title(day)}\", and a day holds one post. Ask him one question: on {self._chat_name(free)}, the nearest free day (post {free} own \"...\"), or in the place of that one (this command again with --replace, and that one stays under Saved stories)?")
            if day and idea and not replace and idea["id"] != new:
                raise state.Refused(f"{name} already has \"{self._chat_title(day)}\". Ask him whether another post may take its place, then add --replace. This one stays under Saved stories.")

        if do == "stories":
            return self._chat_stories(date, words)
        if do == "write" or do == "pick":
            if do == "pick" and not words and day and day["ideas"]:  # he wants to know what there is
                return
            if words:
                have = day["ideas"] if day else []
                n = int(words) if words.isdigit() else 0
                if not 1 <= n <= len(have):
                    raise state.Refused(f"{name} has {len(have)} stories. Give the number of one of them, as `post {date} pick` lists them." if have else
                                        f"There are no stories for {self._chat_name(date)}. Get three with: post {date} stories")
                must_ask(have[n - 1]["id"])
                self.act({"type": "pick", "day": key, "idea_id": have[n - 1]["id"], "week": week})  # type: ignore[attr-defined]
                if not idea or idea["id"] != have[n - 1]["id"]:
                    self._chat_keep("pick", date, idea["id"] if idea else "")
            elif not idea:
                raise state.Refused(f"No story is picked for {name}. Pick one with: post {date} pick 2, or put his own idea in with: post {date} own \"...\"")
            self._chat_open(date, True)
        elif do == "own":
            if not words:
                raise state.Refused("Give his idea or his text in quotes.")
            if day and idea and self._chat_same(day, words):  # the post of this day with his own changes in it: it is no other story
                return
            if state.unanswered(words):
                note = next((m for m in re.findall(r"\[[^\]]*\]?", words) if state.unanswered(m)), "")
                raise state.Refused(f"His text still has an open note in square brackets, so nothing is saved: \"{note[:160]}\". Ask him what belongs there, or send the text again without that note.")
            must_ask()
            before = next((x["date"] for x in self.earlier()["posts"] if live.even(x["post"]) == live.even(words)), "")  # type: ignore[attr-defined]
            out = self.act({"type": "save_idea", "day": key, "text": words, "write": "no" if finished else "yes", "week": week, **({"again": before} if before else {})})  # type: ignore[attr-defined]
            self.act({"type": "pick", "day": key, "idea_id": out["idea_id"], "week": week})  # type: ignore[attr-defined]
            self._chat_visible(date)
            try:
                self._chat_open(date)
            except state.Refused:  # the day goes back to what it had. His text is kept as a story of that day
                self.act({"type": "pick", "day": key, "idea_id": idea["id"], "week": week} if idea else {"type": "unpick", "day": key, "week": week})  # type: ignore[attr-defined]
                raise
            self._chat_keep("pick", date, idea["id"] if idea else "")
        elif do == "remove":
            if not idea:
                raise state.Refused(f"No story is picked for {name}.")
            self.act({"type": "unpick", "day": key, "week": week})  # type: ignore[attr-defined]
            self._chat_keep("remove", date, idea["id"])
        elif do == "move":
            to = self._chat_day(words, "move")
            if not idea:
                raise state.Refused(f"No story is picked for {name}, so there is nothing to move.")
            if to == date:
                raise state.Refused(f"It is on {name} already.")
            other, there = self._chat_pick(to), self._on_board(to)  # type: ignore[attr-defined]
            if other and not swap:
                raise state.Refused(f"{self._chat_name(to)} already has \"{self._chat_title(there)}\". Ask him whether the two may change places, then add --swap.")
            self.move_pick({"from": date, "to": to, "idea_id": idea["id"], **({"swap_id": other["id"]} if other else {})})  # type: ignore[attr-defined]
            self._chat_visible(to)
            self._chat_keep("move", date, to=to, swap=bool(other))
        elif do in ("posted", "notposted"):
            if not idea and not (day and day["status"] == "posted"):
                wait = [on for on, d in self._live_around(self.today())[0] if on != date and on <= self.today() and d["status"] != "posted" and state.pick_of(d)]  # type: ignore[attr-defined]
                yes = list(dict.fromkeys([*(on for _, on in self._chat_yes()), *sorted(wait, reverse=True)]))[:3]
                raise state.Refused(f"There is no post on {self._chat_name(date)}. " + ("Ask him whether he means one of these: " + "; ".join(f"{self._chat_name(on)}, \"{self._chat_title(self._on_board(on))}\" (post {on} posted)" for on in yes) + ". " if yes else "") +  # type: ignore[attr-defined]
                                    f"When he posted a text of his own that is not on the board: post {date} own \"<the text>\" --finished, then post {date} posted")
            if do == "posted" and date > self.today() and day and idea and day["status"] != "posted" and not self._live_receipt(day):  # type: ignore[attr-defined]
                back = (dt.date.fromisoformat(date) - dt.timedelta(7)).isoformat()
                raise state.Refused(f"{self._chat_name(date)} is still to come and he has not approved its post. Ask him whether he means {self._chat_name(back)}" + (
                    f", \"{self._chat_title(there)}\": post {back} posted" if (there := self._on_board(back)) and state.pick_of(there) else  # type: ignore[attr-defined]
                    f". That post is not on this board, so it goes in first: post {back} own \"<the text>\" --finished, then post {back} posted"))
            already = bool(day) and (day["status"] == "posted") == (do == "posted")
            self.act({"type": "posted" if do == "posted" else "not_posted", "day": key, "week": week})  # type: ignore[attr-defined]
            if not already:
                self._chat_keep(do, date)
            if words and do == "posted" and day and day.get("post_dir"):
                path = self.folder / day["post_dir"] / "notes.md"  # type: ignore[attr-defined]
                if not path.is_symlink():
                    old = path.read_text(encoding="utf-8") if path.is_file() else ""
                    store._write_whole(path, (old.rstrip("\n") + "\n\n" if old.strip() else "") + f"Posted, noted on {self.today()}: {' '.join(words.split())[:300]}\n")  # type: ignore[attr-defined]
        elif not idea:
            job = next((e for e in self.waiting if e["kind"] == "more_ideas" and e.get("date") == date), None)  # type: ignore[attr-defined]
            if job and do == "stop":
                self.act({"type": "cancel_job", "id": job["id"], "week": job["week"]})  # type: ignore[attr-defined]
                return
            if job and do == "tell" and not line and words and not words.rstrip().endswith("?"):  # a wish for a day Claude is preparing
                return self._chat_stories(date, words)
            if job:
                raise state.Refused(f"Claude is looking for a story for {self._chat_name(date)}" + (" and then writes the post" if job.get("then") else "") + f", {spoken_wait(self._stories_left(job))} more. What there is so far: post {date}")  # type: ignore[attr-defined]
            if do != "tell" or line:
                raise state.Refused(f"No story is picked for {self._chat_name(date)}, so there is no post to change. What there is for this day: post {date} pick")
            if not words:
                raise state.Refused("Give the words in quotes.")
            if day and day["ideas"]:
                raise state.Refused(f"No story is picked for {name} yet. He takes one with post {date} pick N, or gets three others with post {date} stories \"{words}\". These are there:\n" +
                                    "\n".join(f"{n}. {_first(i['hook'], 160)}" for n, i in enumerate(day["ideas"], 1)))
            raise state.Refused(f"There is no post on {self._chat_name(date)} yet, so there is nothing to change. For a post about something: post {date} own \"<what he said>\". For three stories to choose from: post {date} stories \"about ...\"")
        else:
            self._chat_edit(date, do, words, line)

    def _chat_same(self, day: dict, words: str) -> bool:
        """He copied the text, changed it himself and gives it back. It takes the place of the text, and its sources, its checks and Undo stay."""
        date, said = day["date"], self._written(day.get("post_dir"))["post"]  # type: ignore[attr-defined]
        if day["status"] == "posted":
            return live.same_post({"blocks": [{"text": t} for t in live.paragraphs(said)]}, words) and bool(self.live_act({"date": date, "do": "typo", "text": words}))  # type: ignore[attr-defined]
        if self._live_room(day) is None and said:  # type: ignore[attr-defined]
            with contextlib.suppress(state.Refused):
                self._chat_open(date)
        room = self._live_room(self._live_day(date))  # type: ignore[attr-defined]
        if room is None or not live.same_post(room.s, words):
            return False
        self.live_act({"date": date, "do": "text", "text": words, "by": "chat", "chat": True})  # type: ignore[attr-defined]
        return True

    def _chat_open(self, date: str, again: bool = False) -> None:
        """`again`: he wants it written, so one that was stopped goes on."""
        out = self.live_act({"date": date, "do": "open"})  # type: ignore[attr-defined]
        if out.get("review"):
            raise state.Refused("This post was made before the editor and can only be read on its page.")
        room = self._live_room(self._live_day(date))  # type: ignore[attr-defined]
        if again and room and (room.s["stopped"] or room.s["failed"]):
            self.live_act({"date": date, "do": "go"})  # type: ignore[attr-defined]

    def _chat_edit(self, date: str, do: str, words: str, line: int) -> None:
        day = self._live_day(date)  # type: ignore[attr-defined]
        if day["status"] == "posted":
            have = live.paragraphs(self._written(day.get("post_dir"))["post"])  # type: ignore[attr-defined]
            if do == "words" and words and 1 <= line <= len(have):  # a typo he found after it went out
                self.live_act({"date": date, "do": "typo", "text": "\n\n".join([*have[:line - 1], words, *have[line:]])})  # type: ignore[attr-defined]
                return
            raise state.Refused(f"This post is marked as posted, so nothing rewrites it. A typo he found can be put right here too, he then changes it on LinkedIn himself: post {date} words \"<the whole new line>\" --line N. When he did not post it after all: post {date} notposted, and then this command again.")
        if self._live_room(day) is None:  # type: ignore[attr-defined]
            if not day.get("post_dir"):
                raise state.Refused(f"Nothing is written for {self._chat_name(date)} yet. Start it with: post {date} write")
            self._chat_open(date)
        room = self._live_room(self._live_day(date))  # type: ignore[attr-defined]
        if room is None:
            raise state.Refused("This post changed a moment ago. Try again.")
        s = room.s
        send = lambda **body: self.live_act(dict(body, date=date, by="chat"))  # type: ignore[attr-defined]
        if not s["blocks"] and do not in ("hooks", "hook", "add", "stop") and (do != "tell" or line):
            raise state.Refused(f"This post was stopped before it had a text. Start it again with: post {date} write" if s["stopped"] or s["failed"] else
                                "The post is still being written. It is here in a few seconds.")
        ids = [b["id"] for b in s["blocks"]]
        if line and not 1 <= line <= len(ids):
            raise state.Refused(f"The post has {len(ids)} lines.")
        here = ids[line - 1] if line else ""
        if do in ("words", "cut") and not here:
            raise state.Refused("Say which line with --line, counted as `show` prints them.")
        if do in ("tell", "words", "add", "ending", "comment") and not words:
            raise state.Refused("Give the words in quotes.")
        try:
            if do == "tell" and here:
                how = {"shorter": "shorter", "make it shorter": "shorter", "sharper": "sharper", "more direct": "sharper"}.get(words.lower().strip(" ."))
                send(do="line", p=here, how=how) if how else send(do="line", p=here, how="tell", text=words)
            elif do == "tell":
                send(do="stronger", text=words)
            elif do == "better":  # the better version may be here already
                send(do="use" if s["offer"] and s["offer"]["of"] == live.digest(live.text(s)) else "stronger")
            elif do == "words":
                send(do="type", p=here, text=words, chat=True)
            elif do == "add":
                send(do="mine", text=words)
            elif do == "cut":
                send(do="cut", p=here)
            elif do in ("hook", "ending"):
                have, act, name = (s["openings"], "opening", "open") if do == "hook" else (s["closings"], "closing", "close")
                if words.isdigit():
                    if not 1 <= int(words) <= len(have):
                        raise state.Refused(f"There are {len(have)}. `{do}s` lists them.")
                    send(do=act, n=int(words) - 1, text=live.plain(have[int(words) - 1]))
                else:
                    send(do="type", p=name, text=words, chat=True)
            elif do in ("hooks", "endings"):
                if words or len(s["openings"] if do == "hooks" else s["closings"]) < 2:  # "hooks more", or there is nothing to choose from
                    send(do="more", what="open" if do == "hooks" else "close")
            elif do in ("undo", "redo"):
                send(do=do)
            elif do == "version":
                have = self._chat_texts(date)
                if not words.isdigit() or not 1 <= int(words) <= len(have):
                    raise state.Refused("\n".join(self._chat_versions(date)))
                send(do=do, of=live.digest(have[int(words) - 1]["text"]))
            elif do == "stop":
                send(do=do, all=True)
            elif do == "comment":
                send(do="comment", text=words)
            elif do == "picture":
                first, _, wish = words.partition(" ")
                kind = KINDS.get(first.lower().rstrip(",.:;!"))
                if kind == "text" and re.sub(r"(?i)\b(?:picture|image|photo|carousel|infographic|at all|any|more|please|thanks|for (?:it|this|this one|now)|here)\b|\W", "", wish):  # "no green anywhere" speaks about the picture he has
                    kind = None
                if not kind and words:
                    wish = words  # only a wish: the picture he has, changed
                now = (state.pick_of(day) or {}).get("format") or "text"
                send(do="visual", format=kind or (now if now in ("carousel", "infographic") else "post"), text=wish.strip())
        except state.Refused as e:
            if str(e).startswith("Claude is closed."):
                raise state.Refused(NO_LINK.format(day=date)) from e
            raise

    # ----- the post as it stands -----
    def _chat_show(self, date: str, brief: bool = False, read: bool = False) -> dict:
        """`read`: every line of it is printed for him, so from now on the text changes only when he says so."""
        name, day = self._chat_name(date), self._on_board(date)  # type: ignore[attr-defined]
        idea = state.pick_of(day) if day else None
        out: dict[str, Any] = {"date": date, "name": name, "head": [], "lines": [], "foot": [], "wait": [], "away": False, "said": "", "drawing": False, "secs": 0}
        ideas = day["ideas"] if day else []
        job = next((e for e in self.waiting if e["kind"] == "more_ideas" and e.get("date") == date), None)  # type: ignore[attr-defined]
        lost = next((e for e in reversed(self.events) if e["kind"] == "more_ideas" and e.get("date") == date), None)  # type: ignore[attr-defined]
        out["stories"] = [f"{n}. {_first(i['hook'], 160)}" + (" (the post of this day now)" if i is idea else " (recommended)" if i.get("recommended") and not self._stories_told(i) else "") + (f" (he told this in his post of {when})" if (when := self._stories_told(i)) else "") + (f" (stands on the same source as {twin}'s post)" if i is not idea and (twin := self._stories_twin(date, i)) else "") for n, i in enumerate(ideas, 1)]  # type: ignore[attr-defined]
        out["looking"] = "" if not job else "Claude is looking for three stories."
        out["lost"] = lost["why"] if not job and lost and lost["state"] == "failed" else ""
        if not day or not idea:
            off = date >= self.today() and any(date in days and date not in shown for days, shown in map(self._chat_week, ("this", "next")))  # type: ignore[attr-defined]
            out["head"] = [f"{name}: no post is planned on this day." if off else f"{name}: no story is picked." if ideas else f"{name}: there are no stories yet."]
            if job:
                out.update(wait=["stories"], away=self._live_gone(), secs=self._stories_left(job))  # type: ignore[attr-defined]
                out["head"] = [f"{name}: Claude is looking for three stories{_ready(out)}."]
            elif out["lost"]:
                out["head"].append(out["lost"])
            out["foot"] = out["stories"]
            return out
        out["post"] = _first(live.paragraphs(self._written(day.get("post_dir"))["post"] or idea["hook"])[0])  # type: ignore[attr-defined]
        if job:
            out.update(wait=["stories"], away=self._live_gone(), secs=self._stories_left(job))  # type: ignore[attr-defined]
        why = " ".join(x for x in (idea.get("why", ""), idea.get("why_now", "")) if x)
        if day["status"] == "posted":
            out["head"] = [f"{name}: posted."]
            out["lines"] = [{"id": str(n), "text": t, "his": False, "notes": []} for n, t in enumerate(live.paragraphs(self._written(day.get("post_dir"))["post"]))]  # type: ignore[attr-defined]
            return out
        room = self._live_room(day)  # type: ignore[attr-defined]
        if room is None:
            said = self._written(day.get("post_dir"))["post"]  # type: ignore[attr-defined]
            out["lines"] = [{"id": str(n), "text": t, "his": False, "notes": []} for n, t in enumerate(live.paragraphs(said))]
            review = (self._review_snapshot(day) or {}) if said else {}  # type: ignore[attr-defined]
            scored = f" Claude scored it {review['score']:g} out of 10, his target is {live.BAR}." if review.get("score") else ""
            out["head"] = [f"{name}: " + (("approved by him." if review.get("approved") else "written, not approved yet.") + scored if said else f"the story \"{_first(idea['hook'])}\" is picked and nothing is written yet.")]  # type: ignore[attr-defined]
            out["foot"] = [f"Offered because: {why}"] if why else []
            return out
        v = self.live_view(date, "", 0, read)  # type: ignore[attr-defined]
        out["lines"] = [{"id": x["id"], "text": "".join(g["x"] for g in x["segs"]), "his": x["by"] == "you" and not x["picked"], "notes": [] if brief else self._chat_sources(v, x)} for x in v["lines"]]
        if brief:
            return out
        job = v["job"] if v["job"] and v["job"]["state"] != "failed" else None
        out["away"] = bool(v["away"] or self._live_gone())  # type: ignore[attr-defined]
        if v["state"] not in ("stopped", "failed"):
            out["wait"] += [k for k, on in (("text", not v["here"] or v["improving"] or v["fitting"] or bool(v["more"]) or any(x["busy"] for x in v["lines"])),
                                          ("check", v["here"] and v["clock"]["all"] > 0), ("picture", bool(job))) if on]
        if out["wait"] and "stories" not in out["wait"]:
            out["secs"] = v["clock"]["text"] if not v["here"] else v["clock"]["change"] if v["improving"] or v["fitting"] else v["clock"]["all"] or (job or {}).get("left") or 0
        score = v["score"]
        out["head"] = [name + ": " + ("Claude stopped. " + v["why"] if v["state"] == "failed" else "stopped" if v["state"] == "stopped" else "being written" + _ready(out) if not v["here"] else "approved by him" if v["approved"] else "written, not approved yet") +
                       (f". Claude scores it {score['total']:g} out of 10, his target is {v['bar']}" if score else f". Its new score is on its way; before this change it was {room.s['before']['total']:g}" if v["here"] and room.s["before"] else "") + "." + (f" {score['holds']}" if score and not score["passes"] and score["holds"] else "")]
        if v["lapsed"]:
            out["head"].append(LAPSED[v["lapsed"]])
        if v["said"]:
            out["head"].append(v["said"])
        out["head"] += v["after"]
        out["todo"], out["target"] = len([1 for x in v["lines"] for g in x["segs"] if (g.get("c") or {}).get("state") in ("missing", "differs")]), v["bar"]
        out["said"], out["drawing"] = v["said"], live.drawing(room.s)
        out["second"] = v["second"] == "trying" and not out["away"]
        if v["offer"]:
            out["offer"] = f"Claude has a version of it that scores {v['offer']['total']:g}, and this one scores {score['total']:g}. " if score else f"Claude has a version of it that scores {v['offer']['total']:g}. "
            out["head"].append(f"Claude has a version that scores {v['offer']['total']:g}. " + "".join(f"{f}. " for f in v["offer"]["fixes"]) + f"It goes in when he says so: post {date} better")
        if v["correct"]:
            out["head"].append(f"His facts file says {v['correct']['was']}, and this post now says {v['correct']['now']}. Ask him once whether later posts say that too. If yes: post all rule \"{live.correction(v['correct'])}\"")
        elif out["second"] and read:
            out["head"].append("Claude is trying a better version beside it. This text stays until he takes the other one.")
        out["hooks"] = [t + (" (in the post)" if n == v["choice"]["open"] else "") for n, t in enumerate(v["openings"])]
        out["endings"] = [t + (" (in the post)" if n == v["choice"]["close"] else "") for n, t in enumerate(v["closings"])]
        foot = [f"First comment: {v['comment']}"] if v["comment"] else []
        kind = {"post": "image", "carousel": "carousel", "infographic": "infographic"}.get(v["format"], "")
        if job:
            foot.append(f"The {kind or 'image'} is being made: {job['step']}.")
        elif v["job"]:
            foot.append(f"The {kind or 'image'} was not made. {v['job']['why']}")
        elif v["picture"]:
            if v["stale"]:
                out["old_picture"] = f"Its {kind or 'image'} still shows the text from before this change. Tell him in one line; it is made again with: post {date} picture \"{kind or 'image'}\""
            foot.append(f"It has its {kind or 'image'}" + (f" with {len(v['picture']['show'])} pages" if len(v["picture"]["show"]) > 1 else "") + (". It shows an earlier text" if v["stale"] else "") + "." + (f" On it: {on}." if (on := self._chat_picture(day, v["format"])) else "") + (f" Claude would still improve this on it: {v['remark']}" if v["remark"] else "") + (f" Tell him that it is older than the text. It is made again with: post {date} picture \"{kind or 'image'}\"" if v["stale"] else ""))
        else:
            foot.append("It has no picture.")
        before: list[str] = []

        def once(key: str, words: str, short: str = "") -> None:
            """A reminder stands under the first answer that has it. After that only its name is left, when he asks to see the post."""
            if (self.chat_hints.setdefault(f"{room.key}|{key}", self.chat_run) if read else self.chat_run) == self.chat_run:
                foot.append(words)
            elif short:
                before.append(short)

        if room.s.get("reused") and not v["approved"]:
            once("reused", f"This text went out before, on {self._chat_name(room.s['reused'])}. Say so.", f"it went out before, on {self._chat_name(room.s['reused'])}")
        for x in v["names"]:
            once("name|" + x["words"], f"Claude wrote this in his name, and no source has it from him: \"{_first(x['words'], 200)}\" Read it to him and ask whether that is him. If not: post {date} tell \"take this out: {_first(x['words'], 60)}\"", f"Claude's sentence \"{_first(x['words'], 60)}\"")
        for e in live.echoed(room.s) if v["here"] and not v["approved"] else []:
            if e["story"] and e["on"] > self.today():  # type: ignore[attr-defined]
                once(f"echo|{e['on']}", f"His post for {e['day']}, which is still to come, tells this story too. Tell him: one of the two could tell something else.")
                continue
            once(f"echo|{e['on']}|{e['words']}", f"He told this story before, in his post of {e['day']}. Tell him." if e["story"] else
                 f"His post of {e['day']} says this too: \"{_first(e['words'], 160)}\". Tell him. When he wants it said differently here: post {date} tell \"say it in other words: {_first(e['words'], 60)}\"")
        if v["ask"] and v["choice"]["mine"] is None and v["here"] and not v["approved"]:
            once("ask|" + v["ask"], f"Optional question for him: {v['ask']} His answer goes in with: post {date} add \"...\"", f"the question \"{_first(v['ask'], 90)}\"")
        if before:
            foot.append(f"Told before and still open: {'; '.join(before)}. Say it again only when he asks what is left.")
        if why and not room.s["moved"]:
            once("why", f"The story was offered because: {why}")
        out["foot"] = foot
        out["scored"] = bool(score) or v["state"] == "ready"
        return out

    def _chat_picture(self, day: dict, kind: str) -> str:
        """What stands on his picture, in its own words, so that nobody has to open it to answer him."""
        slides = (self._live_plan(day, kind) or {}).get("slides") or []  # type: ignore[attr-defined]
        said = [" ".join(str(x.get("title") or "").split()) for x in slides if isinstance(x, dict)]
        return " / ".join(f"\"{t}\"" for t in said if t)[:600]

    @staticmethod
    def _chat_sources(v: dict, line: dict) -> list[str]:
        out = []
        for g in line["segs"]:
            c = g.get("c")
            if not c:
                continue
            doc = v["docs"].get(c["at"][:1]) if c.get("at") else None
            name = "what he told Claude" if c.get("at", "").startswith("Y") else ", ".join(dict.fromkeys(x for x in (doc["title"], doc["site"], doc["date"]) if x)) if doc else ""
            if c["state"] in ("missing", "differs"):
                out.append(f"needs a look from him: \"{g['x']}\". {c['why']}")
            elif c["state"] == "found" and name:
                out.append(f"\"{g['x']}\" is from {name}")
        return out


def _near(name: str) -> str:
    """A day of the week as he may write it: "thrusday", "friday's"."""
    name = name.removesuffix("'s")
    return name if len(name) < 4 or name in DAYS or name in NEAR else next(iter(get_close_matches(name, WRITTEN, 1, .75)), name)


def spoken_wait(secs: float) -> str:
    return f"about {round(secs / 60)} minutes" if secs >= 90 else f"about {max(10, math.ceil(secs / 10) * 10)} seconds"


def _ready(out: dict) -> str:
    """How long it takes, for a head line that says something is on its way."""
    return "" if out["away"] or not out["secs"] else f", ready in {spoken_wait(out['secs'])}"


def _first(text: str, size: int = 90) -> str:
    said = " ".join(text.split())
    return said if len(said) <= size else said[:size].rsplit(" ", 1)[0] + "…"
