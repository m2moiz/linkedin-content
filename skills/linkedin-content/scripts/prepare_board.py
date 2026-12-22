"""Attach a reviewed, unpicked text request to an empty date under the board lock."""

import json
import re

import board_state as state
import board_store as store
import editorial
import pick_page
import post_review as review
import revisions


def read(post, name):
    return review._read(post, post / name)


def data(post, name):
    return json.loads(read(post, name))


def text_request(post):
    return (post / "text-request").is_file() or bool(re.search(r"\btext[ -]only\b|\btext post\b", read(post, "request.txt"), re.I))


def prepare(post, date):
    brief = data(post, "brief.json")
    if brief["date"] != date or not text_request(post) or (post / "locks.json").exists():
        raise ValueError("Keep the original request and selection.")
    angle = data(post, "selected-angle.json")
    root = post.parent.parent
    editorial.shortlist([angle], {"facts.md": read(root, "facts.md")}, require_argument=True)
    drafts = data(post, "drafts.json")
    if not isinstance(drafts, list) or len(drafts) != 3:
        raise ValueError("Save the three complete text choices.")
    caption = read(post, "post.txt").strip()
    comment = read(post, "first-comment.txt").strip()
    edit = data(post, "edit.json")
    if (edit["post"].strip(), edit["comment"].strip()) != (caption, comment):
        raise ValueError("Continue with the author's latest changes.")
    hook = editorial.winner(data(post, "anonymous.json"), data(post, "ballot.json"))
    if not caption.startswith(hook):
        raise ValueError("Use the opening that was reviewed.")
    # The blind reader can choose the opening of B or C. Keep the reviewed
    # pair intact and use the displaced original A as the spare alternative.
    choices = [(hook, caption[len(hook):].strip(), comment, angle["quote"])]
    if set(angle) == editorial.STORY:
        import story_review
        story_review.verify(post, angle)
        if data(post, "commission.json").get("drafts") != revisions.digest(drafts):
            raise ValueError("Preserve the ranked alternatives.")
    for draft in (drafts[1], drafts[2], drafts[0]):
        if len(choices) == 3:
            break
        title = draft["hook"].strip()
        body = (draft.get("body") or draft["story"]).strip()
        if any(
            title.casefold() == old.casefold() or body.casefold().split() == text.casefold().split()
            for old, text, _, _ in choices
        ):
            continue
        locator = draft["quote"] if set(angle) == editorial.STORY else angle["quote"]
        choices.append((title, body, draft.get("first_comment", ""), locator))
    if len(choices) != 3:
        raise ValueError("Give three distinct stories for this date.")
    ideas = [
        dict(hook=title, story=body, first_comment=first, format="text",
             recommended=index == 0, locator=locator, **{"from": angle["source"]})
        for index, (title, body, first, locator) in enumerate(choices)
    ]
    critique = review._critique(post)
    check = post / "reviews/fact-check.json"
    if min(critique.stat().st_mtime_ns, check.stat().st_mtime_ns) < max(
        f.stat().st_mtime_ns for f in review.documents(post)
    ):
        raise ValueError("Review the current text first.")
    report = review._read(post, critique)
    facts = data(post, "reviews/fact-check.json")
    if not re.search(r"^kind: *separate agent *$", report, re.M) or facts.get("kind") != "separate agent":
        raise ValueError("Both independent reviews are required.")
    scores, _ = editorial.scorecard(report, caption, False)
    times = re.findall(r"^at: *(.+)$", report, re.M)
    reviews = [dict(who=who, kind="separate agent", at=at or "Time unavailable")
               for who, at in (("Critic", next(iter(times), "")), ("Fact checker", facts.get("at")))]
    pk = dict(day=date, post=caption, first_comment=comment, reviews=reviews,
              final_score=dict(text=round(sum(scores.values()) / len(scores), 1), bar=editorial.BAR))
    return dict(theme=(brief.get("radar") or {}).get("topic") or brief["theme"], ideas=ideas), pk


def attach(desk, date, now):
    """Derive the post path and status locally. A late result must never replace a choice."""
    iso = date.isoformat()
    key = state.KEYS[date.weekday()]
    week = state.monday_for(iso, desk.settings()["week_start"])
    board = desk._writable(week)
    day = next(d for d in board["days"] if d["key"] == key)
    relative = "posts/" + iso + "-editorial"
    post = desk.folder / relative
    if iso < desk.today() or post.is_symlink() or post.parent.is_symlink():
        raise ValueError("Use an upcoming date in this LinkedIn folder.")
    if any(w["week"] == week and w["day"] in ("", key) for w in desk.waiting):
        raise ValueError("Wait for the current job to finish.")
    previous = post / "reviews/board.json"
    revision = review.revision(post)
    if previous.is_file():
        receipt = data(post, "reviews/board.json")
        # A first attachment on a Sunday used to sign the following Sunday,
        # before Desk._save applied the author's week start. Accept only that
        # exact historical shape, with the original path and all other fields.
        valid = {revisions.digest(day)}
        if key == "sun" and day["date"] == iso and desk.settings()["week_start"] == "sun":
            valid.add(revisions.digest(dict(day, date=state.day_date(week, key, "mon"))))
        if day["post_dir"] != relative or receipt["day"] not in valid:
            raise ValueError("Keep the changes already on this date.")
        if receipt["revision"] == revision:
            return dict(week=week, day=key, status=day["status"], existing=True)
        if day["status"] == "ready" and (post / "replacement.json").is_file():
            change = data(post, "replacement.json")
            actual = [read(post, name).strip() for name in ("post.txt", "first-comment.txt")]
            if change["base"] != receipt or change["copy"] != revisions.digest(actual):
                raise ValueError("Keep the author's exact change and check this version again.")
            if review.checked_receipt(post):
                raise ValueError("Review the requested change before updating the finished page.")
        elif day["status"] != "draft_ready":
            raise ValueError("Continue with the existing finished page.")
    elif day["ideas"] or day["post_dir"] or day["status"] != "empty":
        raise ValueError("Keep the work already on this date.")
    entry, pk = prepare(post, iso)
    batch = dict(week=week, days={key: entry})
    planned = state.put_ideas(board, batch, now, frozenset([key]))
    if previous.is_file():
        for idea, old in zip(entry["ideas"], day["ideas"]):
            idea["id"] = old["id"]
        planned = state.put_ideas(board, batch, now)
    ideas = next(d for d in planned["days"] if d["key"] == key)["ideas"]
    private = desk._radar_text()[2]
    if any(state.flagged(idea, private) for idea in ideas):
        raise ValueError("Remove private material from the choices.")
    picked = planned if previous.is_file() else state.apply(
        planned, dict(type="pick", day=key, idea_id=ideas[0]["id"]), now
    )
    spec = dict(title=iso + " · LinkedIn", author=dict(name="Your draft"), package=pk)
    page, _ = pick_page.checked_html(spec, post)
    number = 1 + max([int(m[1] or "1") for f in post.iterdir()
                      if (m := re.fullmatch(r"ready(?:-(\d{1,3}))?\.(?:json|html)", f.name))], default=0)
    if number > 999 or revision != review.revision(post):
        raise ValueError("Check the latest text again.")
    with (post / f"ready-{number}.json").open("x", encoding="utf-8") as file:
        json.dump(spec, file, ensure_ascii=False, indent=2)
    target = post / f"ready-{number}.html"
    with target.open("x", encoding="utf-8") as file:
        file.write(page)
    status = "draft_ready" if review.check_page(post, target) else "ready"
    new = state.set_status(picked, key, status, relative, now=now)
    saved = next(d for d in new["days"] if d["key"] == key)
    # Sign the date that will actually be persisted, even for an empty week.
    saved["date"] = iso
    if status == "ready" and (problem := desk.copy_problem(saved, require_page=True)):
        raise ValueError(problem)
    store._write_whole(store.our_dir(desk.folder) / ("recommend-" + iso + ".txt"), ideas[0]["id"])
    if previous.is_symlink() or not previous.resolve().is_relative_to(post.resolve()):
        raise ValueError("Invalid board receipt.")
    store._write_whole(previous, json.dumps(dict(revision=revision, day=revisions.digest(saved))))
    desk._save(new)
    store.write_active(desk.folder, week)
    return dict(week=week, day=key, status=status, choices=len(ideas))
