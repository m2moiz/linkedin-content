# The pick page

Every decision he makes is shown on one page, the same shape every time, so he learns it once. The chat carries two sentences; the page carries the options.

## When, and where it goes

Five stages, shown as the bar across the top of every page: plan the week, drafts, refining, visual assets, finished posts.

| Stage | Page | What is on it |
|---|---|---|
| plan the week | `weeks/<monday>/direction.html` | the week's direction: a table, five rows |
| plan the week | `weeks/<monday>/pick-<mon|tue|wed|thu|fri>.html` | a day's three ideas: hook, reason, why now, you add, the post |
| drafts | `posts/<date>-<slug>/pick-text.html` | three drafts, each shown as a LinkedIn post, with its shape, reason, score and length |
| refining | `posts/<date>-<slug>/refining.html` | the picked draft through its rounds: the text, what changed, the rounds with the humanizer, his comments, the open question |
| visual assets | `posts/<date>-<slug>/pick-visual.html` | a tab per format; three variants in the recommended format |
| finished posts | `posts/<date>-<slug>/ready.html` | the post as it will look on LinkedIn, beside the copy buttons, how to post it and what was checked |

Also: `onboarding/setup.html` (a `form`), `weeks/<monday>/this-week.html` (a `board`), `weeks/<monday>/stories.html` and `learn/<date>.html` (forms), and the finished page's "After you post" box. Earlier there was no week page and no learn page: the left panel of every page shows each day's status for that stage, and learning happens in the chat at the end of a session (`references/learn.md`).

## What the page looks like

Every page has the same frame and fits one window: nothing scrolls on a desktop window except the box that holds a long post, a tall image or a long table. Across the top, the five stages as a chevron bar, the current one filled. On the left, a white panel: the week's days as calendar tiles, each with its status for this stage ("3 drafts", "to write", "1 question"), then the page's phrases as buttons, each a full sentence ("Three new drafts", "Another direction"). On the right, one white sheet.

- **Option pages** show the options as cards in a carousel, one in focus, arrows either side. A card has its number and a "Choose N" button, the heading, the reason in italics and a fact panel; the recommended card is first, numbered 1, tinted with a blue frame. A draft or a visual sits beside that, on the left, as he will see it.
- **The LinkedIn preview** copies the feed: his photo (or his initials), name and headline, "Now" and the globe, the text cut after three lines with "…more", the image under it, the Like, Comment, Repost and Send bar. "…more" opens the whole text. An `[ask you: …]` gap in the text shows as an amber "Needs from you: …" mark, so he sees what only he can fill before he reads on. Nothing in it comes from LinkedIn: the name, headline and photo come from the "You on LinkedIn" section of `brand.md`; a missing headline or photo is left out, never guessed.
- **Comments, on anything**. Pointing at any part of the page (a card, a hook, a reason, a fact, a direction row, the finished post) shows a "Comment on …" chip; selecting words anywhere shows a Comment button; on a visual, every text element (title, kicker, a row, the footer) is outlined when pointed at and one click opens the editor. He types, Enter saves. Each comment is labelled with where it is ("Visual 1 · page 3 · title “…”", "Draft 2 · hook B"). Words selected in a draft's text go to the comment box under that draft, as before. One tray under the left panel counts every comment on the page and "Copy all N for the chat" puts them in one message ("My comments on Thursday · three drafts: 1. …"); "Choose N" carries that card's comments with the number. The browser keeps them until he removes them. Read every labelled comment as an instruction about exactly that element; change only it.
- **Sources on every claim.** Each draft, the refined text and the finished post carry `claims`: every number, name, date and quoted fact in the text, each with `text` (the exact words as they appear, or the script refuses the page), `source`, `date`, `url` and `why` (what the source backs). On the page the words are underlined with a number that opens the source, and "Where each claim comes from" lists them. A fact from his own files names the file and date and has no link. A source that could not be opened says so in `why`. On the refining and the finished page every claim also carries the fact checker's record from `reviews/fact-check.json`: `quote` (the source's own sentence, shown under the claim so he need not click), `verdict` ("found", "own file", "ask him"), `checked_by` and `checked_at`; a claim without them, or one its source does not back, makes the script refuse the page.
- **Who checked this.** The refining and finished pages carry `reviews`: one line per review file in `reviews/` (`who`: "Critic agent" or "Fact-check agent", `kind`: "separate agent" or "separate pass, same session", `at`, `result` in his words: "8.1 of 10, every gate passed", "6 of 6 claims found in their sources"). Required; the box reads "Who checked this".
- **Other hooks.** Each draft carries `hooks`: two other candidates from `guidance/hooks.md`, each with `label` ("B", "C"), `text`, `score` (of 5) and `lacks` (the component it misses). The script refuses one under 3. "Use hook B" copies "1, hook B"; swap only the hook.
- **Refining** shows the refined text on the left ("Refined text", "What changed", "As it will look", and "Sources": every line with its dated source, checked or open, and the first comment in full) and a bar on the right with the rounds, one per step, the humanizer among them, each opening to its notes and the lines it changed.
- **The question** for him is said plainly at the top: "One question before you post", what the post says, why it waits on him, then the question.
- **Visual assets** shows each design at full height with what it is in a bar on the right; when `render.py` wrote `boxes.json` beside the PNGs (it does whenever Playwright runs), every element on every page can be pointed at, and has one tab per format: infographic, carousel, image (one statement on one card), text only. The recommended format is first, starred, with its reason, and is the only one drawn. The other tabs say which word to type ("carousel"), because only the chat can ask for a drawing.
- The notes box at the bottom opens as a pop-over above its line (so the card above keeps its size) into his rules and where each came from.
- **Sources** are links on each option card (`sources`: label with date, and URL), so every fact can show where it came from. A source that could not be opened says so.

## This week and the answer pages

- **This week** (`board`): run `week_days.py --board --folder <folder>` and use its `days`, `next` and `actions` as they are (it offers "carry on" for a later week already planned, never a fresh plan of it). It opens every session that starts without a request.
- **Answer pages** (`form`): `fields`, each `{"key","label","question","kind"}` with kind `text`, `long` (a box he can dictate into), `choice` (with `choices`) or `done`; `prefix` heads the message, `send` names the button, `later` is the phrase for not now. One "Send" sends every filled field in one message; an empty field is skipped. Used for setup (`show_progress`), the week's story questions, what to keep (one `choice` field per proposal: Yes, No), and his numbers after posting.
- **Buttons send themselves**: where the page can Send to Claude, "Choose N", "Use hook B", every phrase button and every form's Send post the answer straight to the chat; "Change" on a direction row opens the comment box on that row. Where it cannot, they copy, as before.
- **Sources on direction rows**: `table.links`, one list of `[label, url]` per row.
- **After a redraw**: a visual option may carry `before` (the previous PNG) and `before_note`; the card shows it small, so he sees what his comment changed.
- **Finished page**: `package.day` adds the "After you post" box (the link, I posted it); `package.open` adds "Show the file".

## How

1. Write the spec as JSON next to the page (`pick-mon.json`), then `python3 <skill>/scripts/pick_page.py pick-mon.json pick-mon.html`. The spec format is in the script's docstring; the script refuses a spec with the wrong number of options, no recommended option, or no "why" line, and says which.
2. The recommended option is listed first and is always number 1 on the page; numbers follow display order, so the number he types is the number he sees.
3. Every option gets a reason, so every card has the same structure: the spec's `why` for the recommended one, and a one-line `reason` for each other option, built only from facts already on that card or from the separate scoring pass ("the only one of the three built on a fresh study"). A reason never adds a claim the card does not carry.
4. Rail: the week, on every page. Plan the week: Direction, then each day as a tile; the other stages: the five days only. Each tile has its date (`num`), weekday (`label`), theme (`note`) and its status for this stage (`badge`: "3 ideas", "to pick", "3 drafts", "polished", "to write", "3 infographics", "1 question", "to do"). The current day is `now`; a day with a page in this stage links to it (`href`). `stage` is `plan`, `drafts`, `visual` or `finished`; the script refuses anything else.
5. `applied`: up to four of his own rules or past corrections that shaped these options, each with its date. From `rules.md`, `gotchas.md`, `journal.md`. Never a rule from this skill's own references, never a rule code.
6. `commands`: the exact phrases he can type. The option numbers are on the cards ("Choose 1"), and a change to one draft is a comment on it (never a "1, shorter" button), so list only the other phrases ("Another three", "Three new drafts", "Go with your recommendations"); they go in the left panel under the days on every page that has one, with `ask` as the title ("Not these three?") and `ask_note` saying what a click does. A bare number always means the page just shown ("Mon 1" is also accepted). A button only copies its phrase, and only says "Copied" once the copy worked. A page can copy two things in a row (a comment, then a phrase); the chat gets only the last one he pasted. When what he pastes contradicts something he typed on the page that the chat never received, act on what he pasted and name the other in one line ("Your comment on visual 1 did not reach me; want me to apply it?"). Every option page and the refining page also carry "Go with your recommendations", which takes the recommended option at each remaining step (SKILL.md). A page is complete with the buttons ignored.
7. Every number on the page comes from the thing it describes: the script counts characters from the text it renders; a score is the critic's real score with the threshold stated ("7.5 of 10 across six criteria; under your 8 threshold"), never rounded up.
8. The post pages need `author` (`{"name", "headline", "photo"}`) from `brand.md`. Refining is a `refining` block, the finished post a `package` block, the visual assets a `formats` list with each option's `format` key. Scores are a `score` block and the script says them in words ("Scores 7.5 out of 10. Your bar is 8. Strongest: ... Weakest: ..."). The open question is `ask_you` with `ask_why`. The direction table takes `"change": true` for a Change button per day. Formats are in the script's docstring. A check is `ok` or `warn`, and a warn says what is short and by how much.
9. "Another three" or any change writes a new file name (`pick-mon-2.html`), never the same name: the preview may serve the old file.
10. Say in one line what to decide. The page's own buttons are how he answers; use the host's question tool only when the board is not running.

## The chat line that goes with it

Every page is served by the week board (`references/board.md`). It opens from the board: "Read the draft" on a day's card leads to that day's pages, and the first step of the stage bar and the week's title lead back to the board. Never publish a page with an artifact tool, and never give only a file path.

The buttons on a page send their phrase to you through the board: "Choose N", "Use hook B", every phrase button, every form's Send, and each comment with its label ("Visual 1 · page 3 · title …: make it shorter"). Act on each as if he had typed it, change only what it names, and write the changed page under a new file name. Where the board is not running, the buttons copy their phrase and he pastes it, as before.

Then one line in the chat, no more: what to decide ("Monday's three drafts are on your board. Pick 1, 2 or 3, or say three new drafts."). Nothing from the page is repeated in chat.

In Claude Cowork the board cannot be reached from his browser: publish each page with the host's artifact tool instead, to the same artifact every time, as `board.md` says under "Where the board cannot run". Otherwise, if the board cannot be started at all, write the page's full path and tell him once to open it from the folder in his own browser. Every resting style is inlined, so the page still reads there. If it cannot be shown at all, give the same options as a numbered list of four lines each.

## Words on the page

Everything on the page is in his vocabulary. Never: stage letters, script names, JSON, slot codes ("Radar Sun 8 A"), check codes, file paths other than the post folder. Say "from your Radar", "from your bench", "yours", "your note". The amber "Needs from you" line is the one question the option needs from him. Each fact is a full sentence; quotes of his words are shown in italic.
