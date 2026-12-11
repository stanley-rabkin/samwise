---
name: valuation-deck
description: Build or update a stock valuation presentation (.pptx plus PDF) from the user's own valuation model, such as a class valuation final project or a stock pitch. Covers balance sheet and income statement reformulation, forecasts, ReOI/AEG reverse engineering, sensitivities, a Buy/Sell/Hold call, story slides, appendix and sources. Use whenever the user asks for a valuation deck, a final project presentation, "a deck from my model", a pitch deck for a class valuation of any ticker, or fixes to one.
---

# Valuation deck from a model

Put qualitative story slides up front. Without them, a reader of the deck alone can't tell what drives the assumptions. The spine below builds them in.

If you have a finished build you like, keep it in `examples/<ticker>/` (data.py, charts.py, build.py) and copy it next time instead of starting from scratch.

## Rules
1. **The model is the truth.** Every number on a slide must match the user's model. Read numbers by cell reference into `data.py` and assert the key identities. Never retype a model number by hand.
2. **Sources and their roles:**
   - Example decks the instructor or team shared (`<YOUR EXAMPLES FOLDER>`): what content to include, never their style.
   - Style references the user likes (`<YOUR STYLE REFERENCE FOLDER>`): style only, never content.
   - The company's own website: optional aesthetic inspiration (colors, imagery).
   - Qualitative facts: the company briefing, the latest 10-K, the earnings call transcript, broker and independent research.
3. **Requirements** come from the requirements PDF, the course site (announcements, assignment folder, content) and the syllabus. Check whether the project is individual or group, what to upload and when, and whether a time limit is posted.
4. **Sources** go on the last slide, with a one-line source on every content slide.
5. **Audit once at the end**: numbers, facts, layout, AI tells. Then report.
6. **Never overwrite** the user's files. Save next to the model under a new name. If the target is locked (open in PowerPoint) or its timestamp is newer than your last save (the user edited it), save as `v2` and say their edits are not in it.

## Workflow (scratch folder; scripts in `scripts/`)
1. **Copy the model** to the scratch folder. Dump it with `python -E -X utf8 scripts/dump_model.py model.xlsx dump.txt` and grep the dump. Write `data.py` loading every figure into dict `M` by cell. Assert:
   - value per share equals the summary cell
   - the sensitivity base equals the value
   - building blocks sum to the price
   - the last price close equals the model price

   Run with `python -E -X utf8`, not `-P`, because `-P` breaks the local import.
2. **Extract source text** with `pdftotext -layout file.pdf srctext/x.txt` for the briefing, research and transcript. This is what the fact check greps. Some transcript PDFs are image-only: if one extracts to almost nothing, rely on the briefing's citations.
3. **Requirements:** if your course site has an API (Canvas, D2L and others do), you can pull the rubric and due date from it; otherwise ask the user to paste or download the requirements.
4. **Prices:** use Yahoo's chart API for daily closes (some free sources block scripts). Compute event moves as close vs. the prior close.
5. **Charts:** write `charts.py` with matplotlib in Segoe UI at 300 dpi, sized to the exact inches the slide places them at. Label directly; no legends where a label fits. Use numbered markers instead of crowded event labels.
6. **Build:** write `build.py` with python-pptx: native text and tables, PNG charts, a source line and page number on every slide, and speaker notes on every main slide (what the presenter would say).
7. **Render (Windows, PowerPoint):** `powershell -File scripts/render.ps1 -src <copy.pptx> -outdir render`. Then `python scripts/tile.py render` and look at every tile. Render a copy: PowerPoint won't open two files with the same name. On macOS, use LibreOffice or Keynote for the render instead.
8. **Audit:**
   - `declaudify.py audit` and `verify` (skill `declaudify-ppt`): no slide scoring 6+ and zero title rules.
   - `scripts/dashscan.py deck.pptx`
   - `scripts/factscan.py build.py charts.py`: check every hand-typed number and claim against `srctext/` or the model.
   - The COM open and export doubles as the repair test.
9. **Save** the .pptx and the PDF (`render.pdf`) next to the model, then report briefly:
   - where the files are and the call
   - audit results
   - what the user must do: upload, confirm individual or group, the time limit, the font if they present on a Mac (Segoe UI is a Windows font)
   - anything stale in source docs, e.g. a briefing quoting old values

## Slide spine (an order that worked)
1. Cover: the call in the title (e.g. for a fictional software company, "Cheaper than its renewals say it should be."), one strong image, value vs. price.
2. Summary: the call plus three numbered reasons, with a tile of the three values (own, consensus, history) and the call rule.
3. Business today: revenue mix and the profit-pool split (e.g. a support contracts line that is a small share of revenue but a much larger share of operating profit).
4. **Story slides, all qualitative.** A year timeline (about eight dated moments), then one slide per forecast theme. Each theme slide has:
   - evidence on the left (big numerals or two columns)
   - a **"What I assume"** box tying the story to specific model drivers
   - a "Net:" line at the bottom

   These slides are how a standalone reader sees what drives the assumptions.
5. Stock price with numbered events and their one-day moves.
6. Reformulation: NOA vs. OI and the reformulation choices; RNOA = PM x ATO; cost and efficiency drivers (days, cash cycle).
7. Forecasting: history only, then forecast drivers with anchors (guidance, consensus, independent research), then margins and ATO, then your own pro forma and value waterfall.
8. Bridge from history to own to consensus to price (what each factor is worth); tornado (one driver at a time, by about one year's forecast error).
9. Reverse engineering with your own forecasts: the market-implied perpetual growth vs. your g, with cross-checks.
10. Building blocks with one large numeral (e.g. the share of the price that rests on future growth).
11. Sensitivity: call grid by entry price (current, 52-week high, 52-week low) x WACC (base plus or minus 1, 2 and 3 points), plus an implied-g grid. Match whatever grid the assignment requires.
12. News and risks: what supports the call vs. what could prove you wrong.
13. Street vs. you: football field (52-week range, target range, independent fair-value estimates, your values).
14. Recommendation on a dark slide: why, what would change your mind, what to watch with dates.
15. **Appendix divider** (dark, a contents list with page numbers), then the appendix:
    - full pro formas
    - history and consensus forecasts
    - reverse engineering with analyst estimates (worth including when they differ from yours)
    - full sensitivity grids
    - inputs and cost of capital
    - reformulated statements

    Appendix titles carry no "Appendix:" prefix (the de-AI audit flags it); put "Appendix." at the start of the subtitle.
16. Sources.

## Design system
- **Slide:** 13.333 x 7.5 in, margins 0.65 in, Segoe UI (Semibold for headlines, Light for big numerals).
- **Headline:** 30 pt, a full sentence in sentence case, under about 58 characters so it stays on one line. Subtitle 15 pt gray, one line, under about 115 characters. Appendix headlines 24 pt.
- **Palette:** pick one that suits the company, or use this neutral default (slate, off-white, teal):

  | Role | Hex |
  |---|---|
  | Ink (slate) | #1f2933 |
  | Gray | #52606d |
  | Gray 2 | #7b8794 |
  | Light | #cbd2d9 |
  | Canvas (off-white) | #f7f7f2 |
  | Teal (own forecast, highlights) | #0f766e |
  | Amber (downside, risks) | #b45309 |

  Dark slides (slate #1f2933 background) use light gray #9aa5b1, teal #2dd4bf and amber #f59e0b.
- Alternate white, canvas and two or three dark slides. At most one large numeral per slide.
- **Never use:** title rules or accent lines, eyebrows, 01/02 badges, em or en dashes, "Takeaway:" labels, Title Case, or Label: titles.
- Source line 8.5 pt bottom-left, on one line (about 190 characters at most); page number bottom-right.
- Tables: hairline rules only, a header rule in ink, right-aligned numbers, negatives in parentheses in the appendix.

## Gotchas
- **Empty table cells:** an empty cell's end-of-paragraph mark defaults to 18 pt and inflates the row. Set `endParaRPr sz` on every cell in your `table()` helper.
- **Long text:** two-line headlines collide with the subtitle. Shorten the words; don't move the subtitle.
- **Chart labels:** labels sitting on reference lines (price line, zero line) get white boxes or go inside bars. Starting labels that overlap get offset. Waterfalls with a truncated axis say so in a top corner.
- **Matplotlib:** save charts at the exact placed size, or the fonts scale unpredictably.
- **Locked file:** if PowerPoint has the deck open, `cp` fails with "Device or resource busy". Never close the user's PowerPoint; save as v2.

## Fact-check pitfalls
- **Wrong driver:** don't credit a sales result to an item that only affects margin, or the reverse.
- **Over-strong wording:** check that each claim matches the source's exact scope. A record in one narrow metric is not a record in a broader one; a figure for a whole product line should not be credited to a single feature; an analyst who kept a target but flagged a risk did not cut their estimates.
- **Quarter vs. year:** a figure stated for one quarter must not become a full-year claim.
- **Smooth vs. stepped assumptions:** describe stepped assumptions exactly as the model has them (one rate for some years, a different rate after), and check speaker notes too ("improved every year" is false if one year is flat).
- **T=2 vs. T=5:** a T=2 year-3 comparison can look like a BUY because it sets one high near-term growth year against a perpetual rate. Use T=5 when ReOI growth keeps falling, and explain the T=2 result in the appendix. AOIG/AEG implied g is growth of abnormal growth, so don't compare it directly to g.
- **Stale sources:** the briefing may quote older model values. The deck uses the model; tell the user.

## Images
- Use few images, and make each one large and clean rather than small and boxed. Never put a small image inside a card or box.
- Match an image's background to the slide color, or crop it to bleed off the slide edge, so it doesn't sit as a floating rectangle.
- Keep text clear of the image, draw the image first so text sits on top, and keep at least about 130 px per inch at the placed size.
- Credit the image source in the source line (e.g. "Image: <company site>"). No company logos on interior slides.
