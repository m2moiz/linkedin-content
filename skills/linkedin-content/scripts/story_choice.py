"""Fresh text requests only. A vote binds all three drafts to the exact source records and request."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

import board_state
import editorial
import post_review
import preferences
import revisions
import story_review


class Entry(TypedDict):
    decision: str
    quote: str
    body: str
    first_comment: str
    hooks: list[str]


class Vote(TypedDict):
    id: str
    choice: str
    promise: str
    payoff: str
    reason: str


def writing_material(folder: Path, brief: dict) -> dict:
    """The writer gets no raw Radar, archived draft, account data or session notes."""
    facts = editorial.eligible_sections(preferences.read(folder, "facts.md"))
    plan = brief.get("radar") or {}
    return dict(
        date=brief["date"],
        request=brief["request"],
        purpose=brief["purpose"],
        day=brief["weekday"],
        topic=plan.get("topic") or brief["theme"],
        planned_scene=plan.get("scene", []),
        confirmed_records=facts,
        current_feedback=brief["this_post_only"],
        rules=brief["confirmed_rules"],
        style_only=dict(
            corrections=brief["comparable_changes"],
            reading_test=brief["reading_test"],
            voice=preferences.read(folder, "voice.md"),
            writing=preferences.read(folder, "guidance/writing.md"),
            hooks=preferences.read(folder, "guidance/hooks.md"),
            avoid=brief["previous_openings_to_avoid"],
        ),
        scorecard=preferences.read(folder, "scorecard.md"),
    )


def packet(post: Path) -> dict:
    entries = story_review.read(post, "entries.json")
    brief = story_review.read(post, "brief.json")
    stamp = story_review.scope(post)
    root = post.parent.parent
    facts = post_review._read(root, root / "facts.md")
    if not isinstance(entries, list) or len(entries) != 3:
        raise ValueError("Supply three complete alternatives.")
    history = preferences.published(root)
    cards = {}
    seen = {key: set() for key in ("body", "decision")}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != set(Entry.__annotations__):
            raise ValueError("Check the draft fields.")
        for key in ("decision", "quote", "body"):
            editorial.text_field(entry, key)
        if not isinstance(entry["first_comment"], str) or len(entry["quote"].strip()) < 12:
            raise ValueError("Each draft needs its own confirmed fact and a comment string.")
        for key, values in seen.items():
            value = board_state.words(entry[key])
            if not value or value in values:
                raise ValueError("Choose different decisions and different bodies.")
            values.add(value)
        record = editorial.record_for(facts, entry["quote"])
        hooks = entry["hooks"]
        if not isinstance(hooks, list) or len(hooks) != 5:
            raise ValueError("Give each complete story five openings.")
        editorial.blind(hooks)
        if board_state.unanswered(entry["body"], entry["first_comment"], *hooks):
            raise ValueError("Remove private questions before comparison.")
        ticket = revisions.digest([stamp, entry])[:12]
        # Labels remain stable on readback. The writer's order carries no preference.
        order = sorted(hooks, key=lambda h: revisions.digest([ticket, h]))
        cards[ticket] = dict(
            decision=entry["decision"],
            body=entry["body"].strip(),
            first_comment=entry["first_comment"].strip(),
            records=[record],
            related_records=editorial.background([record], facts),
            published_overlap=preferences.closest_passages(history, [record]),
            quote=entry["quote"],
            openings=dict(zip("ABCDE", (h.strip() for h in order))),
        )
    return dict(
        cards=dict(sorted(cards.items())),
        request=brief["request"],
        date=brief["date"],
        this_post_only=brief["this_post_only"],
        purpose=brief["purpose"],
        theme=(brief.get("radar") or {}).get("topic") or brief["theme"],
        prior_openings=brief["previous_openings_to_avoid"],
        reading_test=brief["reading_test"],
    )


def _rank(post: Path, cards: dict) -> list[Vote]:
    votes = story_review.read(post, "ranking.json")
    if not isinstance(votes, list) or len(votes) != len(cards):
        raise ValueError("Check every story before recommending one.")
    seen = set()
    brief = story_review.read(post, "brief.json")
    for vote in votes:
        if not isinstance(vote, dict) or set(vote) != set(Vote.__annotations__):
            raise ValueError("Use the complete reader verdict.")
        for field in vote:
            editorial.text_field(vote, field)
        ticket = vote["id"]
        if ticket in seen or ticket not in cards:
            raise ValueError("Compare the current stories once each.")
        seen.add(ticket)
        card = cards[ticket]
        hook = editorial.winner(card["openings"], {k: vote[k] for k in ("choice", "promise", "reason")})
        if problem := story_review.opening_problem(hook, brief):
            raise ValueError(problem)
        if vote["payoff"] not in card["body"]:
            raise ValueError("The cited payoff must occur in this story.")
    if len({board_state.words(cards[v["id"]]["openings"][v["choice"]]) for v in votes}) != 3:
        raise ValueError("The selected openings must differ.")
    return votes


def choose(post: Path, switch: bool) -> dict:
    """Return all writes only after the anonymous ranking and existing work have been checked."""
    cards = packet(post)["cards"]
    votes = _rank(post, cards)
    current = 0
    used: list[str] = []
    if switch:
        old = story_review.read(post, "commission.json")
        story_review.verify(post, story_review.read(post, "selected-angle.json"))
        if old.get("ranking") != revisions.digest(votes):
            raise ValueError("Keep the original vote.")
        used = old["retired"]
        current = len(used) + 1
        if current >= len(votes):
            raise ValueError("All three stories have been tried.")
        # An edit since the last critique may belong to the author.
        _, last = revisions.archive(post, False)
        files = last["files"]
        if not isinstance(files, dict) or not isinstance(last["scope"], str):
            raise ValueError("Check the archived version.")
        expected = story_review.read(post, "edit.json")
        if (files["post.txt"].strip(), files.get("first-comment.txt", "").strip()) != (
            expected["post"].strip(),
            expected["comment"].strip(),
        ):
            raise ValueError("Preserve the latest edit.")
        used = [*used, last["scope"]]
    elif any(
        (post / f).exists() for f in ("post.txt", "commission.json", "drafts.json", "selected-angle.json")
    ):
        raise ValueError("Continue with the existing draft.")
    order = [votes[current], *votes[:current], *votes[current + 1 :]]
    drafts = []
    for v in order:
        card = cards[v["id"]]
        drafts.append(
            dict(
                hook=card["openings"][v["choice"]],
                body=card["body"],
                first_comment=card["first_comment"],
                quote=card["quote"],
            )
        )
    v = order[0]
    card = cards[v["id"]]
    chosen = drafts[0]
    angle = dict(
        source="facts.md",
        quote=card["quote"],
        decision=card["decision"],
        promise=v["promise"],
        payoff=v["payoff"],
    )
    ballot = {k: v[k] for k in ("choice", "promise", "reason")}
    commission = dict(
        angle=angle,
        scope=story_review.scope(post),
        ranking=revisions.digest(votes),
        drafts=revisions.digest(drafts),
        retired=used,
        lead=angle["quote"],
        review=dict(verdict="strong", reason=v["reason"]),
    )
    return {
        "selected-angle.json": angle,
        "commission.json": commission,
        "drafts.json": drafts,
        "hooks.json": list(card["openings"].values()),
        "anonymous.json": card["openings"],
        "ballot.json": ballot,
        "edit.json": dict(
            post=chosen["hook"] + "\n\n" + chosen["body"], comment=chosen["first_comment"], payoff=v["payoff"]
        ),
    }
