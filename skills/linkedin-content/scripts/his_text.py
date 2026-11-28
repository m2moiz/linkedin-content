"""Read one of his text files, whatever Windows program saved it.

Everything this skill writes is UTF-8. A file he edited himself in an older Windows program may be in the
Windows encoding (cp1252) or start with a byte order mark; read as UTF-8 that file stops a script with a
traceback (seen on Windows 11, 28 Nov 2026). Such a file is read as it was meant, and nothing of his is changed.
"""
from __future__ import annotations

from pathlib import Path


def read(path: Path | str) -> str:
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    # Line ends as Python's own text reading gives them: a file written on Windows has "\r\n", and a check that
    # compares a slide with its stamp must see the same text on every system (seen on Windows 11, 28 Nov 2026).
    return text.replace("\r\n", "\n").replace("\r", "\n")
