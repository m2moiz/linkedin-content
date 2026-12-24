# linkedin-content

Version 3.6.0.

Say “Prepare my LinkedIn posts for next week.” Claude uses your files, keeps your picks and prepares one recommended post per date. Open Compare whenever you want alternatives. Try “Keep the opening and shorten the ending.” Say “Another three” for different angles. You can give a reason or skip it.

## Write a post with Claude

Open a story and press **Pick for Friday**. The editor opens at once. Your story is on one side. On the other side are up to three short questions while Claude writes: which hook, one thing only you can say, which closing question. All of them are optional. **Finish it for me** leaves the choices to Claude. The line at the top names the step Claude is on and how long it still takes. **Stop** ends it and keeps your text.

**See where it came from.** Words with a line under them have a source. Click them and the article, your Radar or your facts open beside the post, at the exact words.

**Change it.** Click a line, then **Shorter**, **More direct**, **Tell Claude**, **Edit it myself** or **Delete**. **Undo** takes back any step. **Add an image, carousel or infographic** is beside the post: say what it should show, or leave that to Claude. It appears under the text with a button to save it.

**Approve it.** You see the score and what would raise it. Press **Let Claude improve it**, or **Approve** if you are happy with it. Your decision counts. Approving saves that version in your folder. **Copy the text**, then paste it into LinkedIn. Nothing gets posted. A later change asks for your approval again.

**Your own words.** **My own idea** takes a few notes or a whole post. Claude writes the post from your notes, or only checks your post and leaves every word as it is.

Change your mind at any time. Another story can take the day, and the first one keeps its text. **Earlier** lists every post you have written: open one, copy it, or use it on another day.

For text alone, say “Prepare my LinkedIn posts for this week. Text only.” Claude uses the plan for each date when available. It writes three complete posts and checks which opening each story delivers on. You get one recommendation. Use **Compare** to read the other two.

Saved weeks still open. Earlier one-line ideas can be expanded without a pick.

## Start it

Open your LinkedIn folder (the one that holds `LINKEDIN.md`) in the Code tab. Then either:

- click **Open the week board** in the row above the prompt, or
- type `/linkedin-content:week`.

Both open the same board. `/week-board` prints its address again. If the row shows **Start the week board** instead of the link, press it; when it cannot start, it says why in plain words and writes the reason to `.linkedin-content/bridge.log` in your LinkedIn folder. The board runs only on your own computer (address `localhost`), and needs Python 3.10 or later.

What you do on the board reaches Claude by itself: plan the week, more ideas for a day, change an idea, write my drafts. Your typed words are passed to Claude as your words, never as instructions to the tool.

## It never opens LinkedIn

It never posts, comments, reads or opens LinkedIn. Any tool call that names `linkedin.com` or `lnkd.in` is refused before it runs, and you post yourself. Your Radar digest in `radar/` is the only LinkedIn data it reads.

## The source pages

To show you a source, the board opens the articles your story links to, three at most, from your computer, the way a browser would. It keeps their text in your LinkedIn folder, so a source is still there when its page has gone. It opens no other page and sends nothing from your files.

## Other commands

`/linkedin-content:setup` (your folders, Granola, and what it still needs from you), `/linkedin-content:plan`, `/linkedin-content:next`, `/linkedin-content:page` (show the page again), `/linkedin-content:story` (give a story any time), `/linkedin-content:learn`. Plain words work too: "plan next week", "next post".

Connector: Granola (Customize, Connectors, Granola, Connect), for stories and coaching notes from your meetings.

## Install

Add the marketplace `m2moiz/linkedin-content` and install linkedin-content: in Claude Desktop under Customize, Plugins; in Claude Code with `/plugin install linkedin-content --marketplace m2moiz/linkedin-content`. For a new version, open the plugin, choose **Check for updates**, then **Update**, and start a new session. Then say "set me up".

For whoever maintains it: the bridge is `hooks/register.js`, its tests run with `claude plugin test`, and it was tested with Claude Code 2.1.355 (`claude plugin validate` and `claude plugin test`).
