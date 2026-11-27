#!/usr/bin/env python3
"""Print the text of a Word file (.docx) as plain Markdown, links included. Standard library only.

Usage: docx_text.py <file.docx>

His Radar digest is a .docx. This reads it without Word and without anything to install: headings become
# lines, list items become - lines, a link becomes [words](address), a table row becomes one line with | marks.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def links(z: zipfile.ZipFile) -> dict[str, str]:
    try:
        root = ET.fromstring(z.read("word/_rels/document.xml.rels"))
    except (KeyError, ET.ParseError):
        return {}
    return {r.get("Id", ""): r.get("Target", "") for r in root.iter(REL + "Relationship") if "hyperlink" in r.get("Type", "")}


def run_text(node: ET.Element) -> str:
    out = []
    for t in node.iter():
        if t.tag == W + "t":
            out.append(t.text or "")
        elif t.tag in (W + "tab",):
            out.append(" ")
        elif t.tag in (W + "br", W + "cr"):
            out.append("\n")
    return "".join(out)


def paragraph(p: ET.Element, rel: dict[str, str]) -> str:
    parts = []
    for child in p:
        if child.tag == W + "hyperlink":
            words, url = run_text(child).strip(), rel.get(child.get(R + "id", ""), "")
            parts.append(f"[{words}]({url})" if words and url else words)
        elif child.tag == W + "r":
            parts.append(run_text(child))
    text = "".join(parts).strip()
    if not text:
        return ""
    style = p.find(f"{W}pPr/{W}pStyle")
    name = (style.get(W + "val", "") if style is not None else "").lower()
    if name.startswith("heading") and name[-1:].isdigit():
        return "#" * min(int(name[-1]), 6) + " " + text
    if name == "title":
        return "# " + text
    if p.find(f"{W}pPr/{W}numPr") is not None or "list" in name:
        return "- " + text
    return text


def text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        rel = links(z)
        body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    lines: list[str] = []
    for block in (body if body is not None else []):
        if block.tag == W + "p":
            if line := paragraph(block, rel):
                lines.append(line)
        elif block.tag == W + "tbl":
            for row in block.iter(W + "tr"):
                cells = [" ".join(filter(None, (paragraph(p, rel) for p in cell.iter(W + "p")))) for cell in row.iter(W + "tc")]
                lines.append("| " + " | ".join(cells) + " |")
    return "\n\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    path = Path(argv[1])
    try:
        sys.stdout.write(text(path))
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        print(f"Could not read {path.name} as a Word file: {e}")
        return 1
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
