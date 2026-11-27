#!/usr/bin/env python3
"""Check that a LinkedIn folder holds everything the linkedin-content skill reads.

Usage: python3 check_folder.py <folder>
Exit 0 and "folder ok: N files" when every required file exists and parses.
Exit 1 with one line per problem: "missing: <path>" or "bad: <path>: <reason>".
Warnings (exit 0) start with "journal:" for journal lines that do not quote the author.
"""

import json
import re
import sys
from pathlib import Path

REQUIRED = [
    "LINKEDIN.md",
    "rules.md",
    "gotchas.md",
    "facts.md",
    "voice.md",
    "voice/pairs",
    "pillars.md",
    "scorecard.md",
    "brand.md",
    "brand/fonts/PlusJakartaSans-ExtraBold.ttf",
    "brand/fonts/Inter-Regular.ttf",
    "brand/fonts/Inter-SemiBold.ttf",
    "gallery/README.md",
    "people.json",
    "skills/critic",
    "skills/carousel",
    "skills/infographic",
    "amplification.md",
    "published/collection.json",
    "radar",
    "inbox",
    "weeks",
    "posts",
    "bench.md",
    "journal.md",
    "guidance/hooks.md",
    "guidance/writing.md",
    "guidance/visuals.md",
    "guidance/notes",
    "guidance/granola",
]

JOURNAL_LINE = re.compile(r'^- \d{4}-\d{2}-\d{2} · .+ · > ".+" · learned: (no|\d{4}-\d{2}-\d{2})\s*$')
RULE_LINE = re.compile(r"^- R\d+ · \d{4}-\d{2}-\d{2} · .+ · source: .+$")


def check(root: Path) -> tuple[list[str], list[str], int]:
    problems: list[str] = []
    warnings: list[str] = []
    for rel in REQUIRED:
        if not (root / rel).exists():
            problems.append(f"missing: {rel}")
    people = root / "people.json"
    if people.exists():
        try:
            data = json.loads(people.read_text(encoding="utf-8"))
            for key in ("people", "pages"):
                if not isinstance(data.get(key), list):
                    problems.append(f"bad: people.json: no '{key}' list")
        except json.JSONDecodeError as exc:
            problems.append(f"bad: people.json: {exc.msg} at line {exc.lineno}")
    rules = root / "rules.md"
    if rules.exists():
        for n, line in enumerate(rules.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("- R") and not RULE_LINE.match(line):
                problems.append(f"bad: rules.md: line {n} is not 'R<nn> · date · rule · source: ...'")
    journal = root / "journal.md"
    if journal.exists():
        for n, line in enumerate(journal.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("- ") and not JOURNAL_LINE.match(line):
                warnings.append(f"journal: line {n} has no quote or date in the required form")
    count = sum(1 for p in root.rglob("*") if p.is_file())
    return problems, warnings, count


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    root = Path(argv[1])
    if not root.is_dir():
        print(f"missing: {root} is not a folder")
        return 1
    problems, warnings, count = check(root)
    for w in warnings:
        print(w)
    if problems:
        for p in problems:
            print(p)
        return 1
    print(f"folder ok: {count} files")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
