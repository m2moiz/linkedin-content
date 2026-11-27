#!/usr/bin/env python3
"""What the skill still needs from the author, read from his LinkedIn folder. Nothing is written.

Usage: onboarding_status.py <LinkedIn folder> [--today YYYY-MM-DD]

Prints JSON: {"ready": bool, "items": [...]}. Each item:
  key        stable name ("headline", "photo", "radar", "unconfirmed", ...)
  group      "needed first" (planning cannot start well without it) or "makes posts better"
  status     "done", "missing" or "ask"
  says       one line in his words about where it stands
  ask        the one question to put to him, or "" when done
  file       where his answer goes
"ready" is true when nothing in "needed first" is missing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

NEEDED, BETTER = "needed first", "makes posts better"


def item(key, group, status, says, ask, file):
    return {"key": key, "group": group, "status": status, "says": says, "ask": ask if status != "done" else "", "file": file}


def section(text: str, title: str) -> str:
    m = re.search(rf"^## {re.escape(title)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return m.group(1) if m else ""


def section_starting(text: str, start: str) -> str:
    """The section whose heading starts with these words (his folder names it after him: "Unconfirmed, ask ...")."""
    m = re.search(rf"^## {re.escape(start)}[^\n]*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return m.group(1) if m else ""


def table_rows(block: str) -> list[str]:
    rows = [ln for ln in block.splitlines() if ln.startswith("|") and not re.match(r"^\|[\s|:-]+\|$", ln)]
    return rows[1:]  # the header


def status(folder: Path, today: dt.date) -> dict:
    items = []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import settings  # the reference folders and Granola, from settings.md
    cfg = settings.read(folder)
    found = [r for r in cfg["references"] if r["found"]]
    items.append(item("folders", NEEDED, "done" if cfg["exists"] else "ask",
                      f"I read {len(found)} reference folders: " + ", ".join(r["path"] for r in found) + "." if cfg["exists"]
                      else "I read your guidance folders. Tell me if other folders hold notes I should read (coaching, client stories, talks).",
                      "Which other folders should I read before I plan and write? Name each one and what it holds, or say none.",
                      "settings.md, Reference folders"))
    items.append(item("granola", BETTER, "done" if cfg["granola"] in ("connected", "no") else "ask",
                      {"connected": "Granola is connected: I search your meetings for stories and coaching notes.",
                       "no": "You chose not to connect Granola."}.get(cfg["granola"],
                      "Granola is not connected yet. With it I can find stories and coaching notes in your meetings."),
                      "Connect Granola? In Claude: Customize, Connectors, Granola, Connect. Then say done, or say no.",
                      "settings.md, Granola"))
    brand = (folder / "brand.md").read_text(encoding="utf-8") if (folder / "brand.md").exists() else ""
    m = re.search(r"^- Headline:[ \t]*(.*)$", brand, re.MULTILINE)
    headline = m.group(1).strip() if m else ""
    items.append(item("headline", NEEDED, "done" if headline else "missing",
                      f"Your headline: {headline}" if headline else "No LinkedIn headline yet; the post previews leave it out.",
                      "What is your LinkedIn headline, exactly as it reads on your profile?", "brand.md, You on LinkedIn"))
    photo = folder / "brand" / "photo.jpg"
    items.append(item("photo", NEEDED, "done" if photo.exists() else "missing",
                      "Your profile photo is in." if photo.exists() else "No profile photo; the previews show your initials.",
                      "Save your LinkedIn profile photo as brand/photo.jpg in this folder, then say done.", "brand/photo.jpg"))
    import board_store  # the same search the board uses: the radar folder and a Radar folder beside the LinkedIn folder
    found = board_store.radar(folder, today.isoformat())
    if found["date"]:
        age = found["age_days"]
        st = "done" if age is not None and age <= 10 else "ask"
        says = f"Newest Radar digest: {found['file']} in {found['where']}" + (f", {age} days old." if age is not None else ".")
    else:
        looked = ", ".join(p.name for p in board_store.radar_places(folder))
        st, says = "missing", f"No Radar digest found (looked in: {looked}); planning needs one."
    items.append(item("radar", NEEDED, st, says,
                      "Run your Radar (or copy its newest digest into the radar folder), then say done.", "radar/"))
    facts = (folder / "facts.md").read_text(encoding="utf-8") if (folder / "facts.md").exists() else ""
    open_rows = table_rows(section_starting(facts, "Unconfirmed"))
    items.append(item("unconfirmed", BETTER, "done" if not open_rows else "ask",
                      f"{len(open_rows)} facts about you wait for your yes or no; until then no post uses them." if open_rows
                      else "Every fact about you is confirmed.",
                      "Shall we go through the facts that wait for your yes or no? About two minutes each, skip any.",
                      "facts.md, Unconfirmed"))
    stories = table_rows(section(facts, "Turning points"))
    items.append(item("stories", BETTER, "done" if len(stories) >= 5 else "ask",
                      f"{len(stories)} stories of yours on file. Drafts without one score about 7 of 10.",
                      "Tell me one moment from your SAP years you would retell to a partner CEO: when, where, what happened, what you did.",
                      "facts.md, Turning points"))
    try:
        people = json.loads((folder / "people.json").read_text(encoding="utf-8")).get("people", [])
    except (OSError, json.JSONDecodeError):
        people = []
    allowed = [p for p in people if p.get("consent")]
    items.append(item("people", BETTER, "done" if allowed else "ask",
                      f"{len(allowed)} people have said yes to being named." if allowed
                      else "No one has said yes to being named, so posts use roles, not names.",
                      "Is there anyone (a partner, a former colleague) who has said you may name them? Who, and when did they say yes?",
                      "people.json"))
    offers = section(facts, "Offers")
    items.append(item("offers", BETTER, "done" if offers.strip() else "ask",
                      "Your offers are on file." if offers.strip()
                      else "No list of what you can offer readers (a sprint, a scorecard, a call), so posts end on a question only.",
                      "What can a reader ask you for today, and is each one available now? (the 2027 Planning Sprint, the 14-criteria scorecard, a call)",
                      "facts.md, Offers"))
    notes = [p for p in (folder / "guidance" / "granola").glob("*") if p.name != "README.md"] if (folder / "guidance" / "granola").exists() else []
    items.append(item("coaching", BETTER, "done" if notes or cfg["granola"] == "connected" else "ask",
                      f"{len(notes)} newer coaching notes in guidance/granola." if notes
                      else "Your newer Granola coaching notes are not in yet; the skill follows your September and October course notes.",
                      "Export your latest coaching notes from Granola into guidance/granola (one file per session, date first), then say done.",
                      "guidance/granola/"))
    ready = not [i for i in items if i["group"] == NEEDED and i["status"] == "missing"]
    return {"ready": ready, "items": items}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="What the skill still needs from the author.")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--today", help="YYYY-MM-DD; default: the computer's date")
    a = ap.parse_args(argv[1:])
    if not (a.folder / "LINKEDIN.md").exists():
        print(f"onboarding: {a.folder} has no LINKEDIN.md", file=sys.stderr)
        return 1
    try:
        today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).astimezone().date()
    except ValueError:
        print(f"onboarding: not a date: {a.today}", file=sys.stderr)
        return 2
    print(json.dumps(status(a.folder, today), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
