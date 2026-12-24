"""One revision for the caption, first comment, visual, fact check and critique.

Only the renderer can bind an HTML page to these files. The board checks the binding
again at copy time, including in an old browser tab. No text leaves through that check.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import board_state as state
import check_post
import his_text
import editorial

BAR = editorial.BAR
STALE = "The text or review changed. Open the latest checked version before copying."
HOLD = "This version is in review. Finish the checks before copying."


EDITOR = "You approve and copy this post on your week page."  # a post from the editor: its page only shows it


def package_problem(pk: dict) -> str:
    if pk.get("ask_you") or any(check_post.requires_confirmation(c) for c in pk.get("claims") or []):
        return "Resolve the question about this post before copying."
    if state.unanswered(pk.get("post"), pk.get("first_comment")):
        return "Finish the open item in the post or first comment."
    score = pk.get("final_score") or {}
    if (type(score.get("text")) not in (int, float) or not BAR <= score["text"] <= 10
            or score.get("bar", BAR) != BAR):
        return "The current review needs a passing score before copying."
    if pk.get("image") or pk.get("pages"):
        if score.get("visual_checks_total") != 8 or score.get("visual_checks_passed") != 8:
            return "Check the selected visual before copying."
    return ""


def _read(directory: Path, file: Path) -> str:
    if file.is_symlink() or not file.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Invalid review path")
    return his_text.read(file)


def _critique(directory: Path) -> Path:
    return max((p for p in (directory / "reviews").glob("critique-*.md")
                if re.fullmatch(r"critique-\d+\.md", p.name)),
               key=lambda p: int(p.stem.split("-")[-1]))


def documents(directory: Path) -> list[Path]:
    paths = [directory / "post.txt"]
    if (directory / "first-comment.txt").exists():
        paths.append(directory / "first-comment.txt")
    return paths


def revision(directory: Path) -> str:
    h = hashlib.sha256(b"linkedin:scorecard-v1")
    files = documents(directory) + [_critique(directory), directory / "reviews/fact-check.json"]
    for name in ("brief.json", "selected-angle.json", "edit.json", "ballot.json", "anonymous.json", "request.txt", "hooks.json", "locks.json", "commission.json", "premise-required", "replacement.json"):
        if (directory / name).exists():
            files.append(directory / name)
    # Include the rendered files as well as the review. A replaced graphic needs another check.
    for pattern in ("*.png", "*.pdf", "visual*.json", "visual*/*.png", "visual*/*.pdf"):
        files.extend(sorted(directory.glob(pattern)))
    for f in files:
        if f.is_symlink() or not f.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Invalid post file")
        h.update(f.relative_to(directory).as_posix().encode())
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def checked_remainder(claim):
    """Recognize only a verified percentage complement, never arbitrary arithmetic in notes."""
    if not re.search(r"\bfacts[.]md\b", claim["source"], re.I):
        return set()
    original = re.search(r"\b(\d{1,2})%? to (\d{1,2})%", claim["quote"])
    remainder = re.search(r"\b(?:other|remaining) (\d{1,2})%? to (\d{1,2})%", claim["text"], re.I)
    if not original or not remainder:
        return set()
    low, high = map(int, original.groups())
    if not 0 < low < high < 100 or tuple(map(int, remainder.groups())) != (100 - high, 100 - low):
        return set()
    return {remainder[1], remainder[1] + "%", remainder[2] + "%"}


def numeric_problem(post, comment, brief, claims, records):
    """Distinguish a proposal for next year's plan from a claim about a historical event."""
    text = re.sub(r"(?m)^[ \t]*\d+[.)] +", "", post + "\n" + comment)
    material = [row.rsplit("|", 2)[0] if row.startswith("|") else row for row in records]
    material += [c["quote"] for c in claims if c["verdict"] == "found" or re.search(r"\bfacts[.]md\b", c["source"], re.I)]
    pattern = r"(?<![\w/])(?:[$€£]\s*)?\d+(?:[.,]\d+)?(?:%|[kKmMbB]\b)?(?![\w/])"
    grounded = set(re.findall(pattern, "\n".join(material)))
    year = int(brief["date"][:4])
    for match in re.finditer(pattern, text):
        value = match[0]
        if value in grounded:
            continue
        if any(value in checked_remainder(c) and c["text"] in text and
               any(a.start() <= match.start() < a.end() for a in re.finditer(re.escape(c["text"]), text))
               for c in claims):
            continue
        if value in (str(year), str(year + 1)) and (
            re.match(r"\s+(?:AI )?(?:plans?|budgets?|objectives?|proposals?|targets?|version|roadmap|items?)\b",
                     text[match.end():], re.I)
            or re.search(r"\b(?:plan|budget|objectives|targets) for $", text[:match.start()], re.I)
        ):
            continue
        if any("hypothetical" in c["source"].lower() and value in c["text"] and
               c["text"] in text and c["quote"] in text for c in claims):
            continue
        return "Verify the number " + value + " against a record or explicit worked example."
    return ""


def evidence_problem(directory, post, comment, checked):
    """Apply the same evidence rules to a held revision and to a finished page."""
    claims = checked.get("claims")
    if (checked.get("kind") != "separate agent" or not isinstance(claims, list) or not claims
            or any(not isinstance(c, dict) or c.get("verdict") not in check_post.OK_VERDICTS or
                   any(not isinstance(c.get(k), str) or not c[k].strip() for k in ("text", "quote", "source"))
                   for c in claims)):
        return "The independent fact check still has an open claim."
    root = directory.parent.parent
    text = check_post.checked_text(directory, post)
    for claim in claims:
        if check_post.requires_confirmation(claim) or check_post.is_stale(claim["text"], text):
            return "The independent fact check still has an open or changed claim."
        if re.search(r"\bfacts[.]md\b", claim["source"], re.I):
            records = editorial.eligible_sections(_read(root, root / "facts.md"))
            quote = editorial.normal(claim["quote"])
            if not quote or quote not in editorial.normal(records):
                return "Check the quotation against the confirmed facts."
    if (directory / "brief.json").exists():
        brief = json.loads(_read(directory, directory / "brief.json"))
        selected = json.loads(_read(directory, directory / "selected-angle.json"))
        if (directory / "premise-required").exists() or (directory / "commission.json").exists():
            import story_review
            story_review.verify(directory, selected)
        records = {"facts.md": _read(root, root / "facts.md")}
        editorial.shortlist([selected], records, require_argument=True)
        edit = json.loads(_read(directory, directory / "edit.json"))
        if post.strip() != edit["post"].strip() or comment.strip() != edit["comment"].strip():
            return STALE
        if not edit["payoff"].strip() or edit["payoff"] not in post[1:]:
            return "The opening still needs an answer in the body."
        locks = directory / "locks.json"
        if locks.exists():
            locked = json.loads(_read(directory, locks))
            if not isinstance(locked, list) or not all(isinstance(s, str) and s and s in post for s in locked):
                return "Check the author's exact wording."
        else:
            locked = []
        if not (directory / "anonymous.json").exists() and not any(post.startswith(s) for s in locked):
            return "Compare the openings before presenting this draft."
        if (directory / "anonymous.json").exists():
            options = json.loads(_read(directory, directory / "anonymous.json"))
            hooks = json.loads(_read(directory, directory / "hooks.json"))
            if len(hooks) != 5 or sorted(options.values()) != sorted(editorial.blind(hooks).values()):
                return "Recheck the five anonymous openings."
            ballot = json.loads(_read(directory, directory / "ballot.json"))
            winner = editorial.winner(options, ballot)
            if (directory / "commission.json").is_file():
                if issue := story_review.opening_problem(winner, brief):
                    return issue
            if not post.startswith(winner) or edit["payoff"] not in post[len(winner):]:
                return "Check that the chosen opening and its payoff still match."
        if brief["date"] != directory.name[:10]:
            return "Check the date on this brief."
        if brief["weekday"] == "Sunday" and re.search(
            r"\b(?:dm me|book a call|comment [A-Z]{2,}|planning sprint|download my|your checklist)\b",
            post + "\n" + comment, re.I
        ):
            return "Keep the personal post free of offers and planning exercises."
        return numeric_problem(post, comment, brief, claims, editorial.source_lines(selected, records))
    return ""


def inspect(directory: Path, pk: dict, *, review_visual: bool = False) -> str:
    """An incomplete result remains readable, with its copy and posted actions withheld."""
    try:
        if problem := package_problem(pk):
            return problem
        docs = documents(directory)
        post, comment = (_read(directory, p).rstrip("\n") if p in docs else ""
                         for p in (directory / "post.txt", directory / "first-comment.txt"))
        if not post.strip() or post != pk["post"].rstrip("\n") or comment != pk.get("first_comment", "").rstrip("\n"):
            return STALE
        critic, facts = _critique(directory), directory / "reviews/fact-check.json"
        latest = max(p.stat().st_mtime_ns for p in docs)
        if min(critic.stat().st_mtime_ns, facts.stat().st_mtime_ns) < latest:
            return "Check the edited text again before copying."
        report = _read(directory, critic)
        score = re.search(r"^total:\s*([0-9.]+)", report, re.I | re.M)
        if (not score or float(score[1]) != pk["final_score"]["text"] or
                not re.search(r"^kind:\s*separate agent\s*$", report, re.I | re.M) or
                re.findall(r"^gates:[ \t]*(.*)$", report.lower(), re.M) not in
                (["passed"], ["pass"], ["all passed"], ["all pass"])):
            return "The latest critique must pass and match this score."
        issue = editorial.review_problem(report, post, review_visual or bool(pk.get("image") or pk.get("pages")))
        if issue:
            return issue
        checked = json.loads(_read(directory, facts))
        if problem := evidence_problem(directory, post, comment, checked):
            return problem
        problems, notices = check_post.check(directory, directory.parent.parent)
        if problems:
            return "Review this post before copying. " + problems[0].partition(": ")[2]
        if any(line.startswith("warn fact-check-stale:") for line in notices):
            return "The fact check quotes an earlier version. Check the latest wording."
        return ""
    except (AttributeError, OSError, TypeError, KeyError, ValueError, RuntimeError):
        return HOLD


PARTS = {"topic": "The topic", "hook": "The hook", "middle": "The middle", "cta": "The ending",
         "copy": "The wording", "share": "How shareable it is", "visual": "The visual"}
COUNTS = ("no", "one", "two", "three", "four", "five", "six", "seven")
REASONS = {"ask him": "Not in your files. Is it true?", "differs": "Your source says it differently."}


def findings(directory: Path, post: str) -> dict | None:
    """What the last review holds against the words as they stand: its score, and the reasons behind a hold.

    None when no review has read this text, so an older score never stands beside newer words.
    """
    try:
        latest = max(p.stat().st_mtime_ns for p in documents(directory))
        critic = _critique(directory)
        if critic.stat().st_mtime_ns < latest:
            return None
        report = _read(directory, critic)
        total = re.search(r"^total:[ \t]*(\d+(?:\.\d+)?)\s*$", report, re.I | re.M)
        if not total or not 0 <= float(total[1]) <= 10:
            return None
        missing = []
        facts = directory / "reviews/fact-check.json"
        if facts.is_file() and facts.stat().st_mtime_ns >= latest:
            text = check_post.checked_text(directory, post)
            for claim in json.loads(_read(directory, facts)).get("claims") or []:
                words = str(claim.get("text") or "").strip()
                verdict = claim.get("verdict")
                if not words or check_post.is_stale(words, text):
                    continue
                if verdict not in check_post.OK_VERDICTS:
                    missing.append(["“" + words + "”", REASONS.get(verdict, "No source found for this.")])
                elif check_post.requires_confirmation(claim):
                    missing.append(["“" + words + "”", "The check asks you to confirm this."])
        missing = missing[:3]
        card = re.search(r"^scorecard:[ \t]*(\{.+\})[ \t]*$", report, re.I | re.M)
        marks = {k: v[0] for k, v in json.loads(card[1]).items() if k in PARTS and isinstance(v, list) and v
                 and type(v[0]) in (int, float)} if card else {}
        low = min(marks.values(), default=BAR)
        if low < BAR:
            names = [PARTS[k] for k in PARTS if marks.get(k) == low]
            names = [names[0]] + [n[0].lower() + n[1:] for n in names[1:]]
            line = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            missing.append([f"{line} scored {low:g}", f"The lowest of the {COUNTS[len(marks)]} marks."])
            for key in editorial.MUST:
                if low < marks.get(key, BAR) < BAR:
                    missing.append([f"{PARTS[key]} scored {marks[key]:g}", "This one has to reach 8 by itself."])
        return {"score": float(total[1]), "missing": missing}
    except (AttributeError, IndexError, OSError, TypeError, KeyError, ValueError, RuntimeError):
        return None


def checked_receipt(directory):
    if (directory / "brief.json").exists():
        try:
            if _read(directory, directory / "reviews/checked.txt") != revision(directory):
                return STALE
        except (ValueError, OSError):
            return HOLD
    return ""


def check_page(directory: Path, page: Path) -> str:
    """Files without a verified revision stay available for reading and comments."""
    try:
        with page.open("rb") as stream:
            header = stream.read(512)
        match = re.search(rb'<!--linkedin-revision:([0-9a-f]{64})-->', header)
        if not match:
            return HOLD
        if match[1].decode() != revision(directory):
            return STALE
        if (directory / "brief.json").exists():
            if _read(directory, directory / "reviews/checked.txt") != match[1].decode():
                return HOLD
            root = directory.parent.parent
            editorial.shortlist([json.loads(_read(directory, directory / "selected-angle.json"))],
                                {"facts.md": _read(root, root / "facts.md")}, require_argument=True)
        # Older builds could bind a positive verdict despite an unresolved reviewer note.
        review = json.loads(_read(directory, directory / "reviews/fact-check.json"))
        for claim in review["claims"]:
            if check_post.requires_confirmation(claim):
                phrase = str(claim.get("text") or "").strip()
                if not phrase:
                    return HOLD
                excerpt = phrase[:64] + ("…" if len(phrase) > 64 else "")
                return f'Confirm or remove “{excerpt}” before copying.'
        return ""
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError, OSError):
        return HOLD


def ensure_held_preview(folder: Path, day: dict) -> None:
    """A writer can finish both checks but leave only the original picker on disk.

    Keep that picker intact. Publish a read-only preview through the regular renderer.
    No approval stamp is ever written here.
    """
    import pick_page

    directory = folder / day["post_dir"]
    if (day["status"] != "draft_ready" or (state.pick_of(day) or {}).get("format") != "text"
            or directory.is_symlink() or not directory.resolve().is_relative_to((folder / "posts").resolve())
            or (folder / "posts").is_symlink() or not (directory / "pick-text.json").is_file()):
        return
    try:
        critic = _critique(directory)
        fact_file = directory / "reviews/fact-check.json"
        latest = max(p.stat().st_mtime_ns for p in documents(directory))
        if min(critic.stat().st_mtime_ns, fact_file.stat().st_mtime_ns) < latest:
            return
        if any(f.stat().st_mtime_ns >= latest for f in directory.glob("ready*.html")):
            return
        report = _read(directory, critic)
        facts = json.loads(_read(directory, fact_file))
        if (facts.get("kind") != "separate agent" or not facts.get("at")
                or not re.search(r"^kind: *separate agent *$", report, re.M)):
            return
        at = re.search(r"^at: *(.+)$", report, re.M)
        if not at:
            return
        picker = json.loads(_read(directory, directory / "pick-text.json"))
        name = picker["author"]["name"]
        post = _read(directory, directory / "post.txt").strip()
        comment = directory / "first-comment.txt"
        first = _read(directory, comment).strip() if comment.exists() else ""
        if not post or not isinstance(name, str) or state.unanswered(post, first):
            return
        reviews = [dict(who="Critic", kind="separate agent", at=at[1]),
                   dict(who="Fact checker", kind="separate agent", at=facts["at"])]
        pk = dict(day=day["date"], post=post, first_comment=first, reviews=reviews, _hold=HOLD)
        scores, problem = editorial.scorecard(report, post, False)
        if editorial.review_problem(report, post, False) == problem:
            pk["final_score"] = dict(text=round(sum(scores.values()) / len(scores), 1), bar=BAR)
        spec = dict(title=day["date"] + " · In review", author=dict(name=name), package=pk)
        pick_page.validate(spec)
        html = pick_page.build_html(spec)
        # Leave previous drafts, their JSON and any author-created files untouched.
        number = max([int(m[1] or "1") for f in directory.iterdir()
                      if (m := re.fullmatch(r"ready(?:-(\d{1,3}))?\.(?:json|html)", f.name))], default=0) + 1
        if number > 999:
            return
        base = directory / f"ready-{number}"
        with base.with_suffix(".json").open("x", encoding="utf-8") as file:
            json.dump(spec, file, ensure_ascii=False, indent=2)
        with base.with_suffix(".html").open("x", encoding="utf-8") as file:
            file.write(html)
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        # A partial review can still be read in its original picker.
        return
