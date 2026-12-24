"""The desk of the posts he writes together with Claude: saved sessions, the queue of questions to Claude, the
source pages, and the files of a finished text. The rules of one post are in live_post.py; nothing here decides them.

Claude is asked through the bridge (hooks/register.js), which fetches open questions from /asks and brings the
answers back to /ask. The page asks /live for what to draw and waits there for the next change.
"""
from __future__ import annotations

import copy
import datetime as dt
import difflib
import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

import board_state as state
import board_store as store
import check_post
import editorial
import his_text
import live_picture as picture
import live_post as live
import live_prompts as prompts
import post_review
import post_picture
import preferences
import render
import source_pages as pages

READ_WAIT = 4.0  # seconds the writing waits for the source pages; a later page still joins for the fact check
TOGETHER = {"chat": 8.0, "page": 3.0}  # seconds in which an Undo from here, after one from the other side, is the same wish said twice
LONGER = 4.0  # seconds after the time he was told before the page says that it takes longer
AWAY = 6.0  # seconds without the bridge before the page says that Claude is not open
LET_GO = 25.0  # seconds without the bridge before a line that waits for Claude is his again
SILENT = 12.0  # seconds a question may stay without a sign of life from the bridge that took it
AT_ONCE = 8
BESIDE = 5  # of these, at most this many may be for versions he did not ask for: his own click never waits behind them
CLICKED = ("line", "more", "fit", "stronger", "picture", "repair", "look")  # what he pressed a button for, or waits for on the screen
TRIES = 3
LIMIT = re.compile(r"(?i)usage limit|hit your|limit reached|resets? (?:at|in)|out of (?:extra )?usage")  # how Claude Code says it
PAGES = 3
ROOM_FOR = {"F": 5200, "R": 4600, "W": 9000, "X": 4000, "Z": 4000}  # characters of each source Claude reads
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
OPEN = ("picked", "draft_ready", "text_approved", "visual_ready", "ready")
KEPT = "Kept as a rule for all your posts: "
CLOSED = "Claude is closed. Open your LinkedIn project in Claude, or change the line yourself."
PICTURE = {"post": "image", "carousel": "carousel", "infographic": "infographic"}
WISH = "picture-wish.txt"  # what he asked the picture to show, in his own words
EARLIER = re.compile(r"(?i)\b(?:older|old one|earlier|previous(?:ly)?|last (?:post|week|month|time)|voice of|sounds? like|like (?:the|my|that) (?:\w+ )?(?:one|post)|did i|have i|i (?:once )?(?:wrote|said|told|posted)|my .{0,20}post)\b")
CHANGED = "the text changed"  # why the work on a picture ended


def _seconds(a: str | None, b: str | None) -> int:
    """Between two times of the board, or 0 when one of them is missing."""
    try:
        return max(0, round((dt.datetime.fromisoformat(b or "") - dt.datetime.fromisoformat(a or "")).total_seconds()))
    except (ValueError, TypeError):
        return 0


def _for_him(note: str) -> str:
    """A checker's note from before the editor, said to him: whole sentences, and "his" is "your"."""
    said = re.sub(r"\b(H|h)is\b", lambda m: "Your" if m[1] == "H" else "your", note.replace("post.txt", "your post"))
    out = ""
    for part in re.findall(r"[^.!?]+[.!?]+(?:['\"’”]+)?", said):
        if len(out) + len(part) > 200:
            break
        out += part
    return out.strip()


def spoken(date: str) -> str:
    try:
        d = dt.date.fromisoformat(date)
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    except ValueError:
        return date


WAITS = re.compile(r"(?i)check before public use|not yet published|confirm before")


def retold(blocks: list[dict]) -> list[dict]:
    """One thing he told stands in two rows of his facts, and only one of them says that it is not for the public yet. Then the other is shut too:
    it comes from the same message and tells the same. A row that is off limits for a name in it says nothing about the others."""
    at = lambda b: set(re.findall(r"\bc\d+ m\d+\b", b["x"]))
    says = lambda b: {w for w in pages.terms(re.sub(r"\bc\d+ m\d+\b", " ", b["x"])) if not re.search(r"\d", w) and w[:3].capitalize() not in {m[:3] for m in MONTHS}}
    shut = [(at(b), says(b)) for b in blocks if WAITS.search(b["x"]) and at(b)]
    return [dict(b, shut=True) if not b.get("shut") and any(at(b) & where and len(says(b) & what) > 2 for where, what in shut) else b for b in blocks]


def drafted(blocks: list[dict]) -> list[dict]:
    """His Radar holds posts an assistant wrote for him. What they say about his life is no fact until he says so."""
    under = 0
    for b in blocks:
        raw = str(b.get("raw") or b["x"])
        if b["t"] == "h":
            level = len(raw) - len(raw.lstrip("#"))
            under = 0 if under and level <= under else under
            under = under or (level if re.search(r"(?i)\bdrafts?\b", b["x"]) else 0)
        elif under or re.search(r"(?i)\bdraft\b", raw):
            b["draft"] = True
    return blocks


def story_key(idea: dict) -> str:
    return hashlib.sha256(state.words(idea["hook"] + " " + idea.get("story", "")).encode()).hexdigest()[:16]


class Room:
    """One post being written: its saved session and what is only true while the server runs."""

    def __init__(self, key: str, s: dict[str, Any], docs: dict[str, dict], chosen: dict[str, list[int]]) -> None:
        self.key, self.s, self.docs, self.chosen = key, s, docs, chosen
        self.names: set[str] = set()  # what this same post was called before it had its folder
        self.asks: dict[str, dict[str, Any]] = {}
        self.partial: dict[str, str] = {}
        self.tries: dict[str, int] = {}
        self.later: dict[str, float] = {}
        self.reading = 0  # source pages still being opened
        self.n = 1
        self.away = False
        self.drawing = 0  # the number of the drawing that is being made on this computer now
        self.rules = ""
        self.written = str(s.get("held") or "")  # what the reviews on disk already say
        self.due: dict[str, tuple[float, int]] = {}  # what the page said about the time: until when, and after which click of his
        self.clicks = 0
        self.echo_of: tuple[str, float] = ("", 0.0)  # the text that was held against his other posts, and when
        self.stands: tuple = ()  # the day and the pages his approval was last held against

    @property
    def version(self) -> str:
        return f"{self.key}:{self.n}"


class LiveDesk:
    """Mixed into board_server.Desk, under its lock."""

    folder: Path
    lock: Any

    def _live_start(self) -> None:
        self.live_change = threading.Condition(self.lock)
        self.rooms: dict[str, Room] = {}
        self.bridge_seen = time.monotonic() - AWAY  # after a restart Claude gets a moment to come back before anything is given up
        self.corrected: tuple[int, list[str]] = (0, [])  # his rules file as it was read last, and the corrected numbers in it
        self.no_calls = False  # this Claude Code cannot answer single questions; posts go to the writer agent
        self.ask_no = int(time.time() * 10) % 1_000_000_000
        self.stops: list[int] = []
        self.undid: dict[str, dict] = {}  # post folder -> the last Undo: from the page or the chat, when, and how the post stood after it
        try:
            saved = store._read_json(self.folder / store.OURS / "pace.json")
        except (OSError, store.Unreadable):  # no post was written here yet
            saved = None
        self.pace: dict[str, float] = {k: float(v) for k, v in saved.items() if (k in live.EXPECT or k == "stories") and type(v) in (int, float)} if isinstance(saved, dict) else {}

    # ----- which post -----
    def _live_file(self, key: str) -> Path:
        return self.folder / key / "live.json" if key.startswith("posts/") else self.folder / store.OURS / "live" / (key + ".json")

    def _live_sources_file(self, key: str) -> Path:
        path = self._live_file(key)
        return path.with_name("live-sources.json" if key.startswith("posts/") else key + "-sources.json")

    def _live_day(self, date: object) -> dict:
        if not isinstance(date, str):
            raise state.Refused("Choose a day in your week.")
        state.parse_date(date)
        day = self._on_board(date)  # type: ignore[attr-defined]
        if day is None or state.pick_of(day) is None:
            raise state.Refused("Choose a story for this day first.")
        return day

    def _live_kept(self, row: dict) -> dict:
        """The finished post of a story he left for another pick, as its folder holds it now. Words he changed in the file by
        hand count too, as long as the folder is still about this story."""
        words = self._written(row["post_dir"])  # type: ignore[attr-defined]
        if not row.get("post") or not words["post"]:
            return {}
        if words["post"] == row["post"] and words["comment"] == row.get("comment", ""):
            return words
        try:
            story = json.loads(his_text.read(self._live_file(row["post_dir"])))["story"]
        except (OSError, ValueError, KeyError, TypeError):
            return {}
        return words if all(story.get(k) == row["idea"].get(k) for k in ("hook", "story")) else {}

    def _live_room(self, day: dict) -> Room | None:
        """The session of a day's pick. A text that something else has changed since is no longer a session."""
        idea = state.pick_of(day)
        if not idea or day["status"] not in OPEN:
            return None
        key = day.get("post_dir") or story_key(idea)
        room = self.rooms.get(key)
        if room is None:
            path = self._live_file(key)
            if path.is_symlink() or not path.is_file():
                return None
            try:
                saved = json.loads(his_text.read(path))
                if saved["schema"] != live.SCHEMA:
                    return None
                room = Room(key, live.upgrade(saved), {}, {})
            except (OSError, ValueError, KeyError, TypeError):
                return None
            try:
                kept = json.loads(his_text.read(self._live_sources_file(key)))
                room.docs, room.chosen = kept["docs"], kept["chosen"]
                for doc in room.docs.values():
                    if doc.pop("opening", None):  # the server stopped while this page was being opened
                        doc["closed"] = "This page took too long to open."
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self._live_gather(room, idea)  # without its sources nothing in the text could be checked
            self.rooms[key] = room
        s = room.s
        if s["date"] != day["date"] or s["idea_id"] != idea["id"]:  # moved to another day, words and all
            s.update(date=day["date"], week=day["week"], day=day["key"], idea_id=idea["id"])
            room.rules = ""
        if self._live_outside(room):
            self._live_changed(room)
        self._live_stands(room, day)
        return room

    def _live_stands(self, room: Room, day: dict) -> None:
        """His yes is to the words. It goes with them to another day, and it is there when he comes back to the story."""
        s, now = room.s, (day["date"], day.get("page") or "", day["status"])
        if room.stands == now:
            return
        room.stands = now
        if live.approved(s) and s.get("approved_page", now[1]) == now[1] and not self._live_receipt(day):
            try:
                self._live_carry(day["date"], self._live_word(s))
            except state.Refused:
                pass

    def _live_word(self, s: dict) -> dict:
        """The receipt of his yes to these words."""
        return {"as_is": True, "score": (live.now_score(s) or {}).get("total"), "saved": s.get("approved_at") or self.now()}  # type: ignore[attr-defined]

    def _live_outside(self, room: Room) -> bool:
        """He may open post.txt or first-comment.txt and change it there. His file wins over what is in the editor."""
        s = room.s
        if not s["blocks"] or not s["disk"] or not room.key.startswith("posts/"):
            return False
        file = self._written(room.key)  # type: ignore[attr-defined]
        post, comment = live.even(file["post"]), file["comment"]
        if not post or [live.digest(post), live.digest(comment)] == s["disk"]:  # an empty file is a file that is being saved
            return False
        since = dt.datetime.fromtimestamp(s["changed"]).isoformat(timespec="seconds")
        claude = any(e["week"] == s["week"] and e["day"] == s["day"] and e["text"] != "visual" and (e["state"] == "running" or e["ended_at"] >= since) and e["started_at"] for e in self.events)  # type: ignore[attr-defined]
        s["disk"] = [live.digest(post), live.digest(comment)]
        old = live.text(s)
        live.outside(s, post, comment, "claude" if claude else "you", time.time())
        if live.text(s) != old:
            self._live_free(room, drawn=True)
        room.written = ""
        store.trace(self.folder, "live", what="files changed outside", date=s["date"])
        return True

    def _live_gone(self) -> bool:
        return time.monotonic() - self.bridge_seen > AWAY

    def _live_sync(self) -> None:
        """After any change on the board: a session whose story is no longer picked rests until it is picked again."""
        if not self.rooms:
            return
        picked = set()
        cfg = self.settings()  # type: ignore[attr-defined]
        weeks = {r.s["week"] for r in self.rooms.values()} | {state.monday_for(self.today(), cfg["week_start"], w) for w in ("this", "next")}  # type: ignore[attr-defined]
        for week in weeks:
            for d in self.load(week)[0]["days"]:  # type: ignore[attr-defined]
                if (idea := state.pick_of(d)) and d["status"] in OPEN:
                    picked.add(d.get("post_dir") or story_key(idea))
        for key in [k for k in self.rooms if k not in picked]:
            room = self.rooms.pop(key)
            for name in list(room.asks):
                self._live_drop(room, name)
            self.live_change.notify_all()

    def live_card(self, day: dict) -> dict | None:
        """What the week shows about a post in the editor."""
        room = self._live_room(day)
        if room is None:
            return None
        clock = self._live_clock(room)
        s = room.s
        here = bool(s["blocks"])
        busy = here and not s["stopped"] and not s["failed"] and bool(s["push"] or s["lines"] or s["fit"] or s["auto"])
        goes_on = here and not (busy or s["stopped"] or s["failed"] or s["approved"] or s["seen"] or room.away)
        checking = here and not (busy or s["stopped"] or s["failed"] or s["approved"] or room.away) and not live.now_score(s) and clock["all"] > 0
        more = "" if not goes_on or checking else "Claude is trying a better version" if s["second"] else ""
        return {"here": here, "own": s["own"], "state": "failed" if s["failed"] else "stopped" if s["stopped"] else "changing" if busy else "ready" if here else "writing",
                "secs": clock["change"] if busy else clock["all"] if checking else clock["text"], "more": more, "checking": checking, "open": len(live.queue(s)), "late": len(live.problems(s)) if here else 0, "away": room.away, "score": (live.now_score(s) or {}).get("total") if here else None, "picture": self._live_shown(room, day) if here else "", "told": next((e["day"].split(" ", 1)[-1] for e in live.echoed(s) if e["story"] and e["on"] < self.today()), "") if here and not s["approved"] else "",  # type: ignore[attr-defined]
                "lapsed": bool(s["approved"]) and not self._live_receipt(day)}

    def _live_shown(self, room: Room, day: dict) -> str:
        """The kind of picture the post has, for its card in the week. Nothing while another one is being made or when it shows an earlier text."""
        if not day.get("page") or self._live_drawn(room):
            return ""
        page = self._live_page(day, live.text(room.s), room.s.get("pic_ok", ""))
        return PICTURE.get((state.pick_of(day) or {}).get("format", ""), "") if page["picture"] and not page["stale"] else ""

    def _live_twin(self, board: dict, key: str) -> None:
        """The same words picked for two days would be one session for both, and one of the two posts would be lost."""
        start, today = self.settings()["week_start"], self.today()  # type: ignore[attr-defined]
        day = next(d for d in board["days"] if d["key"] == key)
        idea, mine = state.pick_of(day), state.day_date(board["week"], key, start)
        if not idea or day.get("post_dir"):
            return
        for week in {board["week"], *(state.monday_for(today, start, w) for w in ("this", "next"))}:
            for d in (board if week == board["week"] else self.load(week)[0])["days"]:  # type: ignore[attr-defined]
                on, other = state.day_date(week, d["key"], start), state.pick_of(d)
                if other and today <= on != mine and not d.get("post_dir") and story_key(other) == story_key(idea):
                    when = state.NAMES[d["key"]] + ("" if week == board["week"] else f" {int(on[8:])} {MONTHS[int(on[5:7]) - 1]}")
                    raise state.Refused(f"This story is on {when} already. Move it from there, or change its words first.")

    # ----- his clicks -----
    def live_act(self, body: object) -> dict:
        if not isinstance(body, dict) or not isinstance(body.get("do"), str):
            raise state.Refused("Something went wrong. Reload this page. Your post is saved.")
        with self.lock:
            body = self._live_meant(body)
            day = self._live_day(body.get("date"))
            if body["do"] == "open":
                return self._live_open(day)
            if body["do"] == "typo":
                return self._live_typo(day, body)
            room = self._live_room(day)
            if room is None:
                raise state.Refused("This post changed somewhere else. Go back to the week and open it again.")
            do = body["do"]
            if do in ("approve", "revoke", "copy"):
                return self._live_yes(room, day, body)
            if do == "posted":  # he put it on LinkedIn himself and says so
                if not self._live_receipt(day):
                    raise state.Refused("Approve this version first, then say that you posted it.")
                return self.act({"type": "posted", "week": day["week"], "day": day["key"]})  # type: ignore[attr-defined]
            if do == "norule":  # what he said holds for this post alone
                if not room.s["ruled"]:
                    raise state.Refused("That is no rule any more.")
                self.drop_rule(room.s["ruled"])
                room.s["said"], room.s["ruled"] = room.s["said"].replace(KEPT + room.s["ruled"] + ".", "It holds for this post only and is no rule."), ""
                self._live_changed(room)
                return {"ok": True, "v": room.version}
            room.clicks += 1
            if do == "visual":
                out = self._live_visual(room, day, body)
                self._live_forget(day["date"], do)
                return out
            if room.s["blocks"] and self._live_gone() and not self.no_calls and (
                    do in ("line", "more", "stronger", "weakest") or do == "claim" and body.get("how") in ("out", "fix")):
                raise state.Refused(CLOSED)
            if self.no_calls and do in ("line", "more", "stronger", "weakest", "go", "auto"):
                raise state.Refused(live.WHY["old"])
            if do == "stop":
                text, drawn = self._live_works(room), self._live_drawn(room)
                if drawn and (body.get("all") or not text):  # from the chat everything stops, on the page the picture has its own button
                    self._live_visual(room, day, {"format": "stop", "undo": True})
                    self._live_forget(day["date"], do)
                elif not text:
                    raise state.Refused("Claude is not working on this post, so there is nothing to stop.")
                if not text:
                    return {"ok": True, "v": room.version}
            if do == "undo" and live.drawing(room.s) and not live.asked_for(room.s) and self._live_pic_event(room):  # the picture that is being made is the last thing he did
                return self._live_visual(room, day, {"format": "stop", "undo": True})
            who = "chat" if body.get("by") == "chat" else "page"
            if do == "undo" and (last := self.undid.get(room.key)) and last["by"] != who and last["at"] == [room.s["steps"], live.digest(live.text(room.s))] and time.monotonic() - last["when"] < TOGETHER[who]:
                if who == "chat":
                    raise state.Refused(f"He took that back on the page a moment ago, so nothing more was undone. The post reads as it did before that change. When he wants one more step back: post {day['date']} undo, once more in a few seconds.")
                room.s["said"] = "That is taken back already, from the chat. Press Undo once more for the step before it."  # one wish, said twice in the same moment
                self.undid.pop(room.key)
                self._live_changed(room)
                return {"ok": True, "v": room.version}
            yes = self._live_receipt(day) if do == "comment" else None
            before = copy.deepcopy(room.s)
            try:
                live.act(room.s, body, time.time())
                live.corrects(room.s, live.text(before), self._live_docs(room))
                if do == "correct" and body.get("how") == "all" and (x := before["correct"]):
                    self.keep_rule(live.correction(x), live.correction(x), day["date"])
                    room.s["said"] = f"Kept. Later posts say {x['now']} too."
            except (state.Refused, KeyError, TypeError, ValueError, IndexError) as e:
                room.s = before
                raise e if isinstance(e, state.Refused) else state.Refused("Something went wrong. Reload this page. Your post is saved.") from e
            if self.no_calls or self._live_gone():  # nobody can read the rest of the text after a new hook now, so the post does not wait for that
                if room.s["fit"]:
                    live.give_up(room.s, "fit:", "old" if self.no_calls else "closed", time.time())
                for name in [n for n, line in room.s["lines"].items() if not line["asked"] and room.s["blocks"]]:
                    live.give_up(room.s, f"line:{name}:0", "closed", time.time())
            if before["blocks"] and live.text(room.s) != live.text(before) or room.s["lines"] and not before["lines"]:
                self._live_free(room)
            self._live_learn(room.s, before, body)
            if do == "undo":
                self.undid[room.key] = {"by": who, "at": [room.s["steps"], live.digest(live.text(room.s))], "when": time.monotonic()}
            if do in ("undo", "redo") and room.s["shown"] and room.s["shown"] != before["shown"]:
                self._live_show(room, room.s["shown"])
            if do == "go":
                room.tries.clear()
                room.later.clear()
            self._live_changed(room)
            self._live_forget(day["date"], do)
            if yes:  # the words he approved are the same words, and the comment is his own
                self._live_carry(day["date"], yes)
                self._live_bump(room)
            return {"ok": True, "v": room.version}

    def _live_meant(self, body: dict) -> dict:
        """The page says which post he pressed on. When that post went to another day in the same moment, his click goes there with it, never into the post that stands here now."""
        seen, date = body.get("seen"), body.get("date")
        if not isinstance(seen, str) or not isinstance(date, str) or not (key := seen.rpartition(":")[0]):
            return body
        day = self._on_board(state.parse_date(date).isoformat())  # type: ignore[attr-defined]
        idea = state.pick_of(day) if day else None
        room = self._live_room(day) if day and idea else None
        if idea and (room is None or key in (room.key, *room.names, story_key(idea))):
            return body
        if to := self._live_where(seen, date):
            return dict(body, date=to)
        if idea:
            raise state.Refused("Another story was picked for this day in the meantime, so your last click was not used. This is the post that stands here now.")
        return body

    def _live_typo(self, day: dict, body: dict) -> dict:
        """A word he put right in a post that is on LinkedIn already. The post stays marked as posted."""
        self._writable(day["week"])  # type: ignore[attr-defined]
        words = live.even(str(body.get("text") or ""))
        if day["status"] != "posted" or not self._written(day.get("post_dir"))["post"]:  # type: ignore[attr-defined]
            raise state.Refused("This post is not marked as posted, so you can change it on its own page.")
        if not words:
            raise state.Refused("Type the text first.")
        if len(words) > state.TEXT_MAX:
            raise state.Refused(f"This is over LinkedIn's limit of {state.TEXT_MAX:,} characters. It is not saved yet: make it shorter.")
        store._write_whole(self.folder / day["post_dir"] / "post.txt", words + "\n")
        store.trace(self.folder, "live", what="typo in a posted post", date=day["date"])
        self.tell()  # type: ignore[attr-defined]
        return {"ok": True}

    def _live_works(self, room: Room) -> bool:
        """Claude is at work on the words of this post, or on a better version of them."""
        s = room.s
        return not s["stopped"] and not s["failed"] and bool(s["more"] or s["lines"] or s["later"] or s["auto"] or s["second"] or not s["blocks"] or self._live_clock(room)["all"])

    def _live_drawn(self, room: Room) -> dict | None:
        """The work on the board that makes a picture for this post now, whoever does it."""
        self._live_pic_event(room)
        return next((e for e in self.waiting if e["week"] == room.s["week"] and e["day"] == room.s["day"] and e["kind"] == "fix_post" and e["text"] == "visual"), None)  # type: ignore[attr-defined]

    def _live_forget(self, date: str, do: str) -> None:
        """He changed this post after a move or a pick from the chat, so "undo that" means the change."""
        last = self.chat_last  # type: ignore[attr-defined]
        if last and do != "go" and date in (last["day"], last["to"]):
            self.chat_last = None

    def _live_receipt(self, day: dict) -> dict | None:
        """His approval of this post, when it stands."""
        return self._approval(day["date"]) if (self._review_snapshot(day) or {}).get("approved") else None  # type: ignore[attr-defined]

    def _live_carry(self, date: str, yes: dict) -> None:
        """The approval goes on for the same words after something beside them changed."""
        now = self._review_snapshot(self._live_day(date)) or {}  # type: ignore[attr-defined]
        if revision := now.get("revision") or now.get("as_is"):
            store._write_whole(self._approval_file(date), json.dumps(dict(yes, revision=revision)))  # type: ignore[attr-defined]

    def _live_open(self, day: dict) -> dict:
        idea = state.pick_of(day)
        assert idea is not None
        room = self._live_room(day)
        if room is None:
            if day["read_only"]:
                raise state.Refused("This week was made with a newer version. You can read it but not change it.")
            if self._day_busy(day["week"], day["key"]):  # type: ignore[attr-defined]
                raise state.Refused(f"{state.NAMES[day['key']]}'s post is being written. Wait until it has finished.")
            if day.get("post_dir") or day["status"] != "picked":
                room = self._live_adopt(day, idea)
                return {"ok": True, "v": room.version} if room else {"ok": True, "review": True}
            if idea.get("private_warning"):
                raise state.Refused("Your Radar marks part of this story as private. Open the story and take that part out first.")
            if idea.get("unfinished"):
                raise state.Refused("This story still has an open note in square brackets. Fill it in or take it out first.")
            if self.no_calls and (live.is_notes(idea) or not (idea.get("own") or idea.get("author_edit"))):
                self.act({"type": "prepare_day", "day": day["key"], "idea_id": idea["id"], "week": day["week"]})  # type: ignore[attr-defined]
                return {"ok": True, "agent": True}
            approved = bool((self._own_copy(day, idea) or {}).get("approved"))  # type: ignore[attr-defined]
            s = live.new(day["date"], day["week"], day["key"], idea, time.time(), day["key"] == "sun")
            room = self.rooms[story_key(idea)] = Room(story_key(idea), s, {}, {})
            self._live_gather(room, idea)
            store.trace(self.folder, "live", what="open", date=day["date"], own=s["own"])
            self._live_changed(room)
            if approved:  # his own words were approved before the editor opened them, and they are the same words
                self._live_yes(room, self._live_day(day["date"]), {"do": "approve", "text": live.digest(live.text(s))})
        return {"ok": True, "v": room.version}

    def _live_shows(self, day: dict) -> list[str]:
        """The picture a day has now, as Undo remembers it: its kind, and the page that shows it."""
        return [(state.pick_of(day) or {}).get("format") or "text", store.newest_pages(self.folder, day.get("post_dir") or "").get("ready", "")]

    def _live_show(self, room: Room, shown: list[str]) -> None:
        """Undo and Redo of a picture: the kind and the page it had."""
        board = self._writable(room.s["week"])  # type: ignore[attr-defined]
        day = next(d for d in board["days"] if d["key"] == room.s["day"])
        if (idea := state.pick_of(day)) is None:
            return
        idea.update(format=shown[0], format_edit="yes")
        if day["status"] in ("ready", "visual_ready", "text_approved"):
            day.update(status="draft_ready", note="")
        self._save(board)  # type: ignore[attr-defined]
        store.show_page(self.folder, room.key, shown[1])
        room.stands = ()
        self.tell()  # type: ignore[attr-defined]

    def _live_adopt(self, day: dict, idea: dict) -> Room | None:
        """A post from before the editor, or changed outside it: its words, its checks and its score as its folder holds them."""
        words = self._written(day.get("post_dir"))  # type: ignore[attr-defined]
        if not words["post"] or day["status"] not in OPEN:
            return None
        root = self.folder / day["post_dir"]
        s = live.new(day["date"], day["week"], day["key"], dict(idea, own=False, author_edit=""), time.time(), day["key"] == "sun")
        room = Room(day["post_dir"], s, {}, {})
        self._live_gather(room, idea, keep=False)
        found = post_review.findings(root, words["post"])
        checked, score = None, None
        if found:
            claims, marks, holds = self._live_reviews(root)
            said = live.pages.normal(words["post"])
            for c in claims:
                fine = c["verdict"] in check_post.OK_VERDICTS
                if fine and (c["text"].endswith("?") or live.pages.normal(c["quote"]) in said and re.search(r"(?i)hypothe|calculat|example|assum|reason|post\.txt", c["source"])):
                    c.update(verdict="none", quote="")  # a question, or an example the post itself makes up: there is no source to show
                c["why"] = "" if fine else _for_him(c["why"])
            told = [{"t": "say", "who": " · ".join(x for x in (c["source"], c["date"]) if x), "x": c["quote"], "url": c["url"]} for c in claims if c["quote"]]
            if told:
                room.docs["Q"] = {"kind": "source", "title": "What the check found", "short": "the fact check", "site": "", "by": "", "date": "", "url": "", "closed": "",
                                  "file": "reviews/fact-check.json", "blocks": told}
            checked = [{"words": c["text"], "quote": c["quote"], "verdict": "none" if c["verdict"] == "none" else "found" if c["verdict"] in check_post.OK_VERDICTS else "differs" if c["verdict"] == "differs" else "missing",
                        "why": c["why"]} for c in claims]
            score = {"total": found["score"], "marks": marks, "gate": "", "holds": holds, "passes": found["score"] >= live.BAR and not found["missing"], "weak": None}
        live.adopt(s, words["post"], words["comment"], checked, score, self._live_docs(room))
        if live.text(s) != live.even(words["post"]):
            return None
        s["disk"] = [live.digest(live.text(s)), live.digest(words["comment"])]
        if found:
            s["held"] = room.written = self._live_key(s)
        self.rooms[room.key] = room
        self._live_keep_sources(room)
        store.trace(self.folder, "live", what="open", date=day["date"], adopted=True, checked=bool(found))
        self._live_changed(room)
        return room

    def _live_reviews(self, root: Path) -> tuple[list[dict], dict[str, float], str]:
        """The claims, the marks and the main point of an earlier review, whatever part of it can be read."""
        try:
            claims = json.loads(his_text.read(root / "reviews" / "fact-check.json")).get("claims") or []
        except (OSError, ValueError, AttributeError):
            claims = []
        clean = [{k: " ".join(str(c.get(k) or "").split()) for k in ("text", "quote", "verdict", "source", "date", "url")} | {
            "why": " ".join(str(c.get("why") or c.get("note") or "").split())} for c in claims if isinstance(c, dict) and c.get("text")]
        report = his_text.read(post_review._critique(root))
        card = re.search(r"^scorecard:[ \t]*(\{.+\})[ \t]*$", report, re.I | re.M)
        marks = {k: float(v[0]) for k, v in json.loads(card[1]).items() if k in live.NAMED and isinstance(v, list) and v and type(v[0]) in (int, float)} if card else {}
        main = re.search(r"^## Main problem\s*\n(.+)$", report, re.I | re.M)
        holds = " ".join(re.findall(r"[^.!?]+[.!?]", main[1])[:2]).strip() if main else ""
        return clean, marks, " ".join(holds.split())[:320]

    def _live_yes(self, room: Room, day: dict, body: dict) -> dict:
        """Approve, take back, copy: the same receipts as everywhere on the board, for exactly the words he saw."""
        do, s = body["do"], room.s
        if not s["blocks"]:
            raise state.Refused("The post is still being written.")
        if s["lines"] or s["push"] or s["fit"]:
            raise state.Refused(live.CHANGING)
        if do == "revoke" and not self._live_receipt(day):  # a second click on the same button
            return {"ok": True, "v": room.version}
        if body.get("text") != live.digest(live.text(s)):
            raise state.Refused("The text changed a moment ago. Read it again, then press the button once more.")
        review = self._review_snapshot(day) or {}  # type: ignore[attr-defined]
        revision = review.get("revision") or review.get("as_is")
        if not revision:
            raise state.Refused("This post cannot be approved yet. Reload this page and try again." if not review.get("busy") else "Claude is still working on this post.")
        action = {"revoke": "revoke", "approve": "approve" if review.get("revision") else "approve_as_is"}.get(do) or ("comment" if body.get("what") == "comment" else "post")
        window = self._live_window(s["date"])
        out = self.review_action({"week": window, "date": s["date"], "revision": revision, "action": action})  # type: ignore[attr-defined]
        if do in ("approve", "revoke"):
            if do == "approve":
                s.update(stopped=False, failed="", trouble="")  # it is finished by his word, whatever was stopped before
            s.update(auto=0, approved=live.digest(live.text(s)) if do == "approve" else "", approved_page=day.get("page") or "", approved_at=self.now(), open_then=len(live.problems(s)))  # type: ignore[attr-defined]
            s["knew"] = {"slips": [x["wrong"] for x in live.open_slips(s, False)], "scored": bool(live.now_score(s))} if do == "approve" else None  # what comes to light after this he hears on the page
            self._live_changed(room)
        if do == "approve":
            store.trace(self.folder, "live", what="approve", date=s["date"], seconds=round(time.time() - s["began"]), score=(live.now_score(s) or {}).get("total"))
            self._live_picks(s)
        self._live_bump(room)
        return dict(out, v=room.version)

    def _live_visual(self, room: Room, day: dict, body: dict) -> dict:
        """The picture comes after the words, and leaves them as they are. Claude plans it and this computer draws it; an agent
        does both when single questions are not possible here."""
        idea = state.pick_of(day)
        assert idea is not None
        kind, wish, room.s["wants"], room.s["seen"] = body.get("format") or idea.get("format"), body.get("text", ""), "", True
        if kind == "later":  # he asked for a picture under a question, and wants none now
            self._live_changed(room)
            return {"ok": True, "v": room.version}
        if kind == "keep":  # the text changed since, and he says that the picture still fits it
            live.keep(room.s)
            room.s["pic_ok"] = live.digest(live.text(room.s))
            self._live_changed(room)
            return {"ok": True, "v": room.version}
        better = kind == "better"  # what Claude itself would still improve on the picture he has
        if better:
            kind, wish = idea.get("format"), self._live_page(day, "")["remark"]
            if not wish:
                raise state.Refused("This picture has changed. Reload this page.")
        if room.s["said"] and room.s["said"] == room.s["pic_ask"] or re.match(r"Claude stopped\. The post", room.s["said"]):  # it was about what he asked for before
            room.s["said"] = ""
        had = (self._live_drawn(room) or {}).get("old")
        old = had or self._live_shows(day)  # before this one, and before the one that is being made
        room.s["pic_left"] = room.s["pic_ask"] = ""
        if kind == "stop":  # he stops this one. The picture he had is there again, and so are his words in the box
            self._live_free(room, "", drawn=True)
            room.s["pic_left"], room.s["pic"] = (room.s.get("pic") or {}).get("wish", ""), None
            if had and (had[1] and had[0] != "text" or body.get("undo")):
                self._live_show(room, had)
            if body.get("undo"):
                room.s["said"] = "Claude stopped. The post is as it was."
            self.tell()  # type: ignore[attr-defined]
            self._live_changed(room)
            return {"ok": True, "v": room.version}
        if kind not in ("post", "carousel", "infographic", "text") or not isinstance(wish, str) or len(wish) > 500:
            raise state.Refused("Choose an image, a carousel or an infographic.")
        if kind == "text":  # he wants none
            self._live_free(room, "")
        if not room.s["blocks"]:
            raise state.Refused("The post is still being written. The picture comes after the words.")
        if (pic := room.s.get("pic")) and self._live_pic_event(room):  # what he asks for now replaces what is being made
            if (kind, wish.strip()) == (pic["format"], pic["wish"]):  # the same button twice
                return {"ok": True, "v": room.version}
            self._live_free(room, "", drawn=True)
            self._live_pic_event(room)
        if self._day_busy(day["week"], day["key"]):  # type: ignore[attr-defined]
            raise state.Refused("Claude is already working on this post.")
        yes = self._live_receipt(day) or (self._live_word(room.s) if kind == "text" and live.approved(room.s) else None)  # a picture that came after his yes goes, and the yes is there again
        if idea.get("format") != kind:
            board = self._writable(day["week"])  # type: ignore[attr-defined]
            chosen = state.pick_of(next(d for d in board["days"] if d["key"] == day["key"]))
            assert chosen is not None
            chosen.update(format=kind, format_edit="yes")
            self._save(board)  # type: ignore[attr-defined]
        if yes:  # his yes was to the words, and they are the same words
            self._live_carry(day["date"], yes)
        if kind == "text":
            if old[0] != "text":
                room.s["shown"] = old
                live.keep(room.s)
                room.s["shown"] = ["text", old[1]]
            self.tell()  # type: ignore[attr-defined]
            self._live_changed(room)
            return {"ok": True, "v": room.version}
        have = self._live_plan(day, kind) if wish.strip() and not better else None
        ask = picture.which_colour(wish, have) if have and (picture.no_colour(wish, have) and len(wish.split()) < 16 or picture.same_colour(wish, have)) else ""
        if have and not ask and (full := picture.enlarged(wish, have, kind)) and full[0]["slides"] == have["slides"]:
            ask = full[1]
        if ask:  # nothing to draw yet, and no words of his are lost
            room.s["said"] = room.s["pic_ask"] = ask  # the box stays open with this over it, and what he types is the answer
            self.tell()  # type: ignore[attr-defined]
            self._live_changed(room)
            return {"ok": True, "v": room.version}
        path = self.folder / room.key / WISH
        if wish.strip():
            store._write_whole(path, wish.strip() + "\n")
            if not better:
                self._live_note(room.s, "change", wish, PICTURE[kind])
        else:
            path.unlink(missing_ok=True)
        base = self._live_plan(day, kind)
        exact = (picture.swapped(wish, base, kind) or picture.enlarged(wish, base, kind)) if base and wish.strip() and not better else None  # he names the words himself, so nothing is planned again
        event = self._live_draw_job(room.s, idea["id"], kind)
        event["old"] = old
        if not self.no_calls:
            event["taken"] = event["quick"] = True  # no agent takes this one up
            room.s["pic"] = {"job": event["id"], "format": kind, "wish": wish.strip(), "phase": "picture", "n": self._live_turn(room), "since": time.time(), "began": time.time(), "base": base, "spec": None,
                             "problem": "", "faults": [], "tries": 0, "repairs": 0, "looks": 0, "made": "", "passed": None, "note": "", "show": [], "better": "", "first": None, "old": old, "step": room.s["steps"], "says": "", "yes_at": room.s.get("approved_at", "")}
            if exact:
                room.s["pic"].update(spec=exact[0], says=exact[1])
                self._live_pic_next(room, "draw", "Changing that on the " + PICTURE[kind])
            if base and (exact or picture.CHANGE.search(wish) or picture.LARGER.search(wish) or picture.only_page(room.s["pic"])) and not better:  # one thing changes, and no second look changes three more
                room.s["pic"]["looks"] = 1
        self._save_jobs()  # type: ignore[attr-defined]
        self.tell()  # type: ignore[attr-defined]
        self._live_changed(room)
        return {"ok": True, "v": room.version}

    def _live_wanted(self, room: Room, draw: dict) -> None:
        """The picture he asked for in the box for the text, in the kind he named or the one the post has."""
        try:
            day = self._live_day(room.s["date"])
            has = (state.pick_of(day) or {}).get("format")
            kind = draw["format"] or (has if has in PICTURE else "post")
            self._live_visual(room, day, {"format": kind, "text": draw["text"]})
            room.s["said"] = f"The text stays as it is. Claude is making the {PICTURE[kind]}."
        except state.Refused as e:
            room.s["said"] = str(e)

    def _live_draw_job(self, s: dict, idea_id: str, kind: str) -> dict:
        out = self.act({"type": "fix_post", "day": s["day"], "idea_id": idea_id, "week": s["week"]})  # type: ignore[attr-defined]
        event = next(e for e in self.events if e["id"] == out["event_id"])  # type: ignore[attr-defined]
        event.update(text="visual", format=kind)
        return event

    @staticmethod
    def _live_turn(room: Room) -> int:
        """A number no question and no drawing of this post had before."""
        room.s["count"] += 1
        return room.s["count"]

    def _live_plan(self, day: dict, kind: str) -> dict | None:
        """What stands on the picture he has now, when he wants another one of the same kind."""
        shown = (self._live_page(day, "")["picture"] or {}).get("show") or []
        plan = self.folder / re.sub(r"/[^/]+$", ".json", shown[0]) if shown else None
        try:
            spec = json.loads(his_text.read(plan)) if plan else {}
            return {"slides": spec["slides"], "wishes": spec.get("wishes") or []} if (spec["format"] == "carousel") == (kind == "carousel") and spec.get("kind", kind) == kind else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    # ----- the picture, step by step -----
    def _live_pic_event(self, room: Room) -> dict | None:
        """The work on the board this picture belongs to. Stopped or over there, it is over here."""
        pic = room.s.get("pic")
        event = next((e for e in self.waiting if pic and e["id"] == pic["job"]), None)  # type: ignore[attr-defined]
        if pic and not event:
            room.s["pic"] = None
        return event

    def _live_pic_next(self, room: Room, phase: str, step: str, **more: object) -> None:
        pic, event = room.s["pic"], self._live_pic_event(room)
        if not event:
            return
        pic.update(more, phase=phase, n=self._live_turn(room))
        now = self.now()  # type: ignore[attr-defined]
        if event["state"] == "queued":
            event.update(state="running", started_at=now)
        event.update(step=step, beat_at=now)
        event["steps"].append({"name": step, "at": now})
        self._save_jobs()  # type: ignore[attr-defined]

    def _live_known(self, room: Room) -> str:
        """Every word a number on the picture may come from. A number he asks for himself is his word."""
        docs = self._live_docs(room)
        return "\n".join([live.text(room.s), room.s["comment"], *picture.wishes_of(room.s["pic"] or {}), *(str(b.get("x", "")) for d in docs.values() for b in d["blocks"] if not b.get("shut")), *(f"{d.get('title', '')} {d.get('date', '')}" for d in docs.values())])

    def _live_pic_answer(self, room: Room, kind: str, said: str) -> None:
        """One answer about the picture. Raises ValueError when it cannot be used at all."""
        pic, date, post = room.s["pic"], room.s["date"], live.text(room.s) + "\n" + room.s["comment"]
        if kind == "picture":
            try:
                only = picture.only_page(pic)
                pages = len(pic["base"]["slides"]) if only else 0
                said = picture.in_place(said, pic, only) if only else said
                pic["spec"] = picture.take(said, pic["format"], live.text(room.s), (pages, pages) if only else picture.wanted(pic), picture.toned(pic), "://" in room.s["comment"], picture.marked(pic), picture.single(pic), picture.sparse(pic) if pic["tries"] < picture.TRIES - 1 else "", only)
                pic["faults"] = [f for f in picture.faults(pic["spec"], self._live_known(room), date, post) if only in (0, f[0])]
                pic["says"] = picture.told(said, pic["wish"]) if pic["wish"] and not pic.get("better") else pic.get("says", "")
            except ValueError as e:
                pic["problem"] = "the answer could not be read. Answer with the JSON object only." if isinstance(e, json.JSONDecodeError) else str(e)
                return self._live_pic_again(room)
            picture.dressed(pic["spec"], picture.tinted(pic), picture.sided(pic))
            if pic["wish"] and not pic.get("better") and pic["base"] and pic["spec"]["slides"] == pic["base"]["slides"]:  # the same picture again is no change, and Undo gets no step for it
                self._live_free(room, "", drawn=True)
                room.s["pic"], room.s["said"], room.s["pic_left"] = None, pic["says"] or f"The {PICTURE[pic['format']]} stays as it is: Claude found nothing on it to change for this. Say it in other words, or name the words on it.", pic["wish"]
                room.s["pic_ask"] = room.s["said"]
                self.tell()  # type: ignore[attr-defined]
                return
            pic.update(repairs=0, problem="")
        elif kind == "repair":
            picture.repaired(said, pic)
            pic["faults"] = [f for f in picture.faults(pic["spec"], self._live_known(room), date, post) if picture.only_page(pic) in (0, f[0])]
            pic["repairs"] += 1
        else:
            changed = picture.looked(said, pic, self._live_known(room), date, post)
            pic["looks"] += 1
            if pic["note"] and pic["passed"] < len(picture.CHECKS) and len(pic["spec"]["slides"]) == 1 and not pic.get("first"):
                # a weak image is made again at once; he need not ask for that. The better one of the two stays
                pic.update(better=pic["note"], first={k: pic[k] for k in ("made", "passed", "note", "spec")})
                return self._live_pic_next(room, "picture", "Making it clearer", looks=0, faults=[], repairs=0, problem="", base={"slides": pic["spec"]["slides"], "wishes": (pic["base"] or {}).get("wishes") or []})
            if not changed:
                return self._live_pic_ready(room)
            pages = sorted({p for p, _ in changed})
            return self._live_pic_next(room, "draw", ("Making page " + " and ".join(map(str, pages)) if len(pic["spec"]["slides"]) > 1 else "Making one text") + " clearer")
        self._live_pic_check(room)

    def _live_pic_check(self, room: Room) -> None:
        """Texts that must change go back to Claude, twice at most. Then the pages are drawn."""
        pic = room.s["pic"]
        if not pic["faults"]:
            count = len(pic["spec"]["slides"])
            self._live_pic_next(room, "draw", f"Drawing {count} pages" if count > 1 else f"Drawing the {PICTURE[pic['format']]}")
        elif pic["repairs"] < picture.REPAIRS:
            self._live_pic_next(room, "repair", "Shortening a text that is too long" if "characters" in pic["faults"][0][3] else "Correcting a text")
        else:
            page, field, text, why = pic["faults"][0]
            pic["problem"] = f"page {page}, {field}, \"{text}\": {why}"
            self._live_pic_again(room)

    def _live_pic_again(self, room: Room) -> None:
        """Another plan, with what was wrong with this one. After three the agent takes over."""
        pic = room.s["pic"]
        pic["tries"] += 1
        store.trace(self.folder, "live", what="picture again", date=room.s["date"], why=pic["problem"][:200], tries=pic["tries"])
        if pic["tries"] >= picture.TRIES:
            return self._live_pic_agent(room)
        self._live_pic_next(room, "picture", "Planning it another way", faults=[], repairs=0)

    def _live_pic_agent(self, room: Room) -> None:
        """Single questions did not get there: the agent that draws takes it from the start."""
        pic, event = room.s["pic"], self._live_pic_event(room)
        room.s["pic"] = None
        if not event:
            return
        event.update(state="cancelled", ended_at=self.now(), why="asked again")  # type: ignore[attr-defined]
        try:
            self._live_draw_job(room.s, event["idea_id"], pic["format"])["old"] = pic.get("old")
        except state.Refused as e:
            event.update(state="failed", why=str(e))
        self._save_jobs()  # type: ignore[attr-defined]
        self.tell()  # type: ignore[attr-defined]

    def _live_pic_lost(self, room: Room, why: str) -> None:
        """Claude cannot go on: he reads why, and tries again when he wants."""
        event = self._live_pic_event(room)
        room.s["pic"] = None
        if event:
            self._end(event, "failed", why, self.now())  # type: ignore[attr-defined]
            self._save_jobs()  # type: ignore[attr-defined]
            self.tell()  # type: ignore[attr-defined]

    def _live_draw(self, key: str, n: int, plan: Path, looks: bool) -> None:
        """Beside everything else: the browser of this computer makes the pages."""
        began, sheet = time.monotonic(), None
        try:
            code, said, spills = render.draw(plan, plan.with_suffix(""))
            if not code and looks:
                sheet = render.phone(plan.with_suffix(""))
        except Exception as e:  # a full disk, a browser that breaks: the agent can still try
            code, said, spills = 2, f"{type(e).__name__}: {e}", []
        with self.lock:
            store.trace(self.folder, "live", what="drawn", ok=not code, seconds=round(time.monotonic() - began, 1), said=said[:200])
            room = self.rooms.get(key) or next((r for r in self.rooms.values() if r.drawing == n), None)
            if room is None or room.drawing != n:
                return
            room.drawing = 0
            pic = room.s.get("pic")
            if self._live_pic_event(room) and pic and pic["n"] == n:
                made = sorted(plan.with_suffix("").glob("slide-*.png")) if not code else []
                if spills:
                    pic["faults"] = picture.too_long(pic["spec"], spills)
                    self._live_pic_check(room)
                elif not made or len(made) > 1 and not plan.with_suffix("").joinpath("carousel.pdf").is_file():
                    self._live_pic_agent(room)
                else:
                    pic.update(made=plan.stem, show=[f"{room.key}/{plan.stem}/{p.name}" for p in made])
                    if sheet and not self._live_gone():
                        self._live_pic_next(room, "look", "Looking at it the way a phone shows it")
                    else:
                        self._live_pic_ready(room)
            self._live_changed(room)

    def _live_pic_draw(self, room: Room) -> None:
        """Starts the drawing that is due. After a restart of the board it is due again."""
        pic = room.s.get("pic")
        if not pic or pic["phase"] != "draw" or room.drawing or not self._live_pic_event(room):
            return
        root = self.folder / room.key
        have = [int(m[1]) for p in root.glob("visual-*") if (m := re.fullmatch(r"visual-(\d+)(?:\.json)?", p.name))]
        plan = root / f"visual-{max(have, default=0) + 1}.json"
        wishes = [*((pic["base"] or {}).get("wishes") or []), *([pic["wish"]] if pic["wish"] else [])]
        store._write_whole(plan, json.dumps(dict(pic["spec"], kind=pic["format"], wishes=list(dict.fromkeys(wishes))[-6:]), ensure_ascii=False, indent=1))
        room.drawing = pic["n"]
        threading.Thread(target=self._live_draw, args=(room.key, pic["n"], plan, pic["looks"] < 1), daemon=True).start()

    def _live_pic_ready(self, room: Room) -> None:
        """The page of the post with its new picture. His words are read from his file, never typed again."""
        pic, event = room.s["pic"], self._live_pic_event(room)
        if not event:
            return
        if (first := pic.get("first")) and (pic["passed"] or 0) < first["passed"]:
            pic.update(first)
        s = room.s
        yes = self._live_receipt(self._live_day(s["date"])) if live.approved(s) and s.get("approved_at", "") != pic.get("yes_at", s.get("approved_at", "")) else None  # he said yes while this one was on its way, and the words are the same
        try:
            page = post_picture.finish(self.folder, room.key, pic["made"], pic["passed"], self._author(), pic["note"], room.s["date"])  # type: ignore[attr-defined]
            self.cli({"cmd": "set_status", "day": room.s["day"], "status": "draft_ready", "post_dir": room.key, "week": room.s["week"]})  # type: ignore[attr-defined]
        except Exception as e:  # whatever is wrong with this drawing, asking about it again does not repair it
            store.trace(self.folder, "live", what="picture refused", date=room.s["date"], type=type(e).__name__, why=str(e)[:200])
            return self._live_pic_agent(room)
        store.trace(self.folder, "live", what="picture", date=room.s["date"], format=pic["format"], seconds=_seconds(event["queued_at"], self.now()), passed=pic["passed"], tries=pic["tries"])  # type: ignore[attr-defined]
        room.s["pic"] = None
        pic["says"] = " ".join(x for x in (pic.get("says"), picture.unsaid(pic), picture.strays(pic, live.text(s) + "\n" + s["comment"]) if pic.get("spec") else "") if x)
        self._live_paced(PICTURE[pic["format"]], time.time() - pic.get("began", time.time()))
        if pic.get("old"):  # one step for Undo
            live.pictured(room.s, pic["old"], [pic["format"], page], pic.get("step", -1))
        if pic.get("says"):
            room.s["said"] = pic["says"]
        if yes:
            self._live_carry(s["date"], yes)
            s["approved_page"] = self._live_day(s["date"]).get("page") or ""
            s["said"] = f"The {PICTURE[pic['format']]} you asked for before you approved is here now. Look at it before you post. " + (pic.get("says") or "")
            s["said"] = s["said"].strip()

    def _live_paced(self, kind: str, seconds: float) -> None:
        """How long this takes on his computer, learned from every run. A picture counts more when it was slow: too early is a better surprise than too late."""
        new = .7 if kind in PICTURE.values() and seconds > self.pace.get(kind, live.EXPECT[kind]) else .4
        self.pace[kind] = round((1 - new) * self.pace.get(kind, seconds if kind not in PICTURE.values() else live.EXPECT[kind]) + new * seconds, 1)
        store._write_whole(store.our_dir(self.folder) / "pace.json", json.dumps(self.pace))

    def _live_pic_left(self, pic: dict) -> int:
        """Seconds until the picture is there, by the times of this computer."""
        usual = lambda kind: float(self.pace.get(kind) or live.EXPECT[kind])
        draw = 2.0 + 1.3 * (len(pic["spec"]["slides"]) if pic["spec"] else (picture.wanted(pic) or (7, 7))[1] if pic["format"] == "carousel" else 1)
        look = usual("look") if not pic["looks"] else 0.0
        least = {"picture": usual("picture") + draw + look, "repair": usual("repair") + draw + look, "draw": draw + look, "look": look or 2.0}[pic["phase"]]
        return round(max(least, usual(PICTURE[pic["format"]]) - (time.time() - pic.get("began", time.time()))))

    def _live_free(self, room: Room, why: str = CHANGED, drawn: bool = False) -> None:
        """He changes the words while the picture is being made: that work ends first, for it would show the old ones. A picture
        made with single questions starts again by itself once he is done typing.
        `drawn`: only the work on a picture, which never changes a word itself."""
        if why == CHANGED and self._live_pic_event(room):
            wait = room.s["pic"]["phase"] == "picture" and not any(k.startswith("picture:") and a["sent"] for k, a in room.asks.items())
            self._live_pic_next(room, "picture", "You changed the text. The " + PICTURE[room.s["pic"]["format"]] + " starts again with your new words",
                                since=time.time() + live.QUIET, began=time.time() + live.QUIET, spec=None, faults=[], problem="", tries=0, repairs=0, looks=0, show=[], passed=None, note="", better="", first=None) if not wait else room.s["pic"].update(since=time.time() + live.QUIET, began=time.time() + live.QUIET)
            return
        for e in [e for e in self.waiting if e["week"] == room.s["week"] and e["day"] == room.s["day"] and e["kind"] == "fix_post" and (not drawn or e["text"] == "visual")]:  # type: ignore[attr-defined]
            self._stop(e, self.now())  # type: ignore[attr-defined]
            e["why"] = why
            room.written = ""
            self._save_jobs()  # type: ignore[attr-defined]

    def _live_job(self, day: dict, room: Room | None = None) -> dict | None:
        """The picture of this post: being made, or not made and why."""
        mine = [e for e in self.events if e["week"] == day["week"] and e["day"] == day["key"] and e["kind"] == "fix_post"]  # type: ignore[attr-defined]
        if not mine or mine[-1]["state"] not in ("queued", "running", "failed") and mine[-1].get("why") != CHANGED:
            return None
        e, kind = mine[-1], PICTURE.get((state.pick_of(day) or {}).get("format", ""), "image")
        took = [n for x in self.events if x["kind"] == "fix_post" and x["text"] == "visual" and x["state"] == "done" and not x.get("quick") and (n := _seconds(x["started_at"], x["ended_at"]))][-5:]  # type: ignore[attr-defined]
        pic = room.s.get("pic") if room and (room.s.get("pic") or {}).get("job") == e["id"] else None
        quick: dict[str, Any] = {}
        if pic:
            ask = next((a for k, a in room.asks.items() if k == f"{pic['phase']}:{pic['n']}"), None)  # type: ignore[union-attr]
            text = room.partial.get(ask["key"], "") if ask and pic["phase"] == "picture" else ""  # type: ignore[union-attr]
            since = _seconds(e["steps"][-1]["at"] if e["steps"] else e["queued_at"], self.now())  # type: ignore[attr-defined]
            secs, over = self._live_due(room, f"pic{e['id']}|{pic.get('began', 0)}", max(1, self._live_pic_left(pic) - since))  # type: ignore[arg-type]
            quick = {"left": secs, "slow": over, "titles": picture.titles(text) or [str(x.get("title", "")) for x in (pic["spec"] or {}).get("slides", [])], "show": pic["show"]}
        return quick | {"id": e["id"], "state": "failed" if e["state"] == "cancelled" else "running" if pic else e["state"], "step": e.get("step") or (f"Choosing what the {kind} shows" if pic else ""), "asking": bool(e.get("asking")),
                "why": f"You changed the text, so Claude stopped making the {kind}." if e.get("why") == CHANGED else e.get("why") or "",
                "gone": _seconds(e.get("started_at"), self.now()) or 0, "usual": sorted(took)[len(took) // 2] if took else 0}  # type: ignore[attr-defined]

    def _live_page(self, day: dict, said: str, fine: str = "") -> dict:
        """The finished page of a post: the picture it shows, the file he adds on LinkedIn, and whether it still fits his words.
        `fine`: the text he said the picture fits."""
        page, pack = day.get("page") or "", {}
        try:
            pack = json.loads((self.folder / page).with_suffix(".json").read_text(encoding="utf-8"))["package"] if page else {}
            words = pack.get("post")
            show, whole = [self._live_inside(page, n) for n in pack.get("pages") or [pack.get("image")]], self._live_inside(page, pack.get("open"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # a page without notes still opens by its link
            show, whole, words = [], "", None
        if (state.pick_of(day) or {}).get("format") == "text":  # he took it out again
            show = []
        show = [n for n in show if n and not n.lower().endswith((".pdf", ".html"))]
        # A picture can be finished while the post stays below his target, so the status says nothing about its words.
        stale = live.even(words) != said if isinstance(words, str) else day["status"] == "draft_ready"
        if stale and said and show and isinstance(words, str) and (live.digest(said) == fine or not self._live_touched(show[0], live.even(words), said)):
            stale = False
        return {"page": page, "stale": bool(page) and stale, "picture": {"show": show, "file": whole or show[0]} if show else None, "remark": str(pack.get("remark") or "") if show else ""}

    def _live_touched(self, shown: str, old: str, new: str) -> bool:
        """Whether what changed in the text is something the picture shows."""
        try:
            return picture.touched(json.loads(his_text.read(self.folder / re.sub(r"/[^/]+$", ".json", shown))), old, new)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # nobody knows what stands on it
            return True

    def _live_inside(self, page: str, name: object) -> str:
        """The file a page names, as a path in his folder. The folder may have moved since: the part from posts/ on counts."""
        if not isinstance(name, str) or not name:
            return ""
        name = name.replace("\\", "/")
        rel = "posts/" + name.rsplit("/posts/", 1)[1] if "/posts/" in name else name if name.startswith("posts/") else page.rsplit("/", 1)[0] + "/" + name
        file = store.page_file(self.folder, rel)
        return file.relative_to(self.folder.resolve()).as_posix() if file else ""

    def _live_window(self, date: str) -> str:
        for which in ("this", "next"):
            monday = dt.date.fromisoformat(state.monday_for(self.today(), "mon", which))  # type: ignore[attr-defined]
            if monday <= dt.date.fromisoformat(date) < monday + dt.timedelta(7):
                return which
        raise state.Refused("This day is no longer in your week.")

    # ----- what he says is kept for the next posts -----
    noted: set[str] | None = None  # while one wish goes to every post of a week: what stands in his journal for it already

    def _live_note(self, s: dict, kind: str, words: str, place: str = "") -> None:
        words = " ".join(words.replace('"', "'").split())
        if not words or self.noted is not None and words in self.noted:
            return
        if self.noted is not None:
            self.noted.add(words)
        path = self.folder / "journal.md"
        if path.is_symlink():
            return
        line = f"- {self.today()} · post {s['date']} · text · {kind} · " + (place.replace("·", "-") + " · " if place else "") + f"> \"{words}\" · learned: no\n"  # type: ignore[attr-defined]
        try:
            old = his_text.read(path) if path.is_file() else "# Journal\n\n"
            store._write_whole(path, old.rstrip("\n") + "\n" + ("" if old.strip().splitlines()[-1:][0].startswith("- ") else "\n") + line)
        except OSError:
            store.trace(self.folder, "live", what="journal not written", date=s["date"])

    def _live_rule(self, room: Room) -> None:
        """He said that something holds for all his posts. It stands in his rules from now on, in his own words, and he reads where."""
        rule, room.s["rule"] = room.s["rule"], ""
        if not rule:
            return
        name = self.keep_rule(rule, room.s["talk"][-1][0] if room.s["talk"] else rule, room.s["date"])
        if name:
            room.s["ruled"] = rule.rstrip(".")
            room.s["said"] = " ".join(x for x in ("This post follows it already." if room.s["said"] == live.NOTHING else room.s["said"], KEPT + room.s["ruled"] + ".", self._live_against(rule, room.s["date"])) if x)
            if room.s.get("news"):
                room.s["news"] = room.s["said"]

    def keep_rule(self, rule: str, words: str, about: str) -> str:
        """Adds a rule to his rules file and returns its number, or "" when it stands there already."""
        path, rule = self.folder / "rules.md", " ".join(rule.replace("·", ",").split()).rstrip(".") + "."
        if path.is_symlink():
            raise state.Refused("rules.md is a link to another file, so nothing was written there.")
        old = his_text.read(path) if path.is_file() else "# Rules\n"
        if state.words(rule) in state.words(old):
            return ""
        number = max([99, *(int(n) for n in re.findall(r"(?m)^- [RP](\d+)\b", old))]) + 1
        line = f"- R{number} · {self.today()} · {rule} · source: > \"{' '.join(words.replace(chr(34), chr(39)).split())[:300]}\" ({about}, {self.today()})\n"  # type: ignore[attr-defined]
        kept, cut, retired = old.partition("\n## Retired")
        if "\n## 3." not in kept:
            kept = kept.rstrip("\n") + "\n\n## 3. Learned since (each after your yes, or your own always or never)\n"
        store._write_whole(path.with_name("rules.md.bak"), old)
        store._write_whole(path, kept.rstrip("\n") + "\n" + line + (cut + retired if cut else ""))
        for room in self.rooms.values():
            room.rules = ""
        store.trace(self.folder, "live", what="rule kept", number=number)
        return f"R{number}"

    def drop_rule(self, name: str) -> str:
        """Takes a rule out of force. Its line stays in the file, under Retired, with the day."""
        path = self.folder / "rules.md"
        old = his_text.read(path) if path.is_file() and not path.is_symlink() else ""
        kept, _, retired = old.partition("\n## Retired")
        lines = re.findall(r"(?m)^- [RP]\d+ · .*$", kept)
        want = re.fullmatch(r"(?i)\W*([RP]\d+)\W*", name)
        found = [x for x in lines if want and re.match(rf"- {want[1]}\b", x, re.I)] if want else lines[-1:] if name.lower() in ("", "last") else [x for x in lines if state.words(name) in state.words(x)]
        if len(found) != 1:
            raise state.Refused("No rule fits that." if not found else "More than one rule fits that. Name it by its number:\n" + "\n".join(x[:200] for x in found))
        store._write_whole(path.with_name("rules.md.bak"), old)
        store._write_whole(path, kept.replace(found[0] + "\n", "", 1).replace(found[0], "", 1).rstrip("\n") + "\n\n## Retired" + (retired.rstrip("\n") or "\n") + f"\n{found[0]} · retired {self.today()}\n")  # type: ignore[attr-defined]
        for room in self.rooms.values():
            room.rules = ""
        return found[0]

    def _live_against(self, rule: str, date: str = "") -> str:
        """The other posts of these days that still hold a word the rule names."""
        named = [w for w in re.findall(r"[\"“‘']([^\"”’']{3,40})[\"”’']", rule)]
        if not named or not re.search(r"(?i)\b(?:never|no|not|avoid|without|stop|leave out|don.t)\b", rule):
            return ""
        days = []
        for on, d in sorted(self._live_around(self.today())[0], key=lambda x: x[0]):  # type: ignore[attr-defined]
            if on != date and on >= self.today() and d["status"] != "posted" and any(re.search(rf"(?i)(?<!\w){re.escape(w)}", self._written(d.get("post_dir"))["post"]) for w in named):  # type: ignore[attr-defined]
                days.append(state.NAMES[d["key"]])
        return f"{' and '.join(', '.join(days).rsplit(', ', 1))} still {'has' if len(days) == 1 else 'have'} it." if days else ""

    def _live_learn(self, s: dict, before: dict, body: dict) -> None:
        do = body["do"]
        if str(body.get("text") or "").rstrip().endswith("?") and do in ("line", "mine", "stronger"):
            return  # a question, or a wish that sounds like one: `answered` knows which when Claude has read it
        if do == "line" and body.get("how") == "tell":
            self._live_note(s, "change", str(body.get("text")))
        elif do == "put":
            self._live_note(s, "edit", str(body.get("text")), "instead of '" + " ".join(str(body.get("was") or "").split())[:300].replace('"', "'") + "'")
        elif do == "type":
            old = next((live.plain(b["text"]) for b in before["blocks"] if b["id"] == body.get("p") and b["by"] == "claude"), "")
            if old:
                self._live_note(s, "edit", str(body.get("text")), "instead of '" + " ".join(old.split())[:300].replace('"', "'") + "'")
        elif do == "mine" and "text" in body:
            self._live_note(s, "answer", str(body["text"]), s["ask"])
        elif do == "stronger" and body.get("text"):
            self._live_note(s, "change", str(body["text"]), "whole post")
        elif do == "opening":
            s["chose"] = True

    def _live_picks(self, s: dict) -> None:
        first = next((b for b in s["blocks"] if b["id"] == "open"), None)
        if s.get("chose") and not s["own"] and first:  # the opening he chose himself, among all he saw, is a taste worth keeping
            self._live_note(s, "pick", live.plain(first["text"]), "opening")

    # ----- the sources -----
    def _live_gather(self, room: Room, idea: dict, keep: bool = True) -> None:
        about = " ".join(idea.get(k, "") for k in ("hook", "story", "why", "locator", "answer"))
        link = idea.get("source_url", "").strip()
        urls = [link] if link.startswith(("http://", "https://")) else []
        for key, blocks, head in self._live_files():
            whole = room.docs[key] = dict(head, blocks=blocks)
            open_to_use = [dict(b, x="" if b.get("shut") else b["x"]) for b in blocks]
            rows = pages.closest(open_to_use, about, ROOM_FOR[key])
            at = pages.locate(open_to_use, idea.get("locator", "")) if len(idea.get("locator", "")) > 12 else None
            if at is not None:
                rows = sorted({*rows, *(n for n in (at - 1, at, at + 1) if 0 <= n < len(blocks))})
            room.chosen[key] = [n for n in rows if not blocks[n].get("shut") and blocks[n]["x"]]
            if at is not None:  # the paragraph the story names often links its own page
                urls += re.findall(r"https?://[^\s)>\]\"]+", str(whole["blocks"][at].get("raw", "")))
        urls += re.findall(r"https?://[^\s)>\]\"]+", idea.get("first_comment", ""))
        clean = list(dict.fromkeys(u.rstrip(".,;") for u in urls))
        for key, url in zip("WXZ", [u for n, u in enumerate(clean) if n == 0 or not pages.NEVER.search(pages.urlparse(u).hostname or "")][:PAGES]):
            room.docs[key] = {"kind": "web page", "title": url, "site": pages.urlparse(url).hostname or "", "short": (pages.urlparse(url).hostname or "").removeprefix("www."),
                              "by": "", "date": "", "url": url, "closed": "", "blocks": [], "opening": True}
            room.reading += 1
            threading.Thread(target=self._live_fetch, args=(room, key, url, about), daemon=True).start()
        if keep:
            self._live_keep_sources(room)

    def _live_files(self) -> list[tuple[str, list[dict], dict]]:
        """His facts file and his newest Radar, paragraph by paragraph. What he may not use is shown to him and kept from Claude."""
        out = []
        facts = preferences.read(self.folder, "facts.md")
        if facts.strip():
            allowed = pages.normal(editorial.eligible_sections(facts))
            blocks = [dict(b, shut=True) if pages.normal(b.get("raw") or b["x"]) not in allowed or WAITS.search(b["x"]) else b
                      for b in pages.read_markdown(facts)]
            out.append(("F", retold(blocks), {"kind": "your facts", "title": "Your facts", "short": "your facts", "site": "", "by": "", "date": "", "url": "", "closed": "", "file": "facts.md"}))
        try:
            digest, name, passages = self._radar_text()  # type: ignore[attr-defined]
        except (OSError, ValueError, RuntimeError, state.Refused):
            digest, name, passages = "", "", []
        if digest.strip():
            blocks = [dict(b, shut=True) if re.search(r"\[[aà] confirmer\]|confirm before posting|confidentiality:", b.get("raw") or b["x"], re.I)
                      or state.flagged({"story": b["x"]}, passages) else b for b in drafted(pages.read_markdown(digest))]
            m = re.search(r"\d{4}-\d{2}-\d{2}", name)
            out.append(("R", blocks, {"kind": "your Radar", "title": "Your Radar", "short": "your Radar", "site": "", "by": "", "date": spoken(m[0]) if m else "",
                                      "url": "", "closed": "", "file": name}))
        return out

    def _live_fetch(self, room: Room, key: str, url: str, about: str) -> None:
        began = time.monotonic()
        closed, found = "", None
        try:
            found = pages.fetch(url)
        except pages.Closed as e:
            closed = str(e)
        except Exception as e:  # a page can break the reader in ways nobody has seen; he gets the link instead
            closed = "This page could not be shown here."
            store.trace(self.folder, "live", what="source error", type=type(e).__name__, message=str(e)[:200])
        with self.lock:
            doc = room.docs[key]
            doc.pop("opening", None)
            if found:
                doc.update({k: found.get(k) or doc.get(k, "") for k in ("title", "site", "by", "date", "url", "blocks", "more")})
                doc["date"] = spoken(str(doc["date"]))
                doc["short"] = str(doc["site"] or doc["short"]).removeprefix("www.")
                room.chosen[key] = pages.closest(doc["blocks"], about, ROOM_FOR[key])
            else:
                doc["closed"] = closed
            room.reading -= 1
            store.trace(self.folder, "live", what="source", ok=bool(found), seconds=round(time.monotonic() - began, 1), why=closed)
            if self.rooms.get(room.key) is room:
                self._live_keep_sources(room)
                self._live_changed(room)

    def _live_fresh(self, room: Room) -> None:
        """He put a line of his facts file right, or Claude did for him in the chat. The post reads the file as it is now. Every address keeps its place:
        a changed line stands where the old one stood, and what is new comes last."""
        had = room.docs.get("F")
        path = self.folder / "facts.md"
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return
        if not had or had.get("stamp") == stamp:
            return
        now = next((dict(head, blocks=blocks) for key, blocks, head in self._live_files() if key == "F"), None)
        if now is None:
            return
        had["stamp"], old, new, more, gone = stamp, had["blocks"], now["blocks"], [], []
        for how, a, b, c, d in difflib.SequenceMatcher(a=[x["x"] for x in old], b=[x["x"] for x in new], autojunk=False).get_opcodes():
            for n in range(a, b) if how != "equal" else ():
                gone.append(n)
                old[n] = new[c + n - a] if how == "replace" and c + n - a < d else {"t": "p", "x": "", "shut": True}
            if how == "equal":
                old[a:b] = new[c:d]
            more += new[c + (b - a if how == "replace" else 0):d] if how in ("replace", "insert") else []
        old += more
        self._live_keep_sources(room)
        if gone and not room.s["approved"]:  # what stood on a line that is another one now is checked again
            ats = {f"F{n}" for n in gone}
            for text, rows in list(room.s["checks"].items()):
                if any(r["at"] in ats and r["quote"] not in old[int(r["at"][1:])]["x"] for r in rows or []):
                    del room.s["checks"][text]
            self._live_changed(room)

    def _live_older(self, room: Room, words: str) -> tuple[str, str] | None:
        """The earlier post of his that these words are about, as (its day, its text): by its date, or by what only that one tells."""
        if not words:
            return None
        have = [p for p in self.earlier()["posts"] if p["date"] < room.s["date"] and p["id"] != room.key][:60]  # type: ignore[attr-defined]
        named = self._chat_named(words, [p["date"] for p in have])  # type: ignore[attr-defined]
        held = [pages.terms(p["post"]) for p in have]
        said = {w for w in pages.terms(words) if 0 < sum(w in h for h in held) <= max(1, len(have) // 3)}
        marks = [(4 * (p["date"] in named) + len(said & h), p["date"], p) for p, h in zip(have, held)]
        best = max(marks, key=lambda m: m[:2], default=None)
        if best is None or best[0] < (1 if EARLIER.search(words) else 2):
            return None
        return spoken(best[1]), best[2]["post"][:3200]

    def _live_docs(self, room: Room) -> dict[str, dict]:
        told = live.told(room.s)
        docs = {k: d for k, d in room.docs.items() if d["blocks"]}
        if told:
            docs["Y"] = {"kind": "what you told Claude", "title": "What you told Claude", "short": "you told Claude", "blocks": [{"t": "p", "x": t} for t in told]}
        return docs

    def live_doc(self, date: str, key: str) -> dict:
        """One source, whole and in reading order, for the panel beside the text."""
        with self.lock:
            room = self._live_room(self._live_day(date))
            if room:
                self._live_fresh(room)
            doc = (self._live_docs(room) | {k: d for k, d in room.docs.items() if not d["blocks"]}).get(key) if room else None
            if doc is None:
                raise state.Refused("That source is no longer part of this post.")
            return dict({k: doc.get(k, "") for k in ("kind", "title", "short", "site", "by", "date", "url", "closed", "file", "more")},
                        blocks=[{k: b[k] for k in ("t", "x", "who", "role", "cells", "url", "strong") if k in b} | ({"links": links} if (links := self._live_links(b)) else {}) for b in doc["blocks"]])

    @staticmethod
    def _live_links(block: dict) -> list[str]:
        """The pages a paragraph of his Radar links to, so that he can open the article itself."""
        found = [u.rstrip(".,;") for u in re.findall(r"https?://[^\s)>\]\"|]+", str(block.get("raw") or ""))]
        return [u for u in dict.fromkeys(found) if not pages.NEVER.search(pages.urlparse(u).hostname or "")][:3]

    # ----- saving -----
    def _live_keep_sources(self, room: Room) -> None:
        path = self._live_sources_file(room.key)
        path.parent.mkdir(parents=True, exist_ok=True)
        store._write_whole(path, json.dumps({"docs": room.docs, "chosen": room.chosen}, ensure_ascii=False))

    def _live_save(self, room: Room) -> None:
        path = self._live_file(room.key)
        path.parent.mkdir(parents=True, exist_ok=True)
        store._write_whole(path, json.dumps(room.s, ensure_ascii=False))

    def _live_changed(self, room: Room) -> None:
        """After any change of a session: its files, its open questions, and a word to whoever waits."""
        for u in (*room.s["undo"], *room.s["redo"]):
            u.setdefault("at", time.time())  # until when that text stood there: "how it was this morning"
        if room.s["blocks"]:
            self._live_credit(room)
            self._live_write(room)
        self._live_pic_draw(room)
        self._live_save(room)
        self._live_pump(room)
        self._live_bump(room)

    def _live_credit(self, room: Room) -> None:
        """The first comment names its sources. When he approved before they were checked, it comes later and his yes stays."""
        s = room.s
        old, stood = s["comment"], live.approved(s)
        live.credit(s, self._live_docs(room))
        if s["comment"] == old or not stood:
            return
        try:
            yes = self._live_receipt(self._live_day(s["date"]))
        except state.Refused:
            yes = None
        s["said"] = "The facts are checked. The first comment now names the source."
        if yes:
            self._live_write(room)
            self._live_carry(s["date"], yes)

    def _live_bump(self, room: Room) -> None:
        room.n += 1
        self.live_change.notify_all()

    def _live_home(self, room: Room) -> bool:
        """Whether the story this post is written from is still the one of its day. When he moved it in the meantime, the post goes along."""
        s, own = room.s, lambda d: bool(d and (idea := state.pick_of(d)) and story_key(idea) == room.key)
        if own(self._on_board(s["date"])):  # type: ignore[attr-defined]
            return True
        if not (to := self._live_where(room.key + ":", s["date"])):
            return False
        day = self._live_day(to)
        s.update(date=day["date"], week=day["week"], day=day["key"], idea_id=(state.pick_of(day) or {})["id"])
        room.rules = ""
        return True

    def _live_write(self, room: Room) -> None:
        """The text as every other screen reads it: post.txt, first-comment.txt and the reviews of exactly these words."""
        s = room.s
        said = live.text(s)
        if not room.key.startswith("posts/"):
            if not self._live_home(room):  # he took another story while this one was on its way, and the day is that one's
                self.rooms.pop(room.key, None)
                return
            root, old = self._live_folder(s), room.key
            (root / "reviews").mkdir(parents=True, exist_ok=True)
            self.rooms.pop(old, None)
            room.names.add(old)
            room.key = root.relative_to(self.folder).as_posix()
            self.rooms[room.key] = room
            store._write_whole(root / "post.txt", said + "\n")
            store._write_whole(root / "first-comment.txt", s["comment"] + "\n")
            self._live_save(room)
            self._live_keep_sources(room)
            board = state.set_status(self._writable(s["week"]), s["day"], "draft_ready", room.key, None, self.now())  # type: ignore[attr-defined]
            self._save(board)  # type: ignore[attr-defined]
            for left in (self._live_file(old), self._live_sources_file(old)):
                left.unlink(missing_ok=True)
            s["times"]["text"] = round(time.time() - s["began"], 1)
            store.trace(self.folder, "live", what="text", date=s["date"], seconds=s["times"]["text"])
            self.tell()  # type: ignore[attr-defined]
        root = self.folder / room.key
        if self._live_outside(room):
            said = live.text(s)
        stands = self._written(room.key)  # type: ignore[attr-defined]
        if live.even(stands["post"]) != said:
            store._write_whole(root / "post.txt", said + "\n")
            room.written = ""
            board = self._writable(s["week"])  # type: ignore[attr-defined]
            day = next(d for d in board["days"] if d["key"] == s["day"])
            if day["status"] in ("ready", "visual_ready", "text_approved"):  # its page still shows the words before
                day.update(status="draft_ready", note="")
                self._save(board)  # type: ignore[attr-defined]
        if stands["comment"] != s["comment"].strip():
            store._write_whole(root / "first-comment.txt", s["comment"] + "\n")
            room.written = ""
        s["disk"] = [live.digest(said), live.digest(s["comment"].strip())]
        score = live.now_score(s)
        facts = [(b, s["checks"].get(live.digest(b["text"]))) for b in s["blocks"]]
        key = self._live_key(s)
        if key == room.written:
            return
        room.written = key
        at = self.now()  # type: ignore[attr-defined]
        if all(f is not None for _, f in facts):
            store._write_whole(root / "reviews" / "fact-check.json", json.dumps({"kind": "separate call", "at": at, "claims": [
                self._live_claim(s, b, r, room) for b, f in facts for r in f or []]}, ensure_ascii=False, indent=1))
        if score:
            have = [int(m[1]) for f in (root / "reviews").glob("critique-*.md") if (m := re.fullmatch(r"critique-(\d+)\.md", f.name))]
            path = root / "reviews" / f"critique-{max(have, default=1)}.md"
            if path.is_file() and "kind: separate call" not in his_text.read(path):
                path = root / "reviews" / f"critique-{max(have) + 1}.md"
            card = {k: [v, ""] for k, v in score["marks"].items()}
            store._write_whole(path, f"kind: separate call\nat: {at}\ntotal: {score['total']:g}\ngates: {score['gate'] or 'passed'}\nscorecard: {json.dumps(card)}\n\n"
                               + (score["holds"] + "\n" if score["holds"] else ""))
        if score and all(f is not None for _, f in facts) and "all" not in s["times"]:
            s["times"]["all"] = round(time.time() - s["began"], 1)
            store.trace(self.folder, "live", what="ready", date=s["date"], seconds=s["times"]["all"], score=score["total"], passes=score["passes"])

    @staticmethod
    def _live_key(s: dict) -> str:
        """The reviews of a text in one short word: the files are written again only when it changes."""
        return live.digest(json.dumps([live.now_score(s), [s["checks"].get(live.digest(b["text"])) for b in s["blocks"]], s["kept"], live.text(s)], sort_keys=True))

    def _live_claim(self, s: dict, block: dict, row: dict, room: Room) -> dict:
        kept = live.is_kept(s, block, row)
        doc = room.docs.get(row["at"][:1]) or {}
        source = doc.get("file") or doc.get("url") or ("what he told Claude" if row["at"][:1] == "Y" else "")
        verdict = {"found": "own file" if row["at"][:1] in "FRY" else "found", "yours": "own file", "differs": "own file" if kept else "differs",
                   "missing": "own file" if kept else "not found"}.get(row["verdict"], "not found")
        if verdict == "own file" and not row["quote"]:
            source = "his own words" if row["verdict"] == "yours" else "his own view, kept by him"
        return {"text": row["words"], "verdict": verdict, "source": source or "none", "quote": row["quote"] or (row["words"] if verdict == "own file" else ""), "why": row["why"]}

    def _live_folder(self, s: dict) -> Path:
        words = re.findall(r"[a-z0-9]+", live.pages.normal(live.plain(s["blocks"][0]["text"])).encode("ascii", "ignore").decode())
        slug = "-".join([w for w in words if w not in ("the", "a", "an", "of", "to", "in", "is", "and", "your", "it")][:4])[:40].strip("-") or "post"
        posts = self.folder / "posts"
        if posts.is_symlink():
            raise state.Refused("Claude cannot use your posts folder. Ask Claude in your LinkedIn project to check it.")
        for n in range(1, 100):
            root = posts / f"{s['date']}-{slug}{'' if n == 1 else f'-{n}'}"
            if not root.exists():
                return root
        raise state.Refused("There are too many posts for this day in the posts folder.")

    # ----- questions to Claude -----
    def _live_drop(self, room: Room, key: str) -> None:
        ask = room.asks.pop(key, None)
        room.partial.pop(key, None)
        if ask and ask["sent"]:
            self.stops = [*self.stops, ask["id"]][-40:]
            self.live_change.notify_all()

    def _live_corrected(self) -> list[str]:
        """The numbers of his facts file that he put right for every post. They stand in his rules."""
        path = self.folder / "rules.md"
        try:
            stamp = path.stat().st_mtime_ns
            if stamp != self.corrected[0]:
                kept = his_text.read(path).partition("\n## Retired")[0]
                self.corrected = (stamp, re.findall(r"(?m)^- [RP]\d+ · [^·\n]* · (Corrected fact: .+?) · source:", kept))
        except (OSError, ValueError):
            return []
        return self.corrected[1]

    def _live_pump(self, room: Room) -> None:
        self._live_pic_event(room)
        room.s["corrected"] = self._live_corrected()
        if (x := room.s["correct"]) and any(f"{x['now']}, not {x['was']}" in t for t in room.s["corrected"]):  # he said it in the chat, or in another post
            room.s["correct"] = None
        todo = live.needed(room.s, time.time())
        for key in [k for k in room.asks if k not in todo]:
            self._live_drop(room, key)
        for key, spec in todo.items():
            if key not in room.asks and room.later.get(key, 0) <= time.monotonic() and room.tries.get(key, 0) < 2 * TRIES:  # never a question without end
                self.ask_no += 1
                room.asks[key] = {"id": self.ask_no, "key": key, "spec": spec, "sent": 0.0, "at": 0.0, "alive": 0.0}
                self.live_change.notify_all()

    def _live_tick(self) -> None:
        """What only the clock changes: a source page that takes too long, a pause before scoring, a silent call, no Claude."""
        now, mono = time.time(), time.monotonic()
        self._stories_tick()  # type: ignore[attr-defined]
        for room in list(self.rooms.values()):
            s = room.s
            if not s["read_at"] and (room.reading <= 0 or now - s["began"] > READ_WAIT):
                s["read_at"] = now
                self._live_changed(room)
            self._live_fresh(room)
            for key, ask in list(room.asks.items()):
                if ask["sent"] and mono - ask["alive"] > SILENT:
                    self._live_failed(room, key, "Claude took too long to answer.", 0)
            self._live_pump(room)
            away = any(not a["spec"].get("beside") for a in room.asks.values()) and mono - self.bridge_seen > AWAY
            if away != room.away:
                room.away = away
                self._live_bump(room)
            if s["blocks"] and mono - self.bridge_seen > LET_GO and (stuck := [k for k in room.asks if k.partition(":")[0] in ("line", "more", "stronger", "trial", "fit", *live.SECOND, *live.PICTURE)]):
                for key in stuck:
                    self._live_drop(room, key)
                    if key.partition(":")[0] in live.PICTURE:
                        self._live_pic_lost(room, "Claude is closed. Open Claude, then try again.")
                    else:
                        live.give_up(s, key, "closed", now)
                self._live_changed(room)

    def live_tick(self) -> None:
        """The week asks too: a card must not promise a text while Claude is not open."""
        with self.lock:
            self._live_tick()

    def asks(self, wait: float, running: set[int] | frozenset[int] = frozenset()) -> dict:
        """The open questions, each handed out once. The bridge waits here until there is one, and says which it is still on."""
        with self.live_change:
            end = time.monotonic() + min(max(wait, 0), 25)
            while True:
                self.bridge_seen = time.monotonic()
                for ask in (a for q in (*(r.asks for r in self.rooms.values()), self.story_asks) for a in q.values() if a["id"] in running):  # type: ignore[attr-defined]
                    ask["alive"] = self.bridge_seen
                self._live_tick()
                sent = sum(1 for q in (*(r.asks for r in self.rooms.values()), self.story_asks) for a in q.values() if a["sent"])  # type: ignore[attr-defined]
                ready, stories = self._live_next(max(0, AT_ONCE - sent))
                left = end - time.monotonic()
                if ready or stories or self.stops or left <= 0:
                    break
                self.live_change.wait(min(.4, left))
            out = []
            for room, ask in ready:
                ask.update(sent=time.monotonic(), at=time.time(), alive=time.monotonic())
                out.append(self._live_call(room, ask))
                self._live_bump(room)
            out += [self._stories_call(work) for work in stories]  # type: ignore[attr-defined]
            stops, self.stops = self.stops, []
            return {"asks": out, "stop": stops}

    def _live_next(self, free: int) -> tuple[list[tuple[Room, dict]], list[dict]]:
        """What goes to Claude next: what he clicked, then the stories and texts that are on their way, then versions he did not ask for."""
        waiting = [(r, a) for r in self.rooms.values() for a in r.asks.values() if not a["sent"]]
        rank = lambda a: 3 if a["spec"].get("beside") else 0 if a["spec"]["kind"] in CLICKED else 2
        ready = sorted((x for x in waiting if rank(x[1]) < 3), key=lambda x: rank(x[1]))
        clicked = sum(1 for _, a in ready if rank(a) == 0)
        stories = self._stories_open()[:max(0, free - clicked)]  # type: ignore[attr-defined]
        ready = ready[:max(0, free - len(stories))]
        beside = sum(1 for r in self.rooms.values() for a in r.asks.values() if a["sent"] and a["spec"].get("beside"))
        rest = [x for x in waiting if rank(x[1]) == 3][:max(0, min(free - len(stories) - len(ready), BESIDE - beside))]
        return ready + rest, stories

    def _live_call(self, room: Room, ask: dict) -> dict:
        kind, s = ask["spec"]["kind"], room.s
        if kind in live.PICTURE:
            return self._live_pic_call(room, ask)
        if not room.rules:
            room.rules = prompts.rules(self.folder, s["date"], " ".join((s["story"]["hook"], s["story"]["story"])))
        if kind in ("write", "openings", "stronger", "score"):  # the critic suggests lines too, and needs no more than the addresses
            ask["spec"]["week"] = self._live_week(room, bool((s["push"] or {}).get("wish")), kind == "score")
        if kind == "stronger" and (s["push"] or {}).get("wish") or kind == "fit" and "answer" in s["fit"] or kind == "line" and s["lines"][ask["spec"]["p"]]["how"] == "tell":  # his own words, and maybe a question
            said = s["push"]["why"] if kind == "stronger" else s["fit"]["answer"] if kind == "fit" else s["lines"][ask["spec"]["p"]]["words"]
            ask["spec"]["stands"] = self._live_knows(room, said)
        card = preferences.read(self.folder, "scorecard.md") if kind == "score" else ""
        story = {"hook": s["story"]["hook"], "story": s["story"]["story"], "why": s["story"]["why"], "note": s["story"]["note"],
                 "needs": s["story"]["needs"], "answer": s["story"]["answer"], "notes": s.get("notes"), "wish": s["story"].get("wish", ""), "most": s["most"] if kind in ("write", "openings", "questions") else 0}
        call = {"id": ask["id"], "kind": kind, "model": prompts.MODEL.get(kind, prompts.FAST), "effort": prompts.EFFORT.get(kind, "medium"),
                "system": [room.rules, prompts.sources(story, {k: d for k, d in room.docs.items() if d["blocks"]}, room.chosen)],
                "prompt": live.task(s, ask["spec"], card, s["sunday"]), "maxTokens": prompts.ROOM[kind]}
        if kind in prompts.SCHEMA:
            call["schema"] = prompts.SCHEMA[kind]
        return call

    def _live_knows(self, room: Room, words: str = "") -> str:
        """What the board knows about this post and its text does not say, for the day he asks "is it approved?"."""
        s, today, on = room.s, self.today(), lambda d: f"{state.NAMES[state.KEYS[dt.date.fromisoformat(d).weekday()]]} {spoken(d)}"  # type: ignore[attr-defined]
        try:
            yes = bool(self._live_receipt(self._live_day(s["date"])))
        except state.Refused:
            yes = False
        gone = max((d for d, x in self._live_around(today)[0] if x["status"] == "posted"), default="")
        last, score = on(gone) if gone else self._chat_last_told(), live.now_score(s)  # type: ignore[attr-defined]
        before = next((x for x in reversed(list(s["scores"].values())) if x), None) if not score else None  # he asks while the new score is on its way
        return prompts.stands(on(today), on(s["date"]), "yes" if yes else "before" if s["approved"] else "no", f"{score['total']:g} out of 10, and his target is {live.BAR}" if score else
                              f"no score yet for the text as it is now. The one before it had {before['total']:g} out of 10, and his target is {live.BAR}" if before else "", last, live.reasons(score or before), self._live_picked(s["date"]), self._live_older(room, words))

    def _live_picked(self, date: str) -> str:
        """Why he has this story and not another one, for the day he asks: what spoke for it, and which others he was offered."""
        try:
            day = self._live_day(date)
        except state.Refused:
            return ""
        idea = state.pick_of(day)
        if not idea:
            return ""
        if idea.get("own"):
            return "It is his own idea. Nobody offered it to him."
        others = [i["hook"] for i in day["ideas"] if i is not idea and not i.get("own")]
        return " ".join(x for x in (f"It was offered to him for this day{' and recommended' if idea.get('recommended') else ''}. What spoke for it: {idea.get('why', '')} {idea.get('why_now', '')}".strip(),
                                    "The other stories of that day were: " + "; ".join(json.dumps(" ".join(t.split())[:160], ensure_ascii=False) for t in others[:4]) + "." if others else "") if x)

    def _live_around(self, date: str) -> tuple[list[tuple[str, dict]], list[dict]]:
        """(the days from two weeks before this one to two weeks after it, nearest first, the boards they stand on). His Sunday may be filed with the days before or after it."""
        start, middle = self.settings()["week_start"], dt.date.fromisoformat(date)  # type: ignore[attr-defined]
        dates = {(middle + dt.timedelta(days=n)).isoformat() for n in range(-14, 15)}
        boards = [self.load(w)[0] for w in sorted({state.monday_for(d, start) for d in dates})]  # type: ignore[attr-defined]
        days = [(state.day_date(b["week"], d["key"], start), d) for b in boards for d in b["days"]]
        return sorted((x for x in days if x[0] in dates), key=lambda x: (abs((dt.date.fromisoformat(x[0]) - middle).days), x[0])), boards

    def _live_week(self, room: Room, wish: bool, rows_only: bool = False) -> str:
        """What belongs to the days around this one, so that no example, no figure and no sentence comes twice in one week.
        Six posts are often written in the same minute, so the stories he picked count too, and not only the posts that stand."""
        story = room.s["story"]
        date, told, kept, days = room.s["date"], [], [], {room.s["date"]: story["hook"] + "\n" + story["story"]}
        around: list[str] = []
        read: list[str] = []
        for on, d in self._live_around(date)[0]:
            pick = state.pick_of(d)
            if on != date and abs((dt.date.fromisoformat(on) - dt.date.fromisoformat(date)).days) < 7:
                rest = [f"{i['hook']}\n\n{i.get('story') or ''}" for i in d["ideas"][:3] if i is not pick]
                around += rest
                read += rest
            if on == date or not pick:
                continue
            days[on] = f"{pick.get('hook', '')}\n{pick.get('story', '')}"
            said = self._written(d.get("post_dir"))["post"]  # type: ignore[attr-defined]
            around.insert(0, said or f"{pick['hook']}\n\n{pick.get('story') or ''}")
            (told if said else kept).append((abs((dt.date.fromisoformat(on) - dt.date.fromisoformat(date)).days), f"[{state.NAMES[d['key']]} {spoken(on)}]\n{said or days[on]}"))
        rows = [f"{key}{n}" for key in ("F", "R") if key in room.docs for n, day in pages.share_out(room.docs[key]["blocks"], days).items()
                if day != date and n in room.chosen.get(key, [])]
        if rows_only:
            return prompts.week([], [], rows)
        room.s["around"] = around[:30]
        listed = any(near < 8 and re.search(r"(?m)^\s*2[.)] ", t) for near, t in told)  # two lists in a week read as a habit
        cased = sum(near < 4 and bool(live.INVENTED.search(t.partition("\n")[2][:500])) for near, t in told) > 1
        return prompts.week([t for _, t in sorted(told)[:14]], [t for _, t in sorted(kept)[:6]], rows, wish, listed, read[:9], cased)

    def _live_pic_call(self, room: Room, ask: dict) -> dict:
        kind, s = ask["spec"]["kind"], room.s
        theme = [c.strip() for c in preferences.brief(self.folder, s["date"], s["story"]["hook"])["theme"].strip("| ").split("|")]
        words = picture.ask(kind, self.folder, s, {"post": live.text(s), "comment": s["comment"]}, theme[1] if len(theme) > 1 else "")
        event = self._live_pic_event(room)
        if event and event["state"] == "queued":
            event.update(state="running", started_at=self.now(), beat_at=self.now())  # type: ignore[attr-defined]
            self._save_jobs()  # type: ignore[attr-defined]
        docs = prompts.sources({"hook": s["story"]["hook"], "story": s["story"]["story"]}, {k: d for k, d in room.docs.items() if d["blocks"]}, room.chosen)
        return {"id": ask["id"], "kind": kind, "model": prompts.FAST, "effort": prompts.EFFORT.get(kind, "medium"), "maxTokens": prompts.ROOM[kind],
                "system": [prompts.NEVER, docs] if kind != "look" else ["You check pictures for LinkedIn posts, with the eyes of a busy reader."],
                "prompt": picture.seen(words, self.folder / room.key / s["pic"]["made"] / "phone.png") if kind == "look" else words}

    def answered(self, body: object) -> dict:
        """One word from the bridge about one question: text so far, the answer, or why there is none."""
        if not isinstance(body, dict) or not isinstance(body.get("id"), int):
            raise state.Refused("An answer names its question.")
        with self.lock:
            self.bridge_seen = time.monotonic()
            if work := next((w for w in self.story_asks.values() if w["id"] == body["id"]), None):  # type: ignore[attr-defined]
                return self._stories_answered(work, body)  # type: ignore[attr-defined]
            found = next(((r, k, a) for r in self.rooms.values() for k, a in r.asks.items() if a["id"] == body["id"]), None)
            if found is None:
                return {"ok": False, "stop": True}
            room, key, ask = found
            if self._live_outside(room):  # the words this answer is about are not the post any more
                self._live_changed(room)
                if key not in room.asks:
                    return {"ok": False, "stop": True}
            ask["alive"] = time.monotonic()
            what, said = body.get("state"), body.get("text") if isinstance(body.get("text"), str) else ""
            if what == "partial":
                if room.partial.get(key) != said:
                    room.partial[key] = str(said)[:20000]
                    if ask["spec"]["kind"] in ("write", "stronger", "line", "picture") and not ask["spec"].get("beside"):
                        self._live_bump(room)
                return {"ok": True}
            if what == "unsupported":
                self._live_without(str(body.get("why") or ""))
                return {"ok": True}
            seconds: float = round(time.monotonic() - ask["sent"], 1)
            kind = ask["spec"]["kind"]
            if what != "done":
                status = body.get("status")
                self._live_failed(room, key, " ".join(str(body.get("why") or "").split())[:200], status if isinstance(status, int) else 0)
                return {"ok": True}
            before = copy.deepcopy(room.s)
            if kind == "picture" and what == "done":
                store.trace(self.folder, "live", what="plan", date=room.s["date"], characters=len(str(said)))
            if kind in live.WRITING:
                room.s["lag"] = before["lag"] = min(4.0, max(1.0, seconds / float(self.pace.get(kind) or live.EXPECT[kind])))
            try:
                if kind in live.PICTURE:
                    self._live_pic_answer(room, kind, str(said))
                else:
                    live.apply(room.s, key, str(said), self._live_docs(room), time.time())
                    live.corrects(room.s, live.text(before), self._live_docs(room))
                    if room.s.get("pic") and live.text(room.s) != live.text(before):
                        self._live_free(room)
            except (ValueError, KeyError, TypeError, AttributeError, IndexError, state.Refused) as e:
                room.s = before
                store.trace(self.folder, "live", what="unusable", call=kind, date=room.s["date"], why=str(e)[:200], said=str(said)[:300])
                self._live_failed(room, key, "Claude's answer could not be used.", 0)
                return {"ok": True}
            room.asks.pop(key, None)
            room.partial.pop(key, None)
            room.tries.pop(key, None)
            self._live_paced(kind, seconds)
            usage: dict[str, Any] = body["usage"] if isinstance(body.get("usage"), dict) else {}
            store.trace(self.folder, "live", what="answer", call=kind, date=room.s["date"], seconds=seconds, tokens=usage.get("output_tokens"), cached=usage.get("cache_read_input_tokens"), **({"beside": key.partition(":")[0]} if ask["spec"].get("beside") else {}))
            for wish in [w for w in room.s["wishes"] if w not in before["wishes"] and (w.endswith("?") or "? (about the line" in w)]:
                self._live_note(room.s, "change", wish)
            self._live_rule(room)
            if draw := room.s["draw"]:  # he asked for a picture in his own words
                room.s["draw"] = None
                self._live_wanted(room, draw)
            if room.s["weighed"] and not before["weighed"] and before["second"]:
                store.trace(self.folder, "live", what="second version", date=room.s["date"], **room.s["verdict"])
            self._live_changed(room)
            return {"ok": True}

    def _live_failed(self, room: Room, key: str, why: str, status: int) -> None:
        """A second and a third try come by themselves. After that the post goes on without this answer. A usage limit and a
        sign-in do not go away in seconds: he hears about them at once."""
        ask = room.asks.pop(key, None)
        room.partial.pop(key, None)
        room.tries[key] = room.tries.get(key, 0) + 1
        store.trace(self.folder, "live", what="failed", call=(ask or {}).get("spec", {}).get("kind", key), date=room.s["date"], why=why, status=status, tries=room.tries[key])
        limit = status == 429 and (room.s["trouble"] == live.WHY["limit"] or bool(LIMIT.search(why)))
        if room.tries[key] >= (1 if limit or status in (401, 403) else 2 if status == 429 else TRIES):
            reason = "limit" if status == 429 else "busy" if status in (500, 502, 503, 529) else "out" if status in (401, 403) else ""
            kind = key.partition(":")[0]
            if kind == "look" and not reason and room.s.get("pic"):  # the picture is there; nobody looked at it a second time
                self._live_pic_ready(room)
            elif kind in live.PICTURE:
                self._live_pic_lost(room, live.WHY[reason]) if reason else self._live_pic_agent(room)
            else:
                live.give_up(room.s, key, reason, time.time())
            room.tries.pop(key, None)
        else:
            room.later[key] = time.monotonic() + (5.0 if status in (429, 529) else 1.0) * room.tries[key]
        self._live_changed(room)

    def _live_without(self, why: str) -> None:
        """This Claude Code takes no single questions. What has no text yet goes to the writer agent, as before."""
        self.no_calls = True
        store.trace(self.folder, "live", what="no single calls here", why=why[:200])
        for job in [e for e in self.waiting if e["id"] in self.story_asks]:  # type: ignore[attr-defined]
            self._stories_agent(job, "no single calls here")  # type: ignore[attr-defined]
        for key, room in list(self.rooms.items()):
            for name in list(room.asks):
                self._live_drop(room, name)
            if room.s.get("pic"):
                self._live_pic_agent(room)
            if room.s["blocks"]:
                live.act(room.s, {"do": "stop"}, time.time())
                room.s["trouble"] = live.WHY["old"]
                self._live_changed(room)
                continue
            self.rooms.pop(key)
            self._live_file(key).unlink(missing_ok=True)
            self.act({"type": "prepare_day", "day": room.s["day"], "idea_id": room.s["idea_id"], "week": room.s["week"]})  # type: ignore[attr-defined]
        self.live_change.notify_all()

    # ----- what the page draws -----
    def _live_where(self, seen: str, date: str) -> str:
        """The day on which the post he had open stands now, when it is another one than `date`."""
        key, cfg = seen.rpartition(":")[0], self.settings()  # type: ignore[attr-defined]
        for week in sorted({state.monday_for(self.today(), cfg["week_start"], w) for w in ("this", "next")} | {state.monday_for(date, cfg["week_start"])}):  # type: ignore[attr-defined]
            for d in self.load(week)[0]["days"]:  # type: ignore[attr-defined]
                idea, on = state.pick_of(d), state.day_date(week, d["key"], cfg["week_start"])
                if key and idea and on != date and key in (d.get("post_dir"), story_key(idea)):
                    return on
        return ""

    def _live_due(self, room: Room, what: str, secs: float) -> tuple[int, bool]:
        """The seconds that are left, and whether it takes longer than he was told. What he read a moment ago holds: the number
        only goes down until he asks for something else."""
        now, told = time.monotonic(), room.due.get(what)
        if told is None or told[1] != room.clicks and now + secs > told[0]:
            room.due[what] = told = (now + secs, room.clicks)
        return max(1, round(min(told[0] - now, secs) if told[0] - now < 1 else told[0] - now)), now - told[0] > LONGER

    def _live_clock(self, room: Room) -> dict:
        running: dict[str, float] = {}
        for ask in room.asks.values():
            if ask["sent"] and ask["spec"]["kind"] not in live.PICTURE and not ask["spec"].get("beside"):
                running[ask["spec"]["kind"]] = min(ask["at"], running.get(ask["spec"]["kind"], ask["at"]))
        clock, over = live.steps(room.s, self.pace, running, time.time()), False
        for what in ("text", "change", "all"):
            if clock[what]:
                clock[what], late = self._live_due(room, what, clock[what])
                over = over or late
            else:
                room.due.pop(what, None)
        clock["slow"] = over  # one step can be late and the whole still come in the time he was told
        return clock

    def _live_echo(self, room: Room) -> None:
        """Holds the text against his posts of the two weeks before and after it, and against older ones of the last two months."""
        s = room.s
        if not s["blocks"] or s["push"] or s["fit"] or s["lines"]:
            return
        said = live.digest(live.text(s))
        if room.echo_of[0] == said and time.monotonic() - room.echo_of[1] < 5:
            return
        room.echo_of = (said, time.monotonic())
        near, here, start = [], {room.key}, dt.date.fromisoformat(s["date"])
        for on, d in self._live_around(s["date"])[0]:
            here.add(d.get("post_dir") or "")
            if on != s["date"] and state.pick_of(d) and (post := self._written(d.get("post_dir"))["post"]):  # type: ignore[attr-defined]
                near.append((on, post))
        old = []
        root = self.folder / "posts"
        for folder in sorted(root.iterdir(), reverse=True) if root.is_dir() and not root.is_symlink() else []:
            on, where = folder.name[:10], "posts/" + folder.name
            if where in here or not re.fullmatch(r"\d{4}-\d\d-\d\d", on) or not (start - dt.timedelta(60)).isoformat() <= on < min(s["date"], self.today()):  # type: ignore[attr-defined]
                continue
            day = self._on_board(on)  # type: ignore[attr-defined]
            if day and day.get("post_dir") and day["post_dir"] != where:  # another one took its place on that day
                continue
            if post := self._written(where)["post"]:  # type: ignore[attr-defined]
                (near if (start - dt.date.fromisoformat(on)).days <= 14 else old).append((on, post))
        first = live.even("\n\n".join(live.paragraphs(s["story"]["hook"] + "\n" + s["story"]["story"])))
        if (s["own"] or s.get("notes")) and not s.get("again") and (was := next((on for on, post in (*near, *old) if on < s["date"] and (live.even(post) == first or len(post) > 200 and live.even(post) in first)), "")):
            s["again"] = was  # he took this very post for another day himself, so nobody asks him whether he told it before
            if s["own"]:
                s["reused"] = was
        if s.get("again"):
            near, old = ([x for x in some if x[0] != s["again"]] for some in (near, old))
        s["echo"] = [dict(e, day=f"{state.NAMES[state.KEYS[dt.date.fromisoformat(e['on']).weekday()]]} {spoken(e['on'])}") for e in live.echoes(s, near, old)]

    def live_view(self, date: str, seen: str, wait: float, read: bool = False) -> dict:
        """The editor's picture of one post. With `seen` it waits until something changed. `read`: he sees every word of it."""
        with self.live_change:
            end = time.monotonic() + min(max(wait, 0), 20)
            while True:
                self._live_tick()
                try:
                    day = self._live_day(date)
                except state.Refused:
                    if not seen:
                        raise
                    to = self._live_where(seen, date)
                    name = state.NAMES[state.KEYS[dt.date.fromisoformat(date).weekday()]]
                    return {"gone": True, "busy": False, "to": to, "why": f"You moved this post to {spoken(to)}. It is there with its text." if to else f"{name} has no story now. You took it back in another window or in the chat. Your text is kept."}
                room = self._live_room(day)
                left = end - time.monotonic()
                if room is None or room.version != seen or left <= 0:
                    break
                self.live_change.wait(min(.4, left))
            if room is None:
                key, idea = seen.rpartition(":")[0], state.pick_of(day)
                if day["status"] != "posted" and (to := self._live_where(seen, date)):  # the two days changed places, and the post that came here was never opened
                    return {"gone": True, "busy": False, "to": to, "why": f"You moved this post to {spoken(to)}. It is there with its text."}
                why = "This post is marked as posted. Its words stay as they went out." if day["status"] == "posted" else \
                    "Another story was picked for this day in the meantime. The post you had open is kept with the stories of this day." if key and idea and key not in (day.get("post_dir"), story_key(idea)) else ""
                return {"gone": True, "busy": self._day_busy(day["week"], day["key"]), "posted": day["status"] == "posted", **({"why": why} if why else {})}  # type: ignore[attr-defined]
            if read and room.s["blocks"] and not room.s["seen"]:  # from now on nothing in the text changes without him
                room.s["seen"] = True
                self._live_save(room)
            self._live_echo(room)
            out = live.view(room.s, room.docs, room.partial, self._live_clock(room))
            idea = state.pick_of(day) or {}
            other_post = seen.rpartition(":")[0] not in ("", room.key, *room.names, story_key(idea) if idea else "")  # another post stands here now: he hears where the one he had open went
            review = (self._review_snapshot(day) or {}) if out["here"] else {}  # type: ignore[attr-defined]
            moved = self._live_where(seen, date) if other_post else ""
            out.update(v=room.version, moved=moved, replaced=other_post and not moved, away=room.away, again_try=any(room.tries.get(k) for k in (*room.asks, *room.later) if k.partition(":")[0] not in live.SECOND), opening=[k for k, d in room.docs.items() if d.get("opening")], approved=bool(review.get("approved")),
                       lapsed="" if review.get("approved") or not room.s["approved"] else "text" if not live.approved(room.s) else
                       "image" if day.get("page") and (idea.get("format") or "text") != "text" else "other",
                       digest=live.digest(live.text(room.s)) if out["here"] else "", question=bool(review.get("question")), format=idea.get("format") or "text",
                       copied=bool(self._approval(day["date"]).get("copied")), **self._live_page(day, live.text(room.s), room.s.get("pic_ok", "")), job=self._live_job(day, room), folder=room.key if out["here"] else "")  # type: ignore[attr-defined]
            return out
