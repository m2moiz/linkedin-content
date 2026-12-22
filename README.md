# linkedin-content

Version 3.5.1.

Say “Prepare my LinkedIn posts for next week.” Claude uses your files, keeps your picks and prepares one recommended post per date. Open Compare whenever you want alternatives. Try “Keep the opening and shorten the ending.” Say “Another three” for different angles. You can give a reason or skip it.

Open **Review post** to read the full text and first comment. **Approve** saves that version in your folder. Copy each part when you want it. **Undo approval** clears the decision. A change to the text, review or visual requires a fresh approval. Nothing gets posted.

A post is held if its average, topic, opening or closing ask scores below 8 out of 10, or if a claim needs checking. The page shows the score and what is missing. Press **Ask Claude to fix this**, or **Approve as it is** if you are happy with it. Your decision counts.

Change your mind at any time. **Stop** ends what Claude is doing and brings your text back. Picking another story keeps the first one with its finished post. **Earlier** lists every post you have written: open one, copy it, or use it on another day.

For text alone, say “Prepare my LinkedIn posts for this week. Text only.” Claude uses the plan for each date when available. It writes three complete posts and checks which opening each story delivers on. You get one recommendation. Use **Compare** to read the other two or add your own idea.

For a visual, pick a story and use **Prepare this post**. Claude checks the draft and the visual together.

Saved weeks still open. Earlier one-line ideas can be expanded without a pick. **Week tools & archive** keeps the original planning and batch controls.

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

Add the marketplace `m2moiz/linkedin-content` and install linkedin-content: in Claude Desktop under Customize, Plugins; in Claude Code with `/plugin install linkedin-content --marketplace m2moiz/linkedin-content`. For a new version, open the plugin, choose **Check for updates**, then **Update**, and start a new session. Then say "set me up".

For whoever maintains it: the bridge is `hooks/register.js`, its tests run with `claude plugin test`, and it was tested with Claude Code 2.1.355 (`claude plugin validate` and `claude plugin test`).
