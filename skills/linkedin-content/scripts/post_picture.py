"""The finished page of a post whose words are done and whose picture was just made.

The one who draws hands over a folder of rendered pages. Everything else on the page is already in the post folder,
so it is put together here: no word is typed again, and nothing is checked again that was checked in the editor.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import board_state as state
import board_store as store
import his_text
import pick_page
import post_review

CHECKS = 8


def _marks(root: Path) -> dict:
    """The score the text already has. None when no check has read these words."""
    found = post_review.findings(root, his_text.read(root / "post.txt").rstrip("\n"))
    return {"text": found["score"], "bar": post_review.BAR} if found else {}


def finish(folder: Path, post_dir: str, made: str, passed: int | None, author: dict, remark: str | None = None, date: str = "") -> str:
    """Writes the next ready page and its notes. Returns the page's name. `remark`: Claude looked at the drawing with a
    single question, and this is what it would still improve. Then the page says how many checks passed, whatever the
    number, and None says that nobody looked. `date`: the day the post is for now; its folder keeps the name of the first one."""
    posts, root = (folder / "posts").resolve(), folder / post_dir
    if not re.fullmatch(r"posts/[\w.-]{1,120}", post_dir) or ".." in post_dir or root.is_symlink() or root.resolve().parent != posts or not (root / "post.txt").is_file():
        raise state.Refused(f"There is no post in {post_dir}.")
    where = (root / made).resolve()
    if not where.is_relative_to(root.resolve()) or not where.is_dir():
        raise state.Refused(f"There is no folder {made} in {post_dir}. Render the picture there first.")
    shown = sorted(p for p in where.glob("slide-*.png") if p.stat().st_size)
    if not shown:
        raise state.Refused(f"There is no picture in {made}: no slide-01.png. Render it first.")
    whole = where / "carousel.pdf"
    if len(shown) > 1 and not whole.is_file():
        raise state.Refused(f"carousel.pdf is missing in {made}. LinkedIn takes a carousel as one PDF. Render it again.")
    if remark is None and passed != CHECKS:
        raise state.Refused(f"Only {passed} of {CHECKS} checks passed. Repair the picture first, then hand it over.")
    said = root / "first-comment.txt"
    names = [p.as_posix() for p in shown]
    pack = {"day": dt.date.fromisoformat(date or root.name[:10]).strftime("%A"), "post": his_text.read(root / "post.txt").rstrip("\n"),
            "first_comment": his_text.read(said).rstrip("\n") if said.is_file() else "",
            "reviews": [{"who": "Checks on the picture", "kind": "separate pass, same session" if remark is None else "separate call", "at": dt.datetime.now().strftime("%H:%M"),
                         "result": f"{passed} of {CHECKS} passed" if passed is not None else "All texts fit. Claude has not looked at it."}],
            "image_file": (whole if len(names) > 1 else shown[0]).name, **({"pages": names, "open": whole.as_posix()} if len(names) > 1 else {"image": names[0], "open": names[0]})}
    pack["_hold"] = post_review.EDITOR
    if remark:
        pack["remark"] = remark
    if marks := _marks(root):
        pack["final_score"] = dict(marks, **({"visual_checks_total": CHECKS, "visual_checks_passed": passed} if passed is not None else {}))
    spec = {"title": f"{pack['day']} · the post with its {'carousel' if len(names) > 1 else 'image'}", "sub": "", "author": dict(author, name=author.get("name") or "Your post"), "package": pack}
    have = [int(m[1] or 1) for p in root.glob("ready*.*") if (m := re.fullmatch(r"ready(?:-(\d{1,3}))?\.(?:html|json)", p.name))]
    name = f"ready-{max(have, default=0) + 1}"
    html, _ = pick_page.checked_html(spec, root)
    store._write_whole(root / f"{name}.json", json.dumps(spec, ensure_ascii=False, indent=1))
    store._write_whole(root / f"{name}.html", html)
    return f"{name}.html"
