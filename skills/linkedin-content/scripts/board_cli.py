#!/usr/bin/env python3
"""Claude's way in to the week board. Standard library only.

  board_cli.py put-ideas    <folder> <file.json>     IdeasBatch: {"week":"2026-11-09","days":{"mon":{"theme":"...","ideas":[Idea x3]}}}
  board_cli.py recommend    <folder> --date YYYY-MM-DD    keep a pick or choose a supported recommendation
  board_cli.py set-status   <folder> <day> <status> [--post-dir posts/2026-11-09-slug] [--note "..."] [--week <monday>]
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
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_server as server  # noqa: E402
import board_state as state  # noqa: E402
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
