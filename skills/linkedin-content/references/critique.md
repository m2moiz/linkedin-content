# Critique

Runs on every text before he sees it (B1) and on the refined one (B3). It applies his own course critic, `skills/critic/` in the folder (`SOURCE-SKILL.md`, `hook-principles.md`, `angle-techniques.md`, `post-structures.md`), with his scorecard, `scorecard.md`. Where the course says "accessible to 80% of LinkedIn", his profile wins: the reader is a SAP partner executive.

## Separate pass, separate eyes

The draft is never graded in the same breath it was written. Write the draft to the post folder first. Then:

1. The `linkedin-critic` agent is there (the plugin install): call it with the post folder, his folder, the skill folder and the time now from `date -u +%Y-%m-%dT%H:%MZ`. Nothing else: not the drafting reasoning, not the other drafts.
2. No such agent, but the host can start a second agent (an Agent or Task tool): start one with the text of `references/agents/critic.md` below its front matter as its instructions, and the same three paths.
3. Neither: start the critique as a new pass that reads the file back and this brief, with no reference to the drafting reasoning, and write the same file with `kind: separate pass, same session`.

Every critique is a file, `reviews/critique-<n>.md`, with the header in `references/agents/critic.md` (reviewer, kind, time, total, gates). Take its scores unchanged into the page and `run.json`. The refining page's "Who checked this" box and the delivery block are built from these headers, so he sees who scored it and when, never a claim that it was checked without the file.

## Order

0. Landscape: what has already been said on this topic. Two items from the Radar digest's top posts or the source's own headline, each with its point. Then what this post adds. Nothing added: change the angle, not the wording.
1. Core message in 15 words or fewer. Cannot: the post has no message. Problem one.
2. Audience: a partner executive at a 30 to 1,000 consultant firm. Not "80% of LinkedIn".
3. The gates (below). Any fail blocks, whatever the score.
4. Scorecard: require an average of 8 before rounding, with topic, hook and CTA each at least 8. Use 8 as the `bar`. Score every criterion from zero on every revision. A personal story can earn a high score with a decision the reader can relate to. A general lesson with an SAP label cannot. Quote the exact line earning each mark of 8 or higher. Check whether the opening's promise is resolved in the body and whether the reader would forward one specific line to a colleague. An unresolved promise or a reader verdict of misses fails the hook gate. Record a scorecard: line as in references/agents/critic.md. Do not copy previous marks.
5. Line gate on the caption and on every phrase of the visual: picture it, prove it, swap test. List failing lines with the test and a direction.
6. Angles: if a problem is the angle, propose four others with a hook each before any rewrite (his course: angles before rewriting; anti-loop: an angle that fails twice is changed, not tweaked).
7. Reader lens (below).

## The gates

Written from his own rejections. Each gets pass or fail with evidence.

| Gate | Fails when |
|---|---|
| value | a partner CEO cannot name one thing he learned that he would act on or forward |
| first read | a reader of fifteen could not say what the post is about after one read; a line is clever where it should be clear; a word his readers, CFOs and partner bosses, would not use |
| plot | the point is not the point that matters in the source or the slot; the strongest material is buried |
| purpose | the post bends the slot's intent into something else (a plan input, a pitch, a lead magnet) |
| not salesy | the post exists to sell, the offer comes before the value, or the close is a pitch block. One short ask after real value passes; his published posts do it |
| hook | the first line is a question; the hook scores under 3 of 5 on `guidance/hooks.md`; the authority sits in brackets instead of opening; the reader cannot tell the subject from the two lines alone; it opens on an AI opener ("After 35 years, I've noticed", "Most partners") |
| day rule | the post breaks its weekday's rule in `pillars.md`. On Tuesday (Grow with SAP) any line that casts SAP's move as a cost, a burden or a problem for the partner fails, including a hook that leads with what SAP's change costs; credit what SAP did, then the partner's step |

CTA scores fit to the funnel stage, not strength of the ask: a question a partner CEO answers from his own firm, or one short DM or P.S. ask after value, can score 8 to 10; a pitch block on a top or middle post scores 3 or less.

## Named people

A caption or image names an SAP or partner person only with consent recorded in `people.json`, or as a credited public quote (a stage or earnings-call line) with the link in the first comment, and only to credit, never to argue against. A post that argues with what someone said uses the role ("SAP's CEO"). `check_post.py` enforces the mechanical half; the critique confirms credit, not critique, per name.

## Stake

His strongest posts carry something only he can say. Check for it: `present` (cite the `facts.md` line), `question` (one specific question that would supply it, kept as `[ask you: …]`; keep producing, no placeholder story), or `not needed` (a data post can stand alone, say why). One question per post at most. Never invent or embellish biography.

## Reader lens

A second, narrow pass, after the scorecard: you are the managing director of a 150-person SAP partner firm, on a phone between two meetings. You see only the first 210 characters and the image. In under 60 words: what did you take away, would you tap "see more" and why, where did you stop. Verdict `lands` or `misses`. `misses` means fix the opening or the image before he sees it. Do not suggest rewrites in this pass.

## What the critique returns

Plain text, in the post folder as `reviews/critique-<n>.md` for the refined version (B1 versions keep a score line only): core message, gates with evidence, scores with evidence, problems, failing lines, angles if any, stake, reader verdict, humanize ran on caption and on image text (yes, no, which tool). Two improvement passes at most; after that the real score is shown and the post goes out as a draft with the problem stated. Never a third round to rescue a post. When line fixes were made after the last pass, score the final text once more, score only, no new fixes: the number on the page must belong to the text on the page. Run the second pass after the humanizer, never before: the humanizer's own rewrite can bring in a new tell.
