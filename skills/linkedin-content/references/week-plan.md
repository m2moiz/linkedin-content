# Stage A: plan the week

With the week board open, the whole week is planned in one pass and saved to the board: follow `references/board.md`, sections "Plan the week" and "One day again". Reading the sources (section 1), what an idea is (section 2) and the week file (section 5) apply as written here. The direction page and the day by day stops (sections 3 and 4) apply only without a board, and to "just one post". Sunday is a normal posting day whenever the board's Days setting includes it.

"Plan next week", "plan this week", "plan the rest of the week". Once per week, when he asks. Target: ten minutes of his time, one day on screen at a time.

## 0. Which days

Work out the days from today's date, never by hand: run `python3 <skill>/scripts/week_days.py --folder <LinkedIn folder>` and use its labels and dates as they are. Whatever day he starts on, the plan fits it:

- `ask` is true (Monday to Thursday, this week not planned yet): one question before anything else, with the host's question tool, rest of this week first, labels from the script. If he already said "this week", "rest of the week" or named next week's dates, take that and do not ask; "plan next week" is his everyday phrase, so it still gets the question on those days.
- `ask` is false: Friday to Sunday, or this week already planned: plan next week, no question. If this week's file has a day without a pick, resume that first ("plan next week" resumes, section 4).
- Rest of this week: the week file is this week's (`this_week.file`); the direction page, the rail and the week file list only the days left, from tomorrow. Today and earlier days are not planned and not shown. The week check applies to the days there are: no format twice, no source twice, as many funnel stages as the days allow (two days: top and middle or bottom, not both the same).
- Next week after a part week: plan it whole, as usual.
- "Finish this week's plan" (the This week page's button for a half-planned week): the direction in `weeks/<this monday>/direction.html` stands, with any change he made to it (read `journal.md`); do not ask "this week or next" and do not write a new direction. Go straight to the first day without a pick (section 4).
- `planned_next_week` is true: the choice is "rest of this week" or "carry on with next week" (resume at its first day without a pick), never a fresh plan of a week he already planned. A later week file in `weeks/` with days left to pick is offered the same way.
- "Just one post", or "next post" with no planned day left: one post for `next_day`. No direction page and no question: that day's three ideas page straight away (section 4), a week file with that one row, then stage B.

## 1. Read

Read in this order, and only this much:

1. `radar/`: the newest `digest_linkedin_radar_*.md`. Page 1 (his own posts' results, the fortnight table), then Part 2 for the target week only, then the Part 1 tables (1A, 1B, patterns), not the per-post analyses. Do not read LinkedIn.
   - More than 10 days old: say so at the top, and make "Run my Radar first" the first option of the question under the direction page, before "Go". If he chooses it, stop; "plan next week" after his new digest starts again.
   - Plan window does not reach the target week (the digest plans a fortnight; the week he asks for may be after it): say so in one line, then build from the digest's unposted ideas, its Part 1 signals and his files. Never from guesses about what happened since.
2. `inbox/`: every file not yet named in a week file. His own material comes first: he said he "almost always went with idea I pushed forward", and asked to get "drastically better at using recent news".
3. `published/` and the last two `weeks/` files: what he posted recently, so no topic repeats inside a month unless he asks.
4. `bench.md`: texts he did not pick. One may return as an idea, marked "from the bench".
5. `pillars.md`, `facts.md` (for what only he can add), `rules.md`, and `guidance/` (his course method: hooks, proof, the how; `guidance/granola/` newest first). Each idea's hook on the pick page already follows `guidance/hooks.md`: no question opener.

What the Radar covers: page 1 reports his own posts; Part 1A is his roster (partner and SAP voices); Part 1B is a LinkedIn keyword search outside his community, which does reach AI-world posts (NVIDIA, Anthropic, consulting M&A) but only as LinkedIn posts; Part 2 proposes three scored ideas (A, B, C) per day with sources, format and close; Part 3 lists engagement actions. Primary sources outside LinkedIn (press releases, investor pages, dated within three months) come from `inbox/` or from what you read yourself. Say which ideas came from which.

## 2. Ideas

An idea is not a popular post or a headline. It answers four things: what happened; what changes for a partner executive; what he adds beyond the source (a fact from `facts.md`, a position he has taken, a scene of his); whether it can be finished without a fact he has not given. If it cannot, the idea carries `needs: <one question>` and still appears.

Rehash is the first thing he rejects. For each idea, know what the digest's top posts and the source headline already said, and what this adds. If it adds nothing, drop it.

Start from the Radar's own A, B and C for the day: keep the ones that survive the four questions and the rules (R16: no rehash; R22: Tuesday credits SAP; `people.json`), replace the ones that do not, and add one from `inbox/` or `bench.md` when it beats them. Do not redo the Radar's research; add what it cannot see (his facts, his bench, his inbox).

## 3. First screen: the week's direction

Before any idea, write the direction page (`references/pick-page.md`: `weeks/<monday>/direction.html`, a table with Day, Label, Direction, Funnel and format) and stop. One line per day, no sources, no scores. Its sub-line says the digest date and age, what the inbox and bench held, and the week check (all three funnel stages, formats, no source twice). Commands: "go", "change a day".

Chat: "The week's direction is in weeks/2026-11-09/direction.html. Say go for Monday's three ideas, or change a day first."

The direction follows the weekday grid in `pillars.md`. Sunday only when `facts.md` or `inbox/` holds a story of his for it. Across the week: all three funnel stages present, at most two posts of the same format, at most one question hook (Radar rule), no two days on the same source. Keep this screen under 15 lines.

A change he asks for here is taken as given, journaled, and the direction is shown again.

## 4. Then one day at a time

Three ideas for the day on its pick page (`weeks/<monday>/pick-mon.html` and so on), the recommended one starred with the reason in one line. Each idea: the hook, "Why now" (dated), "You add" (his fact, position or scene, with its date), chips for funnel, format and origin ("from your Radar", "from your inbox", "from the bench", "yours"), and a `needs:` line when a fact is missing. Each idea carries its `sources` as links he can open, each with its date ("SAP Community, 6 Jul 2026"); a source you could not open (a LinkedIn post, a page behind a bot check) is listed as such, never as checked. If the newest source you could open is older than three months, say so on the card as the `needs:` question ("The newest source I could open is from 6 July; is that fine for a January 2027 deadline?"), because his rule is nothing older than three months. Check every reason against the direction table and his published posts before it goes on the page: a reason that says another day covers something must match that day's row, and a reason that cites his post must match what the post says. Before an idea goes on the page, check it against his own posts of the last two months (`published/collection.json`): an idea whose number, list or angle he has already posted is not offered. Name the post it would have repeated in the card's reason when you offer something close to it. Write "your week plan", never "the week file". The rail shows Direction and the days being planned (five, or the days left this week).

Chat: "Monday's three ideas are in weeks/2026-11-09/pick-mon.html. Pick 1, 2 or 3, or say another three." One day per message. After his pick, journal it, update the week file, then write the next day's page at once. Do not show two days in one message unless he asks ("show me the whole week").

- "Another three": ask one question first ("wrong angle, wrong topic, too close to last week, or just not it?"), journal his answer, then three new ideas for that day. After the second round, ask him what he wants the day to be about.
- "Swap Wednesday and Friday": do it, no questions.
- He may give his own idea for a day. It wins, and goes in the file as `source: his own`.
- He may stop after any day. The week file holds what is picked so far; "plan next week" later resumes at the first day without a pick.

Journal every pick and every remark (`references/learn.md`, form).

### Story questions, once per week

After the last day's pick, before "next post": one message with one question per picked day that `facts.md` holds no scene or receipt for. Each question asks for one thing only he can supply, tied to that day's idea, and answerable in a line or two: "Tuesday is SAP's AI fund. When you ran partner programmes, what did the partners who got funding first do differently?" Ask them on one page (`weeks/<monday>/stories.html`, a `form`: one `long` field per day, `prefix` "My stories for this week:", `later` "skip the stories"), not in the chat. Offer "skip" for each, and say plainly why: drafts without a scene of his stay around 7 of 10 on topic and shareability.

His answers go into `facts.md` under its "in session" section (the `## From …, in session` heading) with the date and his words, and `journal.md`. The writer uses them for those days. Asking once per week, in one go, is the point: it is how a story reaches every post without a stop in the middle of each one. A day he skipped is written without a scene; never invent one.

## 5. The week file

Written after the first pick and updated after each one. `weeks/<monday>.md`:

```
# Week of <Monday date>

Radar: digest_linkedin_radar_<date>.md · inbox used: <files or none> · bench used: <slug or none>

| Day | Label | Idea | Pillar | Funnel | Format | Status |
|---|---|---|---|---|---|---|
| Mon <date> | What great looks like | <angle> | 2 | top | post | planned |
...

## Sources
<day>: <links the idea rests on>

## Ideas not picked
<day>: <angle> (<why it was offered>)
```

After the last planned day's pick (Friday), say the week is set and stop. There is no week page: the left panel of every page shows each day with its status for that stage. Status moves: `planned` → `texts shown` → `text picked` → `visuals shown` → `ready` (package written) → `published <date>` (when he says so). "Next post" takes the first day that is not `ready` or `published`.

## Write the week

"Write the week" runs stage B for every `planned` day: three texts for each day in one message per day, his five picks, then refining (his OK per day) and three visuals per day, his five picks, then five packages. Two passes of picks for the week. Everything else as in stage B.
