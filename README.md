# linkedin-content

Version 2.3.1.

Plans and writes one author's LinkedIn posts from his own LinkedIn folder (his rules, facts, brand, Radar digests and journal live there, never in this plugin). It runs in the Code tab of Claude Desktop and in Claude Code. The week is a board in your browser: ideas for every posting day, the recommended one first, picked and moved with the mouse, and one button that has Claude write the drafts for every picked day in one go. A separate critic agent scores every draft and a separate fact-check agent opens every source; each claim on the page shows the source's own sentence and who checked it.

## Start it

Open your LinkedIn folder (the one that holds `LINKEDIN.md`) in the Code tab. Then either:

- click **Open the week board** in the row above the prompt, or
- type `/linkedin-content:week`.

Both open the same board. `/week-board` prints its address again. If the row shows **Start the week board** instead of the link, press it; when it cannot start, it says why in plain words and writes the reason to `.linkedin-content/bridge.log` in your LinkedIn folder. The board runs only on your own computer (address `localhost`), and needs Python 3.10 or later.

What you do on the board reaches Claude by itself: plan the week, more ideas for a day, change an idea, write my drafts. Your typed words are passed to Claude as your words, never as instructions to the tool.

## It never opens LinkedIn

It never posts, comments, reads or opens LinkedIn. Any tool call that names `linkedin.com` or `lnkd.in` is refused before it runs, and you post yourself. Your Radar digest in `radar/` is the only LinkedIn data it reads.

## Other commands

`/linkedin-content:setup` (your folders, Granola, and what it still needs from you), `/linkedin-content:plan`, `/linkedin-content:next`, `/linkedin-content:page` (show the page again), `/linkedin-content:story` (give a story any time), `/linkedin-content:learn`. Plain words work too: "plan next week", "next post".

Connector: Granola (Customize, Connectors, Granola, Connect), for stories and coaching notes from your meetings.

## Install

Add the marketplace `m2moiz/linkedin-content` and install linkedin-content: in Claude Desktop under Customize, Plugins; in Claude Code with `/plugin install linkedin-content --marketplace m2moiz/linkedin-content`. New versions arrive by themselves. Then say "set me up".

For whoever maintains it: the bridge is `hooks/register.js`, its tests run with `claude plugin test`, and it was tested with Claude Code 2.1.330 (`claude plugin validate` and `claude plugin test`).
