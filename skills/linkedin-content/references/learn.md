# Stage C: learn

Capture happens as he speaks. Consolidation runs in the chat at the end of a session: when he says he is done, or asks "what did you learn?". It never interrupts a pick and has no page; nothing about it is shown on the pages. Modelled on Claude Code's memory consolidation and the Hermes agent's memory review: capture everything raw while awake, consolidate once, with approval, with a backup.

## Capture (every stage, as it happens)

Every pick, change, remark and rejected set goes to `journal.md` the moment he says it, in this form:

`- <date> · <week or post slug> · <plan | text | visual | package | learn> · <pick | change | remark | reject-set> · > "<his words, verbatim>" · learned: no`

Quote him. Never paraphrase him in the journal; a paraphrase is your reading, and the Learn stage would then learn from you, not from him. A pick with no words is recorded as `> "2"`. A rejected set of three is one line, `reject-set`, with his reason quoted.

## After every post: run.json and lessons.md

Learning has two halves. His rules change only with his yes (below). The skill's own habits change after every post, without asking, because they are about the skill's work, not his voice.

Write `posts/<date>-<slug>/run.json` when the post is packed, every number from the files it came from (`critique-b1.md`, `critique.md`, the refining rounds, `journal.md`):

```json
{"date": "2026-11-09", "post": "2026-11-09-ceo-roles", "day": "Mon", "stand_in": false,
 "picks": {"idea": {"picked": 1, "recommended": 1}, "draft": {"picked": 1, "recommended": 1, "shape": "three tests as a list"},
           "visual": {"picked": 1, "recommended": 1, "format": "infographic", "layout": "checklist"}},
 "scores": {"first": {"total": 7.5, "bar": 7, "parts": {"the topic": 7, "the opening line": 7}},
            "final": {"total": 7.2, "bar": 7, "parts": {"the topic": 7, "the opening line": 8}}},
 "humanizer": [{"kind": "x-not-y", "text": "Pay for reuse, not for creation."}],
 "facts_open": ["the owner test"], "visual_fixes": [{"check": "density", "note": "seven rows on a carousel page"}],
 "comments": ["his comment, verbatim"], "rounds": 2}
```

Humanizer kinds: `x-not-y`, `tag-ending`, `ai-word`, `dash`, `fragment`, `cliffhanger`. Score parts use the six plain names ("the topic", "the opening line", "the middle", "the closing question", "the wording", "how shareable it is"). `stand_in: true` marks a run where someone else picked for him.

Then run `python3 <skill>/scripts/learn.py <folder> --write`. It rewrites `lessons.md` from the last eight posts: the parts averaging under his bar, the tells found on two or more posts (marked "Avoid them while drafting"), visual checks that needed a fix, facts open on two or more posts, how often he picks the recommendation and what he picks instead, his latest comments, and the remarks waiting for his yes. When the folder holds fewer than eight `run.json` files and `lessons.md` already covers more posts than that, the earlier lessons stay under "Kept from earlier posts" until eight recorded posts exist. The writer reads it before every post (`references/writing.md`). It is never shown to him as a page; the chat at the end of a session lists only what waits for his yes.

## His numbers

When he gives a post's numbers (the after-posting form, a screenshot, or typed), write them to that post's `run.json` as `"results": {"impressions": 0, "reactions": 0, "comments": 0, "reposts": 0}` (only the ones he gave) and the opening line as `"hook"`, then run `learn.py --write`. `lessons.md` then ranks the posts by what readers did (comments count twice, reposts three times), so the writer copies what worked for his readers, not only what he picked.

## Consolidate

1. Read every `learned: no` line in `journal.md`, and every `bench.md` entry since the last learn.
2. Group them. Look for: the same remark twice ("shorter", "too salesy", a word he struck twice); an explicit "always" or "never"; a fact about himself (a year, a role, a number, a story) that is not in `facts.md`; a pick pattern (he chose the story shape three times out of four; he rejected every question hook).
3. For each group, propose one of:
   - new rule, with the two journal lines (or the one "always/never") it comes from;
   - stronger rule: an existing `R` line plus the new evidence;
   - retire a rule: an existing `R` line he has now contradicted, shown with both quotes;
   - new fact for `facts.md`, with the quote and date as its source, under its "in session" section (the newest `## From …, in session` heading; make one with today's date when there is none);
   - new gotcha for `gotchas.md`: his words, a bad and a good example from this session.
4. One remark changes one post, not the rules. A rule needs two signals, or his explicit always or never. Say when a signal is still single: "noted once; not a rule yet".
5. Show him the proposals in the chat as a numbered list, each in two lines: the rule or fact as it would be written, and the quotes it comes from. Then one line for what was noted once and is not a proposal yet. Nothing else. Stop.

## His answer

- "Yes to 1 and 3, no to 2": copy `rules.md` to `rules.md.bak` (overwrite the previous backup), append the accepted lines to section 3 of `rules.md` in the `R<nn>` form with `source: > "<quote>" (<post>, <date>)`, append facts to `facts.md`, gotchas to `gotchas.md`. Mark every journal line used as `learned: <date>`, including the ones behind a "no" (they were considered; a later signal may revive them).
- "Not that one, I meant X": rewrite the proposal with his words and show it again.
- A retired rule is not deleted: its line moves under "## Retired" at the end of `rules.md` with the date and quote.

## Caps and honesty

`rules.md` is capped at about 2,500 words. Over the cap, merge or retire before adding, and show the merge. A rule never changes silently: old line and new line are shown side by side before the write. If `journal.md` has no `learned: no` lines, say "nothing new to learn" and stop.
