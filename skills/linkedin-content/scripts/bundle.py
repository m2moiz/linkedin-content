#!/usr/bin/env python3
"""Put everything a writer, a critic or a fact checker reads about him into one file for one post.

Usage: bundle.py <LinkedIn folder> <post folder> [topic or day]

Writes <post folder>/context.md: his rules, voice, pillars, facts, scorecard, gotchas, lessons, brand, his hook
notes, the last lines of his journal, and the skill's method for writing and for critique. Each helper reads this
one file once and does not open those files again. In his first Windows run, 796 of 1,898 tool calls were the
same files being read again by every helper. Standard library only. Nothing of his is changed.
"""
from __future__ import annotations

import his_text
import datetime as dt
import sys
from preferences import corrections, lesson
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
HIS = ["rules.md", "voice.md", "pillars.md", "facts.md", "scorecard.md", "gotchas.md", "lessons.md", "brand.md", "guidance/hooks.md", "guidance/writing.md"]
METHOD = ["references/writing.md", "references/critique.md"]
JOURNAL_LINES = 20
LIMIT = 60_000  # characters of one file; a longer one is cut and says so


def part(title: str, path: Path, tail: int = 0) -> str:
    try:
        text = his_text.read(path)
    except (OSError, UnicodeDecodeError):
        return f"## {title}\n\n(not there)\n"
    if tail:
        text = "\n".join(text.splitlines()[-tail:])
    cut = ""
    if len(text) > LIMIT:
        text, cut = text[:LIMIT], f"\n\n(cut after {LIMIT:,} characters; open {path.name} for the rest)"
    when = dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
    return f"## {title} (as of {when})\n\n{text.rstrip()}{cut}\n"


def build(folder: Path, topic: str = "") -> str:
    out = ["# Everything about him for this post, in one file",
           "Read this once. Do not open the files it holds again: they are all here, as they were when it was written.", ""]
    out.append("## Relevant corrections\nApply the editing lesson only. Never reuse names, numbers, lines or incidents from these examples as evidence.")
    for path in corrections(folder, topic):
        change = lesson(his_text.read(path))
        if change["change_and_reason"]:
            out.append(path.relative_to(folder).as_posix() + "\n" + change["change_and_reason"])
    for name in HIS:
        out.append(part(f"His {name}", folder / name))
    out.append(part(f"His journal.md, last {JOURNAL_LINES} lines", folder / "journal.md", JOURNAL_LINES))
    for name in METHOD:
        out.append(part(f"The method: {name}", SKILL / name))
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__.strip())
        return 2
    folder, post = Path(argv[1]), Path(argv[2])
    if not (folder / "LINKEDIN.md").is_file():
        print(f"Not a LinkedIn folder (no LINKEDIN.md): {folder}")
        return 2
    post.mkdir(parents=True, exist_ok=True)
    text = build(folder, argv[3] if len(argv) == 4 else post.name)
    (post / "context.md").write_text(text, encoding="utf-8")
    print(f"context.md written: {len(text) // 1024} KB")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
