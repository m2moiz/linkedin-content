"""Private, source-bound story selection and repair instructions for one date."""

import json
import re

import board_state
import check_post
import editorial
import post_review
import preferences
import revisions


def read(post, name):
    return json.loads(post_review._read(post, post / name))


def scope(post):
    root = post.parent.parent
    return revisions.digest(
        [
            post.name,
            read(post, "brief.json"),
            post_review._read(root, root / "facts.md"),
            read(post, "locks.json") if (post / "locks.json").exists() else [],
        ]
    )


def fresh_angles(angles, sources, recent_pairs):
    """For an open date, screen whole records, including citations in the source column."""
    fresh = []
    for angle in angles:
        lines = editorial.source_lines(angle, sources)
        if frozenset(lines) in recent_pairs:
            continue
        publications = []
        for line in lines:
            fields = line.strip().strip("|").split("|")
            source = fields[-1] if len(fields) > 1 else ""
            publications.append({int(n) for n in re.findall(r"\bpost-(\d+)\b", source, re.I)})
        if len(publications) == 2 and publications[0] & publications[1]:
            continue
        fresh.append(angle)
    if not fresh:
        raise ValueError("These records already appeared together. Find a fresh example for this date.")
    return fresh


def options(post, angles, sources):
    """No strategist ranking or self-assessment goes to the independent reader."""
    stamp = scope(post)
    cards = {}
    history = preferences.published(post.parent.parent)
    for angle in angles:
        key = revisions.digest([stamp, angle])[:12]
        lines = editorial.source_lines(angle, sources)
        cards[key] = dict(
            records=lines,
            published_overlap=preferences.closest_passages(history, lines),
            proposed={k: angle[k] for k in sorted(angle) if k not in ("quote", "support", "source")},
        )
    brief = read(post, "brief.json")
    return dict(
        cards=dict(sorted(cards.items())),
        **{k: brief[k] for k in ("request", "theme", "purpose", "this_post_only")},
    )


def decide(packet, verdict, angles):
    """Allow only an independently supported premise, keeping rank as a tie breaker."""
    cards = packet["cards"]
    if not isinstance(verdict, dict) or set(verdict) != set(cards):
        raise ValueError("Check every candidate against the current records for this date.")
    approved = []
    for angle in angles:
        key = next(k for k, card in cards.items() if card["proposed"]["decision"] == angle["decision"])
        review = verdict[key]
        if not isinstance(review, dict) or set(review) != {"verdict", "reason", "lead"}:
            raise ValueError("Use a separate premise review for each candidate.")
        editorial.text_field(review, "reason")
        if review["verdict"] == "drop":
            continue
        lead = editorial.text_field(review, "lead")
        if (
            review["verdict"] not in ("strong", "usable")
            or len(lead.split()) < 4
            or not any(
                editorial.normal(lead)
                in editorial.normal(record.rsplit("|", 2)[0] if record.startswith("|") else record)
                for record in cards[key]["records"]
            )
        ):
            raise ValueError("Quote a distinctive detail from the supporting record.")
        approved.append((review["verdict"] == "strong", angle, review))
    if not approved:
        raise ValueError("Discard these premises. Find a different documented argument within the request.")
    _, chosen, review = max(approved, key=lambda row: row[0])
    return chosen, review


def verify(post, selected):
    if (post / "premise-required").is_file() and not (post / "commission.json").is_file():
        raise ValueError("Check the premise with pitches and select before writing.")
    if isinstance(selected, dict) and set(selected) == editorial.STORY:
        saved = read(post, "commission.json")
        brief = read(post, "brief.json")
        if brief["date"] != post.name[:10] or brief["request"] != post_review._read(post, post / "request.txt").strip():
            raise ValueError("Check the author’s latest request.")
        if saved.get("drafts") != revisions.digest(read(post, "drafts.json")):
            raise ValueError("Preserve the ranked alternatives.")
    if (post / "commission.json").is_file():
        saved = read(post, "commission.json")
        if saved["angle"] != selected or saved["scope"] != scope(post):
            raise ValueError("The subject or evidence changed. Review the premise again.")


def repair(post, visual=False):
    """Keep defects with the editor. Only a locked factual assertion can require an answer."""
    report = post_review._read(post, post_review._critique(post))
    caption = post_review._read(post, post / "post.txt")
    scores, _ = editorial.scorecard(report, caption, visual)
    claims = read(post, "reviews/fact-check.json")["claims"]
    locks = read(post, "locks.json") if (post / "locks.json").exists() else []
    # Overlapping flags in the caption and comment are one editing job.
    blocked = list(
        dict.fromkeys(
            editorial.text_field(c, "text")
            for c in claims
            if c.get("verdict") not in check_post.OK_VERDICTS or check_post.requires_confirmation(c)
        )
    )
    locked = [s for s in blocked if any(s in line or line in s for line in locks)]
    _, current = revisions.archive(post, visual)
    attempts = set()
    retired = read(post, "commission.json").get("retired", []) if (post / "commission.json").exists() else []
    for path in (post / "reviews/versions").glob("*.json"):
        entry = read(post, path.relative_to(post))
        if revisions.digest(entry) != path.stem:
            raise ValueError("Review archive changed.")
        if entry["scope"] in [current["scope"], *retired] and entry["visual"] == visual:
            files = entry["files"]
            attempts.add((files["post.txt"], files.get("first-comment.txt", "")))
    if not attempts:
        raise ValueError("Check the current text before deciding what to revise.")
    if locked:
        # Keep one pending question per date even when the checker flags the comment too.
        line = next(line for line in locks if locked[0] in line or line in locked[0])
        key = revisions.digest(board_state.words(line))
        marker = post / "reviews" / ("question-" + key + ".txt")
        try:
            with marker.open("x", encoding="utf-8") as file:
                file.write(line)
        except FileExistsError:
            return dict(action="pending", reason="Keep the existing question. Continue with the other dates.")
        return dict(action="confirm", assertion=locked[0], reason="The author locked this claim.")
    if len(attempts) > editorial.MAX_REWRITES:
        return dict(action="hold", reason="Keep the strongest cleared version or leave this date in review.")
    if blocked:
        return dict(
            action="remove",
            passages=blocked,
            instruction="Remove the disputed premise everywhere, including the comment. "
            "Rebuild from the strongest original fact. Never ask for a new opinion.",
        )
    if scores["topic"] < editorial.BAR:
        return dict(action="refocus", instruction="Lead with the most specific decision in the records.")
    if scores["hook"] < editorial.BAR and not any(caption.startswith(s) for s in locks):
        return dict(action="openings", instruction="Start from the payoff. Run a fresh blind reading.")
    weak = min(sorted(scores), key=scores.get)
    return dict(
        action="edit", focus=weak, instruction="Repair the weakest part and check the whole post again."
    )


def opening_problem(opening, brief):
    """Catch observable misses before the editor spends a pass on the body."""
    first = opening.splitlines()[0]
    line = board_state.words(first)
    if (
        not line
        or re.match(r"^[^.!?]*[?]", first)
        or re.match(
            r"^(?:most partners\b|in today s\b|here s the thing\b|after [0-9]+ years i ve noticed\b)", line
        )
    ):
        return "Use a specific statement in the first line. Run the blind reading again."
    if len(line.split()) >= 5 and any(
        line == board_state.words(old) for old in brief.get("previous_openings_to_avoid", [])
    ):
        return "That first line has already appeared. Find a new lead in the body."
    return ""


def replace_span(post, change):
    """Keep the original copy outside the single passage the author named."""
    if not isinstance(change, dict) or set(change) != {"field", "before", "after"}:
        raise ValueError("Provide the original passage and its replacement.")
    field = change["field"]
    if field not in ("post", "comment") or not isinstance(change["after"], str):
        raise ValueError("Select one passage in the caption or comment.")
    original = editorial.text_field(change, "before")
    edit = read(post, "edit.json")
    for key, name in (("post", "post.txt"), ("comment", "first-comment.txt")):
        if post_review._read(post, post / name).strip() != edit[key].strip():
            raise ValueError("Keep the more recent changes. Read this post again.")
    if edit[field].count(original) != 1:
        raise ValueError("Choose a passage that occurs once.")
    updated = edit[field].replace(original, change["after"], 1)
    if field == "post":
        if (post / "anonymous.json").exists():
            opening = editorial.winner(read(post, "anonymous.json"), read(post, "ballot.json"))
            if not updated.strip().startswith(opening):
                raise ValueError("Compare the new opening before changing the first line.")
        if edit["payoff"] not in updated:
            raise ValueError("Recheck the opening promise before changing its answer.")
    edit[field] = updated
    return edit
