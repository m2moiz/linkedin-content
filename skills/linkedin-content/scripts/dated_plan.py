"""Read-only, date-specific Radar context. Never an evidence source."""

import datetime as dt
import re
import zipfile
from xml.etree import ElementTree
from pathlib import Path
from typing import TypedDict

import board_store
import docx_text
import editorial
import his_text


class Plan(TypedDict):
    file: str
    revision: int
    topic: str
    leads: str


def for_date(folder: Path, date: str) -> Plan | None:
    latest = board_store.newest_digest(folder)
    if not latest:
        return None
    issued, path = latest
    day = dt.date.fromisoformat(date)
    try:
        # A weekly digest can include the following Sunday. Never reuse a weekday in another week.
        if not 0 <= (day - dt.date.fromisoformat(issued)).days <= 10:
            return None
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 8_000_000:
            return None
        text = docx_text.text(path) if path.suffix.lower() == ".docx" else his_text.read(path)
        topic, leads = _sections(text, day)
        if not topic or not leads:
            return None
        linked = _linked(folder, leads)
        return Plan(
            file=path.name,
            revision=board_store.digest_revision(path, issued),
            topic=topic[:240],
            leads=(leads[:10000] + ("\nPrior draft\n" + linked if linked else "")),
        )
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ElementTree.ParseError):
        return None


def _sections(text: str, day: dt.date) -> tuple[str, str]:
    weekday = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day.weekday()]
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[day.month - 1]
    stamp = re.compile(
        rf"^{weekday}[a-z]*\s+0?{day.day}\b(?:\s+{month}[a-z]*\b(?:\s+{day.year})?)?(?=\s*[·:|,–—-]|$)", re.I
    )
    active = False
    topic, parts = "", []
    for line in text.splitlines():
        plain = line.strip().replace("*", "")
        heading = re.sub(r"^#{1,6}\s+", "", plain)
        item = re.sub(r"^(?:\||-)\s*", "", heading)
        date = stamp.match(item)
        if date:
            label = item[date.end() :].lstrip(" ·:|,–—-").strip()
            active = not plain.startswith(("|", "- ")) and "ready drafts" not in label.lower()
            if "ready drafts" in label.lower():
                continue
            if active or not topic:
                topic = label.split("|")[0].strip()
        elif plain.startswith("#") or re.match(
            r"^(?:content score ?card|(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s+\d+\b|\x60{3})", item, re.I
        ):
            active = False
        if (date or active) and plain and not plain.startswith("<w:"):
            if not re.search(r"\[(?:ask|confirm|a confirmer|à confirmer)\b", plain, re.I):
                parts.append(plain)
    return topic, "\n".join(parts)


def _linked(folder: Path, leads: str) -> str:
    """Follow only a dated local post named in this day's material."""
    refs = re.findall(r"(?<![\w/.-])posts/(\d{4}-\d{2}-\d{2}-[a-zA-Z0-9_-]+)/post\.txt\b", leads)
    for name in dict.fromkeys(refs):
        path = folder / "posts" / name / "post.txt"
        if path.is_file() and all(not p.is_symlink() for p in (path, path.parent, path.parent.parent)):
            if path.resolve().is_relative_to(folder.resolve()) and path.stat().st_size <= 60000:
                return "\n".join(
                    s
                    for s in his_text.read(path).splitlines()
                    if not re.search(r"\[(?:ask|confirm|a confirmer|à confirmer)\b", s, re.I)
                )[:3500]
    return ""


def subject(plan: Plan | None, facts: str) -> dict | None:
    """Only a dated topic and independently documented scene may reach a writer."""
    if not plan:
        return None
    # A linked draft can help find the event. Never use its wording or its proposed conclusion.
    scene = []
    first = plan["leads"].partition("\nPrior draft\n")[2][:240]
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", first))
    names = set(re.findall(r"\b[A-Z][a-z]{3,}\b", first))
    if names and years:
        for record in editorial.eligible_sections(facts).splitlines():
            if not record.startswith("|"):
                continue
            material = record.rsplit("|", 2)[0]
            if not years & set(re.findall(r"\b\d{4}\b", material)):
                continue
            if not names & set(re.findall(r"\b[A-Z][a-z]{3,}\b", material)):
                continue
            try:
                scene.append(editorial.record_for(facts, material.strip("| ")))
            except ValueError:
                continue
    return dict(file=plan["file"], revision=plan["revision"], topic=plan["topic"], scene=scene[:5])
