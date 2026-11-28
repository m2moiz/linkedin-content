#!/usr/bin/env python3
"""Which days a plan covers, from today's date, so no weekday is worked out by hand.

Usage: week_days.py [--today YYYY-MM-DD] [--folder <LinkedIn folder>]

Prints JSON:
  today, weekday            the date used and its weekday ("Wed")
  this_week                 the days after today up to Friday, or null when none are left (Friday to Sunday)
  next_week                 Monday to Friday of next week
  next_day                  the next weekday after today: the day a one-off post is for
  ask                       true when there is a choice to offer: this week's days are left and not yet planned
  planned_this_week         true when the folder's weeks/<this monday>.md exists
  planned_next_week         true when next week's file exists: offer "carry on with it", never "plan next week" afresh

Each week is {"monday": "2026-11-09", "file": "weeks/2026-11-09.md", "days": [{"key": "mon", "date": "2026-11-09",
"label": "Mon 9 Nov"}, ...]}. The key names the day's pick page (pick-mon.html).
Monday to Thursday with nothing planned for this week: ask, rest of this week first. Friday to Sunday: next week.
"""

from __future__ import annotations

import his_text
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def day(d: dt.date) -> dict:
    return {"key": KEYS[d.weekday()], "date": d.isoformat(), "label": f"{NAMES[d.weekday()]} {d.day} {d:%b}"}


def week(monday: dt.date, start: dt.date) -> dict | None:
    days = [monday + dt.timedelta(n) for n in range(5)]
    days = [d for d in days if d >= start]
    if not days:
        return None
    return {"monday": monday.isoformat(), "file": f"weeks/{monday.isoformat()}.md", "days": [day(d) for d in days]}


def plan(today: dt.date, folder: Path | None = None) -> dict:
    monday = today - dt.timedelta(today.weekday())
    this_week = week(monday, today + dt.timedelta(1))
    next_week = week(monday + dt.timedelta(7), monday + dt.timedelta(7))
    nxt = today + dt.timedelta(1)
    while nxt.weekday() > 4:
        nxt += dt.timedelta(1)
    planned = bool(folder and this_week and (folder / this_week["file"]).exists())
    next_planned = bool(folder and (folder / next_week["file"]).exists())
    return {"today": today.isoformat(), "weekday": NAMES[today.weekday()], "this_week": this_week,
            "next_week": next_week, "next_day": day(nxt), "ask": bool(this_week) and not planned,
            "planned_this_week": planned, "planned_next_week": next_planned}


STATUSES = ("visuals shown", "texts shown", "text picked", "published", "planned", "ready")
FULL = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}


def status_of(cell: str) -> tuple[str, str]:
    """The status word a cell starts with, and the note after it ("ready (1 question)" is ready, note "1 question")."""
    low = cell.lower()
    for st in STATUSES:
        if low.startswith(st):
            return st, cell[len(st):].strip(" ,;()")
    return cell, ""


def nice(iso: str) -> str:
    """2026-11-09 as he says it: 9 November."""
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%B}"


def short(text: str, n: int = 90) -> str:
    """Cut on a word, with an ellipsis, never mid-word (Cowork test, 4 Nov: "Outcome prici")."""
    text = text.strip()
    if len(text) <= n:
        return text
    cut = text.rfind(" ", 0, n)
    return text[:cut if cut > 0 else n].rstrip(" ,;:") + "…"


def week_rows(path: Path) -> list[dict]:
    """The day rows of a week file: day, label, idea, status."""
    rows, head = [], None
    for ln in his_text.read(path).splitlines():
        if not ln.startswith("|"):
            if head and rows:
                break
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if head is None:
            head = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        r = dict(zip(head, cells))
        if r.get("day"):
            rows.append({"day": r["day"], "label": r.get("label", ""), "theme": r.get("label", ""),
                         "idea": short(re.sub(r"^\(to pick\)\s*", "", r.get("idea", ""))),
                         "status": status_of(r.get("status", ""))[0], "note": status_of(r.get("status", ""))[1]})
    return rows


def board(today: dt.date, folder: Path) -> dict:
    """This week at a glance: the week in progress (this week's file, else next week's), each day's status, the next step."""
    p = plan(today, folder)
    monday = today - dt.timedelta(today.weekday())
    half = bool(p["this_week"]) and not (folder / "weeks" / f"{monday.isoformat()}.md").exists() \
        and (folder / "weeks" / monday.isoformat() / "direction.html").exists()
    files = [folder / "weeks" / f"{d.isoformat()}.md" for d in (monday, monday + dt.timedelta(7))]
    open_weeks = [f for f in files if f.exists() and any(r["status"] not in ("ready", "published") for r in week_rows(f))]
    week = open_weeks[0] if open_weeks else next((f for f in files if f.exists()), None)
    days = week_rows(week) if week else []
    todo = next((d for d in days if d["status"] not in ("ready", "published")), None)
    for d in days:
        d["now"] = d is todo
    later = sorted(f for f in (folder / "weeks").glob("*.md") if f.stem > (week.stem if week else monday.isoformat())) \
        if (folder / "weeks").exists() else []
    actions = [{"label": f"Carry on with the week of {nice(f.stem)}", "phrase": f"carry on with the week of {f.stem}"} for f in later
               if any(r["status"] not in ("ready", "published") for r in week_rows(f))][:1]
    if not p["planned_next_week"] and not later:
        actions.append({"label": "Plan next week", "phrase": "plan next week"})
    actions.append({"label": "Set me up", "phrase": "set me up"})
    if half:  # this week's direction was shown but no day was picked: finish that first
        labels = " and ".join(d["label"] for d in p["this_week"]["days"])
        nxt = {"label": "Finish this week's plan", "phrase": "finish this week's plan",
               "title": f"This week is half planned: {labels} have a direction, no idea picked"}
        days = [{"day": d["label"], "theme": "", "idea": "", "status": "direction set", "note": "", "now": i == 0}
                for i, d in enumerate(p["this_week"]["days"])]
        if week:
            actions.insert(0, {"label": f"Carry on with the week of {nice(week.stem)}", "phrase": f"carry on with the week of {week.stem}"})
        return {"week": f"Week of {nice(monday.isoformat())}", "file": None, "days": days, "next": nxt, "actions": actions[:3]}
    if todo:
        wd = FULL.get(todo["day"].split()[0][:3], todo["day"])
        is_today_week = week.stem == (today - dt.timedelta(today.weekday())).isoformat()
        nxt = {"label": f"Start {wd}" if is_today_week else f"Start {todo['day']}", "phrase": "next post",
               "title": f"Next: {todo['day']}, {todo['label'] or 'the next post'}"}
    elif p["ask"]:
        nxt = {"label": "Plan the rest of this week", "phrase": "plan this week", "title": "Nothing planned for the rest of this week"}
    else:
        nxt = {"label": "Plan next week", "phrase": "plan next week", "title": "This week is done. Next week is not planned yet"}
    title = f"Week of {nice(week.stem)}" if week else "No week planned yet"
    return {"week": title, "file": f"weeks/{week.name}" if week else None, "days": days, "next": nxt, "actions": actions}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Which days a plan covers, from today's date.")
    ap.add_argument("--today", help="YYYY-MM-DD; default: the computer's date")
    ap.add_argument("--folder", type=Path, help="the LinkedIn folder, to see whether this week is planned")
    ap.add_argument("--board", action="store_true", help="this week at a glance, for the This week page (needs --folder)")
    a = ap.parse_args(argv[1:])
    try:
        today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).astimezone().date()
    except ValueError:
        print(f"week_days: not a date: {a.today}", file=sys.stderr)
        return 2
    if a.board:
        if not a.folder:
            print("week_days: --board needs --folder", file=sys.stderr)
            return 2
        print(json.dumps(board(today, a.folder), indent=2, ensure_ascii=False))
        return 0
    print(json.dumps(plan(today, a.folder), indent=2))
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
