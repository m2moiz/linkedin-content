# Stage B4: visuals

## His own methods first

If his folder holds `skills/carousel/` or `skills/infographic/` (the skills from his courses), read them before anything here and follow their method for structure and copy; the layouts below are how it gets drawn. Say on the visual assets page which of his skills shaped the drawing ("Built with your carousel skill"). Never replace his method with a recipe of your own.

## A cheat sheet carries content

His complaint about the first one was not the look: it was too light. Before a cheat sheet, checklist or infographic is shown, it passes this floor, and a drawing that fails it is redrawn, never shown:

- At least five rows, each one a complete instruction a reader can act on without the post: a verb, the thing, and the number, test or example that makes it usable.
- No row that is only a label or a heading.
- Every number on it has its source line.
- A reader who saves only the image still gets the method.

Record the result with the eight checks, as "content: pass" with the row count.

How many: one for a message from the board (`references/board.md`, The editor). Three for the chosen text, one per layout, only where he picks from a page without the board. Read `guidance/visuals.md` first: format, title and density come from his courses; `brand.md` gives fonts, colours and footer; `gallery/` shows his brand in use, never the quality bar. Name the gallery image you took brand details from. The format comes from the week file (post with image, carousel, infographic); a text-only post is a real option and his best unpaid post had no image. Read `brand.md` first, and for a carousel `skills/carousel/`, for an infographic `skills/infographic/formats.md` and `titre.md`.

## Layouts

| Layout | Use for |
|---|---|
| `checklist` | 5 to 7 tests, rules or red flags, dense or roomy |
| `compare` | two options or before and after, row labels, one column highlighted, a result bar |
| `stats` | a before/after flow plus one to four number tiles |
| `chart` | one sorted bar or column chart, from real data, bars from zero |
| `list` | three to five numbered points with an action box ("Your Monday") |
| `cover` + pages + `closing` | carousel: big statement cover, one idea per page, closing question |

When he or a reviewer asks for a "cheat sheet", that is the dense `checklist` or a `list` with an action box: rows a reader saves and uses, not a diagram. Three options means three layouts, not three colourways. If the content truly fits one layout, say so and offer two, with the reason in the delivery block.

## Title

A visual title states a problem, a goal or a belief challenged, never only a category (R113). At least three of: recognisable situation, stakes, concrete anchor, tension, implicit benefit. If the subtitle is stronger, it becomes the title. The caption and the visual share wording and units; the visual adds structure, it does not repeat the caption.

## Spec

Write `posts/<date>-<slug>/visual-<n>.json`:

```json
{"format":"image","slides":[{"layout":"checklist","kicker":"7 TESTS","title":"Run these on every agentic platform",
 "items":[{"n":1,"title":"Data and model in the client's region","body":"Europe for European clients.","flag":"Vendor says 'EU only'"}],
 "footer":"Which test fails on the platform you were shown last week?","source":"Bain Technology Report, 29 Sept 2026"}]}
```

`format`: `image` (one slide) or `carousel` (6 to 10 slides: `cover`, pages, `closing`). Per layout: `checklist` and `list` take `items` (≤ 7); `compare` takes `columns` (two, each `{"title","sub","on"}`, one with `"on":true`) and `items` with `label`, `left` and `right`, optional `result` (`{"label","left","right"}`, or one sentence shown under the highlighted column); `list` may add an `action` box (`{"title":"YOUR MONDAY","items":[{"label","text"}]}`, 1 to 4 items, image only); `stats` takes `flow` (steps) and `tiles` (1 to 4, one `"on":true`); `chart` takes `chart` (`{"type":"bar|column","unit":"%","series":[{"label":"…","value":12,"on":true}],"source":"…"}`). `cover` and `closing` carry no rows; like his cover they take `"caps": true` (the statement in capitals, fitted to the box), `"accent"` (the one word in orange) and `"strong"` (the phrase in the subtitle set in bold); a carousel cover's footer says how many slides and what to save it for, and shows "SWIPE →". A page with one item (one test, one point) gets large type automatically. When he asks for orange on one thing only, set `"accent_only": true` on the slide with that thing as `accent`: numbers, flag labels, kicker and the title bar turn ink or grey. Never patch a rendered HTML file; the next render loses the change. The renderer refuses a slide where any text runs out of its box (`render: text runs out of its box on slide N in <field>`): shorten the text, never the check. Numbers in a chart come from `first-comment.txt` sources.

A comment on an element of a visual arrives labelled ("Visual 1 · page 3 · title “…”", "page 2 · kicker"). The label names the slide and the spec field (`render.py` measured them into `boxes.json`): change that field on that slide only, re-render, and say in one line what changed. A comment without a label is about the whole visual.

Render: `python3 <skill>/scripts/render.py visual-<n>.json visual-<n>/`. With Playwright present you get `slide-01.png` (1080 × 1350) or `carousel.pdf`; without it, `slide-01.html` and a line saying so, and he opens the HTML in a browser. Either way, look at the result.

## The eight checks

Before he sees a visual, look at it at full size and at phone width (360 px), and answer each with pass or fix and what you saw. One fix blocks that option.

| Check | Pass when |
|---|---|
| focal point | at phone size one element wins the first second |
| hierarchy | title, then evidence, then footer, in size and weight |
| phone legibility | every word that carries meaning reads at 360 px, including chart labels and the source |
| contrast | text clears its background; orange only where his published images put it: the numbers, the highlighted phrase in the title, the rule under the title, the flag labels; never as a background or decoration. The result bar of `compare` is drawn that way: leave `result` out unless he asked for it |
| alignment | left edges on the 72 px margin; nothing clips or floats; consistent gaps |
| density | no crammed row; six or seven rows only in the dense checklist style |
| brand | his fonts, colours and footer as in `brand.md`; branding in the footer only, none on a carousel title page; light mode (`guidance/visuals.md`) |
| chart integrity | bars from zero; the highlighted value is the one the caption discusses; units and source real; type fits the data |

Carousel rules on top (R114, R115): one idea per page, at most four bullets, visible numbering, 6 to 10 pages, closing page asks or acts, title readable at 200 px, one line icon per page at most. From the 4 Nov test:
- Never put his weekday theme ("Grow with SAP", "Defense pays for it") on a visual; it is his internal grid. Kickers are public words ("2027 PLAN", "SAP PARTNERS").
- Every page carries his dark footer bar (the footer line in `brand.md`), except a big-statement cover, which keeps the light footer and "SWIPE →" like his cover.
- A page with a number, a date or a quote from a source shows that source.
- The closing question appears once, on the last page.
- A number on a page belongs to a sequence the pages show ("1 of 3"); no lone "03" on an unnumbered page.
- A page with one point carries its red flag or its consequence, so it is never one sentence on an empty page.

## Showing them

On the visual assets page (`references/pick-page.md`: `posts/<date>-<slug>/pick-visual.html`): one tab per format, infographic, carousel, image (one statement on one card, the `cover` layout) and text only. Pick the format first: the one that fits the text and his published families in `gallery/README.md`, with its reason from those facts. Draw three in that format only; each is a card with the rendered image (or, without a renderer, the HTML path and a line saying so), the layout in his words ("checklist", "two columns", "numbered list"), the nearest of his published visuals by date, and a chip with the check result ("8 of 8" or "fix: density"). Every other tab carries one fact from his folder about that format and the word to type for it. A carousel option is a card with its pages (`pages`: the slide PNGs in order), shown one at a time with a page count, the way LinkedIn shows a document. Give every visual option `open` (the PDF for a carousel, the PNG for an image) so he can open it at full size from the card; on a laptop screen the card shows it small. Chat: "Three infographics for Monday: posts/<date>-<slug>/pick-visual.html. Pick 1, 2 or 3, or type carousel, image or no image." Then stop. "carousel" or "image" draws three in that format and writes `pick-visual-2.html` with every drawn format on it, numbered on across the tabs; "no image" packs the text alone. His pick, "another three" (three other layouts; never ask what was wrong) or a format word go to `journal.md`. The picked file is copied to `visual.png` (or `carousel.pdf`); the others stay in their folders.
