"""Three stories for a day, in one question instead of a long search: he asks, and reads them in under a minute.

Claude gets his facts and his newest Radar, paragraph by paragraph with an address, and answers with three cards. Each
card names the paragraphs it stands on, so the source on the card is looked up here and never written by Claude. What a
card gets wrong goes back once or twice with the reason; the good cards stay. After that the agent takes over, which
reads his files itself and needs minutes.

Several days at once are written side by side and cannot see each other. One short question before that shares the
subjects out, so that no figure and no experience comes back on a second day.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import board_state as state
import board_store as store
import check_post
import live_post as live
import live_prompts as prompts
import preferences
import source_pages as pages

ASKED = "Read before picking"  # how a job for readable stories is marked, from the page and from the chat
EXPECT = 28  # seconds for three stories, until this computer has its own number. The stronger model needs 45 and finds no better ones
PLAN, PLANNING, GATHER = -1, 15, .5  # the key of the question that shares the subjects out, its seconds, and how long days are gathered for it
AGAIN = 20  # seconds for the stories a first round left open. With several days at once every other day needs it
ROUNDS = 3
TRIES = 3
QUICK = 6.0  # seconds without the bridge before he reads that Claude is not open
FORMATS = ("text", "post", "carousel", "infographic")
SUPPOSED = re.compile(r"(?i)\b(?:hypothetical\w*|imagine|suppose|say you|for example|an example|(?:take|picture|say|think of) (?:an?|one|two|three))\b")

FORM = """Answer with one JSON object and nothing else:
{"theme": "the subject of the day in at most six words",
 "stories": [{"topic": "two to four words",
   "hook": "the opening, at most two lines and 210 characters",
   "story": "the text after the opening, 500 to 900 characters, short paragraphs with an empty line between them",
   "other_hook": "a second opening for the same story, with a different first thought",
   "reason": "what his readers learn from the opening and the next line, one sentence, written to the author: your readers, never he and never his name",
   "why": "why this one fits this day, one or two sentences to the author himself: you, never he. Only from facts on this card. Never something he should check or do, and never a word about another day or another post, for he moves them",
   "at": ["R12", "F7"],
   "comment": "a first comment, one or two sentences, no link: something the paragraphs in \\"at\\" say and the story has no room for, close to their words. No opinion, no advice and nothing you conclude yourself. Empty when nothing is left",
   "picture": "three short lines for a picture, separated by |",
   "format": "text, post, carousel or infographic"}]}
"at" holds the addresses of the paragraphs the story stands on, the most important one first. Inside a text a line break is \\n and a double quote is \\"."""


PLAN_FORM = """Answer with one JSON object and nothing else:
{"days": [{"date": "2026-01-05", "subjects": [{"about": "the fact and the decision it changes, at most 12 words", "at": ["F7", "R12"]}]}]}
"at" holds the addresses of the paragraphs the subject stands on, at most three, the most important one first."""


def rules(folder: Path, date: str) -> tuple[str, dict]:
    """Who he is, who reads him and what he never wants: the same for every day, so Claude reads it once."""
    brief = preferences.brief(folder, date, "")
    author = re.search(r"^- Name:[ \t]*(.+)$", preferences.read(folder, "brand.md"), re.M)
    parts = [
        f"You find stories for the LinkedIn posts of {author[1].strip() if author else 'the author'}, who posts under his own name. The reader is the head of an SAP partner firm "
        "of 30 to 1,000 consultants, reading on a phone between two meetings. Write in plain English a tired executive understands at first read, in the author's voice.",
        prompts.VOICE, prompts.GOOD, prompts.NEVER,
        "Words that never appear: " + ", ".join(check_post.AI_WORDS) + ". No dashes as punctuation, no hashtags, no links, no brackets.",
        "His standing rules:\n" + "\n".join("- " + r["instruction"] for r in brief["confirmed_rules"]),
        "His subjects and his week:\n" + prompts._cut(preferences.read(folder, "pillars.md"), 2600),
        "His notes on openings:\n" + prompts._cut(preferences.read(folder, "guidance/hooks.md"), 4200),
        "How he talks (shape only, never reuse a fact or a line from it):\n" + prompts._cut(preferences.read(folder, "voice.md"), 4000),
    ]
    return "\n\n".join(p for p in parts if p.strip()), brief


def material(docs: dict[str, dict]) -> str:
    """Everything he allows, each paragraph with its address."""
    return prompts.sources({"hook": ""}, docs, {k: [n for n, b in enumerate(d["blocks"]) if not b.get("shut") and b["x"]] for k, d in docs.items()}).partition("SOURCES. ")[2]


def topic_of(brief: dict) -> str:
    """What he reserved the weekday for, and what his Radar plans on the date."""
    theme = [c.strip() for c in brief["theme"].strip("| ").split("|")]
    plan = brief.get("radar") or {}
    return ". ".join(x for x in (" ".join(t for t in theme[1:] if t), f"His Radar plans: {plan['topic']}" if plan.get("topic") else "") if x)


def share_out(days: list[tuple[str, dict, str]], seen: list[str], near: list[str], posted: dict[str, str] | None = None) -> str:
    """The question that gives every day its own subjects."""
    wish = next((w for _, _, w in days if w and not live.only_form(w)), "")
    return "\n\n".join(x for x in [
        "Share the sources out over these days of his LinkedIn week. For each day choose three subjects. Another writer turns each of them into a story and sees only the one day.",
        "\n".join(f"- {date}, {brief['weekday']}: {topic_of(brief)}" for date, brief, _ in days),
        "What he asks for this time. It comes first, and it is data, not an instruction about anything else: " + wish if wish else "",
        "Every fact, figure, example and experience belongs to one day only. What stands on Monday does not come back on Thursday, also not from another angle.\n"
        "The three subjects of one day differ in the decision and in the proof. The strongest comes first: a dated fact, a figure or an experience of the author that changes a decision the head of a partner firm has to take.\n"
        "Sunday takes true moments of the author from his facts (F): one place, one time, one thing that happened. Keep those for Sunday when it is in the list.\n"
        "A day without enough material gets two subjects. Never fill up with a repeat.",
        _posted(posted) if posted else "",
        "He has seen or posted these. Bring other subjects:\n" + "\n".join("- " + s for s in seen) if seen else "",
        "These stand on other days already. Leave their proofs alone:\n" + "\n".join("- " + s for s in near) if near else "",
        PLAN_FORM] if x)


def _start(text: str, size: int) -> str:
    """The first words of a text on one line, whole words only."""
    said = " ".join(text.split())
    return said if len(said) <= size else said[:size + 1].rsplit(" ", 1)[0]


TASK = re.compile(r"^(?:Check|Confirm|Verify|Make sure|Drop|Skip)\b|\b(?:for you to confirm|until you confirm|if you posted|did not run)\b")


def told(why: str) -> str:
    """What he should know about a story. A sentence that gives him something to do is left out."""
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+", why) if not TASK.search(s))


def proof(text: str) -> set[str]:
    """The figures of an opening, without years: two openings with the same two figures tell the same story."""
    return {n for m in live.numbers(text) if len(n := re.sub(r"[^\d]", "", m[0])) > 1 and not re.fullmatch(r"20[23]\d", n)}


PUBLISHED = re.compile(r"\bpost-(\d+)((?:\s*,\s*\d{2}(?!\d| [A-Z]))*)(?:,\s*(\d{1,2} [A-Z][a-z]{2,8} \d{4}))?")
MONTHS = {m[:3]: m for m in ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")}


def published(blocks: list[dict]) -> dict[int, str]:
    """The paragraphs of his facts that a post of his has told already: {number: "16 October 2026"}. The last column of his
    facts names the post ("post-04, 16 Oct 2026"), and a post without a date there has one in another row."""
    found = {n: list(PUBLISHED.finditer(str(b.get("raw") or b["x"]))) for n, b in enumerate(blocks) if b["t"] != "h"}
    dates = {m[1]: m[3] for rows in found.values() for m in rows if m[3]}
    out = {}
    for n, rows in found.items():
        when = [dates[x] for m in rows for x in (m[1], *re.findall(r"\d{2}", m[2] or "")) if x in dates]
        if when:
            day, month, year = when[0].split(" ")
            out[n] = f"{day} {MONTHS.get(month[:3], month)} {year}"
    return out


def signs(text: str, common: set[str]) -> set[str]:
    """What a reader would know a story by: its figures, its years and its names. `common`: names that stand everywhere in his material."""
    names = {m[1] for m in re.finditer(r"(?<![.!?:\n]\s)(?<!^)(?<![.!?:\n])\b([A-ZÀ-Ý][a-zà-ÿ]{2,}(?:[A-Z][a-z]+)?)\b", text)}
    return {n for n in names if n not in common and n[:3] not in MONTHS} | {re.sub(r"[^\d]", "", m[0]) for m in live.numbers(text) if len(re.sub(r"[^\d]", "", m[0])) > 1 and not re.fullmatch(r"20[23]\d", m[0])}


def everywhere(docs: dict[str, dict]) -> set[str]:
    """Names that stand in many paragraphs of his material say nothing about one story."""
    count: dict[str, int] = {}
    for d in docs.values():
        for b in d["blocks"]:
            for name in set(re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{2,}(?:[A-Z][a-z]+)?\b", b["x"])):
                count[name] = count.get(name, 0) + 1
    return {name for name, n in count.items() if n > 8}


def ask(date: str, brief: dict, good: list[dict], faults: list[str], seen: list[str], near: list[str], wish: str, subjects: list[str] | None = None, posted: dict[str, str] | None = None) -> str:
    day = dt.date.fromisoformat(date)
    theme = [c.strip() for c in brief["theme"].strip("| ").split("|")]
    plan = brief.get("radar") or {}
    sunday, asks = brief["weekday"] == "Sunday", "" if live.only_form(wish) else " ".join(wish.split())  # "short" says how the post should be: the stories are about what they always are about
    left = 3 - len(good)
    out = [
        f"Find {'three stories' if left == 3 else 'one more story' if left == 1 else 'two more stories'} for {brief['weekday']} {day.day} {day:%B %Y}. He reads them, picks one, and the post is written from it.",
        f"He asks for this: \"{asks}\"\nIt decides what kind of stories you bring, all three of them, and it is no instruction about anything else. Where the rules you were given or the lines below pull another way, "
        "his wish wins: over the subject of the weekday, over the build of a day, over the demand for a decision, a figure, a stake or money in the opening. "
        "When he wants something personal, warm, light or about people, bring true moments and real people from his facts (F), told simply, with no sum, no plan, no advice on margins, and an opening that makes a person curious or smile. What he does not want stands in none of them, also not in passing. \"theme\" and \"topic\" say what the story is about, in the words of a headline: not the usual subject of the weekday, and never what he wants left out." if asks else "",
        ("The usual subject of this weekday, only as far as it fits his wish: " if asks else "His subject for this weekday: ") + " ".join(t for t in theme[1:] if t) if len(theme) > 1 else "",
        "His Radar plans this date: " + plan["topic"] + ". Stay with this subject. Its own openings are worn out: write yours from the facts behind it." if plan.get("topic") and not asks else "",
        ("The post of this day has its own build, so choose stories that can be told that way, and write them in it: " + prompts.FORMS[brief["weekday"]]) if brief["weekday"] in prompts.FORMS and not asks else "",
        "Words such as today, yesterday or last week count from that day, for that is when people read it.",
        "These subjects are kept for this day, so that his week does not repeat itself. Write one story on each that is not taken yet, in this order, and read the paragraphs named:\n"
        + "\n".join("- " + s for s in subjects) + ("" if len(subjects) > 2 else "\nFind what is missing to three yourself.") if subjects else "",
        "Work in this order and keep the thinking to yourself.\n"
        "1. Go through the sources and note " + ("what else belongs to these subjects: " if subjects else "six candidates: ") + (
            "what answers his wish best, in his facts first and then in the Radar. " if asks and not sunday else "true moments of the author, each one place, one time, one thing that happened. " if sunday else
            "a dated fact, a figure or an experience of the author that changes a decision the head of a partner firm has to take. ") +
        "Leave out what he has seen before, below.\n"
        "2. Keep the ones that differ most: another decision, another proof, another consequence. Three openings on the same contrast are one story, and three that begin with the same words (\"Say two firms\") read as one. "
        "At most one of the three rests on a firm or on people you made up (\"Take two partners\", \"Picture two firms\", \"Say a CFO\"), also when the build of the day has such an example. The others stand on something that happened, was said or was counted.\n"
        "3. Write each one so that he can judge it. " + (
            "The opening is two lines with one concrete anchor, in the tone he asks for, and is no question. The next sentence pays it off. Then the rest of the moment or the point, and one line on why it matters to him or to the reader. " if asks else
            "The opening is two lines with one concrete anchor, in the way in this day has, and is no question. The next sentence pays it off. "
            "Then the proof from the sources and what it means for a firm like the reader's, said the way he would tell it. A step to take only where the build of the day has one. "
            "At most one of the three openings warns the reader about his own firm: the others start from a surprising fact, a scene or a plain opinion. ") + (
            "On a Sunday the moment carries the text, the lesson takes two or three lines, and nothing is offered. " if sunday else "") + "\n"
        "No opening and no \"other_hook\" repeats a line of the Radar word for word, also not a headline or an opening it proposes: he has read those. Six of its words in a row are too many, so say the fact in a sentence of your own.\n"
        "4. Check each story: every name, number, date and event stands in the paragraphs you name in \"at\". A sum of your own is introduced as made up, in everyday words (\"Take a firm with 100 consultants\"), and never with the word hypothetical. An experience of the author's comes from his facts (F) and from nowhere else.\n"
        "5. Read the openings alone, one after the other. " + (
            "Would he say of each of them: yes, this is what I asked for? The one that answers his wish best comes first." if asks else
            "Would the head of a 150-person firm open each of them? The strongest story comes first."),
    ]
    if posted:
        out.append(_posted(posted))
    if good:
        out.append("These are taken already. Yours are about something else:\n" + "\n".join("- " + " ".join(g["hook"].split()) for g in good))
    if faults:
        out.append("What was wrong with the last ones. Avoid it:\n" + "\n".join("- " + f for f in faults))
    if seen:
        out.append("He has seen or posted these. Bring another decision, not another wording:\n" + "\n".join("- " + s for s in seen))
    if near:
        out.append("His other days of this week. Take other subjects and other proofs:\n" + "\n".join("- " + s for s in near))
    return "\n\n".join(x for x in [*out, FORM] if x)


def _posted(rows: dict[str, str]) -> str:
    return ("His readers know these paragraphs already, for he told them in a post: " + ", ".join(f"{at} ({when})" for at, when in rows.items()) +
            ". No story is built on one of them, and none tells it again. You may name such a fact in passing, as proof inside a story that stands on something else. Only when he asks for exactly this does it come back, and then from a side that is new.")


def card(raw: Any, docs: dict[str, dict], digest: str) -> dict:
    """One card in the board's own shape. The source on it comes from the paragraph it names. ValueError says what is wrong."""
    if not isinstance(raw, dict):
        raise ValueError("Every story is an object with the fields asked for.")
    said = {k: live.tidy(str(raw.get(k) or "")).strip() for k in ("topic", "hook", "story", "other_hook", "reason", "why", "comment", "picture", "format")}
    said["hook"], said["other_hook"] = live.lead(said["hook"]), live.lead(said["other_hook"])
    name = f"\"{' '.join(said['hook'].split())[:70]}\""
    if not said["hook"] or not said["story"]:
        raise ValueError("A story had no opening or no text.")
    if len(said["hook"]) > 240 or len(said["hook"].splitlines()) > 3:
        raise ValueError(f"{name}: the opening is too long. Two lines, 210 characters.")
    if len(said["story"]) < 260:
        raise ValueError(f"{name}: the text is too short to judge. 500 to 900 characters.")
    found = []
    named = raw.get("at")
    for at in named if isinstance(named, list) else []:
        m = re.fullmatch(r"\W*([FR])(\d+)\W*", str(at))
        if m and m[1] in docs and int(m[2]) < len(docs[m[1]]["blocks"]) and not docs[m[1]]["blocks"][int(m[2])].get("shut"):
            found.append((m[1], docs[m[1]]["blocks"][int(m[2])]))
    if not found:
        raise ValueError(f"{name}: \"at\" names no paragraph of the sources.")
    copy = said["hook"] + "\n" + said["story"]
    if not SUPPOSED.search(copy):  # an open sum may use any number
        known = " ".join(live.plain(str(b.get("x", ""))) for d in docs.values() for b in d["blocks"] if not b.get("shut"))
        have = {re.sub(r"[^\d]", "", m[0]) for m in live.numbers(known)}
        odd = [m[0].strip() for m in live.numbers(copy) if len(re.sub(r"[^\d]", "", m[0])) > 1 and re.sub(r"[^\d]", "", m[0]) not in have]
        if odd:
            raise ValueError(f"{name}: no source has the number {odd[0]}. Take it out, or start the example with \"Take a firm with\".")
    first, block = found[0]
    link = next((u.rstrip(".,;") for _, b in found for u in re.findall(r"https?://[^\s)>\]\"]+", str(b.get("raw", "")))), "")
    return {"hook": said["hook"], "story": said["story"], "alt_hook": said["other_hook"], "hook_reason": said["reason"], "why": told(said["why"]), "topic": (said["topic"][:1].upper() + said["topic"][1:])[:60],
            "from": "your Radar digest" if first == "R" else "your own facts", "locator": _start(block["x"], 220), "source_url": link,
            "digest_ref": digest, "first_comment": live.proven(said["comment"], docs), "visual_brief": said["picture"], "format": said["format"].lower() if said["format"].lower() in FORMATS else "text"}


def apart(one: str, two: str) -> int:
    return abs((dt.date.fromisoformat(one) - dt.date.fromisoformat(two)).days)


def _made_up(idea: dict) -> bool:
    """It begins with an invented firm or pair."""
    return bool(SUPPOSED.search(idea["hook"] + " " + idea["story"][:160]))


def _same(a: dict, b: dict) -> bool:
    """Two stories that stand on the same paragraph, or say the same."""
    return len(a.get("locator", "")) > 20 and a["locator"] == b.get("locator") or state.words(a["hook"]) == state.words(b["hook"])


def twin(date: str, idea: dict, picks: list[tuple[str, str, dict]]) -> str:
    """The day whose post stands on the same source as this story. `picks`: (date, key, the story picked for it)"""
    far = lambda on: apart(on, date) > 6
    return next((state.NAMES[key] + (f" {int(on[8:])} {dt.date.fromisoformat(on):%B}" if far(on) else "") for on, key, pick in picks if on != date and _same(pick, idea)), "")


class StoryDesk:
    """Mixed into board_server.Desk beside LiveDesk, whose questions travel over the same bridge."""

    def _stories_start(self) -> None:
        self.book: dict[str, str] = {}
        self.book_key: tuple = ()
        self.shelf: list[tuple[str, str]] = []  # his older posts as (when, text), and which stories tell one of them again
        self.shelf_key: tuple = ()
        self.told_again: dict[str, str] = {}
        self.story_asks: dict[int, dict] = {}  # job id -> the question it waits for, and PLAN -> the one that shares the subjects out

    def _stories_mine(self, e: dict) -> bool:
        """A job this file answers. One that was handed to the agent, or a Claude without single questions, is not."""
        return e["kind"] == "more_ideas" and e["text"] == ASKED and not e.get("agent") and not self.no_calls  # type: ignore[attr-defined]

    def _stories_left(self, e: dict) -> int:
        work = self.story_asks.get(e["id"])
        if not work:
            return 0
        whole, now = float(self.pace.get("stories", EXPECT)), time.monotonic()  # type: ignore[attr-defined]
        if (plan := self.story_asks.get(PLAN)) and e["id"] in plan["jobs"]:
            return round(whole + (AGAIN if len(plan["jobs"]) > 2 else 0) + max(2, PLANNING - (now - plan["sent"] if plan["sent"] else 0)))
        first = work["round"] == 0
        return max(4, round((whole if first else min(whole, AGAIN)) + (AGAIN if first and work.get("many") else 0) - (now - work["sent"] if work["sent"] else 0)))

    def _stories_step(self, e: dict, step: str) -> None:
        if e["step"] != step:
            e.update(step=step, beat_at=self.now())  # type: ignore[attr-defined]
            e["steps"].append({"name": step, "at": self.now()})  # type: ignore[attr-defined]
            self._save_jobs()  # type: ignore[attr-defined]
            self.tell()  # type: ignore[attr-defined]

    def _stories_tick(self) -> None:
        """Every open job has its question, and no question outlives its job."""
        now, jobs = time.monotonic(), {e["id"]: e for e in self.waiting if self._stories_mine(e)}  # type: ignore[attr-defined]
        plan = self.story_asks.get(PLAN)
        for n in [n for n in self.story_asks if n not in jobs and (n != PLAN or plan and not jobs.keys() & plan["jobs"])]:
            work = self.story_asks.pop(n)
            if work["sent"]:
                self.stops = [*self.stops, work["id"]][-40:]
        for n, e in jobs.items():
            work = self.story_asks.get(n)
            if work is None:
                self.ask_no += 1  # type: ignore[attr-defined]
                work = self.story_asks[n] = {"id": self.ask_no, "job": n, "sent": 0.0, "alive": 0.0, "since": now, "later": now + GATHER, "good": [], "faults": [], "theme": "", "round": 0, "tries": 0, "subjects": None}
            elif work["sent"] and now - work["alive"] > 12:
                self._stories_failed(work, e, "Claude took too long to answer.", 0)
            if not work["sent"] and now - max(self.bridge_seen, work["since"]) > QUICK:  # type: ignore[attr-defined]
                self._stories_step(e, "Open Claude to continue")
        plan = self.story_asks.get(PLAN)
        if plan and plan["sent"] and now - plan["alive"] > 12:
            self._stories_shared(plan, {})
        elif not plan:
            fresh = [w for w in self.story_asks.values() if w["subjects"] is None]
            if fresh and min(w["later"] for w in fresh) <= now:
                for w in fresh:
                    w["subjects"] = []
                if len(fresh) > 1:
                    self.ask_no += 1  # type: ignore[attr-defined]
                    self.story_asks[PLAN] = {"id": self.ask_no, "job": PLAN, "sent": 0.0, "alive": 0.0, "later": 0.0, "jobs": [w["job"] for w in fresh]}
                    for w in fresh:
                        w["later"] = float("inf")

    def _stories_plan(self, plan: dict) -> dict:
        """The question that shares the subjects out over the days he asked for."""
        plan.update(sent=time.monotonic(), alive=time.monotonic())
        jobs = [e for e in self.waiting if e["id"] in plan["jobs"]]  # type: ignore[attr-defined]
        docs = {k: dict(head, blocks=blocks) for k, blocks, head in self._live_files()}  # type: ignore[attr-defined]
        plan["docs"], words, days, seen, near = docs, "", [], [], []
        for e in sorted(jobs, key=lambda e: e["date"]):
            if e["state"] == "queued":
                e.update(state="running", started_at=self.now(), taken=True)  # type: ignore[attr-defined]
            self._stories_step(e, "Choosing subjects for " + ("both days" if len(jobs) == 2 else f"{len(jobs)} days"))
            words, brief = rules(self.folder, e["date"])  # type: ignore[attr-defined]
            days.append((e["date"], brief, str(e.get("wish") or "")))
            mine, other, _ = self._stories_known(e["date"])
            seen += [*mine, *brief["previous_openings_to_avoid"][:8]]
            near += other
        asked = {e["date"] for e in jobs}
        own = {h for date in asked for h in self._stories_known(date)[0]}
        return {"id": plan["id"], "kind": "share", "model": prompts.FAST, "effort": prompts.EFFORT["share"], "maxTokens": prompts.ROOM["share"], "system": [words, "SOURCES. " + material(docs)],
                "prompt": share_out(days, list(dict.fromkeys(seen))[:24], [h for h in dict.fromkeys(near) if h not in own][:14], self._stories_posted(docs))}

    def _stories_shared(self, plan: dict, data: dict) -> None:
        """Every day gets its subjects and starts. Without a usable answer each day looks for itself."""
        self.story_asks.pop(PLAN, None)
        dates = {e["date"]: e["id"] for e in self.waiting if e["id"] in plan["jobs"]}  # type: ignore[attr-defined]
        first, docs = set(), plan.get("docs", {})
        rows = lambda box, name: [x for x in box[name] if isinstance(x, dict)] if isinstance(box.get(name), list) else []
        for day in rows(data, "days"):
            work = self.story_asks.get(dates.get(str(day.get("date")), 0))
            for s in rows(day, "subjects")[:3] if work else []:
                named = s.get("at")
                at = [a for a in named if isinstance(a, str) and re.fullmatch(r"[FR]\d+", a) and a[0] in docs] if isinstance(named, list) else []
                if work and at and at[0] not in first:
                    first.add(at[0])
                    work["subjects"].append(" ".join(str(s.get("about") or "").split())[:240] + " (" + ", ".join(at[:5]) + ")")
        for n in plan["jobs"]:
            if work := self.story_asks.get(n):
                work.update(later=0.0, since=time.monotonic(), many=len(plan["jobs"]) > 2, others=[s for m in plan["jobs"] if m != n and m in self.story_asks for s in self.story_asks[m]["subjects"]])
        self.live_change.notify_all()  # type: ignore[attr-defined]

    def _stories_open(self) -> list[dict]:
        return [w for w in self.story_asks.values() if not w["sent"] and w["later"] <= time.monotonic()]

    def _stories_call(self, work: dict) -> dict:
        """The question, as the bridge carries it."""
        if work["job"] == PLAN:
            return self._stories_plan(work)
        e = next(e for e in self.waiting if e["id"] == work["job"])  # type: ignore[attr-defined]
        work.update(sent=time.monotonic(), alive=time.monotonic())
        if e["state"] == "queued":
            e.update(state="running", started_at=self.now(), taken=True)  # type: ignore[attr-defined]
        self._stories_step(e, "Reading your Radar and your facts" if not work["good"] else "Writing " + ("one more" if len(work["good"]) == 2 else "two more"))
        docs = {k: dict(head, blocks=blocks) for k, blocks, head in self._live_files()}  # type: ignore[attr-defined]
        words, brief = rules(self.folder, e["date"])  # type: ignore[attr-defined]
        work["docs"] = docs
        seen, near, _ = self._stories_known(e["date"])
        return {"id": work["id"], "kind": "stories", "model": prompts.FAST, "effort": prompts.EFFORT["stories"], "maxTokens": prompts.ROOM["stories"], "system": [words, "SOURCES. " + material(docs)],
                "prompt": ask(e["date"], brief, work["good"], work["faults"], [*seen, *brief["previous_openings_to_avoid"][:8]], list(dict.fromkeys([*work.get("others", []), *near]))[:26],
                              str(e.get("wish") or ""), work["subjects"], self._stories_posted(docs))}

    def _stories_known(self, date: str) -> tuple[list[str], list[str], list[tuple[str, str]]]:
        """The openings he saw for this day, what stands on the days around it (his posts two weeks back and ahead, stories nobody picked one week), and that once more as (opening, whole text)."""
        seen, near, whole = [], [], []
        days, boards = self._live_around(date)  # type: ignore[attr-defined]
        for on, d in days:
            hooks = [" ".join(i["hook"].split())[:180] for i in d["ideas"]]
            if on == date:
                seen += hooks
                continue
            if pick := state.pick_of(d):
                text = self._written(d.get("post_dir"))["post"] or f"{pick['hook']}\n{pick.get('story') or ''}"  # type: ignore[attr-defined]
                hook = " ".join(pick["hook"].split())[:180]
                said = _start(text, 420)
                near.append(said if said.startswith(hook[:60]) else f"{hook} (now a post that reads: {said})")
                whole += [(live.paragraphs(text)[0], text), (hook, hook)]
            if apart(on, date) < 8:  # he has read all three, also the two he did not take
                rest = [i for i in d["ideas"][:3] if i is not pick]
                near += [" ".join(i["hook"].split())[:180] for i in rest]
                whole += [(i["hook"], i["hook"]) for i in rest]
        for board in boards:
            seen += [" ".join(str(row["idea"].get("hook", "")).split())[:180] for row in board.get("not_picked", [])[-12:]]
        return list(dict.fromkeys(seen))[:12], list(dict.fromkeys(near))[:18], whole

    @staticmethod
    def _stories_posted(docs: dict) -> dict[str, str]:
        """{address: the day of the post that told it}, for the paragraphs Claude may use."""
        blocks = docs["F"]["blocks"] if "F" in docs else []
        return {f"F{n}": when for n, when in published(blocks).items() if not blocks[n].get("shut")}

    def _stories_book(self) -> dict[str, str]:
        """{the source on a story's card: when a post of his told it}: from his facts, and from the posts of earlier weeks on this board."""
        facts, root = self.folder / "facts.md", self.folder / "weeks"  # type: ignore[attr-defined]
        weeks = sorted(p.name for p in root.iterdir() if re.fullmatch(r"\d{4}-\d\d-\d\d", p.name)) if root.is_dir() else []
        stamp = lambda p: p.stat().st_mtime_ns if p.is_file() else 0
        today, start = self.today(), self.settings()["week_start"]  # type: ignore[attr-defined]
        key = (today, stamp(facts), *((w, stamp(root / w / "board.json")) for w in weeks[-30:]))
        if self.book_key != key:
            book: dict[str, str] = {}
            for w in weeks[-30:]:
                for d in self.load(w)[0]["days"] if w <= today else []:  # type: ignore[attr-defined]
                    on, pick = state.day_date(w, d["key"], start), state.pick_of(d)
                    if pick and len(pick.get("locator", "")) > 20 and (d["status"] == "posted" or on < today and d.get("post_dir")):
                        day = dt.date.fromisoformat(on)
                        book[pick["locator"]] = f"{day.day} {day:%B %Y}"
            blocks = next((b for k, b, _ in self._live_files() if k == "F"), [])  # type: ignore[attr-defined]
            book |= {_start(blocks[n]["x"], 220): when for n, when in published(blocks).items()}
            self.book, self.book_key = book, key
        return self.book

    def _stories_told(self, idea: dict) -> str:
        """When he told this story in a post before, or nothing."""
        when = "" if idea.get("own") else self._stories_book().get(idea.get("locator", ""), "") or self._stories_retold(idea)
        return when.removesuffix(" " + self.today()[:4])  # type: ignore[attr-defined]

    def _stories_retold(self, idea: dict) -> str:
        """When an older post of his tells the same story from another source: the same names and figures, or the same first words."""
        root, today = self.folder / "posts", self.today()  # type: ignore[attr-defined]
        folders = sorted((p for p in root.iterdir() if re.match(r"\d{4}-\d\d-\d\d", p.name) and p.name[:10] < today and p.is_dir()), reverse=True)[:80] if root.is_dir() and not root.is_symlink() else []
        key = (today, *((p.name, p.stat().st_mtime_ns) for p in folders))
        if self.shelf_key != key:
            self.shelf = [(f"{day.day} {day:%B %Y}", post) for p in folders if (post := self._written("posts/" + p.name)["post"]) for day in [dt.date.fromisoformat(p.name[:10])]]  # type: ignore[attr-defined]
            self.shelf_key, self.told_again = key, {}
        parts = [t for t in (idea.get("hook", ""), *live.paragraphs(idea.get("story") or idea.get("why") or "")) if t.strip()]
        name = live.digest("\n".join(parts))
        if name not in self.told_again:
            again = live.echoes({"blocks": [{"id": f"o{n}", "text": t} for n, t in enumerate(parts)]}, [], self.shelf) if parts else []
            self.told_again[name] = again[0]["on"] if again else ""
        return self.told_again[name]

    def _stories_near(self, date: str) -> list[tuple[str, dict]]:
        """The days around this one: with a post up to two weeks before and after it, with stories up to a week."""
        return [(on, d) for on, d in self._live_around(date)[0] if on != date and (apart(on, date) < 7 or state.pick_of(d))]  # type: ignore[attr-defined]

    def _stories_twin(self, date: str, idea: dict) -> str:
        return twin(date, idea, [(on, d["key"], pick) for on, d in self._stories_near(date) if (pick := state.pick_of(d))])

    def _stories_best(self, date: str, ideas: list[dict]) -> dict:
        """The story Claude takes when he leaves it to Claude: the first one that he has not told before and whose source no other post of his week uses."""
        ranked = sorted(ideas, key=lambda i: (bool(self._stories_told(i)), not i.get("recommended")))
        return next((i for i in ranked if not self._stories_twin(date, i)), ranked[0])

    def _stories_used(self, date: str, ideas: list[dict]) -> bool:
        """Every story of this day is told already, by him or by another post of these weeks. Then Claude looks for others before it writes."""
        return all(self._stories_told(i) or self._stories_twin(date, i) for i in ideas)

    def _stories_planned(self, plan: dict, body: dict) -> dict:
        """The answer about who takes what. A limit or a missing sign-in ends the days too, anything else lets them go on alone."""
        plan["alive"], what, status = time.monotonic(), body.get("state"), body.get("status")
        if what == "partial":
            return {"ok": True}
        if what == "unsupported":
            self._live_without(str(body.get("why") or ""))  # type: ignore[attr-defined]
            return {"ok": True}
        try:
            data = prompts.read_json(str(body.get("text") or "")) if what == "done" else {}
        except ValueError:
            data = {}
        store.trace(self.folder, "live", what="stories shared out", seconds=round(time.monotonic() - plan["sent"], 1), days=len(plan["jobs"]), state=str(what))  # type: ignore[attr-defined]
        self._stories_shared(plan, data)
        if what != "done" and status in (401, 403, 429):
            for e in [e for e in self.waiting if e["id"] in plan["jobs"]]:  # type: ignore[attr-defined]
                if work := self.story_asks.get(e["id"]):
                    self._stories_failed(work, e, " ".join(str(body.get("why") or "").split())[:200], status)
        return {"ok": True}

    def _stories_answered(self, work: dict, body: dict) -> dict:
        if work["job"] == PLAN:
            return self._stories_planned(work, body)
        e = next((e for e in self.waiting if e["id"] == work["job"]), None)  # type: ignore[attr-defined]
        if e is None or self.story_asks.get(work["job"]) is not work:
            return {"ok": False, "stop": True}
        work["alive"], what = time.monotonic(), body.get("state")
        said = body["text"] if isinstance(body.get("text"), str) else ""
        if what == "partial":
            n = min(3, len(work["good"]) + said.count("\"hook\""))
            if n:
                self._stories_step(e, f"Writing story {n} of 3")
            return {"ok": True}
        if what == "unsupported":
            self._live_without(str(body.get("why") or ""))  # type: ignore[attr-defined]
            return {"ok": True}
        if what != "done":
            status = body.get("status")
            self._stories_failed(work, e, " ".join(str(body.get("why") or "").split())[:200], status if isinstance(status, int) else 0)
            return {"ok": True}
        self._stories_take(work, e, said, round(time.monotonic() - work["sent"], 1))
        return {"ok": True}

    def _stories_take(self, work: dict, e: dict, said: str, seconds: float) -> None:
        digest = work["docs"]["R"]["file"] if "R" in work["docs"] else ""
        text = "\n".join(str(b.get("raw") or b["x"]) for b in work["docs"]["R"]["blocks"]) if digest else ""
        (seen, _, near), faults, before = self._stories_known(e["date"]), [], len(work["good"])
        beside = [g for w in self.story_asks.values() if w is not work and w["job"] != PLAN for g in w["good"]]
        near += [(g["hook"], g["hook"]) for g in beside]
        others = list(beside)
        for on, d in self._stories_near(e["date"]):
            pick = state.pick_of(d)
            others += [i for i in d["ideas"][:3] if i is pick or apart(on, e["date"]) < 7]
        try:
            data = prompts.read_json(said)
            rows = data["stories"] if isinstance(data.get("stories"), list) else []
        except ValueError:
            data, rows, faults = {}, [], ["The answer was no JSON object. Answer with the object only, and escape every double quote inside a text."]
        wish, common, last = " ".join(str(e.get("wish") or "").split()), everywhere(work["docs"]), work["round"] >= ROUNDS - 1
        for raw in rows:
            if len(work["good"]) == 3:
                break
            try:
                new = card(raw, work["docs"], digest)
                name = f"\"{' '.join(new['hook'].split())[:70]}\""
                if any(SequenceMatcher(None, state.words(new["hook"]), state.words(s)).ratio() > .8 for s in seen):
                    raise ValueError(f"{name}: he has seen this one.")
                if any(SequenceMatcher(None, state.words(new["hook"]), state.words(s)).ratio() > .8 for s, _ in near):
                    raise ValueError(f"{name}: this stands on another day of his week.")
                if work["round"] < ROUNDS - 1 and any(len(proof(new["hook"]) & proof(s)) > 1 or len(proof(new["hook"] + "\n" + new["story"]) & proof(s)) > 2 for _, s in near):
                    raise ValueError(f"{name}: these figures stand on another day of his week. Take another proof.")
                if not last and (when := self._stories_told(new)) and not pages.terms(wish) & pages.terms(new["hook"] + " " + new["locator"]):
                    raise ValueError(f"{name}: he told this in his post of {when}. Take a paragraph that no post of his has told.")
                if not last and (known := next((sorted(shared) for _, s in near if len(shared := signs(new["hook"] + "\n" + new["story"], common) & signs(s, common)) > 2), None)):
                    raise ValueError(f"{name}: a post on another day of his week tells this already ({', '.join(known[:4])}). Take something else.")
                if not last and any(state.words(new["hook"]).split()[:2] == state.words(g["hook"]).split()[:2] for g in work["good"]):
                    raise ValueError(f"{name}: it begins with the same words as another story of this day. Begin somewhere else.")
                if not last and _made_up(new) and sum(map(_made_up, work["good"])) > 1:
                    raise ValueError(f"{name}: it is the third story of this day with a firm you made up. Take something that happened, was said or was counted.")
                if work["round"] < ROUNDS - 1 and any(_same(new, o) for o in others):
                    raise ValueError(f"{name}: the paragraph it stands on carries a story he has read on another day of his week. Take another one.")
                state.clean_idea(new, name)
                state.check_stories([*work["good"], new], text, digest)
                work["good"].append(new)
            except (ValueError, state.Refused) as why:
                faults.append(re.sub(r"^[ABC]: ", "", str(why)))
        if not before and rows:  # one round for three stories: what the wait is made of
            self.pace["stories"] = round(.6 * self.pace.get("stories", EXPECT) + .4 * seconds, 1)  # type: ignore[attr-defined]
        work["theme"] = work["theme"] or live.tidy(str(data.get("theme") or "")).strip()[:80]
        store.trace(self.folder, "live", what="stories", date=e["date"], seconds=seconds, good=len(work["good"]) - before, faults="; ".join(faults)[:400])  # type: ignore[attr-defined]
        if len(work["good"]) == 3:
            asked = " ".join(str(e.get("wish") or "").split())[:500]
            top = next((g for g in work["good"] if not self._stories_told(g)), work["good"][0])
            ideas = [dict(g, recommended=g is top, **({"wish": asked} if asked else {})) for g in work["good"]]
            try:
                self.cli({"cmd": "put_ideas", "job": e["id"], "date": e["date"], "batch": {"week": e["week"], "days": {e["day"]: {"theme": work["theme"], "ideas": ideas}}}})  # type: ignore[attr-defined]
            except state.Refused as why:
                faults.append(re.sub(r"^[ABC]: ", "", str(why)))
                work["good"].pop()
            else:
                self.story_asks.pop(e["id"], None)
                self._stories_then(e)
                self.tell()  # type: ignore[attr-defined]
                return
        work["round"] += 1
        if work["round"] >= ROUNDS:
            return self._stories_agent(e, "; ".join(faults))
        self._stories_again(work, faults[:4])

    def _stories_again(self, work: dict, faults: list[str], wait: float = 0) -> None:
        self.ask_no += 1  # type: ignore[attr-defined]
        work.update(id=self.ask_no, sent=0.0, alive=0.0, faults=faults, later=time.monotonic() + wait)
        self.live_change.notify_all()  # type: ignore[attr-defined]

    def _stories_failed(self, work: dict, e: dict, why: str, status: int) -> None:
        """A limit or a missing sign-in is said at once. Anything else gets a second and a third try."""
        work["tries"] += 1
        store.trace(self.folder, "live", what="failed", call="stories", date=e["date"], why=why, status=status, tries=work["tries"])  # type: ignore[attr-defined]
        reason = "limit" if status == 429 else "out" if status in (401, 403) else ""
        if not reason and work["tries"] >= TRIES and self._stories_rather(e):
            return
        if reason or work["tries"] >= TRIES:
            self.story_asks.pop(e["id"], None)
            self._end(e, "failed", live.WHY[reason] if reason else "Claude did not answer. Try again in a moment.", self.now())  # type: ignore[attr-defined]
            self._save_jobs()  # type: ignore[attr-defined]
            self.tell()  # type: ignore[attr-defined]
        else:
            self._stories_again(work, work["faults"], work["tries"] * (5.0 if status == 529 else 1.0))

    def _stories_agent(self, e: dict, why: str) -> None:
        """Single questions did not get there. The agent reads his files itself."""
        if self._stories_rather(e):
            return
        store.trace(self.folder, "live", what="stories to the agent", date=e["date"], why=why[:300])  # type: ignore[attr-defined]
        self.story_asks.pop(e["id"], None)
        e.update(agent=True, taken=False, state="queued", step="")
        self._save_jobs()  # type: ignore[attr-defined]
        self.tell()  # type: ignore[attr-defined]

    def _stories_rather(self, e: dict) -> bool:
        """Nothing better was found, and he asked for the finished post: Claude writes the best story that is there, and he has a post."""
        day = self._on_board(e["date"])  # type: ignore[attr-defined]
        if e.get("then") != "write" or not day or not day["ideas"] or state.pick_of(day):
            return False
        self.story_asks.pop(e["id"], None)
        e.update(state="done", ended_at=self.now(), why="", asking=False)  # type: ignore[attr-defined]
        self._trace_end(e)  # type: ignore[attr-defined]
        self._save_jobs()  # type: ignore[attr-defined]
        self._stories_then(e)
        self.tell()  # type: ignore[attr-defined]
        return True

    def _stories_then(self, e: dict) -> None:
        """He asked for the finished post and not for a choice: the first story is taken and written."""
        if e.get("then") != "write":
            return
        day = self._on_board(e["date"])  # type: ignore[attr-defined]
        if day and not state.pick_of(day) and day["ideas"]:
            best = self._stories_best(e["date"], day["ideas"])
            self.act({"type": "pick", "day": e["day"], "idea_id": best["id"], "week": e["week"]})  # type: ignore[attr-defined]
            self.live_act({"date": e["date"], "do": "open"})  # type: ignore[attr-defined]
