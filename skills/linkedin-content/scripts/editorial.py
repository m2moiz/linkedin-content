"""Private editing steps. Pure functions. No board writes or model calls."""

from __future__ import annotations

import collections
import json
import re
import secrets

BAR = 8
PARTS = {"topic", "hook", "middle", "cta", "copy", "share"}
MUST = ("topic", "hook", "cta")
MAX_REWRITES = 2


def normal(text: str) -> str:
    return " ".join(text.replace("’", "'").split())


def text_field(obj: dict, key: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {key}.")
    return value.strip()


def eligible_sections(text: str) -> str:
    """Strip excluded and unconfirmed sections before checking any evidence."""
    sections = re.split(r"(?m)(?=^## )", text)
    return "\n".join(
        section
        for section in sections
        if not re.match(r"^## (?:Off limits|Unconfirmed|How this grows|Names he allows)\b", section, re.I)
    )


STORY = {"decision", "source", "quote", "promise", "payoff"}
EXTENDED = {"tension", "occasion", "test", "support"}
BASE = {"decision", "consequence", "position", "source", "quote"}


def record_for(text: str, quote: str) -> str:
    """Return one whole record including qualifications. Never match a source tag alone."""
    matches = set()
    for line in eligible_sections(text).splitlines():
        if line.startswith("#") or re.search(
            r"check before public use|not yet published|confirm before", line, re.I
        ):
            continue
        value = line.strip()
        parts = value.strip("|").split("|")
        material = "|".join(parts[:-1]) if value.startswith("|") and len(parts) > 1 else value
        if normal(quote) in normal(material):
            matches.add(value)
    if len(matches) != 1:
        raise ValueError("Choose a passage unique to one confirmed record.")
    return matches.pop()


def source_lines(idea: dict, sources: dict[str, str]) -> list[str]:
    text = sources[idea["source"]]
    records = [record_for(text, idea["quote"])]
    if "support" in idea:
        if idea["source"] != "facts.md":
            raise ValueError("Use confirmed author records for the argument.")
        records.append(record_for(text, idea["support"]))
        if (
            len(set(records)) != 2
            or min(len(normal(idea[k])) for k in ("quote", "support")) < 12
            or max(len(idea[k].split()) for k in ("quote", "support")) < 7
            or len({normal(idea[k]).casefold() for k in ("decision", "position", "tension", "test")}) < 4
        ):
            raise ValueError("Supply two distinct records and a specific reason to choose.")
    return records


def background(records: list[str], text: str) -> list[str]:
    """Recover context split across rows of an incident. Ignore reference IDs and general terms."""

    def tokens(row):
        cells = row.strip("|").split("|")
        material = "|".join(cells[:-1]) if len(cells) > 1 else row
        return {
            word
            for word in re.findall(r"[a-z]{5,}|(?:19|20)\d{2}", material.casefold())
            if word
            not in {
                "about",
                "after",
                "their",
                "first",
                "which",
                "would",
                "where",
                "there",
                "service",
                "services",
                "partner",
                "partners",
                "project",
                "projects",
            }
        }

    rows = [
        line.strip()
        for line in eligible_sections(text).splitlines()
        if line.startswith("|")
        and not re.search(r"check before public use|not yet published|confirm before", line, re.I)
    ]
    counts = collections.Counter(word for row in rows for word in tokens(row))
    scored = []
    for row in rows:
        if row in records:
            continue
        overlap = max((tokens(row) & tokens(source) for source in records), key=len)
        rare = {word for word in overlap if counts[word] <= 6 and word.isalpha()}
        proper = {word.casefold() for word in re.findall(r"\b[A-Z][a-z]{4,}\b", row)}
        same_occasion = any(word.isdigit() for word in overlap) and bool(proper & rare)
        if same_occasion or len(rare) >= 3:
            scored.append((same_occasion, len(rare), row))
    return [row for _, _, row in sorted(scored, reverse=True)[:2]]


def shortlist(angles: list[dict], sources: dict[str, str], *, require_argument=False) -> list[dict]:
    """Screen alternatives independently so one broken citation cannot discard a sound story."""
    if not isinstance(angles, list):
        raise ValueError("Expected story candidates.")
    chosen, seen = [], set()
    for idea in angles:
        if not isinstance(idea, dict) or (
            set(idea) != BASE | EXTENDED and (require_argument or set(idea) != BASE)
            and not (set(idea) == STORY and idea.get("source") == "facts.md")
        ):
            continue
        if not all(isinstance(s, str) and s.strip() for s in idea.values()):
            continue
        key = normal(idea["decision"]).casefold()
        if key in seen or len(normal(idea["quote"])) < 12:
            continue
        try:
            source_lines(idea, sources)
        except (ValueError, KeyError):
            continue
        seen.add(key)
        chosen.append(idea)
    if not chosen:
        raise ValueError("No supported angle. Find a different documented position or story.")
    return chosen


def vary(angles: list[dict], used: list[str]) -> list[dict]:
    """Prefer a new source passage when the author left the choice open."""

    def count(quote):
        quote = normal(quote).casefold()
        return sum(quote in old or old in quote for old in previous)

    previous = [normal(value).casefold() for value in used if value.strip()]

    def repeats(angle):
        return count(angle["quote"]), count(angle["support"]) if angle.get("support") else 0

    return sorted(angles, key=repeats)


def blind(hooks: list[str]) -> dict[str, str]:
    """Only copy is visible to the reader. A short list is valid for a locked opening."""
    if not isinstance(hooks, list) or not 1 <= len(hooks) <= 5:
        raise ValueError("Use up to five openings.")
    if any(not isinstance(s, str) or not s.strip() or len(s.strip()) > 210 for s in hooks):
        raise ValueError("Each opening must fit the first 210 characters.")
    if len(set(normal(s).casefold() for s in hooks)) != len(hooks):
        raise ValueError("The openings repeat.")
    shuffled = [s.strip() for s in hooks]
    secrets.SystemRandom().shuffle(shuffled)
    return dict(zip("ABCDE", shuffled))


def winner(options: dict, ballot: dict) -> str:
    if not isinstance(ballot, dict) or set(ballot) != {"choice", "promise", "reason"}:
        raise ValueError("The reader must name the promise and explain the choice.")
    if text_field(ballot, "choice") not in options:
        raise ValueError("The reader found no sound opening. Change the angle.")
    for key in ("promise", "reason"):
        text_field(ballot, key)
    return options[ballot["choice"]]


def scorecard(report: str, post: str, visual: bool) -> tuple[dict, str]:
    """Compute from criteria, check every high mark against the actual caption."""
    lines = re.findall(r"^scorecard:[ \t]*(.+)$", report, re.M | re.I)
    if len(lines) != 1:
        raise ValueError("The independent review needs a complete scorecard.")
    card = json.loads(lines[0])
    if not isinstance(card, dict) or set(card) != PARTS | ({"visual"} if visual else set()):
        raise ValueError("The criteria must match the selected format.")
    scores = {}
    for key, pair in card.items():
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"Missing score or evidence for {key}.")
        mark, quote = pair
        if type(mark) is not int or not 0 <= mark <= 10 or not isinstance(quote, str):
            raise ValueError(f"Invalid mark for {key}.")
        if mark >= BAR:
            target = post[:210] if key == "hook" else post
            if not quote.strip() or (key != "visual" and normal(quote) not in normal(target)):
                raise ValueError(f"Check the cited wording for {key}.")
        scores[key] = mark
    return scores, quality_problem(scores)


def quality_problem(scores: dict) -> str:
    low = [k for k in MUST if scores[k] < BAR]
    if low:
        return "Below 8 for " + ", ".join(low) + "."
    if sum(scores.values()) < BAR * len(scores):
        return "Average below 8."
    return ""


def review_problem(report: str, post: str, visual: bool) -> str:
    try:
        scores, issue = scorecard(report, post, visual)
        total = re.findall(r"^total:[ \t]*(\d+(?:\.\d+)?)\s*$", report, re.I | re.M)
        if len(total) != 1 or float(total[0]) != round(sum(scores.values()) / len(scores), 1):
            return "The average does not match the independent scorecard."
        return issue
    except (ValueError, KeyError, TypeError):
        return "The independent scorecard is incomplete or its evidence does not match this post."
