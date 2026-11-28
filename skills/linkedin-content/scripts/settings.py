#!/usr/bin/env python3
"""His LinkedIn folder's settings: which other folders the skill reads, and whether Granola is connected.

Usage:
  settings.py <LinkedIn folder>                       list, as JSON
  settings.py <LinkedIn folder> --add <path> --note "what it holds"
  settings.py <LinkedIn folder> --remove <path>
  settings.py <LinkedIn folder> --granola connected|no|unknown

The settings live in settings.md in the LinkedIn folder, so they travel with his files and survive every
update of the skill or plugin. A path is relative to the LinkedIn folder or absolute. Until settings.md
exists, the two folders that ship with his LinkedIn folder are the reference folders: guidance/ and
guidance/granola/.

JSON: {"file": "settings.md", "exists": bool, "granola": "connected|no|unknown",
       "references": [{"path", "note", "added", "found": bool, "files": int}]}
"""

from __future__ import annotations

import his_text
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

DEFAULTS = [("guidance/", "your course notes: hooks, writing, visuals"), ("guidance/granola/", "your Granola coaching notes, as files")]
GRANOLA = ("connected", "no", "unknown")
LINE = re.compile(r"^- `(?P<path>[^`]+)` · (?P<note>.*?)(?: · added (?P<added>\d{4}-\d{2}-\d{2}))?\s*$")


def read(folder: Path) -> dict:
    f = folder / "settings.md"
    refs: list[dict] = []
    granola = "unknown"
    if f.exists():
        part = ""
        for ln in his_text.read(f).splitlines():
            if ln.startswith("## "):
                part = ln[3:].strip().lower()
                continue
            if part == "reference folders" and (m := LINE.match(ln)):
                refs.append({"path": m["path"], "note": m["note"], "added": m["added"] or ""})
            if part == "granola" and (m := re.match(r"^- Granola: (\w+)", ln)):
                granola = m.group(1) if m.group(1) in GRANOLA else "unknown"
    else:
        refs = [{"path": p, "note": n, "added": ""} for p, n in DEFAULTS]
    for r in refs:
        p = Path(r["path"]).expanduser()
        p = p if p.is_absolute() else folder / p
        r["found"] = p.is_dir()
        r["files"] = len([x for x in p.iterdir() if x.is_file() and x.name != "README.md"]) if r["found"] else 0
    return {"file": "settings.md", "exists": f.exists(), "granola": granola, "references": refs}


def write(folder: Path, refs: list[dict], granola: str) -> None:
    lines = ["# Settings", "",
             "Kept by the LinkedIn skill. Change it by telling Claude (\"add my coaching folder\", \"stop reading X\"), or edit it here.",
             "", "## Reference folders", "",
             "Read before planning and writing, newest file first. A newer note wins over an older one.", ""]
    for r in refs:
        lines.append(f"- `{r['path']}` · {r['note'] or 'no note'}" + (f" · added {r['added']}" if r.get("added") else ""))
    lines += ["", "## Granola", "", f"- Granola: {granola}",
              "  (connected: the Granola connector answers in Cowork; the skill searches your meetings for stories and coaching notes)", ""]
    (folder / "settings.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--add")
    ap.add_argument("--note", default="")
    ap.add_argument("--remove")
    ap.add_argument("--granola", choices=GRANOLA)
    ap.add_argument("--today", help="YYYY-MM-DD; default: the computer's date")
    a = ap.parse_args(argv[1:])
    if not (a.folder / "LINKEDIN.md").exists():
        print(f"settings: {a.folder} has no LINKEDIN.md", file=sys.stderr)
        return 1
    s = read(a.folder)
    if a.add or a.remove or a.granola:
        refs = [{k: r[k] for k in ("path", "note", "added")} for r in s["references"]]
        today = a.today or dt.datetime.now(dt.timezone.utc).astimezone().date().isoformat()
        if a.add:
            p = Path(a.add).expanduser()
            if not (p if p.is_absolute() else a.folder / p).is_dir():
                print(f"settings: no folder at {a.add}", file=sys.stderr)
                return 2
            refs = [r for r in refs if r["path"] != a.add] + [{"path": a.add, "note": a.note, "added": today}]
        if a.remove:
            if a.remove not in [r["path"] for r in refs]:
                print(f"settings: {a.remove} is not a reference folder", file=sys.stderr)
                return 2
            refs = [r for r in refs if r["path"] != a.remove]
        write(a.folder, refs, a.granola or s["granola"])
        s = read(a.folder)
    print(json.dumps(s, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
