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
from urllib.parse import parse_qs, quote, urlparse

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


def plugin_version() -> str:
    """The version in the plugin's manifest when it is 2.x, otherwise the one the rules were written for."""
    try:
        with open(Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json", encoding="utf-8") as f:
            v = json.load(f).get("version", "")
        return v if isinstance(v, str) and re.fullmatch(r"2\.\d+\.\d+", v) else state.VERSION
    except (OSError, ValueError, AttributeError):
        return state.VERSION


class Desk:
    """One LinkedIn folder: load, ask the rules, save, tell the page. The only writer while the server runs."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.lock = threading.RLock()
        self.events: list[dict] = []
        self.waiting: list[dict] = []
        self.listeners: list[queue.Queue] = []
        self.version = plugin_version()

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
        return state.recover(board, self.now()), problems, True

    # ----- what the page draws -----
    def state(self, which: object) -> dict:
        with self.lock:
            if which == "active":  # the week Claude last worked on, for a post page that does not know its week
                which = ""
            monday = self.monday(which)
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
                      "sources": store.sources(self.folder), "problems": problems, "read_only": not writable,
                      "waiting": [w for w in self.waiting if w["week"] == monday], "version": self.version,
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

    def _writable(self, monday: str) -> dict:
        board, problems, writable = self.load(monday)
        if not writable:
            raise state.Refused(problems[0] if problems else "This week cannot be changed.")
        return board

    def _event(self, kind: str, monday: str, day: str = "", idea_id: str = "", text: str = "", page: str = "") -> int:
        eid = len(self.events) + 1
        self.events.append({"id": eid, "kind": kind, "day": day, "idea_id": idea_id, "text": text, "week": monday,
                            "page": page})
        if kind != "page_says":
            self.waiting.append({"id": eid, "kind": kind, "day": day, "idea_id": idea_id, "week": monday,
                                 "taken": False})
        store.log(self.folder, "event", kind, day or "-", self.version)
        return eid

    def _done(self, monday: str, test) -> None:
        self.waiting = [w for w in self.waiting if not (w["week"] == monday and test(w))]

    # ----- the page's actions -----
    def act(self, action: object) -> dict:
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
                new = state.apply(board, a, now, shown)
                if kind in state.SETTINGS_ACTIONS:
                    store.write_settings(self.folder, state.apply_settings(settings, a, today))
            except state.Refused as e:
                store.log(self.folder, "refused", str((action or {}).get("type", "?") if isinstance(action, dict) else "?")[:40],
                          "-", self.version)
                raise e
            store.write_board(self.folder, new)
            store.log(self.folder, "action", kind, str(a.get("day") or a.get("to_day") or a.get("idea_id") or "-"), self.version)
            out: dict = {"ok": True}
            if kind in state.EVENT_KINDS:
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

    def events_since(self, since: int) -> list[dict]:
        with self.lock:
            out = [e for e in self.events if e["id"] > since]
            fresh = [w for w in self.waiting if not w["taken"] and any(e["id"] == w["id"] for e in out)]
            for w in fresh:
                w["taken"] = True
            if fresh:
                self.tell()
            return out

    # ----- Claude's commands -----
    def cli(self, cmd: object) -> dict:
        if not isinstance(cmd, dict) or not isinstance(cmd.get("cmd"), str):
            raise state.Refused("The command has no name.")
        name = cmd["cmd"]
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
                store.write_board(self.folder, new)
                store.write_active(self.folder, monday)
                days = set(batch["days"])
                ids = {i.get("id") for d in batch["days"].values() for i in d["ideas"]}
                self._done(monday, lambda w: w["kind"] == "plan_week" or (w["kind"] == "more_ideas" and w["day"] in days)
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
                    self._done(monday, lambda w: w["kind"] == "write_drafts")
                    store.log(self.folder, "cli", "set-status", f"{cmd.get('day')} {cmd.get('status')}", self.version)
                elif name == "doing":
                    kind = cmd.get("kind", "")
                    new = state.set_doing(board, kind, cmd.get("day") or "", cmd.get("n") or 0, cmd.get("total") or 0, now)
                    self._done(monday, (lambda w: True) if kind == "idle" else (lambda w: w["kind"] in ("write_drafts", "plan_week")))
                    store.log(self.folder, "cli", "doing", kind, self.version)
                else:
                    new, lines = state.take_journal(board, now)
                    out["journal"] = lines
                    store.log(self.folder, "cli", "take-journal", str(len(lines)), self.version)
                store.write_board(self.folder, new)
            elif name == "state":
                return self.state(cmd.get("week") or self.monday(""))
            else:
                raise state.Refused(f"The board does not know the command \"{name}\".")
            self.tell()
            return out


# ---------- the door ----------

def make_handler(desk: Desk, token: str, port_box: list[int], stop):
    class H(BaseHTTPRequestHandler):
        server_version = "LinkedInBoard"

        def log_message(self, *a) -> None:
            pass

        def good_hosts(self) -> set[str]:
            return {f"127.0.0.1:{port_box[0]}", f"localhost:{port_box[0]}"}

        def refuse(self, why: str) -> None:
            self.send_text(403, why + " Press \"Open the week board\" in Claude to get a fresh link.")

        def allowed(self, url, by_referer: bool = False) -> str:
            """'' when refused (and answered), 'token' or 'referer' when let in."""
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
            if by_referer:
                ref = urlparse(self.headers.get("Referer", ""))
                if ref.netloc in good and secrets.compare_digest((parse_qs(ref.query).get("t") or [""])[0].encode(), token.encode()):
                    return "referer"
            self.refuse("This link to the board has expired.")
            return ""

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
            url = urlparse(self.path)
            path = url.path
            q = parse_qs(url.query)
            how = self.allowed(url, by_referer=path.startswith(("/page/", "/assets/")))
            if not how:
                return
            try:
                if path == "/":
                    with open(ASSETS / "index.html", encoding="utf-8") as f:
                        html = f.read().replace("{{T}}", quote(token)).replace("{{VERSION}}", desk.version)
                    return self.send_bytes(200, html.encode("utf-8"), ASSET_TYPES[".html"], {"Content-Security-Policy": CSP})
                if path == "/ping":
                    return self.send_json({"pong": True, "folder": str(desk.folder), "version": desk.version})
                if path.startswith("/assets/"):
                    f = store.asset_file(ASSETS, path[len("/assets/"):])
                    if f is None or f.suffix not in ASSET_TYPES:
                        return self.send_text(404, "The board has no such file.")
                    return self.send_bytes(200, f.read_bytes(), ASSET_TYPES[f.suffix])
                if path.startswith("/page/"):
                    return self.page(path[len("/page/"):], how, url)
                if path == "/state":
                    return self.send_json(desk.state((q.get("week") or ["next"])[0]))
                if path == "/summary":
                    return self.send_json(desk.summary())
                if path == "/events":
                    try:
                        since = int((q.get("since") or ["0"])[0])
                    except ValueError:
                        return self.send_json({"ok": False, "why": "since must be a number."}, 400)
                    return self.send_json(desk.events_since(since))
                if path == "/stream":
                    return self.stream((q.get("week") or ["next"])[0])
            except state.Refused as e:
                return self.send_json({"ok": False, "why": str(e)}, 400)
            self.send_text(404, "The board has no such page.")

        def page(self, rel: str, how: str, url) -> None:
            from urllib.parse import unquote
            rel = unquote(rel)
            f = store.page_file(desk.folder, rel)
            if f is None:
                return self.send_text(404, "The board only shows pages from your weeks and posts folders.")
            ctype = store.PAGE_TYPES[f.suffix.lower()]
            if f.suffix.lower() != ".html":
                return self.send_bytes(200, f.read_bytes(), ctype)
            if how == "referer":  # a link from one of his pages: give it the token so its own files load
                self.send_response(302)
                self.send_header("Location", f"{url.path}?t={quote(token)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                html = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return self.send_text(404, f"Could not read {rel}.")
            tag = f'<script src="/assets/bridge-old-pages.js?t={quote(token)}" data-page="{rel.replace(chr(34), "")}"></script>'
            at = html.lower().rfind("</body>")
            html = html[:at] + tag + html[at:] if at >= 0 else html + tag
            self.send_bytes(200, html.encode("utf-8"), ctype)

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
            url = urlparse(self.path)
            if not self.allowed(url):
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 <= n <= BODY_MAX:
                    raise ValueError
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return self.send_json({"ok": False, "why": "The board could not read that request. Reload the page."}, 400)
            try:
                if url.path == "/action":
                    return self.send_json(desk.act(body))
                if url.path == "/say":
                    return self.send_json(desk.say(body))
                if url.path == "/cli":
                    if isinstance(body, dict) and body.get("cmd") == "stop":
                        self.send_json({"ok": True})
                        return stop()
                    return self.send_json(desk.cli(body))
            except state.Refused as e:
                return self.send_json({"ok": False, "why": str(e)}, 400)
            except (TypeError, KeyError, AttributeError):
                return self.send_json({"ok": False, "why": "The board could not read that request. Reload the page."}, 400)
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

    def start(self) -> "Server":
        self.thread.start()
        store.write_server(self.folder, {"port": self.port, "token": self.token, "pid": os.getpid()})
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
    srv = serve(folder)
    try:
        while srv.thread.is_alive():
            srv.thread.join(0.5)
    except KeyboardInterrupt:
        srv.close()


def start(folder: Path) -> None:
    if not store.is_linkedin_folder(folder):
        raise SystemExit(f"Not a LinkedIn folder (no LINKEDIN.md): {folder}")
    info = live(folder)
    if info is None:
        store.clear_server(folder)
        flags: dict = {}
        if os.name == "nt":
            flags["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            flags["start_new_session"] = True
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "run", str(folder)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        for _ in range(100):
            time.sleep(0.1)
            info = live(folder)
            if info is not None:
                break
        else:
            raise SystemExit("The board server did not start.")
    print(json.dumps({"port": info["port"], "token": info["token"], "pid": info.get("pid")}))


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
    sys.exit(main(sys.argv))
