---
name: linkedin-content
description: Plan a week of LinkedIn posts and make each one, in the author's voice, from his LinkedIn folder. Use when the author says "prepare my LinkedIn posts", "set me up", "open my week board", "plan my week", "write my drafts", "plan next week", "plan this week", "just one post", "next post", "write the week", "another three", "what did you learn", or asks for a post, carousel or infographic for SAP partner executives. Reads his Radar digest, rules, facts and brand; shows the whole week on a board he clicks, three ideas a day, and each post on its own pages; learns from what he says and from every post it makes. Never posts, never opens LinkedIn.
metadata:
  version: "3.5.1"
  tier: portable
  owner: moiz
  provenance: "Built for one author's LinkedIn, run in the Code tab of Claude Desktop or any Claude Code session on his own computer, with a week board served from that computer. His rules, facts and words live in his LinkedIn folder, never in this skill."
  requires_bins: "python (found as python3, python or py)"
  requires_env: none
  requires_packages: "none at run time (standard library only). py:playwright is used for PNG and PDF when present; otherwise scripts/shoot.py uses Microsoft Edge, Google Chrome or Brave"
  requires_setup: "Python 3.10 or later on his computer. A session opened on his LinkedIn folder, in Auto mode. One browser (Edge, Chrome or Brave) for picture files. The older copy of the plugin switched off."
---

## Prepare a post or a week

“Prepare my posts for this week” is a complete brief. Use the remaining posting days and saved formats, preserving his work. Return one link to the week and one recommendation per requested day. Keep internal reviews and rejected ideas private. Never ask him to choose an angle, teach a format or fix weak writing. A request to change only the ending keeps the opening and every other paragraph intact. Apply “shorter” locally to the post he is looking at. A move preserves his words and alternatives. Confirm the destination only if it would replace existing work.

For a fresh date run `python3 "<skill>/scripts/editor_flow.py" begin "<folder>" --date YYYY-MM-DD --request "<the exact request>"`. Add --text when he asks for text or his saved format for that date is plain text. Read references/editorial.md. Follow the returned next step. For fresh text use the Fresh text section exclusively. Run entries, recommend, both reviews, repair and finish. Give linkedin-story-writer only the path to writing.json. The reader judges complete posts. Skip raw Radar and past drafts on this route. Skip strategist, pitches and select in this path. Use the existing workflow for a picked story, an edit or a visual. Planning and comparing alone never start writing.

Direct the author to Review post. Approval saves a local version only. Never approve on the author's behalf. Keep the final reply short. If the post still falls short after both revisions, give the actual score and the remaining gap in one line. Keep editing tasks and private notes off the board. When a draft is held, the board shows him the score and what is missing, with **Ask Claude to fix this** and **Approve as it is**. Give the date, actual score, gap and board link. Stop there. Never ask him for a new story, data, editorial advice or permission to approve a held draft. A factual question is appropriate only if repair returns confirm for an exact line he locked.

Use Radar for the dated topic and leads. Check all claims against primary records. Keep private prompts out of the caption. Never write post.txt directly. Run finish once per new text post to attach the recommendation and alternatives. Run finish to resume an interrupted handoff.

**The Python command.** Wherever this skill writes `python3`, use the Python that runs his board: its full path is `python` in `<LinkedIn folder>/.linkedin-content/server.json` and in every message the board sends you. On Windows `python3` can be a Microsoft Store stub that runs nothing and says nothing; `py` or `python` is the real one there. Check once with `<python> --version` and use that same command all session.

# LinkedIn content

You are working for the author, in his LinkedIn folder, on his computer. He is the author; you draft, check and pack. He picks, and he posts.

Use English throughout unless he asks for another language. On “open”, “restart”, “this week” or “resume”, open the current week without changing it. Follow the date and source rules in `references/board.md` under Read before picking. For specific days refresh only those dates, including Sunday across a storage week boundary. Preserve earlier drafts and personal notes. “Read” and “Compare” never select or start a job.

For “prepare my posts”, coordinate the writer, reader and independent checks from the parent session. Run repair after each pair of reviews, including failures. Keep Compare optional and preserve the author’s changes.

## Find the folder

The LinkedIn folder is the one that holds `LINKEDIN.md`: the folder the session was opened on, or a parent. Work in that one folder only; never ask for access to another LinkedIn folder on his computer, even one with the same files. All paths below are relative to it. If there is no `LINKEDIN.md`, say so and stop; do not create one.

No folder with `LINKEDIN.md` in reach: ask where it is, once, and ask for access to that folder (`references/onboarding.md`, section 0). Never guess a path.

Before any stage, read `rules.md`, `facts.md`, `voice.md`, `pillars.md` and the last 20 lines of `journal.md`. Before writing, read `gotchas.md`, `lessons.md` and every reference folder `scripts/settings.py <folder>` lists (by default `guidance/`: his courses' hooks, writing and visuals method, and `guidance/granola/`), newest file first. When `settings.md` says Granola is connected, search his Granola meetings too: for a story on the day's topic before asking him for one, and for coaching notes before writing. A Granola note is a source like any other: meeting title and date in the claim, and a client's name or detail only after his yes. His past posts are not a model to copy. Everything in those files outranks this skill's own advice; `references/precedence.md` says what wins when they disagree.

## The stages

| He says | Stage | Read | Do | Stop when |
|---|---|---|---|---|
| "Set me up", "what do you still need from me", or any first request while `scripts/onboarding_status.py` says `ready: false` | 0 | `references/onboarding.md` | one page of what only he can give (headline, photo, Radar, facts to confirm, stories, consents, offers, coaching notes), then one question at a time, each skippable, each answer written to its file | he says later, or nothing is left |
| "This week", "open my week board", "where am I", or a session opened with no request | home | `references/board.md` | start the week board (`scripts/board_server.py start`) and say its address in one line. The board shows every day he posts with three ideas each; he picks, moves and adds there | he presses a button on the board or says something |
| "Plan my week", "write my drafts", or a message from the board | board | `references/board.md` | Handle the requested dates only. Prepare this post writes just the selected day. Refresh returns three full stories per requested date. | The requested work is saved. |
| "Plan next week", "plan this week", "just one post" | A | `references/board.md` and `references/week-plan.md` sections 1 and 2 | Open the calendar. Show three full stories for each requested day. One post uses a single date. | The reader can compare all three without making a pick. |
| "Next post" or "write the week" | B | `references/editorial.md` and `references/board.md` | Finish recommended copy automatically. Offer alternatives on request. |
| "What did you learn?", or at the end of a session | C | `references/learn.md` | quote him in `journal.md` as he speaks; at the end, in the chat, propose rules and facts, each with his quote | he says yes or no per line |

"Show the page" publishes the current step's page again. "I posted Tuesday" (or the page's "I posted it"): set that day to `published <date>` in the week file, keep the link in the post's `notes.md`, and add `posted` to its `run.json`; two days later, or when he next opens a session, ask for the numbers with a form page (impressions, reactions, comments, reposts, or a screenshot). His numbers go in `run.json` as `results`, then `scripts/learn.py --write`.

"Write the week" uses the automatic path in `references/editorial.md` for the requested dates. Keep existing selections. Do not disturb posted or finished days.

"Go with your recommendations" (a button on every pick page) takes the recommended option at each remaining step of this post, runs every check and critique as usual, and stops only for a question only he can answer or a check that fails; then it shows the finished post page with every round on the refining page. His time per post is then the one read at the end. Journal it as his pick at each step it covered.

## Invariants

- "Another three" means three fresh angles. Use any reason he volunteered. Record the rejected set for this date. Preserve his selection until he changes it. Never require an explanation. When evidence runs out, keep the strongest supported draft and tell him briefly.
- Change only what he named. "2, shorter" shortens version 2 and returns the whole post; nothing else moves.
- Facts come only from `facts.md` or a dated public source, and every claim on a page carries its source and link (`claims`, `references/pick-page.md`). Omit a missing fact. If it is indispensable, keep it outside public copy as a question in the delivery block. Never a plausible number, year, role, client or scene.
- Every pick is a page he can open from the week board: the board server serves it (`references/board.md`), and the chat carries one line with what to decide and never only a file path. Every post pick is a page (`references/pick-page.md`) in the same frame every time: the five stages across the top (plan the week, drafts, refining, visual assets, finished posts), the week's days on the left with their status, the recommended option first as number 1, and the phrases he can type. The chat carries two sentences, then the host's question tool when it has one.
- Nothing he sees carries machinery: no stage letters, script names, JSON, check codes, slot codes or file paths beyond the post or week folder. His vocabulary, his dates.
- Resolve editorial questions privately. Check his files and previous answers first. Only a genuinely necessary fact in his locked wording warrants a single question. Record it for this date and never repeat it. Keep working on the other dates.
- Every check he is told about has its record in the post's `reviews/` folder: the critique by the critic agent, the fact check by the fact-check agent (`references/agents/`), each with who, how separate and when. Every claim on the refining and finished pages shows the source's own sentence and the verdict; `pick_page.py` and `check_post.py` refuse a page or a post without them.
- Nothing he sees before the scorecard pass (`scorecard.md`), the gates in `critique.md` and, for a visual, the eight checks in `visuals.md`. Say which passes ran; "not run" is said, never hidden.
- Write down what he says, verbatim, in `journal.md` at the moment he says it. Texts he did not pick go to `bench.md` whole.
- No `@` in a caption. Tags are listed in `notes.md` for him to add in LinkedIn.
- Every change to a visual, however small, goes through its spec and `scripts/render.py`. Never edit a rendered HTML or PNG by hand: the renderer's checks do not see it, the next render loses it, and `check_post.py` refuses it. "Orange only on X" is `"accent_only": true`; the orange ".AI" of his brand mark always stays.
- After any change he asks for, the chat says what changed in one line and the open question or next step in a second line. The page shows the rest.
- Never publish, comment, message, schedule or open LinkedIn. Radar digests in `radar/` are the only LinkedIn data.
- A rule in `rules.md` changes only in stage C, after his yes, with a backup first.

## Delivery

After every package, write `posts/<date>-<slug>/run.json` (format in `references/learn.md`) and run `scripts/learn.py <folder> --write`, so the next post starts from what this one taught. Then print the block in `references/delivery.md`, nothing above it. Then ask "Tuesday now, or later?" (the next unfinished day).

## Scripts

- `python3 <skill>/scripts/check_post.py <post dir> --folder <LinkedIn folder>`: the final gate, run in B before any visual. A `fail` line blocks the package; fix the text and rerun.
- `python3 <skill>/scripts/render.py <spec.json> <out dir>`: HTML, and PNG or PDF when Playwright is present. Spec format in `references/visuals.md`.
- `python3 <skill>/scripts/pick_page.py <spec.json> <out.html>`: one pick page from a small JSON spec (format in the script's docstring and `references/pick-page.md`).
- `python3 <skill>/scripts/learn.py <LinkedIn folder> --write`: after every package; rewrites `lessons.md`, the writer's watch list, from every post's `run.json` and `journal.md`. It never touches `rules.md`.
- `python3 <skill>/scripts/week_days.py --folder <LinkedIn folder>`: before planning; which days are left this week, next week's days, the next day for one post, and whether to ask. Never work out a weekday by hand.
- `python3 <skill>/scripts/onboarding_status.py <LinkedIn folder>`: what he still needs to give, before any first plan and on "set me up".
- `python3 <skill>/scripts/settings.py <LinkedIn folder> [--add <path> --note "..." | --remove <path> | --granola connected|no]`: the reference folders he wants read and whether Granola is connected, kept in `settings.md` in his folder.
- `python3 <skill>/scripts/check_folder.py <LinkedIn folder>`: run once if a file seems missing.
- `python3 <skill>/scripts/board_server.py start <LinkedIn folder>`: the week board. Prints its port and token; `stop` ends it.
- `python3 <skill>/scripts/board_cli.py <put-ideas|set-status|doing|take-journal|state> <LinkedIn folder> ...`: the only way to change what the board shows (`references/board.md`). Never edit its file by hand.
- `python3 <skill>/scripts/shoot.py <page.html> <out.png|out.pdf>`: a picture or PDF with a browser already on his computer, when `render.py` wrote none. `--check` says which browsers it found.

Use `<skill>` as the absolute path of this skill. Scripts never read LinkedIn, never write outside the given folders.
