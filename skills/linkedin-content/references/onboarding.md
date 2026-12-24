# Onboarding: what only he can give

"Set me up" or "what do you still need from me". It never comes before something else he asked for: do that first, and offer this in one line when `ready` is false. Target: under 15 minutes of his time, one question at a time, every one skippable.

## 0. The folders, first

Setup starts with where things live, before any question about him.

1. **His LinkedIn folder** (rules, facts, weeks, posts, and `settings.md`). If the session was opened on a folder with `LINKEDIN.md`, that is it: say its name in one line. If not, ask once: "Where is your LinkedIn folder? It is the one with LINKEDIN.md in it, from the ZIP I sent." Then ask for access to that one folder with the host's folder tool when it has one; otherwise tell him: in Claude, a new chat, "Project or folder", "New project", name it LinkedIn, "Use a folder", pick it. A folder without `LINKEDIN.md` is not his LinkedIn folder: say so; never create one.
2. **Reference folders** (what to read before planning and writing). Run `python3 <skill>/scripts/settings.py <LinkedIn folder>`: it lists the folders read today (until he names others: `guidance/` and `guidance/granola/`). Ask: "Which other folders should I read before I plan and write? Name each one and what it holds, or say none." For each he names: ask for access to it the same way, then `settings.py <folder> --add <path> --note "<what it holds, his words>"`. A folder inside his LinkedIn folder needs no access request; one elsewhere does, and is read only after he grants it. "None" writes the file as it is (`settings.py <folder> --remove` nothing; run `--granola unknown` to create it).
3. **Granola.** First look at your own tools: if any tool has "granola" in its name, call one (list his recent meetings). If it answers, `settings.py <folder> --granola connected` and ask nothing. His own Granola connector counts exactly like the one this plugin brings; the plugin's own may show as failed until he signs in, and that is no fault if another one answers. Only if no Granola tool answers, ask: "Connect Granola, so I can find stories and coaching notes in your meetings? In the Claude app: Customize, Connectors, Granola, Connect. In Claude Code: type /mcp and sign in to Granola." When he says done, call one Granola tool to see it answer; only then `settings.py <folder> --granola connected`. He says no: `--granola no`. It does not answer: say so, keep `unknown`, carry on.

4. **His computer, once.** One step each, in plain words, and only what is still missing:
   - Python: run `py --version`, then `python --version`. Neither answers: say "Python is not on this computer yet. Shall I install it?" and after his yes install it with the system's package tool (`winget install Python.Python.3.12` on Windows).
   - A browser for picture files: run `python3 <skill>/scripts/shoot.py --check`. It names the browsers it found. None: say so; visuals then open as pages he can save as an image.
   - No stopping to ask: tell him once, "Under the prompt, set the mode to Auto. I can then write your drafts without stopping to ask permission, and it is kept for this folder."
   - Old copies: if his LinkedIn folder or the folder above it holds earlier zips or unzipped copies of this skill, offer once to move them into `tool/archive/` inside his LinkedIn folder, and do it after his yes. Never delete them.
   - One copy: if two LinkedIn content plugins are listed, tell him to switch the older one off in Customize, Plugins.
   - A folder outside his LinkedIn folder that he wants read every week (his course folder, his AI training folder): after his yes, add its path to `permissions.additionalDirectories` in `.claude/settings.json` inside his LinkedIn folder, and record it with `settings.py --add`. Say which folders are linked.

Later, any time: "add my <name> folder", "stop reading <folder>", "connect Granola" run the same steps.

## 1. Read where he stands

Run `python3 <skill>/scripts/onboarding_status.py <LinkedIn folder>`. It reads his files and lists each thing the skill needs from him with its status (`done`, `missing`, `ask`), one line on where it stands, the question, and the file his answer goes in. Never ask for something it marks `done`, and never ask for what his files already answer.

## 2. Show it as one page

Write `onboarding/setup.html` (`references/pick-page.md`, a `form` with `show_progress`, no rail), titled "What I still need from you", sub "About 15 minutes. Fill in what you can and press Send; an empty box is skipped." One field per item, "needed first" items first: `done` for what is on file; `text` for the headline; `long` for a story, the offers and the people who said yes; a `choice` per fact to confirm ("Yes, as written", "No, drop it"); and the files (photo, Radar digest, Granola notes) as a line saying where to save each: `done` when the file is there, `todo` when it is not. `send` "Send my answers", `later` "set me up later". Publish it beside the chat like every page.

## 3. What he sends, then what he left

His Send arrives as one message, one line per filled field. Write each answer (below), then check the files he was asked to save. For anything still missing, ask one question at a time in the chat, each with "Skip" and "Later", and only if he did not press Later.

Write each answer at once, in his words, with the date and "onboarding" as where he said it:

| Item | Where it goes |
|---|---|
| headline | `brand.md`, after `- Headline:` |
| photo | `brand/photo.jpg` (he saves it) |
| radar | `radar/` (he runs or copies it) |
| unconfirmed facts | `facts.md`: a yes moves the row up into its section with his answer as the source; a no strikes it through with the date; a correction replaces it |
| stories | `facts.md`, Turning points: when, where, what happened, what he did; never fill a gap he left |
| people | `people.json`: name, org, role, consent true, who said yes, when, where |
| offers | `facts.md`, a section "Offers": what a reader can ask for, available now or not, price never |
| coaching notes | `guidance/granola/`, one file per session, date first; or nothing to save when Granola is connected |
| folders, Granola | `settings.md`, through `scripts/settings.py` only |

Also write every answer to `journal.md` (`references/learn.md`, form). An answer never changes `rules.md`; a rule he states goes to stage C as a proposal.

Unconfirmed facts go one row at a time: the claim, where it appeared, and the question from the table. Three options: "Yes, as written", "No, drop it", "Something else".

## 4. Close

Run the script again, write the page again under a new name (`setup-2.html`), and say in two lines what is now on file and what is left. If `ready` is true: "You are set up. Say prepare my posts when you want the week." If a needed item is still missing, say which, and that planning will work but the posts will lack it.

## The Sunday plan

There is no plan made while he is away: the week board writes only while his computer is on and Claude is open. Say it once if he asks: "Open Claude on Sunday and press Get the stories. The week is on your board in about a minute."

## When a post needs a skipped item

Ask that one question at the step that needs it (a missing headline when the first preview is drawn, a missing offer when a close is written), once per session. Never block a post on a "makes posts better" item.
