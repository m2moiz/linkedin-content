"""Read the author's private corrections. No model, profile writes or inferred approvals."""

import datetime as dt
import json
import re
from pathlib import Path

import his_text
import dated_plan


def read(root, name):
    p = root / name
    if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()):
        return his_text.read(p)
    return ""


def terms(value):
    stop = {
        "the",
        "and",
        "from",
        "his",
        "for",
        "are",
        "with",
        "post",
        "this",
        "you",
        "what",
        "that",
        "your",
    }
    return {word.rstrip("s") for word in re.findall(r"[a-z0-9]{3,}", value.lower()) if word not in stop}


def corrections(folder: Path, topic: str) -> list[Path]:
    subject = terms(topic)
    for family in (
        "bonus bonuses compensation incentive commission pay pricing margin",
        "rfp proposal demand client sales",
        "sunday personal life lesson story",
        "pitch offer resource link",
        "statistic percentage number data",
        "locked exact edit wording cleanup",
    ):
        if subject & terms(family):
            subject.update(terms(family))
    ranked = []
    for path in sorted((folder / "voice/pairs").glob("*.md")):
        text = read(folder, path.relative_to(folder))
        if text:
            title = terms(path.stem + " " + text.partition("\n")[0])
            notes = terms(text.partition("## What changed and why")[2])
            ranked.append((5 * len(subject & title) + len(subject & notes), path))
    return [p for _, p in sorted(ranked, key=lambda row: -row[0])[:2]]


def published(folder):
    """Use only the author's own captions. Exclude reactions, comments and account details."""
    try:
        data = json.loads(read(folder, "published/collection.json") or "{}")
    except ValueError:
        return []
    posts = data.get("posts") if isinstance(data, dict) else None
    if not isinstance(posts, list):
        return []
    return [
        p["caption"].strip()
        for p in posts
        if isinstance(p, dict) and isinstance(p.get("caption"), str) and p["caption"].strip()
    ]


def closest_passages(history, records):
    """Show the premise reader the most relevant published paragraphs, never reactions or comments."""
    subjects = [terms(line.strip().strip("|").split("|")[0]) for line in records]
    matches = []
    for caption in history:
        for paragraph in caption.split("\n\n"):
            words = terms(paragraph)
            overlap = max((len(t & words) for t in subjects), default=0)
            if overlap >= 3:
                matches.append((overlap, paragraph.strip()[:500]))
    return list(dict.fromkeys(text for _, text in sorted(matches, reverse=True)))[:3]


def lesson(text):
    parts = re.split(r"(?m)^## ", text)
    why = next((p.partition("\n")[2].strip() for p in parts if p.startswith("What changed and why")), "")
    return dict(scope=parts[0].splitlines()[0].lstrip("# "), change_and_reason=why)


def brief(folder: Path, date: str, topic: str) -> dict:
    weekday = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[
        dt.date.fromisoformat(date).weekday()
    ]
    theme = next(
        (s for s in read(folder, "pillars.md").splitlines() if s.startswith("| " + weekday + " |")), ""
    )
    plan = dated_plan.subject(dated_plan.for_date(folder, date), read(folder, "facts.md"))
    subject = " ".join((weekday, theme, topic, plan["topic"] if plan else ""))
    examples = []
    for p in corrections(folder, subject):
        relative = p.relative_to(folder).as_posix()
        example = lesson(read(folder, relative))
        if example["change_and_reason"]:
            examples.append(dict(example, source=relative))
    rules = []
    for line in read(folder, "rules.md").splitlines():
        bits = line.split(" · ")
        if len(bits) >= 3 and re.fullmatch(r"- [RP]\d+", bits[0]):
            rules.append(dict(id=bits[0][2:], instruction=bits[2]))
    local = []
    for line in read(folder, "journal.md").splitlines():
        fields = line.split(" · ")
        if (
            len(fields) >= 5
            and fields[1].startswith("post " + date)
            and fields[3] in ("change", "remark", "reject-set")
        ):
            local.append(fields[4])
    history = sorted(published(folder), key=lambda s: -len(terms(subject) & terms(s)))
    return dict(
        date=date,
        weekday=weekday,
        radar=plan,
        theme=theme,
        request=topic,
        purpose=(
            "Personal story. Give the reader the lesson without a pitch or a planning exercise."
            if weekday == "Sunday"
            else "A decision for the reader, consistent with the brief."
        ),
        this_post_only=local,
        confirmed_rules=rules,
        comparable_changes=examples,
        reading_test=reading_test(folder, weekday),
        opening_pattern=voice_pattern(history),
        previous_openings_to_avoid=[s.splitlines()[0][:210] for s in history[:12]],
        voice_samples_only=[dict(start=s[:280], end=s[-180:]) for s in history[:2]],
    )


def voice_pattern(captions):
    """Measure the author's openings without giving the reader any examples to copy."""
    openings = [s[:210] for s in captions if s.strip()]
    if not openings:
        return {}
    first = [re.split(r"[.!?\n]", s)[0] for s in openings]
    return dict(
        sample=len(openings),
        direct_address=sum(bool(re.search(r"\byou(?:r|rs)?\b", s, re.IGNORECASE)) for s in openings),
        first_sentence_under_ten_words=sum(len(s.split()) < 10 for s in first),
        personal_start=sum(bool(re.match(r"^(I\b|My\b)", s)) for s in first),
    )


def reading_test(folder, weekday):
    """Use known lessons when their source notes are present. Keep the notes private."""
    tests = [
        "Use old posts for vocabulary and rhythm. A prior publication earns no quality credit.",
        "Write one idea per sentence. Give the reader a useful line to take into the decision."
        if weekday != "Sunday"
        else "Let a true personal detail carry the ending.",
    ]
    lessons = {
        "superproductif-day10-post-critic": (
            "Can a reader name the subject and the benefit from the first two lines alone? "
            "Name what a percentage measures. When a list is the benefit, say what the list covers. "
            "Use the visual to explain one point. Credit the source once."
        ),
        "donnelly-day7-post-critic": (
            "Try the most revealing sentence from the middle as an opening. "
            "Choose the version that makes the stakes clearest on a phone."
        ),
        "donnelly-day3-formats-prevalidation": (
            "Check the reader problem against the author's prior feedback. Find a fresh reason to care."
        ),
    }
    for key, test in lessons.items():
        if any(
            read(folder, f.relative_to(folder)).strip()
            for f in (folder / "guidance/notes").glob("*" + key + ".txt")
        ):
            tests.append(test)
    return tests
