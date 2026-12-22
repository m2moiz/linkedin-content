#!/usr/bin/env python3
"""The final gate on a post folder, run before any visual is drawn.

Usage: python3 check_post.py <post dir> --folder <LinkedIn folder>

Reads <post dir>/post.txt, first-comment.txt and, if present, facts-used.md, plus the folder's
people.json, facts.md and rules.md. Prints one line per finding:
  fail <code>: <detail>   blocks the package (exit 1)
  warn <code>: <detail>   reported in the delivery block (exit 0)
and "checks: all pass" when there is nothing to report.

Also reads <post dir>/reviews/: critique-<n>.md and fact-check.json, written by the critic and the
fact checker (references/agents/), so nothing reaches him as "checked" without the record of who checked it.

Codes: no-at-sign, named-person, source-without-first-comment, ai-words, no-critique, no-fact-check,
       claim-unproven (fail); hook-over-fold, offer-invented, length, review-same-session,
       fact-check-stale (warn).
"""

import his_text
from board_state import unanswered
import argparse
import json
import re
import sys
from pathlib import Path

AI_WORDS = [
    "actually", "quietly", "sharpens", "seamless", "delve", "utilise", "utilize", "foster", "robust",
    "elevate", "unlock", "game changer", "game-changer", "move the needle", "baked in", "most people",
    "the real problem",
]
AI_PATTERNS = [
    (r"\bstop \w+(?: \w+)?, start \w+", "stop X, start Y"),
    (r"\bnot (?:just |only )?[^.\n]{2,40}?, (?:but|it's|it is) ", "not X but Y"),
    (r"\b\w+ beats \w+\b", "X beats Y"),
    (r"\bleverag(?:e|es|ing)\b", "leverage as a verb"),
    (r"[①-⑳]", "circled digits"),
]
OFFER_WORDS = re.compile(r"\b(white paper|one-pager|one page version|checklist|cheat ?sheet|scorecard|template|playbook)\b", re.IGNORECASE)
SOURCE_NAMES = re.compile(
    r"\b(Bain|McKinsey|Gartner|EY|BCG|KPMG|Deloitte|Accenture|Forrester|IDC|SAP)\b[^.\n]{0,80}?\b\d[\d.,]*\s?(%|percent|million|billion|M|bn|B)(?!\w)"
)
NAME = re.compile(r"\b([A-Z][a-z]+(?:-[A-Z][a-z]+)?) ([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b")
NOT_NAMES = {"SAP", "Business", "Planning", "Sprint", "Partner", "Summit", "Technology", "Report", "Your", "Monday"}
URL = re.compile(r"https?://\S+")


def load_people(folder: Path) -> tuple[dict[str, bool], set[str]]:
    consent: dict[str, bool] = {}
    allowed: set[str] = set()
    pj = folder / "people.json"
    if pj.exists():
        for p in json.loads(his_text.read(pj)).get("people", []):
            consent[p["name"]] = bool(p.get("consent"))
    facts = folder / "facts.md"
    if facts.exists():
        text = his_text.read(facts)
        m = re.search(r"## Names he allows(.*?)(?:\n## |\Z)", text, re.DOTALL)
        if m:
            allowed.update(f"{a} {b}" for a, b in NAME.findall(m.group(1)))
    return consent, allowed


def quoted_nearby(text: str, name: str) -> bool:
    i = text.find(name)
    window = text[max(0, i - 120): i + len(name) + 120]
    return '"' in window or "said" in window or "says" in window or "called" in window or "keynote" in window


def check(post_dir: Path, folder: Path) -> tuple[list[str], list[str]]:
    fails: list[str] = []
    warns: list[str] = []
    post = his_text.read((post_dir / "post.txt"))
    comment_path = post_dir / "first-comment.txt"
    comment = his_text.read(comment_path) if comment_path.exists() else ""
    facts_used = his_text.read((post_dir / "facts-used.md")) if (post_dir / "facts-used.md").exists() else ""
    consent, allowed = load_people(folder)

    if unanswered(post, comment):
        fails.append("fail unanswered: resolve the open question before finishing this post")

    if "@" in post:
        fails.append("fail no-at-sign: a pasted @ never becomes a tag; write the plain name and list the tag in notes.md")

    lower = post.lower()
    for w in AI_WORDS:
        if re.search(rf"\b{re.escape(w)}\b", lower):
            fails.append(f"fail ai-words: '{w}' (rules.md R109)")
    for pat, label in AI_PATTERNS:
        if re.search(pat, post, re.IGNORECASE):
            fails.append(f"fail ai-words: {label} (rules.md R109)")

    comment_has_url = bool(URL.search(comment))
    for a, b in NAME.findall(post):
        if a in NOT_NAMES or b in NOT_NAMES:
            continue
        name = f"{a} {b}"
        if name in allowed or consent.get(name) is True:
            continue
        listed = name in consent
        near_sap = re.search(rf"{re.escape(name)}[^.\n]{{0,60}}\b(SAP|partner|CEO|CFO|board)\b", post)
        if listed or near_sap:
            if comment_has_url and quoted_nearby(post, name):
                continue
            fails.append(
                    f"fail named-person: '{name}' has no consent in people.json and is not a credited public quote "
                    "with a link in the first comment (rules.md R23)"
                )

    for m in SOURCE_NAMES.finditer(post):
        src = m.group(1)
        # In "a typical SAP VAR earns ..." SAP describes the business.
        # The independent claim check still requires proof of the number.
        if src == "SAP" and re.match(r"\s+(?:VARs?|partners?)\s+(?:earn|generate|derive)s?\b", post[m.end(1):], re.I):
            continue
        if src.lower() not in comment.lower() or not comment_has_url:
            fails.append(f"fail source-without-first-comment: '{src}' is cited with a number but first-comment.txt has no {src} link (R11)")
            break

    first_break = post.find("\n\n")
    if first_break == -1 or first_break > 210:
        warns.append("warn hook-over-fold: the first paragraph runs past 210 characters; a phone shows about three lines before 'more'")

    for m in OFFER_WORDS.finditer(post):
        word = m.group(1).lower()
        facts_text = his_text.read((folder / "facts.md")).lower() if (folder / "facts.md").exists() else ""
        if word.replace(" ", "") not in facts_text.replace(" ", "") and word not in facts_used.lower():
            warns.append(f"warn offer-invented: '{m.group(1)}' is offered but facts.md lists no such resource")
            break

    stamp = re.compile(r'<meta name="rendered-by" content="render.py ([0-9a-f]{16})">')
    for html in sorted(post_dir.glob("*/slide-*.html")):
        page = his_text.read(html)
        m = stamp.search(page)
        if not m:
            continue  # rendered before stamps existed
        import hashlib
        if hashlib.sha256(stamp.sub("", page).encode()).hexdigest()[:16] != m.group(1):
            fails.append(f"fail visual-hand-edited: {html.parent.name}/{html.name} was changed after render.py made it; change the spec "
                         "(accent_only, title, items) and render again, so the visual checks run on what he posts")

    fails_r, warns_r = check_reviews(post_dir, post)
    fails += fails_r
    warns += warns_r

    n = len(post)
    if n < 900 or n > 2200:
        warns.append(f"warn length: {n} characters; his published posts run 1,300 to 1,900 (an observation, not a cap)")

    return fails, warns


OK_VERDICTS = ("found", "own file")


def requires_confirmation(claim: dict) -> bool:
    """A suggested headline is not an author record. An open request overrides a positive label."""
    if claim.get("verdict") == "ask him":
        return True
    source = str(claim.get("source") or "")
    if claim.get("verdict") == "own file":
        if re.search(r"(?i)\b(?:radar\b|digest_linkedin_radar_)", source):
            return True
        # Advice can stand on its own. The copy being checked cannot prove a factual premise.
        if re.search(
            r"(?i)\b(?:post[.]txt|first-comment[.]txt|edit[.]json|claims[.]json|drafts[.]json)\b"
            r"|^\s*(?:(?:this|the|current) )?(?:caption|draft|post|first comment)\b", source
        ):
            return True
    note = str(claim.get("note") or "")
    # A positive label cannot waive a reservation in the reviewer's own explanation.
    if re.search(
        r"\b(?:stronger|broader|more absolute|more certain|more specific) than (?:the |his |her |our )?"
        r"(?:record|line|source|quote|evidence|file|passage|documented|original)\b"
        r"|\b(?:overstates|goes beyond|exceeds) (?:what |the |his )?(?:record|source|evidence|quote|files?)\b"
        r"|\b(?:does not|doesn['’]t|cannot|can't) (?:fully |directly )?(?:support|establish|substantiate) "
        r"(?:this|the claim|that claim|the attribution)\b", note, re.I
    ):
        return True
    return bool(re.search(
        r"\b(?:(?:he|she|they|the author|you|(?-i:(?!Readers?\b|Partners?\b|Clients?\b|This\b|It\b|That\b)[A-Z][a-z]+)) (?:should|must|needs? to) (?:still )?(?:confirm|verify|approve)"
        r"|(?:needs?|requires?|awaiting|pending) (?:his |author |the author's )?(?:confirmation|permission|approval)"
        r"|ask (?:the )?\w+ to (?:confirm|verify|approve)|check the public source before citing)\b",
        note, re.I))


def _normal(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip().lower()


def checked_text(post_dir: Path, post: str) -> str:
    """Everything the fact check covers, as one searchable text: the post, the first comment, the visuals' words."""
    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)
    texts = [post]
    if (post_dir / "first-comment.txt").exists():
        texts.append(his_text.read((post_dir / "first-comment.txt")))
    for spec in post_dir.glob("visual*.json"):
        try:
            texts.extend(strings(json.loads(his_text.read(spec))))
        except ValueError:
            continue
    return _normal("\n".join(texts))


def is_stale(claim_text: str, haystack: str) -> bool:
    """A checked claim whose words are no longer in the post, the comment or a visual."""
    return bool(claim_text) and _normal(claim_text) not in haystack and not all(
        _normal(p) in haystack for p in re.split(r"\s*[|/:]\s*", claim_text) if p.strip())


def stale_claims(post_dir: Path) -> list[dict]:
    """The claims of reviews/fact-check.json that a later text fix changed, each with what was found for it.
    Only these need the fact checker again; every other verdict still stands."""
    fc = post_dir / "reviews" / "fact-check.json"
    if not fc.exists() or not (post_dir / "post.txt").exists():
        return []
    haystack = checked_text(post_dir, his_text.read((post_dir / "post.txt")))
    data = json.loads(his_text.read(fc))
    return [{k: cl.get(k, "") for k in ("text", "source", "date", "url", "quote", "verdict")}
            for cl in data.get("claims", []) if is_stale(cl.get("text", ""), haystack)]


def check_reviews(post_dir: Path, post: str) -> tuple[list[str], list[str]]:
    """Who checked the post: a critique file and the fact check, each by a separate agent or a separate pass."""
    fails: list[str] = []
    warns: list[str] = []
    rv = post_dir / "reviews"
    critiques = sorted(rv.glob("critique-*.md")) if rv.is_dir() else []
    if not critiques:
        fails.append("fail no-critique: reviews/critique-<n>.md is missing; the critic must score the text before he sees it (references/critique.md)")
    for c in critiques:
        head = his_text.read(c)[:400]
        if "kind: separate agent" not in head:
            warns.append(f"warn review-same-session: {c.name} was not written by a separate agent; say so in the delivery block")
    fc = rv / "fact-check.json"
    if not fc.exists():
        fails.append("fail no-fact-check: reviews/fact-check.json is missing; the fact checker opens every source first (references/writing.md)")
        return fails, warns
    data = json.loads(his_text.read(fc))
    # the fact checker also checks the image text and the first comment (Cowork test, 4 Nov 2026: nine image claims
    # were reported stale because only the caption was searched)
    haystack = checked_text(post_dir, post)
    if data.get("kind") != "separate agent":
        warns.append("warn review-same-session: the fact check was not done by a separate agent; say so in the delivery block")
    for cl in data.get("claims", []):
        text, verdict = cl.get("text", ""), cl.get("verdict", "")
        if is_stale(text, haystack):
            warns.append(f"warn fact-check-stale: '{text[:50]}' is no longer in the post; have only the changed claims checked again "
                         "(check_post.py --stale-claims lists them)")
            continue
        if requires_confirmation(cl):
            fails.append(f"fail confirmation: '{text[:50]}' needs the author's approval or removal before copying")
        elif verdict not in OK_VERDICTS:
            fails.append(f"fail claim-unproven: '{text[:50]}' is '{verdict}' in its source; cut it, rewrite it to what the source says, or ask him")
        elif not cl.get("quote"):
            fails.append(f"fail claim-unproven: '{text[:50]}' has no quote copied from its source")
    return fails, warns


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("post_dir", type=Path)
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--stale-claims", action="store_true",
                    help="print, as JSON, only the checked claims a later text fix changed; these alone go back to the fact checker")
    args = ap.parse_args()
    if not (args.post_dir / "post.txt").exists():
        print(f"fail missing: {args.post_dir / 'post.txt'}")
        return 1
    if args.stale_claims:
        print(json.dumps(stale_claims(args.post_dir), ensure_ascii=False, indent=1))
        return 0
    fails, warns = check(args.post_dir, args.folder)
    for line in fails + warns:
        print(line)
    if fails:
        return 1
    if not warns:
        print("checks: all pass")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
