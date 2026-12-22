#!/usr/bin/env python3
"""The skill's own learning: read every post's run.json and journal.md, write lessons.md.

Usage: learn.py <LinkedIn folder>            print what it would write
       learn.py <LinkedIn folder> --write    write lessons.md in the folder

Every packaged post leaves posts/<date>-<slug>/run.json (format in references/learn.md). This script turns
them into lessons.md, the writer's watch list for the next post: the score parts that keep coming in under his
bar, the AI tells the humanizer keeps finding, the visual checks that keep needing a fix, the facts that keep
coming up open, how often he picks what was recommended, and what he chose instead. The writer reads
lessons.md before it writes (references/writing.md), so a weakness found on three posts is worked on before the
fourth is drafted. lessons.md never changes his rules: proposals for rules.md are listed separately and wait
for his yes in the chat (references/learn.md, stage C).
"""

from __future__ import annotations

import his_text
import json
import re
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

RECENT = 8  # runs the watch list looks back over
# he says it again: the skill broke something he had already told it (4 Nov test: "I already told you that")
REPEAT = re.compile(r"\b(already told you|i told you|told you that|as i said|i said it before|again and again|how many times)\b", re.IGNORECASE)
KEPT, FOR_HIS_YES = "## Kept from earlier posts", "## For his yes, at the end of the session"
BUILT_FROM = re.compile(r"^From the (?:only post|last (\d+) posts)\b", re.MULTILINE)
HUMANIZER_KINDS = {"x-not-y": "“X, not Y” lines", "tag-ending": "tacked-on endings", "ai-word": "words from your AI-tell list",
                   "dash": "dashes", "fragment": "stacked fragments", "cliffhanger": "fake cliffhangers"}


class RunError(ValueError):
    pass


def load_runs(folder: Path) -> list[dict]:
    """Every posts/*/run.json, oldest first; a malformed one stops the script with its path."""
    runs = []
    for path in sorted(folder.glob("posts/*/run.json")):
        try:
            run = json.loads(his_text.read(path))
        except json.JSONDecodeError as e:
            raise RunError(f"{path}: not JSON ({e})") from e
        for key in ("date", "post"):
            if not run.get(key):
                raise RunError(f"{path}: missing {key}")
        runs.append(run)
    return sorted(runs, key=lambda r: (r["date"], r["post"]))


def journal_entries(folder: Path) -> list[dict]:
    """The journal's entry lines: date, post, stage, kind, his words, learned."""
    path = folder / "journal.md"
    if not path.exists():
        return []
    pat = re.compile(r"^- (\d{4}-\d{2}-\d{2}) · (.+?) · (\w+) · ([\w-]+) · (?:.*? · )?> \"(.*)\" · learned: (.+)$")
    out = []
    for line in his_text.read(path).splitlines():
        if m := pat.match(line.strip()):
            out.append(dict(zip(("date", "post", "stage", "kind", "words", "learned"), m.groups())))
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


def proposals(entries: list[dict]) -> list[dict]:
    """Remarks he made twice (in his words, close enough), or once with always or never: candidates for a rule.
    Single remarks are listed as noted once. Only lines not yet learned count."""
    remarks = [e for e in entries if e["kind"] in ("remark", "change") and e["learned"].strip() == "no"]
    groups: list[list[dict]] = []
    for e in remarks:
        for g in groups:
            if SequenceMatcher(None, _norm(g[0]["words"]), _norm(e["words"])).ratio() >= 0.8:
                g.append(e)
                break
        else:
            groups.append([e])
    out = []
    for g in groups:
        strong = any(re.search(r"\b(always|never)\b", e["words"], re.IGNORECASE) for e in g)
        repeat = any(REPEAT.search(e["words"]) for e in g)
        out.append({"words": g[0]["words"], "times": len(g), "where": [f"{e['post']}, {e['date']}" for e in g],
                    "propose": len(g) >= 2 or strong or repeat, "repeat": repeat})
    return out


def watch_list(runs: list[dict]) -> dict:
    """What the next post should watch for, from the last RECENT runs."""
    recent = runs[-RECENT:]
    parts, bars = defaultdict(list), []
    for r in recent:
        final = (r.get("scores") or {}).get("final") or (r.get("scores") or {}).get("first") or {}
        if final.get("bar"):
            bars.append(final["bar"])
        for name, value in (final.get("parts") or {}).items():
            parts[name].append(value)
    bar = max([8, *bars])  # Compare older runs with the current scorecard.
    weak = sorted(((sum(v) / len(v), name, len(v)) for name, v in parts.items() if sum(v) / len(v) < bar), key=lambda t: t[0])
    tells = Counter(f["kind"] for r in recent for f in r.get("humanizer", []))
    tell_posts = Counter(k for r in recent for k in {f["kind"] for f in r.get("humanizer", [])})
    fixes = Counter(f["check"] for r in recent for f in r.get("visual_fixes", []))
    open_facts = Counter(_norm(x) for r in recent for x in r.get("facts_open", []))
    open_label = {_norm(x): x for r in recent for x in r.get("facts_open", [])}
    picks = defaultdict(lambda: [0, 0])
    chosen = defaultdict(Counter)
    for r in recent:
        for stage, p in (r.get("picks") or {}).items():
            if p.get("picked") is None:
                continue
            picks[stage][1] += 1
            picks[stage][0] += int(p.get("picked") == p.get("recommended"))
            for key in ("shape", "format", "layout"):
                if p.get(key):
                    chosen[f"{stage} {key}"][p[key]] += 1
    comments = [c for r in recent for c in r.get("comments", [])][-10:]
    # what readers did, once he pastes the numbers: reactions + 2 x comments + 3 x reposts, so talk and shares weigh more
    scored = []
    for r in recent:
        res = r.get("results") or {}
        if any(isinstance(res.get(k), (int, float)) for k in ("reactions", "comments", "reposts", "impressions")):
            pts = res.get("reactions", 0) + 2 * res.get("comments", 0) + 3 * res.get("reposts", 0)
            scored.append((pts, r))
    scored.sort(key=lambda t: -t[0])
    return {"runs": len(recent), "bar": bar, "weak": weak, "tells": tells, "tell_posts": tell_posts, "fixes": fixes,
            "open_facts": [(n, open_label[k]) for k, n in open_facts.most_common() if n >= 2], "picks": dict(picks),
            "chosen": {k: v.most_common(3) for k, v in chosen.items()}, "comments": comments,
            "stand_in": sum(1 for r in recent if r.get("stand_in")), "readers": scored}


def earlier_lessons(folder: Path, runs: list[dict]) -> str:
    """The section to carry over when lessons.md covers more posts than there are run.json files to rebuild it from.
    A folder can hold lessons from eight posts and no record of them; a rebuild from one post would lose them.
    Eight recorded posts fill the window, so from then on the earlier lessons go."""
    path = folder / "lessons.md"
    if not path.exists() or len(runs) >= RECENT:
        return ""
    text = his_text.read(path).split(FOR_HIS_YES)[0]
    if KEPT in text:
        return text[text.index(KEPT):].strip()
    built = BUILT_FROM.search(text)
    if not built or int(built[1] or 1) <= len(runs):
        return ""
    body = re.sub(r"^## ", "### ", text[built.start():].strip(), flags=re.MULTILINE)
    return f"{KEPT}\n\nThe records of these posts are not in this folder. Where they differ from the lessons above, the ones above are newer.\n\n{body}"


def _num(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def render(runs: list[dict], props: list[dict], earlier: str = "") -> str:
    w = watch_list(runs)
    intro = ("The skill's own watch list, rewritten by `learn.py` after every post. It is not a rule file: your rules in "
             "`rules.md` win over anything here, and nothing here changes them. The writer reads it before it writes.")
    lines = ["# Lessons", "", intro, ""]
    if not runs:
        return "\n".join(lines + ["No post has been packed yet, so there is nothing to watch for.", ""] + ([earlier, ""] if earlier else []))
    lines.append(("From the only post so far" if w["runs"] == 1 else f"From the last {w['runs']} posts")
                 + (f" ({w['stand_in']} with a stand-in's picks, not yours)" if w["stand_in"] else "") + ".")
    lines += ["", "## Work on these first", ""]
    for p in [p for p in props if p.get("repeat")]:
        lines.append(f"- He had to say it again: “{p['words']}” ({p['where'][0]}). Check every draft against it before he sees it.")
    if w["weak"]:
        for avg, name, n in w["weak"]:
            lines.append(f"- {name.capitalize()}: {_num(avg)} on average over {n} {'post' if n == 1 else 'posts'}, under your {_num(w['bar'])}.")
    else:
        lines.append(f"- Every part averages {_num(w['bar'])} or more.")
    if w["tells"]:
        lines += ["", "## AI tells the humanizer keeps finding", ""]
        for kind, n in w["tells"].most_common():
            posts = w["tell_posts"][kind]
            mark = " Avoid them while drafting." if posts >= 2 else ""
            label = HUMANIZER_KINDS.get(kind, kind)
            lines.append(f"- {label[:1].upper() + label[1:]}: {n} in {posts} {'post' if posts == 1 else 'posts'}.{mark}")
    if w["fixes"]:
        lines += ["", "## Visual checks that needed a fix", ""]
        lines += [f"- {check[:1].upper() + check[1:]}: {n} {'time' if n == 1 else 'times'}." for check, n in w["fixes"].most_common()]
    if w["open_facts"]:
        lines += ["", "## Facts that keep coming up open", "", "Ask him once, early, instead of drafting around them.", ""]
        lines += [f"- {label}: open on {n} posts." for n, label in w["open_facts"]]
    if w["picks"]:
        lines += ["", "## What he picks", ""]
        for stage, (hit, total) in w["picks"].items():
            lines.append(f"- {stage.capitalize()}: the recommended option {hit} of {total} {'time' if total == 1 else 'times'}.")
        for key, top in w["chosen"].items():
            lines.append(f"- {key.capitalize()}: " + ", ".join(f"{name} ({n})" for name, n in top) + ".")
        missed = [s for s, (hit, total) in w["picks"].items() if total >= 3 and hit / total < 0.5]
        if missed:
            lines.append(f"- He passed over the recommendation more often than not ({', '.join(missed)}): recommend what he "
                         "picks unless a fact says otherwise, and say why.")
    if w["readers"]:
        lines += ["", "## What readers did", "", "Reactions, plus comments counted twice and reposts three times. Write more like the top; check the bottom one's opening line and format.", ""]
        for pts, r in w["readers"]:
            res = r["results"]
            what = ", ".join(f"{res[k]} {k}" for k in ("impressions", "reactions", "comments", "reposts") if isinstance(res.get(k), (int, float)))
            shape = " · ".join(x for x in ((r.get("picks") or {}).get("draft", {}).get("shape", ""),
                                           (r.get("picks") or {}).get("visual", {}).get("format", "")) if x)
            hook = f" · opened on “{r['hook']}”" if r.get("hook") else ""
            lines.append(f"- {r['post']}: {what}" + (f" ({shape})" if shape else "") + hook + ".")
    if w["comments"]:
        lines += ["", "## His latest comments, in his words", ""]
        lines += [f"- “{c}”" for c in w["comments"]]
    if earlier:
        lines += ["", earlier]
    waiting = [p for p in props if p["propose"]]
    once = [p for p in props if not p["propose"]]
    lines += ["", FOR_HIS_YES, ""]
    if waiting:
        lines += [f"- Proposal: “{p['words']}” (said {p['times']} times: {'; '.join(p['where'])})." for p in waiting]
    else:
        lines.append("- No proposal yet.")
    if once:
        lines += [f"- Noted once: “{p['words']}” ({p['where'][0]})." for p in once]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] != "--write"):
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    folder = Path(argv[1])
    if not (folder / "LINKEDIN.md").exists():
        print(f"learn: {folder} has no LINKEDIN.md", file=sys.stderr)
        return 1
    try:
        runs = load_runs(folder)
    except RunError as e:
        print(f"learn: {e}", file=sys.stderr)
        return 1
    text = render(runs, proposals(journal_entries(folder)), earlier_lessons(folder, runs))
    if len(argv) == 3:
        (folder / "lessons.md").write_text(text, encoding="utf-8")
        print(f"lessons: {folder / 'lessons.md'} ({len(runs)} runs)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
