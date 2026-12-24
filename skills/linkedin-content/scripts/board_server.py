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
import post_review  # noqa: E402
import board_state as state  # noqa: E402
import his_text  # noqa: E402
import live_chat  # noqa: E402
import live_desk  # noqa: E402
import live_post  # noqa: E402
import live_stories  # noqa: E402
import board_store as store  # noqa: E402
import source_pages as pages  # noqa: E402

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
    """The version in the plugin's manifest when it is valid, otherwise the one the rules were written for."""
    try:
        with open(Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json", encoding="utf-8") as f:
            v = json.load(f).get("version", "")
        return v if isinstance(v, str) and re.fullmatch(r"\d+\.\d+\.\d+", v) else state.VERSION
    except (OSError, ValueError, AttributeError):
        return state.VERSION


ACTIVE = ("queued", "running")
WORK_ON_A_POST = ("write_drafts", "page_says", "fix_post")
# After Stop, how long a late word from the stopped work is turned away. A note from a post page is handled in the
# chat session, whose reviewers can still be reading for a few minutes; the other jobs are ended within a second.
STOP_SECONDS = {"page_says": 300}
QUIET_MINUTES = 10  # a running job with no report for this long counts as stopped
JOB_BLANK = {"id": 0, "kind": "", "day": "", "idea_id": "", "text": "", "week": "", "page": "", "state": "queued", "step": "",
             "queued_at": "", "started_at": "", "beat_at": "", "ended_at": "", "why": "", "taken": False,
             "steps": [], "tools": {}, "tokens": 0, "helpers": {}, "asking": False}


def _seconds(start: str, end: str) -> float | None:
    try:
        return round((dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(start)).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


class Desk(live_desk.LiveDesk, live_stories.StoryDesk, live_chat.ChatDesk):
    """One LinkedIn folder: load, ask the rules, save, tell the page. The only writer while the server runs."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._digest_key = None
        self._digest = ("", "", [])
        self.lock = threading.RLock()
        # Every ask for Claude is a job: queued, running, done, failed or cancelled. Kept on disk, so a server
        # that starts again still knows what was asked. The newest 300 are kept.
        self.events: list[dict] = [dict(JOB_BLANK, **j) for j in store.read_jobs(folder)]
        for e in self.events:  # a job saved before 2.3.2 has no count for its helpers; each job gets its own
            if e["helpers"] is JOB_BLANK["helpers"]:
                e["helpers"] = {}
        for e in self.events:
            if "date" not in e and e["day"] in state.KEYS:
                e["date"] = state.day_date(e["week"], e["day"], self.settings()["week_start"])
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
        self._stories_start()
        self._live_start()
        self._chat_start()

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

    def _radar_text(self) -> tuple[str, str, list[str]]:
        """Reuse the same confirmation flags on saved cards and on new suggestions."""
        source = store.newest_digest(self.folder)
        if not source:
            return "", "", []
        path = source[1]
        if path.is_symlink():
            raise state.Refused("Use the original Radar file.")
        import zipfile
        from xml.etree import ElementTree
        try:
            stat = path.stat()
            key = (path, stat.st_mtime_ns, stat.st_size)
            if self._digest_key != key:
                if path.suffix.lower() == ".docx":
                    from docx_text import text
                    digest = text(path)
                else:
                    digest = his_text.read(path)
                self._digest = digest, path.name, state.private_passages(digest)
                self._digest_key = key
        except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError, UnicodeError) as error:
            raise state.Refused("The latest Radar could not be read. Check the original file.") from error
        return self._digest

    def copy_problem(self, day: dict, require_page: bool = False) -> str:
        """Old post folders sometimes have a finished page with an open question in post.txt."""
        if not day.get("post_dir"):
            return post_review.HOLD if require_page or day.get("status") == "ready" else ""
        try:
            directory = (self.folder / day["post_dir"]).resolve()
            if not directory.is_relative_to(self.folder.resolve()):
                return "The post folder must be in this LinkedIn folder."
            for name in ("post.txt", "first-comment.txt"):
                path = directory / name
                if path.is_file() and (path.is_symlink() or state.unanswered(his_text.read(path))):
                    return "Check the open question in " + name + " before marking it ready."
            marker = self.folder / store.OURS / ("recommend-" + day.get("date", "") + ".txt")
            if marker.is_file() and his_text.read(marker) == (state.pick_of(day) or {}).get("id"):
                if not (directory / "brief.json").is_file():
                    return "Run the preparation and evidence checks on this recommendation."
            ready = store.newest_pages(self.folder, day["post_dir"]).get("ready")
            if ready:
                return post_review.check_page(directory, directory / ready)
            if require_page or day.get("status") == "ready":
                return post_review.HOLD
        except (OSError, RuntimeError):
            return "Check that the post folder is available."
        return ""

    def _approval_file(self, date: str) -> Path:
        # date comes from the current calendar, never from a browser path.
        path = self.folder / store.OURS / ("approved-" + date + ".json")
        if path.parent.is_symlink() or path.is_symlink() or not path.resolve().is_relative_to(self.folder.resolve()):
            raise state.Refused("Check the approval folder in this LinkedIn project.")
        return path

    def _written(self, post_dir: str | None) -> dict:
        """The post and first comment as they stand in a post folder. Empty when there is none to read."""
        try:
            root = self.folder / (post_dir or "")
            posts = self.folder / "posts"
            if not post_dir or root.is_symlink() or posts.is_symlink() or not root.resolve().is_relative_to(posts.resolve()):
                return {"post": "", "comment": ""}
            comment = root / "first-comment.txt"
            return {"post": post_review._read(root, root / "post.txt").strip(),
                    "comment": post_review._read(root, comment).strip() if comment.is_file() else ""}
        except (OSError, RuntimeError, ValueError):
            return {"post": "", "comment": ""}

    def _approval(self, date: str) -> dict:
        """The saved approval of one date, or nothing when there is none that can be read."""
        try:
            path = self._approval_file(date)
            saved = json.loads(his_text.read(path)) if path.is_file() else {}
            return saved if isinstance(saved, dict) else {}
        except (OSError, ValueError, state.Refused):
            return {}

    def _as_is(self, item: dict, idea: dict, post: str, comment: str, page: Path | None) -> str:
        """The mark of these exact words and this page. A new word, comment, format or picture needs a new yes."""
        kept = {k: v for k, v in idea.items() if k in state.IDEA_FIELDS and k not in ("recommended", "private_note")}
        key = ["as it is", item["date"], item.get("post_dir") or "", kept, post, comment,
               hashlib.sha256(page.read_bytes()).hexdigest() if page and not page.is_symlink() else ""]
        return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()

    def _own_copy(self, item: dict, idea: dict) -> dict | None:
        """His own words with no post folder yet: an edited draft, or an idea he wrote out himself."""
        if item["status"] != "picked" or item.get("post_dir") or live_post.is_notes(idea) or not (idea.get("author_edit") or idea.get("own")):
            return None
        post, comment = (idea["hook"] + "\n" + idea.get("story", "")).strip(), idea.get("first_comment", "").strip()
        busy = self._day_busy(item["week"], item["key"])
        view = dict(post=post, comment=comment, approved=False, revision="", busy=busy, edit_key="", checked=False,
                    question=state.unanswered(post, comment), as_is="")
        if not (item["read_only"] or busy or idea.get("private_warning")):
            view["as_is"] = self._as_is(item, idea, post, comment, None)
            view["approved"] = self._approval(item["date"]).get("revision") == view["as_is"]
        return view

    def _review_snapshot(self, item: dict) -> dict | None:
        """Show the actual saved copy. A checked page earns approval; any other version can be approved as it is."""
        idea = state.pick_of(item)
        if idea and (own := self._own_copy(item, idea)):
            return own
        if not idea or not item.get("post_dir") or item["status"] not in ("ready", "draft_ready", "visual_ready", "writing"):
            return None
        try:
            root = self.folder / item["post_dir"]
            if root.is_symlink() or not root.resolve().is_relative_to((self.folder / "posts").resolve()) or (
                self.folder / "posts"
            ).is_symlink():
                return None
            if item["status"] == "writing" and not (root / "post.txt").is_file():
                return None  # a first draft with no words yet: the story he picked is shown instead
            before = post_review.revision(root) if item["status"] == "ready" and not item["copy_problem"] else None

            def text(name):
                return post_review._read(root, root / name).strip()

            caption = text("post.txt")
            comment = text("first-comment.txt") if (root / "first-comment.txt").is_file() else ""
            if not caption:
                return None
            ready = store.newest_pages(self.folder, item["post_dir"]).get("ready")
            # New stories and a week plan keep his pick, so they never hold up a finished post.
            busy = any(job["week"] == item["week"] and job["day"] in ("", item["key"]) and (
                job["kind"] in WORK_ON_A_POST and job["text"] != "visual" or job["kind"] == "change_idea" and job.get("idea_id") == idea["id"])
                for job in self.waiting)
            identity = [item["date"], item["post_dir"], idea, caption, comment]
            edit_key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            found = post_review.findings(root, caption)
            view = dict(post=caption, comment=comment, approved=False, revision="", busy=busy, edit_key=edit_key,
                        checked=found is not None, question=state.unanswered(caption, comment), as_is="", **(found or {}))
            if not (item["read_only"] or busy or idea.get("private_warning")):
                view["as_is"] = self._as_is(item, idea, caption, comment, root / ready if ready else None)
                view["approved"] = self._approval(item["date"]).get("revision") == view["as_is"]
            if (not before or not ready or item["read_only"] or busy or idea.get("private_warning")
                    or idea.get("unfinished") or (idea.get("needs") and not idea.get("answer"))
                    or (root / ready).is_symlink() or self.copy_problem(item, require_page=True)):
                return view
            if post_review.revision(root) != before:
                return view
            # A different pick, day, file, graphic or review makes an old tab stale.
            key = [item["date"], item["post_dir"], idea, ready, before,
                   hashlib.sha256((root / ready).read_bytes()).hexdigest()]
            digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
            view.update(revision=digest, as_is="", approved=self._approval(item["date"]).get("revision") == digest)
            return view
        except (OSError, RuntimeError, TypeError, KeyError, ValueError, AttributeError, state.Refused):
            return dict(post="", comment="", revision="", approved=False, busy=False, as_is="", checked=False)

    def review_action(self, body: object) -> dict:
        """Review decisions are local receipts. They do not enqueue a job or change posting status."""
        if not isinstance(body, dict) or set(body) != {"week", "date", "revision", "action"} or not all(
                isinstance(value, str) for value in body.values()):
            raise state.Refused("Open this post again before approving it.")
        with self.lock:
            day = next((d for d in self.reading(body["week"])["days"] if d["date"] == body["date"]), None)
            current = (day or {}).get("review") or {}
            action = body["action"]
            # The word "approve" covers a checked version. A version still in review has its own word, so an old
            # tab can never turn one into the other.
            revision = current.get("revision") or current.get("as_is")
            if not revision or revision != body["revision"] or (
                    action == "approve" and not current.get("revision") or action == "approve_as_is" and not current.get("as_is")):
                raise state.Refused("This version changed or needs another check. Reopen the post.")
            if action in ("approve", "approve_as_is"):
                store.our_dir(self.folder)
                receipt = dict(revision=revision, saved=self.now())
                if action == "approve_as_is":
                    receipt.update(as_is=True, score=current.get("score"))
                store._write_whole(self._approval_file(day["date"]), json.dumps(receipt))
            elif not current["approved"]:
                raise state.Refused("Approve this version before copying it.")
            elif action == "revoke":
                self._approval_file(day["date"]).unlink(missing_ok=True)
            elif action in ("post", "comment") and current[action]:
                if action == "post":  # a post he copied is on its way out, so the next day does not offer it again
                    store._write_whole(self._approval_file(day["date"]),
                                       json.dumps(dict(self._approval(day["date"]), copied=self.now())))
                return dict(ok=True, text=current[action])
            else:
                raise state.Refused("Choose a review action for this post.")
            self.tell()
            return dict(ok=True)

    def _preparation(self, item: dict) -> str:
        """Report recent direct writing milestones without creating a second job or locking the day."""
        if item.get("post_dir") or state.pick_of(item) or item["read_only"]:
            return ""
        post = self.folder / "posts" / (item["date"] + "-editorial")
        try:
            if (post.parent.is_symlink() or post.is_symlink() or not post.is_dir()
                    or (post / "reviews").is_symlink() or (post / "reviews/board.json").exists()
                    or not (post / "writing.json").is_file() or (post / "writing.json").is_symlink()):
                return ""
            # A typed request has no queue heartbeat. Don't report a stale or abandoned run as live.
            for name, stage in (("post.txt", "Checking the draft"), ("entries.json", "Comparing openings"),
                                ("writing.json", "Writing drafts")):
                marker = post / name
                if not marker.is_symlink() and marker.is_file():
                    return stage if 0 <= time.time() - marker.stat().st_mtime < 20 * 60 else ""
        except OSError:
            pass
        return ""

    def _author(self) -> dict:
        """The name and headline above every preview, from "You on LinkedIn" in his brand.md. Empty when he gave none."""
        try:
            brand = his_text.read(self.folder / "brand.md")
        except OSError:
            return {"name": "", "headline": ""}
        found = {key: re.search(rf"^- {key}:[ \t]*(.*)$", brand, re.M) for key in ("Name", "Headline")}
        return {key.lower(): " ".join(m[1].split())[:200] if m else "" for key, m in found.items()}

    def _item(self, day: dict, week: str, cfg: dict, writable: bool, passages: list[str]) -> dict:
        """One day as the page reads it: its real date, its ideas with their warnings, and what stops a copy."""
        date = state.day_date(week, day["key"], cfg["week_start"])
        uses = cfg["days"].get(day["key"], False)
        item = dict(day, date=date, week=week, enabled=uses and not state.rests(day, date), rests=uses and state.rests(day, date),
                    read_only=not writable, page=store.newest_page(self.folder, day.get("post_dir")), copy_problem=self.copy_problem(day))
        item["ideas"] = [dict(x, private_warning=state.flagged(x, passages), unfinished=state.unanswered(x["hook"], x.get("story"), x.get("first_comment")))
                         for x in day["ideas"]]
        return item

    def _passages(self) -> list[str]:
        try:
            return self._radar_text()[2]
        except (OSError, ValueError, RuntimeError, state.Refused):
            return []

    def _on_board(self, date: str) -> dict | None:
        """The day a date has on its board, or None when nothing was saved for it."""
        cfg = self.settings()
        week = state.monday_for(date, cfg["week_start"])
        board, _, writable = self.load(week)
        key = state.KEYS[dt.date.fromisoformat(date).weekday()]
        day = next((d for d in board["days"] if d["key"] == key), None)
        return self._item(day, week, cfg, writable, self._passages()) if day else None

    def earlier(self) -> dict:
        """Every post written for a date that has passed, newest first, and the days one of them can go to."""
        with self.lock:
            today, posts, rows = self.today(), self.folder / "posts", []
            folders = [] if posts.is_symlink() or not posts.is_dir() else sorted(posts.iterdir(), reverse=True)
            for root in folders:
                date = root.name[:10]
                try:
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or dt.date.fromisoformat(date).isoformat() >= today:
                        continue
                except ValueError:
                    continue
                where = "posts/" + root.name
                words = self._written(where)
                if not words["post"]:
                    continue
                day = self._on_board(date)
                mine = day if day and day.get("post_dir") == where else None
                review = (self._review_snapshot(mine) if mine else None) or {}
                rows.append(dict(words, id=where, date=date, question=state.unanswered(words["post"], words["comment"]),
                                 approved=bool(review.get("approved")), posted=bool(mine and mine["status"] == "posted"),
                                 page=store.newest_page(self.folder, where), **({"week": mine["week"], "key": mine["key"]} if mine else {})))
                if len(rows) == 200:
                    break
            # His own words, approved as they were, have no post folder. They are posts of his all the same.
            for receipt in (self.folder / store.OURS).glob("approved-*.json"):
                date = receipt.stem[len("approved-"):]
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) and date < today:
                    day = self._on_board(date)
                    review = None if not day or day.get("post_dir") else self._review_snapshot(day)
                    if review and review["approved"]:
                        rows.append(dict(id=date, date=date, post=review["post"], comment=review["comment"], question=review["question"],
                                         approved=True, posted=False, page=""))
            rows.sort(key=lambda r: r["date"], reverse=True)
            days = [dict(date=d["date"], week=d["week"], key=d["key"], window=window, picked=state.pick_of(d) is not None)
                    for window in ("this", "next") for d in self.reading(window)["days"]
                    if d["status"] != "posted" and not d["read_only"]]
            return {"today": today, "posts": rows, "days": days}

    def _day_after(self, today: str) -> dict | None:
        """An approved post whose day has just passed and that he never copied. It stays in reach for two days."""
        for back in (1, 2):
            date = (dt.date.fromisoformat(today) - dt.timedelta(back)).isoformat()
            receipt = self._approval(date)
            if not receipt.get("revision") or receipt.get("copied"):
                continue
            day = self._on_board(date)
            if day and day["status"] != "posted" and (self._review_snapshot(day) or {}).get("approved"):
                return {"date": date, "id": day.get("post_dir") or date}
        return None

    def _went(self, board: dict, key: str) -> str:
        """The day to which his post for this day was moved, as long as it stands there."""
        for j in reversed(board.get("journal_queue", [])):
            week, name = board["week"], j["idea_id"]
            if j["what"] == "moved out" and j["day"] == key:
                week = j["text"]
                name = next((x["idea_id"] for x in self.load(week)[0].get("journal_queue", []) if x["what"] == "moved in" and x["at"] == j["at"] and x["text"] == board["week"]), "")
            elif j["what"] != "moved" or not j["text"].startswith(f"{key} to "):
                continue
            there = board if week == board["week"] else self.load(week)[0]
            on = next((d["key"] for d in there["days"] if name and (state.pick_of(d) or {}).get("id") == name), "")
            return state.day_date(week, on, self.settings()["week_start"]) if on else ""
        return ""

    def reading(self, which: str) -> dict:
        """One calendar window, retaining each date's actual storage week, including Sunday."""
        if which not in ("this", "next", "after"):  # the week after next is only a place a post can go to
            raise state.Refused("Choose this week or next week.")
        with self.lock:
            self._drop_dead()
            today, cfg = self.today(), self.settings()
            monday = state.monday_for(today, "mon", which) if which != "after" else (dt.date.fromisoformat(state.monday_for(today, "mon", "next")) + dt.timedelta(7)).isoformat()
            first = dt.date.fromisoformat(monday)
            dates = [(first + dt.timedelta(days=k)).isoformat() for k in range(7)]
            weeks = {date: state.monday_for(date, cfg["week_start"]) for date in dates}
            snapshots = {w: self.load(w) for w in sorted(set(weeks.values()))}
            visible, past, history, problems = [], [], [], []
            near = {on: (d["key"], pick) for edge in (dates[0], dates[-1]) for on, d in self._live_around(edge)[0] if (pick := state.pick_of(d))}  # his posts of the weeks beside this one too: a story he moved there is told there
            try:
                passages = self._radar_text()[2]
            except (OSError, ValueError, RuntimeError, state.Refused):
                passages = []
                problems.append("The latest Radar could not be read. Check the source before using a draft.")
            for w, (board, issues, writable) in snapshots.items():
                problems.extend(issues)
                by_key = {day["key"]: day for day in board["days"]}
                for key in state.KEYS:
                    day = by_key.get(key) or state.new_day(w, key)
                    date = state.day_date(w, key, cfg["week_start"])
                    if date not in dates:
                        continue
                    item = self._item(day, w, cfg, writable, passages)
                    if date >= today and not state.pick_of(day) and (to := self._went(board, key)):
                        item["went"] = to
                    if date >= today:
                        for idea, saved in zip(item["ideas"], day["ideas"]):  # a post he set aside for another pick waits on its story
                            row = next((r for r in reversed(board.get("history", [])) if saved["state"] != "picked" and r.get("post") and r.get("status") in state.AFTER_WRITING and r["day"] == key
                                        and state.same_story(r["idea"], saved)), None)
                            if row and (words := self._live_kept(row)):
                                idea["kept"] = {"post": words["post"], "comment": words["comment"]}
                            if saved["state"] != "picked" and (twin := live_stories.twin(date, saved, [(on, *x) for on, x in sorted(near.items()) if live_stories.apart(on, date) < 15])):
                                idea["twin"] = twin
                            if saved["state"] != "picked" and (when := self._stories_told(saved)):
                                idea["told"] = when
                        card = self.live_card(item)  # first, for it brings along the approval of a post that moved
                        review = self._review_snapshot(item)
                        if review is None and item["status"] == "posted" and (words := self._written(item.get("post_dir")))["post"]:
                            review = dict(words, approved=False, revision="", as_is="", busy=False, checked=False)  # what went out, to read and to copy
                        if review is not None:
                            item["review"] = review
                        if card:
                            item["live"] = card
                        elif review is None and (stage := self._preparation(item)):
                            item["preparation"] = stage
                        visible.append(item)
                    elif state.pick_of(day) or day.get("post_dir"):
                        past.append(dict(item, **self._written(day.get("post_dir"))))
                for row in board.get("history", []) + board.get("not_picked", []):
                    date = state.day_date(w, row["day"], cfg["week_start"])
                    if date in dates:
                        history.append(dict({"post": "", "comment": ""}, **row, week=w, date=date,
                                            page=store.newest_page(self.folder, row.get("post_dir"))))
            jobs, far = [], []
            for job in self.waiting:  # the other week is being prepared while he looks at this one
                if job["kind"] == "more_ideas" and job["day"] in state.KEYS and today <= (date := state.day_date(job["week"], job["day"], cfg["week_start"])) and date not in dates:
                    far.append(dict(self._public(job), date=date))
            for w in snapshots:
                for job in self.waiting + self._failed(w):
                    if job["week"] != w:
                        continue
                    date = state.day_date(w, job["day"], cfg["week_start"]) if job["day"] in state.KEYS else ""
                    if not date or today <= date <= dates[-1] and date >= dates[0]:
                        jobs.append(dict(self._public(job), week=w, date=date))
            return {"today": today, "start": monday, "end": dates[-1], "version": self.version, "latest": self.latest,
                    "days": sorted(visible, key=lambda x: x["date"]), "past": past, "history": history,
                    "radar": store.radar(self.folder, today), "sources": self.sources(), "problems": problems,
                    "jobs": jobs, "other_jobs": far, "selection": store.read_selection(self.folder, monday), "author": self._author(), "agents_only": self.no_calls,
                    "day_after": self._day_after(today) if which == "this" else None}

    def select_dates(self, body: object) -> dict:
        with self.lock:
            if not isinstance(body, dict) or set(body) != {"week", "dates"}:
                raise state.Refused("Select dates on the current board.")
            reading = self.reading(body["week"])
            dates = body["dates"]
            if not isinstance(dates, list) or not 1 <= len(dates) <= 7 or not all(
                    date in [d["date"] for d in reading["days"]] for date in dates):
                raise state.Refused("Choose at least one of the dates shown.")
            store.save_selection(self.folder, reading["start"], dates)
            return {"ok": True}

    def move_pick(self, body: object) -> dict:
        """Validate both dates before writing. Copy first so a crash cannot lose the only pick."""
        if not isinstance(body, dict) or set(body) not in ({"from", "to", "idea_id"}, {"from", "to", "idea_id", "swap_id"}):
            raise state.Refused("Select a pick and an empty destination.")
        with self.lock:
            start = self.settings()["week_start"]
            def slot(date):
                try:
                    value = dt.date.fromisoformat(date)
                except (TypeError, ValueError):
                    raise state.Refused("Choose a date on this board.") from None
                if date < self.today() or value.isoformat() != date:
                    raise state.Refused("Choose an upcoming date.")
                return state.monday_for(date, start), state.KEYS[value.weekday()]
            origin, key = slot(body["from"])
            target, dest = slot(body["to"])
            if self._day_busy(origin, key) or self._day_busy(target, dest):
                raise state.Refused("Wait for the draft to finish before moving it.")
            board = self._writable(origin)
            other = board if target == origin else self._writable(target)
            if "swap_id" in body:
                old, new = state.swap_picks(board, key, other, dest, body["idea_id"], body["swap_id"], self.now())
            else:
                old, new = state.move_between(board, key, other, dest, body["idea_id"], self.now())
            self._save(new)
            if origin != target:
                try:
                    self._save(old)
                except OSError:
                    self._save(other)
                    raise
            self.tell()
            return {"ok": True}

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
        self._live_sync()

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

    def _public(self, e: dict) -> dict:
        out: dict = {k: e[k] for k in ("id", "kind", "day", "idea_id", "taken", "state", "step", "queued_at", "started_at", "beat_at", "why", "asking")}
        if e["id"] in self.story_asks:
            out["secs"] = self._stories_left(e)
        return dict(out, only_check=e["text"] == "check", visual=e["text"] == "visual") if e["kind"] == "fix_post" else out

    def _failed(self, monday: str) -> list[dict]:
        """Jobs of this week that failed and were not asked for again since."""
        out = []
        for e in self.events:
            if e["week"] == monday and e["state"] == "failed" and (e["kind"] not in ("page_says", "fix_post") or e.get("review_dir")):
                same = [x for x in self.events if x["id"] > e["id"] and (x["kind"], x["day"], x["idea_id"], x["week"]) == (e["kind"], e["day"], e["idea_id"], monday)]
                if not same:
                    out.append(e)
        return out

    def _save_jobs(self) -> None:
        self.events = self.events[-300:]
        store.write_jobs(self.folder, self.events)

    def _review_page(self, directory: str) -> str:
        name = store.newest_pages(self.folder, directory).get("ready")
        page = store.page_file(self.folder, directory + "/" + name) if name else None
        if not page:
            return ""
        try:
            data = page.read_bytes()
            if not data.rstrip().lower().endswith(b"</html>"):
                return ""
            return name + ":" + hashlib.sha256(data).hexdigest()
        except OSError:
            return ""

    def _review_target(self, page: str) -> tuple[str, str, str] | None:
        # Keep a comment on a current post with its actual day, including Sunday.
        match = re.fullmatch(r"(posts/(\d{4}-\d{2}-\d{2})[^/]*)/(?:ready|refining)(?:-\d+)?\.html", page)
        if not match or not store.page_file(self.folder, page):
            return None
        try:
            date = dt.date.fromisoformat(match[2])
        except ValueError:
            return None
        week = state.monday_for(date.isoformat(), self.settings()["week_start"])
        board, _, _ = self.load(week)
        key = state.KEYS[date.weekday()]
        if any(d["key"] == key and d.get("post_dir") == match[1] and d["status"] != "posted" for d in board["days"]):
            return week, key, match[1]
        return None

    def _event(self, kind: str, monday: str, day: str = "", idea_id: str = "", text: str = "", page: str = "") -> int:
        now = self.now()
        if kind != "page_says":
            for e in self.events:  # asking again for the same thing replaces an ask that has not started
                if e["state"] == "queued" and (e["kind"], e["day"], e["idea_id"], e["week"]) == (kind, day, idea_id, monday):
                    e["state"], e["ended_at"], e["why"] = "cancelled", now, "asked again"
        review = self._review_target(page) if kind == "page_says" and not text.startswith("I posted ") else None
        if review:
            monday, day, directory = review
        stood = None
        if day in state.KEYS and kind in WORK_ON_A_POST:
            stood = next((d for d in self.load(monday)[0]["days"] if d["key"] == day), None)
            if kind == "fix_post" and stood:
                review = monday, day, (directory := stood["post_dir"])
        eid = max((e["id"] for e in self.events), default=0) + 1
        self.events.append(dict(JOB_BLANK, id=eid, kind=kind, day=day, idea_id=idea_id, text=text, week=monday, page=page, queued_at=now,
                                steps=[], tools={}, helpers={},
                                date=state.day_date(monday, day, self.settings()["week_start"]) if day in state.KEYS else ""))
        if review:
            self.events[-1].update(review_dir=directory, previous_page=self._review_page(directory), awaiting_draft=False)
        if stood:
            self.events[-1]["before"] = dict({k: stood.get(k) for k in ("status", "post_dir", "note")}, **self._written(stood.get("post_dir")))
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

    def _stop(self, e: dict, now: str) -> None:
        """He pressed Stop, or took back an ask that had not started. The day returns to how it stood before."""
        started, before = e["state"] == "running", e.get("before") or {}
        e.update(state="cancelled", ended_at=now, why="stopped by him" if started else "taken back", asking=False)
        if started and e["day"] and e["kind"] in WORK_ON_A_POST:
            board = self._writable(e["week"])
            day = next((d for d in board["days"] if d["key"] == e["day"]), None)
            if day and day["status"] != "posted" and state.pick_of(day):
                if before.get("status"):
                    day.update({k: before.get(k) for k in ("status", "post_dir")}, note=before.get("note") or "")
                elif day["status"] == "writing":
                    day.update(status="draft_ready" if self._written(day.get("post_dir"))["post"] else "picked", note="")
                self._save(board)
            # A half-finished fix may already have changed the words. The ones he had come back. They are written
            # as a new save, so a review of the other words can never stand beside them.
            # A post in the editor keeps its own steps, and what he wrote since the work began is his.
            if before.get("post") and before.get("post_dir") and not (self.folder / before["post_dir"] / "live.json").is_file():
                stands, root = self._written(before["post_dir"]), self.folder / before["post_dir"]
                for part, name in (("post", "post.txt"), ("comment", "first-comment.txt")):
                    if stands["post"] and stands[part] != before.get(part, ""):
                        store._write_whole(root / name, before.get(part, "") + "\n")
        self._trace_end(e)
        self._save_jobs()

    def _just_stopped(self, monday: str, keys: set, kinds: tuple[str, ...]) -> None:
        """Work he stopped may still have a last word on its way. For a moment that word changes nothing."""
        for e in reversed(self.events):
            if e["week"] == monday and e["kind"] in kinds and (e["day"] in keys or not e["day"]):
                if e["state"] == "cancelled" and e["started_at"] and (_seconds(e["ended_at"], self.now()) or 0) < STOP_SECONDS.get(e["kind"], 30):
                    raise state.Refused("He stopped this work on the board. End here and change nothing more.")
                return

    def _end(self, e: dict, how: str, why: str, now: str, over: bool = False) -> None:
        """A runner says a job ended. The board decides whether its work arrived. `over`: nothing of it still runs."""
        # A foreground Claude turn can end as soon as its first reviewer starts.
        # Only set_status with a rebuilt page completes an edit, even across a restart.
        if how == "done" and e.get("review_dir") and not over:
            e.update(state="running", step="Checking your changes", beat_at=now, asking=False)
            return
        if how == "done" and e["kind"] == "fix_post" and not e.get("awaiting_draft"):
            how, why = "failed", why or ("Claude stopped before the picture was ready." if e["text"] == "visual" else "It stopped before the post was checked.")
        if how == "done" and e["kind"] == "plan_week":
            # A plan that ended with some days written is kept as it is; the days without ideas say so themselves.
            board, _, _ = self.load(e["week"])
            if not any(d["ideas"] for d in board["days"]):
                how, why = "failed", why or "It ended without an answer on the board."
        elif how == "done" and e["kind"] in ("more_ideas", "change_idea"):
            how, why = "failed", why or "It ended without an answer on the board."  # an answer would have ended the job already
        if e["kind"] == "fix_post" and how == "failed":
            board, _, writable = self.load(e["week"])
            day = next((d for d in board["days"] if d["key"] == e["day"]), None)
            if writable and day is not None and day["status"] == "writing":
                day.update(status="draft_ready", note="")
                self._save(board)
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
        if not isinstance(body, dict) or not isinstance(body.get("id"), int) or isinstance(body.get("id"), bool) or set(body) - {"id", "state", "step", "why", "tools", "tokens", "helpers", "asking", "over"}:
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
                self._end(e, want, " ".join(str(body.get("why") or "").split())[:200], now, body.get("over") is True)
            self._save_jobs()
            store.log(self.folder, "job", str(e["id"]), e["state"], self.version)
            self.tell()
            return {"ok": True, "state": e["state"]}

    def _drop_dead(self) -> None:
        """Reconcile a late draft page before treating a quiet job as abandoned."""
        now, changed = self.now(), False
        for e in self.waiting:
            quiet = _seconds(e["beat_at"] or e["started_at"], now) if e["state"] == "running" else None
            # The writer can report a hold a few seconds before the renderer finishes.
            # Older jobs did not persist the flag. Only recover them from a newer saved hold.
            if quiet is not None and e.get("review_dir") and e.get("awaiting_draft", True):
                board, _, _ = self.load(e["week"])
                held = any(d["key"] == e["day"] and d["status"] == "draft_ready" and
                           d.get("post_dir") == e["review_dir"] for d in board["days"])
                if held and (e.get("awaiting_draft") or board.get("saved_at", "") >= e["started_at"]):
                    current = self._review_page(e["review_dir"])
                    if current and current != e.get("previous_page"):
                        e.update(state="done", ended_at=now, asking=False)
                        self._trace_end(e)
                        changed = True
                        continue
            if quiet is not None and quiet > QUIET_MINUTES * 60:
                self._end(e, "failed", f"No sign of life for {QUIET_MINUTES} minutes.", now)
                changed = True
        if changed:
            self._save_jobs()

    def _day_busy(self, monday: str, key: str) -> bool:
        return any((e["kind"] == "write_drafts" or e.get("review_dir")) and e["week"] == monday and e["day"] == key for e in self.waiting)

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
                comment = None
                if kind == "revise_story" and "review_key" in a:
                    expected = a.pop("review_key")
                    current = next(
                        (d for window in ("this", "next") for d in self.reading(window)["days"]
                         if d["week"] == monday and (state.pick_of(d) or {}).get("id") == a["idea_id"]),
                        None,
                    )
                    if not expected or (current or {}).get("review", {}).get("edit_key") != expected:
                        raise state.Refused("This post changed. Save your edits separately and reopen the post.")
                    comment = current["review"]["comment"]
                settings = self.settings()
                today, now = self.today(), self.now()
                if kind == "plan_week":
                    a["week"] = monday
                else:
                    a.pop("week", None)
                shown = [d["key"] for d in state.view(board, settings, today, which if which == "this" else monday)["days"]]
                # A day whose post is being written, or is waiting to be, keeps its pick and its ideas until that ends.
                if kind in ("pick", "unpick", "move", "own_idea", "more_ideas", "change_idea",
                            "refresh_stories", "prepare_day", "fix_post", "revise_story", "save_note", "choose_format", "answer"):
                    home = next((d["key"] for d in board["days"] for i in d["ideas"] if i["id"] == a.get("idea_id")), "")
                    for key in {a.get("day"), a.get("to_day"), home} - {None, ""}:
                        if self._day_busy(monday, key):
                            raise state.Refused(f"{state.NAMES.get(key, key)}'s post is being written. Wait until it has finished.")
                target = next((e for e in self.events if e["id"] == a.get("id")), None) if kind in ("retry_job", "cancel_job") else None
                if kind == "retry_job" and (target is None or target["state"] != "failed"):
                    raise state.Refused("There is nothing to try again there. Reload the page.")
                if kind == "cancel_job" and (target is None or target["state"] not in ACTIVE):
                    raise state.Refused("That work has already ended.")
                if kind in ("prepare_day", "refresh_stories") and any(
                        e["week"] == monday and e["day"] == a["day"] and e["kind"] in ("more_ideas", "change_idea")
                        for e in self.waiting):
                    raise state.Refused("Stories are already being updated for this day.")
                if kind in ("prepare_day", "fix_post", "write_drafts"):
                    passages = self._radar_text()[2]
                    for day in board["days"]:
                        if (day["key"] == a.get("day") if kind != "write_drafts" else
                                day["key"] in shown and day["status"] == "picked"):
                            if state.flagged(state.pick_of(day) or {}, passages):
                                raise state.Refused("Radar marks a passage as private. Remove it before preparing this post.")
                new = state.apply(board, a, now, shown)
                if comment is not None:  # his edit of a finished post keeps the first comment he was reading
                    next(i for d in new["days"] for i in d["ideas"] if i["id"] == a["idea_id"])["first_comment"] = comment
                for row in new.get("history", []):  # the finished words stay with the version he left
                    if "status" in row and "key" not in row:
                        row.update(self._written(row["post_dir"]), key=secrets.token_hex(8))
                if kind == "pick":
                    state.bring_back(new, a["day"], lambda row: bool(self._live_kept(row)))
                    self._live_twin(new, a["day"])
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
            if kind == "refresh_stories":
                store.write_active(self.folder, monday)
                out["event_id"] = self._event("more_ideas", monday, a["day"], text=live_stories.ASKED)
                self.events[-1].update(wish=" ".join(str(a.get("text") or "").split())[:500], **({"then": "write"} if a.get("write") == "yes" else {}))
                self._stories_tick()
                self.live_change.notify_all()
            elif kind == "prepare_day":
                store.write_active(self.folder, monday)
                out["event_id"] = self._event("write_drafts", monday, a["day"], a["idea_id"])
            elif kind == "fix_post":
                store.write_active(self.folder, monday)
                day = next(d for d in new["days"] if d["key"] == a["day"])
                words = self._written(day["post_dir"])["post"]
                read = words and post_review.findings(self.folder / day["post_dir"], words)
                page = store.newest_pages(self.folder, day["post_dir"]).get("ready")
                out["event_id"] = self._event("fix_post", monday, a["day"], a["idea_id"], "fix" if read and read["missing"] else "check",
                                              day["post_dir"] + "/" + page if page else "")
            elif kind == "restore":
                row = next(r for r in board["history"] if r.get("key") == a["key"])
                day = next(d for d in new["days"] if d["key"] == row["day"])
                out["idea_id"] = next(i["id"] for i in day["ideas"] if state.same_story(i, row["idea"]))
            elif kind == "save_idea":
                out["idea_id"] = next(d for d in new["days"] if d["key"] == a["day"])["ideas"][-1]["id"]
            elif kind == "write_drafts":  # one job for each day, so the days can be written side by side
                store.write_active(self.folder, monday)
                out["event_ids"] = [self._event(kind, monday, d["key"], state.pick_of(d)["id"]) for d in todo]
                out["event_id"] = out["event_ids"][0]
            elif kind == "retry_job":
                out["event_id"] = self._event(target["kind"], target["week"], target["day"], target["idea_id"], target["text"], target["page"])
                self.events[-1].update({k: target[k] for k in ("wish", "then") if target.get(k)})
            elif kind == "cancel_job":
                self._stop(target, now)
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
            out = [e for e in self.events if e["id"] > since and (again or (e["state"] == "queued" and not e["taken"] and not self._stories_mine(e)))]
            fresh = [] if again else [w for w in self.waiting if not w["taken"] and any(e["id"] == w["id"] for e in out)]  # a listing takes nothing
            for w in fresh:
                w["taken"] = True
            if fresh:
                self._save_jobs()
                self.tell()
            return out

    def stopped(self) -> list[int]:
        with self.lock:
            return [e["id"] for e in self.events[-60:] if e["state"] == "cancelled" and e["taken"]]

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
        if name not in ("state", "calendar", "step") and cmd.get("do") != "show":
            store.trace(self.folder, "cli", cmd=name, day=str(cmd.get("day") or ""), status=str(cmd.get("status") or cmd.get("kind") or cmd.get("do") or ""),
                        ms=round((time.perf_counter() - began) * 1000, 1))
        return out

    def _cli(self, name: str, cmd: dict) -> dict:
        if name == "post":
            with self.lock:  # one command is one step: a click on the page comes before it or after it, never in between
                return self.chat_post(cmd)
        with self.lock:
            now = self.now()
            if name == "attach_review":
                import prepare_board

                date = state.parse_date(cmd.get("date", ""))
                self._just_stopped(state.monday_for(date.isoformat(), self.settings()["week_start"]),
                                   {state.KEYS[date.weekday()]}, WORK_ON_A_POST)

                try:
                    out = prepare_board.attach(self, state.parse_date(cmd.get("date", "")), now)
                except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
                    raise state.Refused(str(exc)) from exc
            elif name == "recommend":
                date = state.parse_date(cmd.get("date", ""))
                start = self.settings()["week_start"]
                monday = state.monday_for(date.isoformat(), start)
                key = state.KEYS[date.weekday()]
                if date.isoformat() < self.today():
                    raise state.Refused("Choose a current or upcoming date.")
                board = self._writable(monday)
                day = next(d for d in board["days"] if d["key"] == key)
                if day["status"] in state.AFTER_WRITING or day["status"] == "writing":
                    raise state.Refused("This post already has work in progress or a finished page.")
                if any(w["week"] == monday and w["day"] in ("", key) for w in self.waiting):
                    raise state.Refused("Wait for the current job to finish.")
                chosen = state.pick_of(day)
                private = self._radar_text()[2]

                def usable(idea: dict) -> bool:
                    return (not state.flagged(idea, private)
                            and not state.unanswered(idea["hook"], idea.get("story"), idea.get("first_comment"))
                            and (not idea.get("needs") or bool(idea.get("answer"))))

                if chosen is None:
                    items = [i for i in day["ideas"] if usable(i) and not i.get("moved_from")]
                    chosen = next((i for i in items if i["recommended"]), items[0] if items else None)
                    if chosen is None:
                        raise state.Refused("Find another supported story for this date.")
                    marker = store.our_dir(self.folder) / ("recommend-" + date.isoformat() + ".txt")
                    store._write_whole(marker, chosen["id"])
                    board = state.apply(board, {"type": "pick", "day": key, "idea_id": chosen["id"]}, now)
                    self._save(board)
                    chosen = state.pick_of(next(d for d in board["days"] if d["key"] == key))
                elif not usable(chosen):
                    raise state.Refused("Resolve the missing fact or private passage in the selected story.")
                out = {"week": monday, "date": date.isoformat(), "day": key, "idea": chosen}
            elif name == "put_ideas":
                batch = cmd.get("batch")
                week = batch.get("week") if isinstance(batch, dict) else None
                if not isinstance(week, str):
                    raise state.Refused("The batch must name its week: {\"week\": \"<monday>\", \"days\": {...}}.")
                monday = state.monday_for(self.today(), "mon", week) if week not in ("this", "next") else ""
                if not monday:
                    raise state.Refused("The batch must name its week by its Monday, like 2026-11-09.")
                # A writer can give a valid date *and* matching storage week for the wrong Sunday.
                # Compare to the immutable request before creating a board or moving any old cards.
                pending = [j for j in self.waiting if j["kind"] == "more_ideas" and j["text"] == "Read before picking"]
                job = cmd.get("job")
                if job is not None:
                    request = next((j for j in pending if type(job) is int and j["id"] == job), None)
                    if not request:
                        raise state.Refused("That refresh is closed. Check the current dates on the board.")
                    if request["week"] != monday or cmd.get("date") != request.get("date"):
                        raise state.Refused(f"Job {job} needs --date {request.get('date')} and week {request['week']}.")
                elif any(j["taken"] or j["state"] == "running" for j in pending):
                    if cmd.get("date") or any(j["day"] in (batch.get("days") or {}) for j in pending):
                        raise state.Refused("Use --job and --date from the original refresh request.")
                elif pending and cmd.get("date") and not any(j.get("date") == cmd["date"] for j in pending):
                    raise state.Refused("The date must match a requested day.")
                refresh = frozenset(w["day"] for w in self.waiting if w["week"] == monday
                                    and w["kind"] == "more_ideas" and w["text"] == "Read before picking")
                if cmd.get("date") is not None:
                    date = state.parse_date(cmd["date"])
                    key = state.KEYS[date.weekday()]
                    expected = state.day_date(monday, key, self.settings()["week_start"])
                    if expected != cmd["date"] or expected < self.today() or list(batch.get("days") or []) != [key]:
                        raise state.Refused("Use the requested date and its storage week from calendar.")
                    refresh = refresh.union({key})
                self._just_stopped(monday, set(batch.get("days") or {}), ("plan_week", "more_ideas", "change_idea"))
                new = state.put_ideas(self._writable(monday), batch, now, refresh)
                if refresh.intersection(batch["days"]):
                    digest, filename, _ = self._radar_text()
                    for key in refresh.intersection(batch["days"]):
                        state.check_stories(batch["days"][key]["ideas"], digest, filename)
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
                    self._just_stopped(monday, {cmd.get("day")}, WORK_ON_A_POST)
                    post_dir = cmd.get("post_dir")
                    new = state.set_status(board, cmd.get("day", ""), cmd.get("status", ""), post_dir, cmd.get("note"), now)
                    if post_dir is not None and not (self.folder / post_dir).is_dir():
                        raise state.Refused(f"There is no folder {post_dir} in the LinkedIn folder.")
                    day = next(d for d in new["days"] if d["key"] == cmd["day"])
                    if cmd.get("status") == "ready":
                        if problem := self.copy_problem(day, require_page=True):
                            raise state.Refused(problem)
                    # A day that has its draft ends that day's job; a day that starts being written is a sign of life.
                    key, status = cmd.get("day", ""), cmd.get("status", "")
                    if status == "draft_ready" and day.get("post_dir"):
                        post_review.ensure_held_preview(self.folder, day)
                    if status in ("ready", "draft_ready", "posted") and day.get("post_dir"):
                        directory = day["post_dir"]
                        pending = [w for w in self.waiting if w.get("review_dir") == directory and w["week"] == monday]
                        if pending:
                            current = self._review_page(directory)
                            if status == "ready" and any(w["previous_page"] == current for w in pending):
                                raise state.Refused("Build the edited post page before marking it ready.")
                            self._done(monday, lambda w: w in pending and
                                       (status == "posted" or bool(current and current != w["previous_page"])))
                            if status == "draft_ready":
                                for w in pending:
                                    if w["state"] in ACTIVE:
                                        w["awaiting_draft"] = True
                                self._save_jobs()
                    if status in state.AFTER_WRITING:
                        self._done(monday, lambda w: w["kind"] == "write_drafts" and w["day"] in (key, ""))
                    for w in self.waiting:
                        if (w["kind"] == "write_drafts" or w.get("review_dir")) and w["week"] == monday and w["day"] == key:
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
            elif name == "picture":  # the picture of a finished post is made: its page is put together and the day has it
                import post_picture

                monday, post_dir = self.monday(cmd.get("week") or ""), str(cmd.get("post_dir") or "").strip("/")
                self._just_stopped(monday, {cmd.get("day")}, WORK_ON_A_POST)
                self._writable(monday)
                page = post_picture.finish(self.folder, post_dir, str(cmd.get("made") or ""), cmd.get("checks") or 0, self._author(),
                                           date=state.day_date(monday, cmd["day"], self.settings()["week_start"]) if cmd.get("day") in state.KEYS else "")
                board = self._writable(monday)  # the day shows this kind of picture from now on, whoever asked for it
                chosen = state.pick_of(next(d for d in board["days"] if d["key"] == cmd.get("day")))
                many = (self.folder / post_dir / str(cmd.get("made")) / "carousel.pdf").is_file()
                if chosen and chosen.get("format") not in (("carousel",) if many else ("post", "infographic")):
                    chosen.update(format="carousel" if many else "post", format_edit="yes")
                    self._save(board)
                return dict(self.cli({"cmd": "set_status", "day": cmd.get("day"), "status": "draft_ready", "post_dir": post_dir, "week": monday}), page=f"{post_dir}/{page}")
            elif name == "step":  # a job says which step it is at: board_cli.py step <folder> <job> <words>
                self.job({"id": cmd.get("job"), "step": str(cmd.get("text") or "")})
                return {"ok": True}
            elif name == "calendar":
                return self.reading(cmd.get("week") or "this")
            elif name == "state":
                return self.state(cmd.get("week") or self.monday(""))
            else:
                raise state.Refused(f"The board does not know the command \"{name}\".")
            self.tell()
            return out


# ---------- the door ----------

def seconds(q: dict, name: str) -> float:
    try:
        n = float((q.get(name) or ["0"])[0])
    except ValueError:
        return 0.0
    return n if n == n else 0.0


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
                               page=path in ("/", "/stream", "/newest", "/copy-status") or path.startswith(("/page/", "/assets/")))
            if not how:
                return
            try:
                if path == "/":
                    # A post page's link back to the board carries only the page token. The board is given to a
                    # person following that link, never to a script of the page that asks for it.
                    if how == "page" and not self.came_by_link():
                        return self.refuse("The board opens only as a page of its own.")
                    template = "index.html" if q.get("tools") == ["1"] else "reading.html"
                    with open(ASSETS / template, encoding="utf-8") as f:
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
                if path == "/copy-status":
                    rel = (q.get("page") or [""])[0]
                    target = store.page_file(desk.folder, rel)
                    if target is None or not rel.startswith("posts/") or not re.fullmatch(r"ready(?:-\d+)?\.html", target.name):
                        return self.send_json({"current": False})
                    directory = rel.rsplit("/", 1)[0]
                    with desk.lock:
                        active = any(j["page"].startswith(directory + "/") for j in desk.waiting if j["kind"] == "page_says")
                        current = (not active and target.name == store.newest_pages(desk.folder, directory).get("ready")
                                   and not post_review.check_page(target.parent, target)
                                   and hashlib.sha256(target.read_bytes()).hexdigest() == (q.get("version") or [""])[0])
                    return self.send_json({"current": current})
                if path == "/newest":  # the newest page of each stage of one post, for the links between them
                    return self.send_json(store.newest_pages(desk.folder, (q.get("dir") or [""])[0]))
                if path == "/reading":
                    desk.live_tick()
                    return self.send_json(desk.reading((q.get("week") or ["this"])[0]))
                if path == "/asks":  # single questions to Claude, for the bridge that carries them
                    return self.send_json(desk.asks(seconds(q, "wait"), {int(n) for n in (q.get("running") or [""])[0].split(",") if n.isdigit()}))
                if path == "/live":
                    return self.send_json(desk.live_view((q.get("date") or [""])[0], (q.get("seen") or [""])[0], seconds(q, "wait"), read=True))
                if path == "/live-doc":
                    return self.send_json(desk.live_doc((q.get("date") or [""])[0], (q.get("doc") or [""])[0]))
                if path == "/earlier":
                    return self.send_json(desk.earlier())
                if path == "/stopped":  # asks he took back or stopped, for the bridge that runs them
                    return self.send_json(desk.stopped())
                if path == "/digest":
                    found = store.newest_digest(desk.folder)
                    if not found or found[1].is_symlink():
                        return self.send_text(404, "The digest is unavailable.")
                    source = found[1]
                    if "file" in q and (q["file"] != [source.name] or
                            q.get("revision") != [str(store.digest_revision(source, found[0]))]):
                        return self.send_text(409, "Radar has changed. Check the original file named on the story.")
                    try:
                        with desk.lock:
                            contents = desk._radar_text()[0]
                    except state.Refused:
                        return self.send_text(422, "Could not read the latest Radar. Check the file in its folder.")
                    return self.send_bytes(200, pages.radar_page(contents, source.name, quote(token)).encode("utf-8"), ASSET_TYPES[".html"], {"Content-Security-Policy": CSP, **ALONE})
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
            version = hashlib.sha256(f.read_bytes()).hexdigest()
            tag = f'<script data-version="{version}" src="/assets/bridge-old-pages.js?t={ptoken}" data-page="{rel.replace(chr(34), "")}"></script>'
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
                if url.path == "/review":
                    return self.send_json(desk.review_action(body))
                if url.path == "/select-dates":
                    return self.send_json(desk.select_dates(body))
                if url.path == "/move-pick":
                    return self.send_json(desk.move_pick(body))
                if url.path == "/action":
                    return self.send_json(desk.act(body))
                if url.path == "/live":
                    return self.send_json(desk.live_act(body))
                if url.path == "/ask":
                    return self.send_json(desk.answered(body))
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
