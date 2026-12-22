"""Private, content-addressed snapshots for one post. Never copy a score onto different text."""

import hashlib
import json
import re
import secrets

import check_post
import editorial
import post_review as review


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read(post, name):
    return review._read(post, post / name)


def store(post, name, data):
    path = post / name
    if path.is_symlink() or not path.resolve().is_relative_to(post.resolve()):
        raise ValueError("Invalid history path.")
    path.write_text(data, encoding="utf-8")


def scope(post):
    root = post.parent.parent
    paths = [root / n for n in ("facts.md", "rules.md", "pillars.md")]
    paths += [post / n for n in ("request.txt", "brief.json", "selected-angle.json", "locks.json", "replacement.json", "commission.json")]
    for pattern in ("*.png", "*.pdf", "visual*.json", "visual*/*.png", "visual*/*.pdf"):
        paths.extend(sorted(post.glob(pattern)))
    result = {}
    for p in paths:
        if p.is_file():
            if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
                raise ValueError("Invalid source path.")
            result[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digest(result)


def archive(post, visual):
    review_file = review._critique(post)
    fact_file = post / "reviews/fact-check.json"
    files = {
        name: read(post, name)
        for name in (
            "post.txt",
            "first-comment.txt",
            "edit.json",
            "anonymous.json",
            "ballot.json",
            "hooks.json",
            "claims.json",
            "facts-used.md",
        )
        if (post / name).exists()
    }
    report = review._read(post, review_file)
    facts = review._read(post, fact_file)
    entry = dict(files=files, report=report, facts=facts, scope=scope(post), visual=visual)
    key = digest(entry)
    directory = post / "reviews/versions"
    if directory.is_symlink() or (post / "reviews").is_symlink():
        raise ValueError("Invalid history path.")
    directory.mkdir(exist_ok=True)
    file = directory / (key + ".json")
    if not file.exists():
        with file.open("x", encoding="utf-8") as output:
            json.dump(entry, output, ensure_ascii=False)
    if digest(json.loads(review._read(post, file))) != key:
        raise ValueError("Review archive changed.")
    latest = max(p.stat().st_mtime_ns for p in review.documents(post))
    if min(review_file.stat().st_mtime_ns, fact_file.stat().st_mtime_ns) < latest:
        raise ValueError("Check the edited text again before comparing.")
    return key, entry


def rank(post, entry):
    """A low mark may lose to a better draft. An open claim may never win."""
    files, report = entry["files"], entry["report"]
    post_text, comment = files["post.txt"], files.get("first-comment.txt", "")
    card, low = editorial.scorecard(report, post_text, entry["visual"])
    if not re.search(r"^kind:\s*separate agent\s*$", report, re.M | re.I):
        raise ValueError("A separate reader must review each revision.")
    average = sum(card.values()) / len(card)
    totals = re.findall(r"^total:[ \t]*([0-9.]+)\s*$", report, re.M | re.I)
    if len(totals) != 1 or float(totals[0]) != round(average, 1):
        raise ValueError("Check the review average.")
    issue = review.evidence_problem(post, post_text, comment, json.loads(entry["facts"]))
    if issue:
        raise ValueError(issue)
    problems, _ = check_post.check(post, post.parent.parent)
    if problems:
        raise ValueError(problems[0])
    pk = dict(
        post=post_text, first_comment=comment, final_score=dict(text=round(average, 1), bar=editorial.BAR)
    )
    passed = not low and not review.inspect(post, pk, review_visual=entry["visual"])
    return [int(passed), sum(card.values()), min(card[k] for k in editorial.MUST)]


def record(post, visual):
    key, entry = archive(post, visual)
    score = rank(post, entry)
    store(post, "reviews/versions/" + key + ".rank", json.dumps(score))
    return key


def candidates(post, visual):
    context = scope(post)
    entries = {}
    for path in sorted((post / "reviews/versions").glob("*.rank")):
        data = json.loads(review._read(post, path.with_suffix(".json")))
        if digest(data) != path.stem:
            raise ValueError("Revision changed after review.")
        if data["scope"] == context and data["visual"] == visual:
            score = json.loads(review._read(post, path))
            card, _ = editorial.scorecard(data["report"], data["files"]["post.txt"], visual)
            if (
                not isinstance(score, list)
                or not score
                or score[0] not in (0, 1)
                or score[1:] != [sum(card.values()), min(card[k] for k in editorial.MUST)]
            ):
                raise ValueError("Revision marks changed after review.")
            entries[path.stem] = (score, data)
    if not entries:
        raise ValueError("No factually cleared revision. Keep this post in review.")
    return entries


def compare(post, visual):
    current, _ = archive(post, visual)
    entries = candidates(post, visual)
    tier = max(score[0] for score, _ in entries.values())
    keys = [k for k, (score, _) in entries.items() if score[0] == tier]
    secrets.SystemRandom().shuffle(keys)
    options = {str(i + 1): k for i, k in enumerate(keys)}
    ticket = secrets.token_hex(8)
    store(
        post, "reviews/comparison.json", json.dumps(dict(current=current, options=options, ticket=ticket))
    )
    return dict(
        ticket=ticket,
        options={
            n: dict(
                post=entries[k][1]["files"]["post.txt"],
                comment=entries[k][1]["files"].get("first-comment.txt", ""),
            )
            for n, k in options.items()
        },
    )


def keep(post, visual):
    comparison = json.loads(read(post, "reviews/comparison.json"))
    current, latest = archive(post, visual)
    if current != comparison["current"]:
        raise ValueError("The text or brief changed during comparison.")
    entries = candidates(post, visual)
    mapping = comparison["options"]
    best = max(score for score, _ in entries.values())
    if set(mapping.values()) != {k for k, (ranked, _) in entries.items() if ranked[0] == best[0]}:
        raise ValueError("The set of reviewed drafts changed during comparison.")
    key = next(k for k in mapping.values() if entries[k][0] == best)
    if len(mapping) > 1:
        ballot = json.loads(read(post, "reviews/preference.json"))
        if ballot.get("ticket") != comparison["ticket"] or ballot.get("choice") not in mapping:
            raise ValueError("A fresh anonymous comparison is required.")
        editorial.text_field(ballot, "reason")
        preferred = mapping[ballot["choice"]]
        if entries[preferred][0] == best:
            key = preferred
    if key != current:
        entry = entries[key][1]
        if visual or (post / "locks.json").exists():
            raise ValueError(
                "Keep the current visual or locked text. Review the earlier choice separately."
            )
        # Restore the entire checked unit, including its original review and claim evidence.
        for name in latest["files"].keys() - entry["files"].keys():
            if name in {
                "ballot.json",
                "anonymous.json",
                "hooks.json",
                "claims.json",
                "facts-used.md",
                "edit.json",
            }:
                (post / name).unlink()
        for name, value in entry["files"].items():
            store(post, name, value)
        next_n = int(review._critique(post).stem.split("-")[-1]) + 1
        store(post, "reviews/fact-check.json", entry["facts"])
        store(post, f"reviews/critique-{next_n}.md", entry["report"])
        if rank(post, entry) != best:
            raise ValueError("Recheck this restored document.")
    return dict(revision=key, restored=key != current, passed=bool(best[0]))


def trim(post):
    """Propose deletions only. A changed caption needs a new review, including the opening."""
    if (post / "locks.json").exists():
        raise ValueError("Keep the author's exact wording.")
    _, entry = archive(post, False)
    report = entry["report"]
    edit = json.loads(entry["files"]["edit.json"])
    checked = json.loads(entry["facts"])
    if (
        checked.get("kind") != "separate agent"
        or not re.search(r"^kind: *separate agent *$", report, re.M)
        or not re.search(r"^gates: *(?:passed|pass|all passed|all pass) *$", report, re.M | re.I)
        or editorial.review_problem(report, edit["post"], False)
        or edit["post"].strip() != entry["files"]["post.txt"].strip()
        or edit["comment"].strip() != entry["files"]["first-comment.txt"].strip()
    ):
        raise ValueError("A broader edit is needed.")
    opening = editorial.winner(json.loads(entry["files"]["anonymous.json"]), json.loads(entry["files"]["ballot.json"]))
    targets = [
        claim["text"].strip()
        for claim in checked["claims"]
        if claim.get("verdict") not in check_post.OK_VERDICTS or check_post.requires_confirmation(claim)
    ]
    if not 1 <= len(targets) <= 2:
        raise ValueError("Ask the editor to check the argument against the original evidence.")
    for span in targets:
        if not span or span[-1] not in ".!?" or sum(edit[f].count(span) for f in ("post", "comment")) != 1:
            raise ValueError("Only a complete, unambiguous sentence can be removed.")
        key = "post" if span in edit["post"] else "comment"
        left, right = edit[key].split(span)
        if (left.strip() and left.rstrip()[-1] not in ".!?") or (right and not right[0].isspace()):
            raise ValueError("Keep the complete sentence for the editor.")
        boundary = left[len(left.rstrip()):] + right[:len(right) - len(right.lstrip())]
        joiner = "\n\n" if "\n\n" in boundary else "\n" if "\n" in boundary else " "
        edit[key] = (left.rstrip() + joiner + right.lstrip()).strip()
    if not edit["post"].startswith(opening) or edit["payoff"] not in edit["post"][len(opening):]:
        raise ValueError("The opening or its answer would change.")
    return edit
