#!/usr/bin/env python3
"""Claude's way in to the week board. Standard library only.

  board_cli.py put-ideas    <folder> <file.json>     IdeasBatch: {"week":"2026-11-09","days":{"mon":{"theme":"...","ideas":[Idea x3]}}}
  board_cli.py recommend    <folder> --date YYYY-MM-DD    keep a pick or choose a supported recommendation
  board_cli.py set-status   <folder> <day> <status> [--post-dir posts/2026-11-09-slug] [--note "..."] [--week <monday>]
  board_cli.py picture      <folder> <day> --week <monday> --post-dir posts/... --made visual-1 --checks 8    the picture of a finished post
  board_cli.py post         <folder> <day> <what> ["his words"] [--line N]    one post, the way he works on it. "post <folder> fri" prints it, "post <folder> week" the whole week.
                                                      what: show texts stories prepare write pick own move posted notposted remove tell words add cut hooks hook endings ending undo redo versions version picture comment better stop
  board_cli.py doing        <folder> <kind> [--day mon --n 1 --total 3] [--week <monday>]    "doing <folder> idle" clears it
  board_cli.py take-journal <folder> [--week <monday>]   prints and empties journal_queue
  board_cli.py calendar     <folder> [--week this|next]  dates and their storage weeks, including Sunday
  board_cli.py state        <folder> [--week next]       prints the Board JSON

It talks to the running server when .linkedin-content/server.json is live; otherwise it uses the same rules and
the same store directly. A command the rules refuse prints the reason on stdout and exits with code 2.
An idea in put-ideas that carries the id of an idea already on the board replaces it where it is.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import textwrap
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_server as server  # noqa: E402
import board_state as state  # noqa: E402
import live_chat  # noqa: E402
import board_store as store  # noqa: E402


def send(folder: Path, cmd: dict) -> dict:
    """Through the live server when there is one, so the page hears of it; otherwise straight to the files."""
    info = server.live(folder)
    if info is not None:
        code, out = server.call(info, "/cli", cmd, timeout=15.0)
        if code == 200 and isinstance(out, dict):
            return out
        if code == 400 and isinstance(out, dict):
            raise state.Refused(str(out.get("why", "The board refused that.")))
        raise state.Refused("The board server did not answer. Try again.")
    return server.Desk(folder).cli(cmd)


WAITS = {"stories": ("stories",), "tell": ("text", "stories"), "write": ("text", "check"), "pick": ("text", "check"), "own": ("text", "check"), "picture": ("picture",)}  # what a command waits for; the rest waits for the words
PATIENCE = {"stories": 95, "text": 90, "check": 60, "picture": 95}  # under the two minutes a command may take in Claude Code
CHANGES = ("tell", "add", "better", "hook", "ending", "words", "cut", "own")  # after these the mark may be another one, and he hears it when it is lower
SCORE = 12  # seconds a changed text waits for its new mark, so that a fall is told with the change and not with the next command
AWAY = 15  # seconds without the link to Claude before the command stops waiting
SOON = ("Claude is changing the ", "Claude is still changing the ", "Wait until Claude has scored", "The post is still being written")  # refused now, and possible in a few seconds


def post(folder: Path, a: argparse.Namespace) -> str:
    """One command on one post, and the post as it stands after it."""
    if (verb := a.day.lower()) in live_chat.VERBS:  # "undo", with no day named: the post of the command before
        a.day, a.what, a.words = "it", verb, [*([a.what] if a.what != "show" else []), *a.words]
    if server.live(folder) is None:  # the page and the link to Claude need the running board
        with contextlib.redirect_stdout(io.StringIO()):
            server.start(folder)
    if a.what in ("approve", "approved", "publish", "post"):
        info, date = server.live(folder), send(folder, {"cmd": "post", "day": a.day, "do": "show", "glance": True, "poll": True}).get("date", "")
        raise state.Refused("Only he approves a post, with the button on its page, and he posts it on LinkedIn himself. " + (f"He approves this one here: http://127.0.0.1:{info['port']}/?t={info['token']}#{date}" if info and date else ""))
    if a.what in ("rule", "norule"):
        return send(folder, {"cmd": "post", "day": a.day, "do": a.what, "words": " ".join(a.words)})["rule"]
    if a.what == "past":
        return send(folder, {"cmd": "post", "day": "it", "do": "past", "words": " ".join(a.words)})["past"]
    if a.what in ("prepare", "texts", "off") or "," in a.day or " ".join(a.day.lower().split()) in live_chat.WEEKS:
        return several(folder, a)
    ask = {"cmd": "post", "day": a.day, "do": a.what, "words": " ".join(a.words), "line": a.line, "replace": a.replace, "swap": a.swap, "finished": a.finished, "sure": a.sure, "without": a.without}
    end = time.monotonic() + (0 if a.no_wait else 60)
    while True:
        try:
            out = send(folder, ask)
            break
        except state.Refused as e:  # one request right after the other: the second waits for the first
            if not str(e).startswith(SOON) or time.monotonic() > end:
                raise
        now = send(folder, dict(ask, do="show", poll=True))
        if now["away"]:
            raise state.Refused("Claude's link to the board is not open in this session, so what was asked for before this has not come back yet.")
        time.sleep(.7)
    pick = out.get("pick") or ""
    was, wants, stale = {x["id"]: x["text"] for x in out.get("was") or []}, WAITS.get(a.what, ("text",)), out.get("stale", "")
    if a.what == "tell" and out["lines"]:  # there is a post, so stories that come for this day are another matter
        wants = ("text",)
    began, seen = time.monotonic(), time.monotonic()
    left = lambda: [w for w in (*wants, *(("picture",) if out.get("drawing") else ())) if w in out["wait"]]  # what he said may have been a wish for a picture
    while a.what != "show" and not a.no_wait and (now := left()) and time.monotonic() - began < max(PATIENCE[w] for w in now):
        seen = seen if out["away"] else time.monotonic()
        if time.monotonic() - seen > AWAY:
            break
        time.sleep(.5)
        out = send(folder, {"cmd": "post", "day": out["date"], "do": "show", "poll": True, "pick": pick})
        if out.get("other"):
            return "\n".join(out["head"])
    text = [x["text"] for x in out["lines"]]
    if a.what in CHANGES and not a.no_wait and not left() and was and text != list(was.values()):
        began = time.monotonic()
        while "check" in out["wait"] and not out["away"] and time.monotonic() - began < SCORE:
            time.sleep(.5)
            now = send(folder, {"cmd": "post", "day": out["date"], "do": "show", "poll": True, "pick": pick})
            if now.get("other") or [x["text"] for x in now["lines"]] != text:  # something else changes it now, and that is not his answer
                break
            out = now
    if stale:
        out = dict(out, head=[h for h in out["head"] if h != stale], said="")
    what = "stories" if a.what == "pick" and not a.words or a.what == "tell" and "post" not in out else a.what
    return shown(out, was, what, bool(left()), folder)


CLOSED = "Claude's link to the board does not answer at the moment. As soon as it does, this goes on by itself, and the page shows it. Say so in one line."


def _more(secs: float) -> str:
    return f" and needs {live_chat.spoken_wait(secs)} more" if secs else ""


def _look(n: int) -> str:
    return f"{n} {'fact needs' if n == 1 else 'facts need'} his look."


def several(folder: Path, a: argparse.Namespace) -> str:
    """Several days at once: where they stand, three stories for each, or each from nothing to a written post."""
    days = send(folder, {"cmd": "post", "day": a.day, "do": a.what, "words": " ".join(a.words), "line": 0, "without": a.without, "all": a.all})["days"]
    dates, why = [d["date"] for d in days], {d["date"]: d["why"] for d in days}
    began = seen = time.monotonic()
    while a.what not in ("show", "texts", "off") and not a.no_wait and any(d["wait"] for d in days) and time.monotonic() - began < PATIENCE["stories"]:
        seen = seen if any(d["wait"] and d["away"] for d in days) else time.monotonic()
        if time.monotonic() - seen > AWAY:
            break
        time.sleep(1)
        days = [send(folder, {"cmd": "post", "day": d, "do": "show", "glance": True, "poll": True}) for d in dates]
    said = []
    if a.what == "texts":  # he pastes them into another file, so each text stands alone and what is to say about them comes after all of them
        about = []
        for d in days:
            if d["lines"]:
                said += ["", f"--- {d['name']} ---", "", "\n\n".join(x["text"] for x in d["lines"])]
            facts = f" {_look(d['todo'])}" if d.get("todo") else ""
            about.append(d["head"][0] + facts + (f" {d['offer']}He sees it with: post {d['date']} better. `undo` brings this one back." if d.get("offer") else ""))
        return "\n".join([*said, "", "=== End of the texts. For you, not part of them:", *about]).strip()
    for d in days:
        first = " ".join(d["lines"][0]["text"].split()) if d["lines"] else ""
        head = [h for h in d["head"] if a.what != "show" or h != d["said"] or h != d.get("stale")]  # what the chat was told before is not told again
        todo = _look(d["todo"]) if d.get("todo") else ""
        said.append(" ".join(x for x in (*head, f'It opens: "{first}"' if first else "", todo, d.get("old_picture", ""), why[d["date"]]) if x))
        said += ["  " + t for t in d["foot"]] if not d["lines"] else []
    if waiting := [d for d in days if d["wait"]]:
        said.append(CLOSED if any(d["away"] for d in waiting) else
                    f"Claude has not finished all of them yet{_more(max(d.get('secs', 0) for d in waiting))}. It goes on by itself, and the page shows each post as soon as it is there. Say so in one line, or run the same command again to wait for the rest.")
    elif names := [d["name"].split(" ")[0] for d in days if d.get("second")]:
        said.append(f"Claude is still trying to lift {' and '.join(', '.join(names).rsplit(', ', 1))} to his target. A better text goes in by itself as long as he has not read the one that is there. Say so in one line; there is nothing to wait for.")
    info = server.live(folder)
    if info:
        said.append(f"He reads and approves them here: http://127.0.0.1:{info['port']}/?t={info['token']}")
    return "\n".join(said)


def shown(out: dict, was: dict[str, str], what: str, late: bool, folder: Path) -> str:
    fold = lambda text, first, rest: "\n".join(textwrap.fill(p, 150, initial_indent=first if not n else rest, subsequent_indent=rest) for n, p in enumerate(text.split("\n")))
    said = list(out["head"])
    if late:
        said.append(CLOSED if out["away"] else f"Claude has not finished this yet{_more(out.get('secs', 0))}. It goes on by itself, and the page shows it as soon as it is there. Say so in one line; do not write it a second time.")
    if what == "versions" or not out["lines"] and what == "version":
        return "\n".join(said)
    if what in ("hooks", "endings"):
        said += [f"{n}. " + t.replace("\n", " / ") for n, t in enumerate(out.get(what) or [], 1)]
        said.append(f"He names one, then: post {out['date']} {what[:-1]} N. His own words work too. Three others: post {out['date']} {what} more")
        return "\n".join(said)
    if what == "stories" and out["looking"]:
        return "\n".join([f"{out['name']}: {out['looking']}", *said[len(out["head"]):]])
    if what == "stories" and out["stories"]:
        said = [f"{out['name']}: these are the stories for this day.", *([out["lost"]] if out["lost"] else []), *out["stories"]]
        said.append(f"He names one, then: post {out['date']} pick N" + (f" --replace. That needs his yes, for the day has a post: \"{out['post']}\". It is kept under Saved stories." if out.get("post") else ""))
        return "\n".join(said)
    if what in ("tell", "add") and not late and out["said"] and out["lines"] and all(was.get(x["id"]) == x["text"] for x in out["lines"]) and len(was) == len(out["lines"]):
        return "\n".join([*out["head"], "The text is as it was.", *(t for t in out["foot"] if "picture" in t or t.startswith("First comment") and "first comment" in str(out["said"]) or t.startswith(("The image", "The carousel", "The infographic", "It has its")))])
    changed, same = 0, lambda text: " ".join(text.split())
    was = {} if what in ("posted", "notposted", "move", "comment", "picture") else was
    for n, x in enumerate(out["lines"], 1):
        new = bool(was) and same(x["text"]) not in map(same, was.values())  # by the words: a line that only moved has not changed
        changed += new
        said.append(("\n" if n == 1 else "") + fold(x["text"], f"{n}{'*' if new else ' '} ", "   ") + (" (his own words)" if x["his"] else ""))
        said += [fold(note, "     - ", "       ") for note in x["notes"]]
    if was and out["lines"]:
        now = [same(x["text"]) for x in out["lines"]]
        gone = max(0, len([t for t in was.values() if same(t) not in now]) - changed)  # a line written anew is not gone
        said.append("\n" + ("* changed just now." if changed else "The lines stand in another order now." if not gone and now != [same(t) for t in was.values()] else "No line changed.") + (f" {gone} line{'s are' if gone > 1 else ' is'} gone." if gone else ""))
    if out.get("todo") and out["lines"]:
        said.append(("" if was else "\n") + _look(out["todo"]) + " They are marked under their lines.")
    said += ([""] if out["foot"] and out["lines"] else []) + out["foot"]
    info = server.live(folder)
    if info:
        said.append(f"{'The post' if what == 'posted' or ': posted.' in out['head'][0] else 'He reads and approves it here'}: http://127.0.0.1:{info['port']}/?t={info['token']}#{out['date']}")
    return "\n".join(said)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="board_cli.py", description="Claude's commands for the week board.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("put-ideas")
    p.add_argument("folder", type=Path)
    p.add_argument("file", type=Path)
    p.add_argument("--job", type=int, help="Reader refresh job ID, paired with --date.")
    p.add_argument("--date", help="Require three readable stories for this exact ISO date.")
    p = sub.add_parser("recommend", help="Prepare a requested date without disturbing an existing choice.")
    p.add_argument("folder", type=Path)
    p.add_argument("--date", required=True)
    p = sub.add_parser("set-status")
    p.add_argument("folder", type=Path)
    p.add_argument("day")
    p.add_argument("status")
    p.add_argument("--post-dir")
    p.add_argument("--note")
    p.add_argument("--week")
    p = sub.add_parser("picture", help="the picture of a finished post is rendered: put its page together and show it")
    p.add_argument("folder", type=Path)
    p.add_argument("day")
    p.add_argument("--post-dir", required=True)
    p.add_argument("--made", required=True, help="the folder in the post folder that holds slide-01.png")
    p.add_argument("--checks", type=int, required=True, help="how many of the eight checks in references/visuals.md passed")
    p.add_argument("--week")
    p = sub.add_parser("post", help="work on one post the way he does on its page, in one short command")
    p.add_argument("folder", type=Path)
    p.add_argument("day", help="fri, today, tomorrow, next mon or 2026-12-18, with posted also last, with rule always all; with show, stories, prepare, tell and off also thu,fri or week or \"next week\"")
    p.add_argument("what", nargs="?", default="show")
    p.add_argument("words", nargs="*", help="his words, in quotes")
    p.add_argument("--line", type=int, default=0, help="the line as show counts them")
    p.add_argument("--replace", action="store_true", help="he said that the post of this day may go")
    p.add_argument("--swap", action="store_true", help="he said that the two posts may change places")
    p.add_argument("--finished", action="store_true", help="with own: his text is the post, nobody rewrites it")
    p.add_argument("--sure", action="store_true", help="with posted: he said that it is this one, though he never approved it")
    p.add_argument("--without", default="", help="with a week: the days to leave out, like fri or 2026-12-25,sun")
    p.add_argument("--all", action="store_true", help="with a week: his words name a day, and they are for every day all the same")
    p.add_argument("--no-wait", action="store_true")
    p = sub.add_parser("doing")
    p.add_argument("folder", type=Path)
    p.add_argument("kind")
    p.add_argument("--day", default="")
    p.add_argument("--n", type=int, default=0)
    p.add_argument("--total", type=int, default=0)
    p.add_argument("--week")
    p = sub.add_parser("step")
    p.add_argument("folder", type=Path)
    p.add_argument("job", type=int)
    p.add_argument("text", nargs="+")
    p = sub.add_parser("trace", help="what the board did: actions, jobs with their steps and times, errors")
    p.add_argument("folder", type=Path)
    p.add_argument("--last", type=int, default=60)
    p.add_argument("--jobs", action="store_true", help="only the summary line of each finished job")
    p = sub.add_parser("take-journal")
    p.add_argument("folder", type=Path)
    p.add_argument("--week")
    p = sub.add_parser("calendar")
    p.add_argument("folder", type=Path)
    p.add_argument("--week", choices=("this", "next"), default="this")
    p = sub.add_parser("state")
    p.add_argument("folder", type=Path)
    p.add_argument("--week")
    a = ap.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    folder = a.folder.resolve()
    try:
        if not store.is_linkedin_folder(folder):
            raise state.Refused(f"Not a LinkedIn folder (no LINKEDIN.md): {folder}")
        if a.cmd == "post":
            print(post(folder, a))
            return 0
        if a.cmd == "recommend":
            out = send(folder, {"cmd": "recommend", "date": a.date})
        elif a.cmd == "put-ideas":
            try:
                with open(a.file, encoding="utf-8-sig") as f:  # Windows PowerShell puts a byte order mark first
                    batch = json.load(f)
            except OSError:
                raise state.Refused(f"Could not read {a.file}.") from None
            except ValueError as e:
                raise state.Refused(f"{a.file} is not valid JSON: {e}") from None
            out = send(folder, {"cmd": "put_ideas", "batch": batch, "date": a.date, "job": a.job})
        elif a.cmd == "set-status":
            out = send(folder, {"cmd": "set_status", "day": a.day, "status": a.status, "post_dir": a.post_dir,
                                "note": a.note, "week": a.week})
        elif a.cmd == "picture":
            out = send(folder, {"cmd": "picture", "day": a.day, "post_dir": a.post_dir, "made": a.made, "checks": a.checks, "week": a.week})
        elif a.cmd == "doing":
            out = send(folder, {"cmd": "doing", "kind": a.kind, "day": a.day, "n": a.n, "total": a.total, "week": a.week})
        elif a.cmd == "step":
            out = send(folder, {"cmd": "step", "job": a.job, "text": " ".join(a.text)})
        elif a.cmd == "trace":
            for r in store.read_trace(folder, 5000 if a.jobs else a.last):
                if a.jobs and r.get("kind") != "job_end":
                    continue
                rest = " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in r.items() if k not in ("t", "kind") and v not in ("", None, [], {}))
                print(f"{r.get('t', '')[11:19]} {r.get('kind', ''):<12} {rest}")
            return 0
        elif a.cmd == "take-journal":
            out = send(folder, {"cmd": "take_journal", "week": a.week})["journal"]
        else:
            out = send(folder, {"cmd": a.cmd, "week": a.week})
    except state.Refused as e:
        print(f"Refused: {e}")
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
