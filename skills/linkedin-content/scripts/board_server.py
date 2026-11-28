#!/usr/bin/env python3
"""The week board's server. Standard library only.

  board_server.py start <folder>   start detached (or reuse a live one), print {"port","token","pid"}
  board_server.py run <folder>     run in the foreground (used by start)
  board_server.py stop <folder>    stop the server of that folder

127.0.0.1 only. Every request needs the token, its own Host and no foreign Origin. The server holds no rules:
it checks the door, asks board_state, and lets board_store read and write his LinkedIn folder.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import queue
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, parse_qs, quote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_state as state  # noqa: E402
import board_store as store  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "board"
ASSET_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
               ".js": "text/javascript; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"}
BODY_MAX = 1_000_000
KEEP_ALIVE_S = 20
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
# A post page is written by the model from what it read on the web. Its own buttons need inline script, so that
# stays; but it can load and reach nothing outside the board, and it holds only the page token (see page_token).
PAGE_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
            "img-src 'self' data: blob:; media-src 'self' data: blob:; connect-src 'self'; frame-src 'self'; object-src 'none'; "
            "frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
# Keeps a window that a page opened from reading the board's address or content.
ALONE = {"Cross-Origin-Opener-Policy": "same-origin"}


def page_token(token: str) -> str:
    """The token a post page gets. It opens pages, their files, the live state and "point and comment" (/say).
    It cannot run a board action or a command, and the board's own token cannot be worked out from it."""
    return hashlib.sha256(("page:" + token).encode("utf-8")).hexdigest()[:32]


def plugin_version() -> str:
    """The version in the plugin's manifest when it is 2.x, otherwise the one the rules were written for."""
    try:
        with open(Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json", encoding="utf-8") as f:
            v = json.load(f).get("version", "")
        return v if isinstance(v, str) and re.fullmatch(r"2\.\d+\.\d+", v) else state.VERSION
    except (OSError, ValueError, AttributeError):
        return state.VERSION


ACTIVE = ("queued", "running")
QUIET_MINUTES = 10  # a running job with no report for this long counts as stopped
JOB_BLANK = {"id": 0, "kind": "", "day": "", "idea_id": "", "text": "", "week": "", "page": "", "state": "queued", "step": "",
             "queued_at": "", "started_at": "", "beat_at": "", "ended_at": "", "why": "", "taken": False,
             "steps": [], "tools": {}, "tokens": 0, "helpers": {}, "asking": False}


def _seconds(start: str, end: str) -> float | None:
    try:
        return round((dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(start)).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


class Desk:
    """One LinkedIn folder: load, ask the rules, save, tell the page. The only writer while the server runs."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.lock = threading.RLock()
        # Every ask for Claude is a job: queued, running, done, failed or cancelled. Kept on disk, so a server
        # that starts again still knows what was asked. The newest 300 are kept.
        self.events: list[dict] = [dict(JOB_BLANK, **j) for j in store.read_jobs(folder)]
        for e in self.events:  # a job saved before 2.3.2 has no count for its helpers; each job gets its own
            if e["helpers"] is JOB_BLANK["helpers"]:
                e["helpers"] = {}
        for e in self.events:  # an ask nobody had started when the server stopped is offered again
            if e["state"] == "queued":
                e["taken"] = False
        self.listeners: list[queue.Queue] = []
        self.version = plugin_version()
        self.latest = ""  # a newer published version, when the bridge has seen one
        self._sources: dict = {}
        self._sources_at = 0.0
        self._sources_busy = False
        self.last_use = time.monotonic()

    # ----- time, settings, weeks -----
    def today(self) -> str:
        return os.environ.get("LINKEDIN_BOARD_TODAY") or dt.date.today().isoformat()

    def now(self) -> str:
        return dt.datetime.now().isoformat(timespec="seconds")

    def settings(self) -> dict:
        return state.clean_settings(store.read_settings(self.folder))

    def monday(self, which: object) -> str:
        """this, next, a Monday, or nothing for the week Claude last worked on."""
        start = self.settings()["week_start"]
        if not which:
            return store.read_active(self.folder) or state.monday_for(self.today(), start, "next")
        if not isinstance(which, str):
            raise state.Refused("The week must be this, next or a Monday like 2026-11-09.")
        return state.monday_for(self.today(), start, which)

    def load(self, monday: str) -> tuple[dict, list[str], bool]:
        """The board of a week, what could not be read, and whether it may be changed."""
        problems: list[str] = []
        board = None
        try:
            board = store.read_board(self.folder, monday)
        except store.Unreadable as e:
            return state.empty_board(monday), [str(e)], False
        if board is None:
            try:
                old = store.read_old_week(self.folder, monday)
            except store.Unreadable as e:
                old, problems = None, [str(e)]
            if old is not None:
                board = state.from_old_week(monday, old["rows"], old["not_picked"], store.post_dirs(self.folder))
            else:
                board = state.empty_board(monday)
        elif isinstance(board.get("schema"), int) and board["schema"] > state.SCHEMA:
            return board, ["This week was saved by a newer version of LinkedIn content. It is shown read-only."], False
        live = {e["day"] for e in self.waiting if e["kind"] == "write_drafts" and e["week"] == monday}
        return state.recover(board, self.now(), live), problems, True

    # ----- what the page draws -----
    def state(self, which: object) -> dict:
        with self.lock:
            if which == "active":  # the week Claude last worked on, for a post page that does not know its week
                which = ""
            monday = self.monday(which)
            self._drop_dead()
            board, problems, writable = self.load(monday)
            today = self.today()
            settings = self.settings()
            v = state.view(board, settings, today, which if which == "this" else monday)
            # A day of this week that has gone by with a pick that was not posted. The view leaves past days out.
            v["missed"] = []
            if which == "this":
                for d in board["days"]:
                    date = state.day_date(monday, d["key"], settings["week_start"])
                    pick = state.pick_of(d)
                    if settings["days"].get(d["key"]) and date < today and pick is not None and d["status"] not in ("posted", "writing"):
                        v["missed"].append({"key": d["key"], "date": date, "idea_id": pick["id"], "hook": pick["hook"],
                                            "status": d["status"], "page": store.newest_page(self.folder, d.get("post_dir"))})
            for d in v["days"]:
                d["page"] = store.newest_page(self.folder, d.get("post_dir"))
            radar = store.radar(self.folder, today)
            radar["warn"] = bool(radar["age_days"] is not None and radar["age_days"] > 10
                                 and not (settings["radar_ok_until"] and today <= settings["radar_ok_until"]))
            v.update({"which": which if which in ("this", "next") else monday, "radar": radar,
                      "sources": self.sources(), "problems": problems, "read_only": not writable,
                      "waiting": [self._public(w) for w in self.waiting if w["week"] == monday],
                      "failed": [self._public(e) for e in self._failed(monday)], "now": self.now(), "version": self.version, "latest": self.latest,
                      "this_monday": state.monday_for(today, settings["week_start"], "this"),
                      "next_monday": state.monday_for(today, settings["week_start"], "next")})
            return v

    def summary(self) -> dict:
        """How many posts are picked in the week Claude last worked on, for the line above the prompt."""
        with self.lock:
            monday = self.monday("")
            board, _, _ = self.load(monday)
            days = self.settings()["days"]
            return {"week": monday, "picked": sum(1 for d in board["days"] if days.get(d["key"]) and state.pick_of(d) is not None)}

    def tell(self) -> None:
        for q in list(self.listeners):
            q.put(1)

    def _save(self, board: dict) -> None:
        """Write a week. Each day's stored date is the date the board shows: with a week that starts on Sunday
        the file used to say the Sunday after (review finding F25)."""
        start = self.settings()["week_start"]
        for d in board["days"]:
            d["date"] = state.day_date(board["week"], d["key"], start)
        store.write_board(self.folder, board)

    def sources(self) -> dict:
        """What the Sources panel lists. A linked folder on a network drive that is off can take many seconds to
        answer, so it is looked up in its own thread, never under the lock, and kept for a minute (finding F13)."""
        if self._sources and time.monotonic() - self._sources_at < 60:
            return self._sources
        if not self._sources_busy:
            self._sources_busy = True

            def look() -> None:
                try:
                    self._sources, self._sources_at = store.sources(self.folder), time.monotonic()
                finally:
                    self._sources_busy = False
                self.tell()
            t = threading.Thread(target=look, daemon=True)
            t.start()
            t.join(1.5 if not self._sources else 0.05)  # the first look may take a moment; later ones never hold a request
        return self._sources or {"inbox": [], "bench": 0, "guidance": [], "linked": [], "looking": True}

    def _writable(self, monday: str) -> dict:
        board, problems, writable = self.load(monday)
        if not writable:
            raise state.Refused(problems[0] if problems else "This week cannot be changed.")
        return board

    @property
    def waiting(self) -> list[dict]:
        return [e for e in self.events if e["state"] in ACTIVE]

    @staticmethod
    def _public(e: dict) -> dict:
        return {k: e[k] for k in ("id", "kind", "day", "idea_id", "taken", "state", "step", "queued_at", "started_at", "beat_at", "why", "asking")}

    def _failed(self, monday: str) -> list[dict]:
        """Jobs of this week that failed and were not asked for again since."""
        out = []
        for e in self.events:
            if e["week"] == monday and e["state"] == "failed" and e["kind"] != "page_says":
                same = [x for x in self.events if x["id"] > e["id"] and (x["kind"], x["day"], x["idea_id"], x["week"]) == (e["kind"], e["day"], e["idea_id"], monday)]
                if not same:
                    out.append(e)
        return out

    def _save_jobs(self) -> None:
        self.events = self.events[-300:]
        store.write_jobs(self.folder, self.events)

    def _event(self, kind: str, monday: str, day: str = "", idea_id: str = "", text: str = "", page: str = "") -> int:
        now = self.now()
        if kind != "page_says":
            for e in self.events:  # asking again for the same thing replaces an ask that has not started
                if e["state"] == "queued" and (e["kind"], e["day"], e["idea_id"], e["week"]) == (kind, day, idea_id, monday):
                    e["state"], e["ended_at"], e["why"] = "cancelled", now, "asked again"
        eid = max((e["id"] for e in self.events), default=0) + 1
        self.events.append(dict(JOB_BLANK, id=eid, kind=kind, day=day, idea_id=idea_id, text=text, week=monday, page=page, queued_at=now,
                                steps=[], tools={}, helpers={}))
        self._save_jobs()
        store.trace(self.folder, "job", id=eid, job=kind, day=day, idea=idea_id, week=monday, state="queued")
        store.log(self.folder, "event", kind, day or "-", self.version)
        return eid

    def _done(self, monday: str, test) -> None:
        """What Claude wrote to the board answers these jobs."""
        now, changed = self.now(), False
        for e in self.waiting:
            if e["week"] == monday and test(e):
                e["state"], e["ended_at"], changed = "done", now, True
                self._trace_end(e)
        if changed:
            self._save_jobs()

    def _trace_end(self, e: dict) -> None:
        """The whole of one job in one line: how long it waited and ran, each step with its seconds, its tool calls."""
        marks = e["steps"] + [{"name": "", "at": e["ended_at"]}]
        # tokens per stage: the count at the end of each stage less the count at the end of the one before
        seen, per_stage = 0, []
        for st in e["steps"]:
            at_end = st.get("tokens")
            per_stage.append([st["name"], max(0, at_end - seen) if isinstance(at_end, int) else None])
            seen = at_end if isinstance(at_end, int) else seen
        helpers = dict(e.get("helpers") or {})
        store.trace(self.folder, "job_end", id=e["id"], job=e["kind"], day=e["day"], idea=e["idea_id"], week=e["week"], state=e["state"],
                    why=e["why"], wait_s=_seconds(e["queued_at"], e["started_at"] or e["ended_at"]),
                    run_s=_seconds(e["started_at"], e["ended_at"]) if e["started_at"] else None,
                    steps=[[a["name"], _seconds(a["at"], b["at"])] for a, b in zip(marks, marks[1:])],
                    tools=e["tools"], tool_calls=sum(e["tools"].values()), tokens=e["tokens"], helper_tokens=helpers,
                    tokens_all=e["tokens"] + sum(helpers.values()), stage_tokens=per_stage)

    def _end(self, e: dict, how: str, why: str, now: str) -> None:
        """A runner says a job ended. The board decides whether its work arrived."""
        if how == "done" and e["kind"] == "plan_week":
            # A plan that ended with some days written is kept as it is; the days without ideas say so themselves.
            board, _, _ = self.load(e["week"])
            if not any(d["ideas"] for d in board["days"]):
                how, why = "failed", why or "It ended without an answer on the board."
        elif how == "done" and e["kind"] in ("more_ideas", "change_idea"):
            how, why = "failed", why or "It ended without an answer on the board."  # an answer would have ended the job already
        if e["kind"] == "write_drafts" and e["day"]:
            board, _, writable = self.load(e["week"])
            day = next((d for d in board["days"] if d["key"] == e["day"]), None)
            if day is not None and day["status"] in ("picked", "writing"):
                how, why = "failed", why or "It stopped before the draft was ready."
                if writable and day["status"] == "writing":
                    day["status"], day["note"] = "picked", "not finished"
                    self._save(board)
        e["state"], e["ended_at"], e["why"], e["asking"] = how, now, why, False
        self._trace_end(e)

    def job(self, body: object) -> dict:
        """A runner's report on one job: {"id", "state": running|done|failed, "step", "why"}. Any report is a sign of life."""
        if not isinstance(body, dict) or not isinstance(body.get("id"), int) or isinstance(body.get("id"), bool) or set(body) - {"id", "state", "step", "why", "tools", "tokens", "helpers", "asking"}:
            raise state.Refused("A job report is {\"id\": <number>, \"state\", \"step\", \"why\"}.")
        want = body.get("state")
        if want not in (None, "running", "done", "failed"):
            raise state.Refused("A job is reported as running, done or failed.")
        with self.lock:
            e = next((x for x in self.events if x["id"] == body["id"]), None)
            if e is None:
                raise state.Refused("The board knows no job with that number.")
            if e["state"] not in ACTIVE:
                return {"ok": False, "state": e["state"], "why": f"That job is already {e['state']}."}
            now = self.now()
            e["beat_at"] = now
            if isinstance(body.get("step"), str) and body["step"].strip() and " ".join(body["step"].split())[:80] != e["step"]:
                e["step"] = " ".join(body["step"].split())[:80]
                e["steps"].append({"name": e["step"], "at": now})
                store.trace(self.folder, "step", id=e["id"], job=e["kind"], day=e["day"], step=e["step"])
            if isinstance(body.get("tools"), dict):  # tool calls since the last report, by tool name
                for name, n in list(body["tools"].items())[:40]:
                    if isinstance(name, str) and isinstance(n, int) and not isinstance(n, bool) and 0 < n < 10000:
                        e["tools"][name[:60]] = e["tools"].get(name[:60], 0) + n
            if isinstance(body.get("asking"), bool) and body["asking"] != e["asking"]:
                e["asking"] = body["asking"]  # stopped at a permission question in the Claude window, or past it
                store.trace(self.folder, "ask" if e["asking"] else "ask_over", id=e["id"], job=e["kind"], day=e["day"])
            if isinstance(body.get("tokens"), int) and not isinstance(body["tokens"], bool) and body["tokens"] >= 0:
                e["tokens"] = body["tokens"]
            if isinstance(body.get("helpers"), dict):  # tokens of the critic and the fact checker, by kind
                for kind, n in list(body["helpers"].items())[:8]:
                    if isinstance(kind, str) and isinstance(n, int) and not isinstance(n, bool) and n >= 0:
                        e["helpers"][kind[:30]] = max(n, e["helpers"].get(kind[:30], 0))
            if e["steps"]:  # what the writer and its helpers had used by the last sign of life in this stage
                e["steps"][-1]["tokens"] = e["tokens"] + sum(e["helpers"].values())
            if want == "running" and e["state"] == "queued":
                e["state"], e["started_at"] = "running", now
                store.trace(self.folder, "job", id=e["id"], job=e["kind"], day=e["day"], state="running", wait_s=_seconds(e["queued_at"], now))
            elif want in ("done", "failed"):
                self._end(e, want, " ".join(str(body.get("why") or "").split())[:200], now)
            self._save_jobs()
            store.log(self.folder, "job", str(e["id"]), e["state"], self.version)
            self.tell()
            return {"ok": True, "state": e["state"]}

    def _drop_dead(self) -> None:
        """A running job that has shown no sign of life for a long time has stopped: it is failed, so he can try again."""
        now, changed = self.now(), False
        for e in self.waiting:
            quiet = _seconds(e["beat_at"] or e["started_at"], now) if e["state"] == "running" else None
            if quiet is not None and quiet > QUIET_MINUTES * 60:
                self._end(e, "failed", f"No sign of life for {QUIET_MINUTES} minutes.", now)
                changed = True
        if changed:
            self._save_jobs()

    def _day_busy(self, monday: str, key: str) -> bool:
        return any(e["kind"] == "write_drafts" and e["week"] == monday and e["day"] == key for e in self.waiting)

    # ----- the page's actions -----
    def act(self, action: object) -> dict:
        began = time.perf_counter()
        with self.lock:
            try:
                a = dict(state.check_action(action))
                kind = a["type"]
                which = a.get("week", "")
                monday = self.monday(which)
                board = self._writable(monday)
                settings = self.settings()
                today, now = self.today(), self.now()
                if kind == "plan_week":
                    a["week"] = monday
                else:
                    a.pop("week", None)
                shown = [d["key"] for d in state.view(board, settings, today, which if which == "this" else monday)["days"]]
                # A day whose post is being written, or is waiting to be, keeps its pick and its ideas until that ends.
                if kind in ("pick", "unpick", "move", "own_idea", "more_ideas", "change_idea"):
                    home = next((d["key"] for d in board["days"] for i in d["ideas"] if i["id"] == a.get("idea_id")), "")
                    for key in {a.get("day"), a.get("to_day"), home} - {None, ""}:
                        if self._day_busy(monday, key):
                            raise state.Refused(f"{state.NAMES.get(key, key)}'s post is being written. Wait until it has finished.")
                target = next((e for e in self.events if e["id"] == a.get("id")), None) if kind in ("retry_job", "cancel_job") else None
                if kind == "retry_job" and (target is None or target["state"] != "failed"):
                    raise state.Refused("There is nothing to try again there. Reload the page.")
                if kind == "cancel_job" and (target is None or target["state"] != "queued"):
                    raise state.Refused("That has already started, so it cannot be taken back here.")
                new = state.apply(board, a, now, shown)
                todo = [d for d in new["days"] if d["key"] in shown and d["status"] == "picked" and not self._day_busy(monday, d["key"])] if kind == "write_drafts" else []
                if kind == "write_drafts" and not todo:
                    raise state.Refused("Everything you picked is already being written.")
                new_settings = state.apply_settings(settings, a, today) if kind in state.SETTINGS_ACTIONS else None
            except state.Refused as e:
                store.log(self.folder, "refused", str((action or {}).get("type", "?") if isinstance(action, dict) else "?")[:40],
                          "-", self.version)
                store.trace(self.folder, "refused", type=str((action or {}).get("type", "?") if isinstance(action, dict) else "?")[:40], why=str(e)[:200])
                raise e
            self._save(new)
            if new_settings is not None:
                store.write_settings(self.folder, new_settings)
            store.log(self.folder, "action", kind, str(a.get("day") or a.get("to_day") or a.get("idea_id") or "-"), self.version)
            store.trace(self.folder, "action", type=kind, day=str(a.get("day") or a.get("to_day") or ""), idea=str(a.get("idea_id") or ""), week=monday,
                        ms=round((time.perf_counter() - began) * 1000, 1))
            out: dict = {"ok": True}
            if kind == "write_drafts":  # one job for each day, so the days can be written side by side
                store.write_active(self.folder, monday)
                out["event_ids"] = [self._event(kind, monday, d["key"], state.pick_of(d)["id"]) for d in todo]
                out["event_id"] = out["event_ids"][0]
            elif kind == "retry_job":
                out["event_id"] = self._event(target["kind"], target["week"], target["day"], target["idea_id"], target["text"], target["page"])
            elif kind == "cancel_job":
                target["state"], target["ended_at"], target["why"] = "cancelled", now, "taken back"
                self._trace_end(target)
                self._save_jobs()
            elif kind in state.EVENT_KINDS:
                day, idea_id, text = a.get("day", ""), a.get("idea_id", ""), ""
                if kind == "change_idea":
                    text = a["text"]
                    day = next((d["key"] for d in new["days"] for i in d["ideas"] if i["id"] == idea_id), "")
                store.write_active(self.folder, monday)
                out["event_id"] = self._event(kind, monday, day, idea_id, text)
            self.tell()
            return out

    def say(self, body: object) -> dict:
        """Words from one of the 1.8.0 pages, kept for Claude as data."""
        if not isinstance(body, dict) or set(body) - {"text", "page"}:
            raise state.Refused("The page sent something the board does not know. Reload the page.")
        text, page = body.get("text"), body.get("page", "")
        if not isinstance(text, str) or not text.strip():
            raise state.Refused("There is nothing to send yet.")
        if len(text) > state.TEXT_MAX:
            raise state.Refused(f"That is longer than {state.TEXT_MAX:,} characters. Shorten it and try again.")
        if not isinstance(page, str) or len(page) > 300:
            raise state.Refused("The page sent something the board does not know. Reload the page.")
        with self.lock:
            m = re.match(r"^weeks/(\d{4}-\d{2}-\d{2})/pick-([a-z]{3})\.html$", page)
            monday = m.group(1) if m else self.monday("")
            eid = self._event("page_says", monday, m.group(2) if m and m.group(2) in state.KEYS else "", "", text, page)
            self.tell()
            return {"ok": True, "event_id": eid}

    def events_since(self, since: int, again: bool = False) -> list[dict]:
        """The asks after an id. Each is handed out once: a second Claude window on the same folder, or a session
        that lost its place, gets only what nobody has taken (review finding F14). again=True lists everything."""
        with self.lock:
            out = [e for e in self.events if e["id"] > since and (again or (e["state"] == "queued" and not e["taken"]))]
            fresh = [] if again else [w for w in self.waiting if not w["taken"] and any(e["id"] == w["id"] for e in out)]  # a listing takes nothing
            for w in fresh:
                w["taken"] = True
            if fresh:
                self._save_jobs()
                self.tell()
            return out

    # ----- Claude's commands -----
    def cli(self, cmd: object) -> dict:
        if not isinstance(cmd, dict) or not isinstance(cmd.get("cmd"), str):
            raise state.Refused("The command has no name.")
        name = cmd["cmd"]
        began = time.perf_counter()
        try:
            out = self._cli(name, cmd)
        except state.Refused as e:
            store.trace(self.folder, "cli_refused", cmd=name, why=str(e)[:200])
            raise
        if name not in ("state", "step"):
            store.trace(self.folder, "cli", cmd=name, day=str(cmd.get("day") or ""), status=str(cmd.get("status") or cmd.get("kind") or ""),
                        ms=round((time.perf_counter() - began) * 1000, 1))
        return out

    def _cli(self, name: str, cmd: dict) -> dict:
        with self.lock:
            now = self.now()
            if name == "put_ideas":
                batch = cmd.get("batch")
                week = batch.get("week") if isinstance(batch, dict) else None
                if not isinstance(week, str):
                    raise state.Refused("The batch must name its week: {\"week\": \"<monday>\", \"days\": {...}}.")
                monday = state.monday_for(self.today(), "mon", week) if week not in ("this", "next") else ""
                if not monday:
                    raise state.Refused("The batch must name its week by its Monday, like 2026-11-09.")
                new = state.put_ideas(self._writable(monday), batch, now)
                self._save(new)
                store.write_active(self.folder, monday)
                days = set(batch["days"])
                ids = {i.get("id") for d in batch["days"].values() for i in d["ideas"]}
                # The week is planned one day at a time, so he reads the first day while the next is written.
                # The plan is answered when every day still to come has its ideas.
                shown = self.state(monday)["days"]  # the days he posts, as the page shows them
                ahead = [d for d in shown if d["date"] >= self.today()] or shown
                filled = sum(1 for d in ahead if d["ideas"])
                planned = filled == len(ahead)
                if not planned:
                    for w in self.waiting:
                        if w["week"] == monday and w["kind"] == "plan_week" and w["state"] in ("queued", "running"):
                            w["step"] = f"{filled} of {len(ahead)} days"
                            w["steps"].append({"name": w["step"], "at": now})
                            w["beat_at"] = now
                    self._save_jobs()
                self._done(monday, lambda w: (w["kind"] == "plan_week" and planned) or (w["kind"] == "more_ideas" and w["day"] in days)
                           or (w["kind"] == "change_idea" and w["idea_id"] in ids))
                store.log(self.folder, "cli", "put-ideas", " ".join(sorted(days)), self.version)
                out: dict = {"ok": True, "week": monday, "days": sorted(days, key=state.KEYS.index)}
            elif name in ("set_status", "doing", "take_journal"):
                monday = self.monday(cmd.get("week") or "")
                board = self._writable(monday)
                out = {"ok": True, "week": monday}
                if name == "set_status":
                    post_dir = cmd.get("post_dir")
                    new = state.set_status(board, cmd.get("day", ""), cmd.get("status", ""), post_dir, cmd.get("note"), now)
                    if post_dir is not None and not (self.folder / post_dir).is_dir():
                        raise state.Refused(f"There is no folder {post_dir} in the LinkedIn folder.")
                    # A day that has its draft ends that day's job; a day that starts being written is a sign of life.
                    key, status = cmd.get("day", ""), cmd.get("status", "")
                    if status in state.AFTER_WRITING:
                        self._done(monday, lambda w: w["kind"] == "write_drafts" and w["day"] in (key, ""))
                    for w in self.waiting:
                        if w["kind"] == "write_drafts" and w["week"] == monday and w["day"] == key:
                            w["beat_at"] = now
                            if w["state"] == "queued":
                                w["state"], w["started_at"] = "running", now
                    store.log(self.folder, "cli", "set-status", f"{cmd.get('day')} {cmd.get('status')}", self.version)
                elif name == "doing":
                    kind = cmd.get("kind", "")
                    new = state.set_doing(board, kind, cmd.get("day") or "", cmd.get("n") or 0, cmd.get("total") or 0, now)
                    # "idle" ends what was running. An ask for one day or one idea that has not been answered yet is
                    # still waiting its turn: it stays until its ideas arrive.
                    if kind == "idle":
                        self._done(monday, lambda w: w["kind"] == "link_folder")
                    store.log(self.folder, "cli", "doing", kind, self.version)
                else:
                    new, lines = state.take_journal(board, now)
                    out["journal"] = lines
                    store.log(self.folder, "cli", "take-journal", str(len(lines)), self.version)
                self._save(new)
            elif name == "step":  # a job says which step it is at: board_cli.py step <folder> <job> <words>
                self.job({"id": cmd.get("job"), "step": str(cmd.get("text") or "")})
                return {"ok": True}
            elif name == "state":
                return self.state(cmd.get("week") or self.monday(""))
            else:
                raise state.Refused(f"The board does not know the command \"{name}\".")
            self.tell()
            return out


# ---------- the door ----------

def make_handler(desk: Desk, token: str, port_box: list[int], stop):
    ptoken = page_token(token)
    class H(BaseHTTPRequestHandler):
        server_version = "LinkedInBoard"

        def log_message(self, *a) -> None:
            pass

        def good_hosts(self) -> set[str]:
            return {f"127.0.0.1:{port_box[0]}", f"localhost:{port_box[0]}"}

        def refuse(self, why: str) -> None:
            self.send_text(403, why + " Press \"Open the week board\" in Claude to get a fresh link.")

        def allowed(self, url, by_referer: bool = False, page: bool = False) -> str:
            """'' when refused (and answered); 'token', 'page' (the weaker token of a post page, only where
            page=True) or 'referer' when let in."""
            good = self.good_hosts()
            origin = self.headers.get("Origin")
            if self.headers.get("Host", "") not in good:
                self.refuse("This address is not the board's own.")
                return ""
            if origin and urlparse(origin).netloc not in good:
                self.refuse("That request came from another site.")
                return ""
            given = (parse_qs(url.query).get("t") or [self.headers.get("X-Board-Token", "")])[0]
            if given and secrets.compare_digest(given.encode(), token.encode()):
                return "token"
            if page and given and secrets.compare_digest(given.encode(), ptoken.encode()):
                return "page"
            if by_referer:
                ref = urlparse(self.headers.get("Referer", ""))
                had = (parse_qs(ref.query).get("t") or [""])[0].encode()
                if ref.netloc in good and (secrets.compare_digest(had, token.encode()) or secrets.compare_digest(had, ptoken.encode())):
                    return "referer"
            self.refuse("This link to the board has expired.")
            return ""

        def came_by_link(self) -> bool:
            """He followed a link or typed the address: the browser itself says so, and a script cannot fake it."""
            return self.headers.get("Sec-Fetch-Mode") == "navigate" and self.headers.get("Sec-Fetch-Dest") == "document"

        def send_bytes(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, obj: object, code: int = 200) -> None:
            self.send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def send_text(self, code: int, text: str) -> None:
            self.send_bytes(code, text.encode("utf-8"), "text/plain; charset=utf-8")

        def do_GET(self) -> None:
            desk.last_use = time.monotonic()
            url = urlparse(self.path)
            path = url.path
            q = parse_qs(url.query)
            how = self.allowed(url, by_referer=path.startswith(("/page/", "/assets/")),
                               page=path in ("/", "/stream", "/newest") or path.startswith(("/page/", "/assets/")))
            if not how:
                return
            try:
                if path == "/":
                    # A post page's link back to the board carries only the page token. The board is given to a
                    # person following that link, never to a script of the page that asks for it.
                    if how == "page" and not self.came_by_link():
                        return self.refuse("The board opens only as a page of its own.")
                    with open(ASSETS / "index.html", encoding="utf-8") as f:
                        html = f.read().replace("{{T}}", quote(token)).replace("{{PT}}", ptoken).replace("{{VERSION}}", desk.version)
                    return self.send_bytes(200, html.encode("utf-8"), ASSET_TYPES[".html"], {"Content-Security-Policy": CSP, **ALONE})
                if path == "/ping":
                    return self.send_json({"pong": True, "folder": str(desk.folder), "version": desk.version})
                if path.startswith("/assets/"):
                    f = store.asset_file(ASSETS, path[len("/assets/"):])
                    if f is None or f.suffix not in ASSET_TYPES:
                        return self.send_text(404, "The board has no such file.")
                    return self.send_bytes(200, f.read_bytes(), ASSET_TYPES[f.suffix])
                if path.startswith("/page/"):
                    return self.page(path[len("/page/"):], how, url)
                if path == "/newest":  # the newest page of each stage of one post, for the links between them
                    return self.send_json(store.newest_pages(desk.folder, (q.get("dir") or [""])[0]))
                if path == "/state":
                    return self.send_json(desk.state((q.get("week") or ["next"])[0]))
                if path == "/summary":
                    return self.send_json(desk.summary())
                if path == "/trace":
                    try:
                        last = int((q.get("last") or ["200"])[0])
                    except ValueError:
                        last = 200
                    return self.send_json(store.read_trace(desk.folder, last))
                if path == "/events":
                    try:
                        since = int((q.get("since") or ["0"])[0])
                    except ValueError:
                        return self.send_json({"ok": False, "why": "since must be a number."}, 400)
                    return self.send_json(desk.events_since(since, again=(q.get("again") or [""])[0] == "1"))
                if path == "/stream":
                    return self.stream((q.get("week") or ["next"])[0])
            except state.Refused as e:
                return self.send_json({"ok": False, "why": str(e)}, 400)
            except (BrokenPipeError, ConnectionError):
                return
            except Exception as e:  # anything unforeseen is said in plain words and logged, never an empty answer
                return self.unexpected(e, path)
            self.send_text(404, "The board has no such page.")

        def unexpected(self, e: Exception, path: str) -> None:
            try:
                import traceback
                store.log(desk.folder, "error", type(e).__name__, path, desk.version)
                where = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_tb(e.__traceback__)[-4:]]
                store.trace(desk.folder, "error", where=path, type=type(e).__name__, message=str(e)[:300], stack=where)
            except Exception:
                pass
            try:
                self.send_json({"ok": False, "why": "The board ran into a problem it did not expect, so nothing was changed. "
                                "Try again. If it stays, the reason is in .linkedin-content/board.log."}, 500)
            except Exception:
                pass

        def page(self, rel: str, how: str, url) -> None:
            rel = unquote(rel)
            f = store.page_file(desk.folder, rel)
            if f is None:
                return self.send_text(404, "The board only shows pages from your weeks and posts folders.")
            ctype = store.PAGE_TYPES[f.suffix.lower()]
            if f.suffix.lower() != ".html":
                return self.send_bytes(200, f.read_bytes(), ctype)
            if how != "page":
                # A link from one of his pages, or a link that carries the board's own token: the page is opened
                # with the page token instead, so the board's token is never in a page's address.
                self.send_response(302)
                self.send_header("Location", f"{url.path}?t={ptoken}")
                self.send_header("Content-Length", "0")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                return
            try:
                html = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return self.send_text(404, f"Could not read {rel}.")
            tag = f'<script src="/assets/bridge-old-pages.js?t={ptoken}" data-page="{rel.replace(chr(34), "")}"></script>'
            ends = list(re.finditer(r"</body\s*>", html, re.IGNORECASE))  # lower() changes the length of some letters
            at = ends[-1].start() if ends else -1
            html = html[:at] + tag + html[at:] if at >= 0 else html + tag
            self.send_bytes(200, html.encode("utf-8"), ctype, {"Content-Security-Policy": PAGE_CSP})

        def stream(self, which: str) -> None:
            desk.state(which)  # a bad week is refused before the stream opens
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            q: queue.Queue = queue.Queue()
            desk.listeners.append(q)
            try:
                while True:
                    self.wfile.write(b"data: " + json.dumps(desk.state(which), ensure_ascii=False).encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            q.get(timeout=KEEP_ALIVE_S)
                            break
                        except queue.Empty:
                            self.wfile.write(b": still here\n\n")
                            self.wfile.flush()
            except (OSError, state.Refused):
                pass
            finally:
                if q in desk.listeners:
                    desk.listeners.remove(q)

        def do_POST(self) -> None:
            desk.last_use = time.monotonic()
            url = urlparse(self.path)
            # What was sent is read before anything is answered. A refusal sent while the request is still
            # unread makes Windows drop the connection, and the page then sees no answer at all instead of the
            # reason (seen on Windows 11, 28 Nov 2026).
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            raw = self.rfile.read(n) if 0 <= n <= BODY_MAX else b""
            if not self.allowed(url, page=url.path == "/say"):  # a post page may point and comment, nothing else
                return
            try:
                if not 0 <= n <= BODY_MAX:
                    raise ValueError
                body = json.loads(raw.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return self.send_json({"ok": False, "why": "The board could not read that request. Reload the page."}, 400)
            try:
                if url.path == "/action":
                    return self.send_json(desk.act(body))
                if url.path == "/say":
                    return self.send_json(desk.say(body))
                if url.path == "/job":
                    return self.send_json(desk.job(body))
                if url.path == "/latest":  # the bridge has seen a newer published version
                    v = str(body.get("version") or "") if isinstance(body, dict) else ""
                    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", v):
                        raise state.Refused("A version is three numbers, like 2.1.6.")
                    desk.latest = v
                    desk.tell()
                    return self.send_json({"ok": True})
                if url.path == "/log":  # a failure seen by the page or by the bridge, kept with the rest
                    if not isinstance(body, dict) or body.get("from") not in ("page", "bridge"):
                        raise state.Refused("A log line says where it is from: page or bridge.")
                    store.trace(desk.folder, body["from"] + "_error", message=str(body.get("message") or "")[:400], where=str(body.get("where") or "")[:200])
                    return self.send_json({"ok": True})
                if url.path == "/cli":
                    if isinstance(body, dict) and body.get("cmd") == "stop":
                        self.send_json({"ok": True})
                        return stop()
                    return self.send_json(desk.cli(body))
            except state.Refused as e:
                return self.send_json({"ok": False, "why": str(e)}, 400)
            except (TypeError, KeyError, AttributeError):
                return self.send_json({"ok": False, "why": "The board could not read that request. Reload the page."}, 400)
            except (BrokenPipeError, ConnectionError):
                return
            except Exception as e:
                return self.unexpected(e, url.path)
            self.send_text(404, "The board has no such page.")

    return H


class Server:
    """A running board server. serve() returns one; .close() stops it."""

    def __init__(self, folder: Path) -> None:
        if not store.is_linkedin_folder(folder):
            raise SystemExit(f"Not a LinkedIn folder (no LINKEDIN.md): {folder}")
        self.folder = folder
        self.desk = Desk(folder)
        self.token = secrets.token_urlsafe(24)
        box = [0]
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.desk, self.token, box, self.close_soon))
        self.httpd.daemon_threads = True
        self.port = box[0] = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        # Nobody has asked anything for half a day and no page is open: the server stops (review finding F07).
        # The next session starts a new one, with a new token, so an old link in the browser's history dies.
        limit = float(os.environ.get("LINKEDIN_BOARD_IDLE_SECONDS") or 12 * 3600)

        def watch() -> None:
            while True:
                time.sleep(min(60.0, max(limit / 4, 0.05)))
                if not self.desk.listeners and time.monotonic() - self.desk.last_use > limit:
                    store.log(self.folder, "stop", "idle", "", self.desk.version)
                    self.close_soon()
                    return
        threading.Thread(target=watch, daemon=True).start()

    def start(self) -> "Server":
        self.thread.start()
        store.write_server(self.folder, {"port": self.port, "token": self.token, "pid": os.getpid(), "python": sys.executable})
        store.log(self.folder, "server", "started", str(self.port), self.desk.version)
        return self

    def close_soon(self) -> None:
        threading.Thread(target=self.close, daemon=True).start()

    def close(self) -> None:
        store.clear_server(self.folder, os.getpid())
        self.httpd.shutdown()
        self.httpd.server_close()


def serve(folder: Path) -> Server:
    return Server(folder.resolve()).start()


def call(info: dict, path: str, body: object = None, timeout: float = 5.0) -> tuple[int, object]:
    """One request to a server found through server.json. (0, None) when nothing answers."""
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", headers={"X-Board-Token": str(info["token"])},
                                 data=None if body is None else json.dumps(body).encode("utf-8"),
                                 method="GET" if body is None else "POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except ValueError:
            return e.code, None
    except (OSError, ValueError):
        return 0, None


def live(folder: Path) -> dict | None:
    """The running server of this folder, or None."""
    info = store.read_server(folder)
    if info is None:
        return None
    code, pong = call(info, "/ping", timeout=2.0)
    if code == 200 and isinstance(pong, dict) and pong.get("folder") == str(folder):
        return info
    return None


def run(folder: Path) -> None:
    # Why a server could not start is written to a small file by the server itself, and the file is closed at
    # once. Handing the server an open file for its errors kept that file held for the server's whole life on
    # Windows, so his folder could not be moved or cleaned up (seen on Windows 11, 28 Nov 2026).
    error_file = store.our_dir(folder) / "server-error.log"
    try:
        srv = serve(folder)
    except BaseException as e:
        try:
            error_file.write_text(f"{type(e).__name__}: {e}\n", encoding="utf-8")
        except OSError:
            pass
        raise
    try:
        error_file.unlink()
    except OSError:
        pass
    try:
        while srv.thread.is_alive():
            srv.thread.join(0.5)
    except KeyboardInterrupt:
        srv.close()


def start(folder: Path) -> None:
    if not store.is_linkedin_folder(folder):
        raise SystemExit(f"Not a LinkedIn folder (no LINKEDIN.md): {folder}")
    info = live(folder)
    lock = folder / ".linkedin-content" / "start.lock"
    held = False
    if info is None:
        # Two sessions opening at the same moment must not both start a server (review finding F06). The one
        # that finds the lock waits for the other's server. A lock left by a start that died is taken over.
        lock.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(120):
            try:
                os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                held = True
                break
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > 20:
                        lock.unlink()
                        continue
                except OSError:
                    pass
                time.sleep(0.1)
                info = live(folder)
                if info is not None:
                    break
            except OSError:
                break
        info = info or live(folder)
    try:
        info = _start_one(folder, info)
    finally:
        if held:
            try:
                lock.unlink()
            except OSError:
                pass
    # "python" is the program that runs the board. Every command the model is given uses it, by its full path,
    # so it does not matter which of python3, python and py this computer has (issue log I19, I22).
    print(json.dumps({"port": info["port"], "token": info["token"], "pid": info.get("pid"), "python": info.get("python") or sys.executable}))


def _start_one(folder: Path, info: dict | None) -> dict:
    if info is None:
        store.clear_server(folder)
        flags: dict = {}
        if os.name == "nt":
            flags["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            flags["start_new_session"] = True
        error_file = store.our_dir(folder) / "server-error.log"  # written by the server itself if it cannot start
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "run", str(folder)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        for _ in range(100):
            time.sleep(0.1)
            info = live(folder)
            if info is not None:
                break
        else:
            why = ""
            try:
                said = [ln.strip() for ln in error_file.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                why = " " + said[-1][:300] if said else ""
            except OSError:
                pass
            raise SystemExit("The board server did not start." + why)
    return info


def stop(folder: Path) -> None:
    info = live(folder)
    if info is None:
        store.clear_server(folder)
        print(json.dumps({"stopped": False, "why": "no board server was running for this folder"}))
        return
    call(info, "/cli", {"cmd": "stop"})
    for _ in range(30):
        time.sleep(0.1)
        if live(folder) is None:
            break
    else:
        try:
            os.kill(int(info["pid"]), signal.SIGTERM)
        except (OSError, ValueError, KeyError):
            pass
    store.clear_server(folder)
    print(json.dumps({"stopped": True}))


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("start", "run", "stop"):
        print("usage: board_server.py start|run|stop <LinkedIn folder>", file=sys.stderr)
        return 2
    {"run": run, "start": start, "stop": stop}[argv[1]](Path(argv[2]).resolve())
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
