---
name: class-summary
description: Summarize the user's course readings, lectures and study materials (study guides, exec summaries, author comparisons, exam prep) strictly from the files the instructor posted on the course site (Canvas, Blackboard, Moodle or similar). Use this whenever the user asks to summarize, outline, compare, or make a study guide for an assigned reading, lecture slides, or class ("summarize this week's readings", "study guide for the midterm"), even if the course site isn't mentioned.
---

# Class reading summaries

The rule that matters most: **the summary reflects what was assigned and posted, not what you know about the author.** A study guide that mixes in material from beyond the readings (an author's full framework, the rest of the chapter, a famous theory from another book) changes how the authors' arguments come across, and the user then has to catch and correct it. Exams and seminars test the posted pages, so outside knowledge is a liability when it blends in.

## Sources
1. Get the posted materials from the course site (<YOUR COURSE SITE>, e.g. Canvas or Blackboard; course <YOUR COURSE>): PDFs, linked readings, the syllabus and lecture slides. Use a browser tool if needed. If the user has not given you access, ask them to download the files into a folder and point you at it.
2. Check the syllabus for the exact assigned pages for each reading.
3. If the syllabus assigns pages that aren't in the posted PDF, **say so**. Don't fill the gap from memory.

### Reading PDFs
Extract text with Python (`pypdf` or `pdfplumber`; pip install if missing). For scanned pages, render the pages to PNG (for example `pdftoppm -r 150 -png file.pdf page`) and read the images. On Windows, avoid opening PDFs in Word: its PDF Reflow conversion can hang.

## Output structure
Unless the user asks for something else:

```
# [Course]: [Week/Topic] Readings

## Executive summary
3-6 bullets: the core claim of each reading in one line.

## [Author], [Title] (pp. X-Y as posted)
- Main argument
- Key concepts / terms (with page cites)
- Notable quotes (short, with page)
- How the argument proceeds

(repeat per reading)

## Comparisons
Where the authors agree, disagree, or answer each other, grounded only in the posted text.

## Likely discussion / exam questions

## Beyond the posted readings
Clearly labelled appendix: author bios, historical context, the rest of the book, related works.
Nothing here may change how the author's views are characterized above.
```

## Rules of thumb
- Cite page numbers from the posted file for each substantive claim.
- Characterize each author from the posted pages alone. If the excerpt is narrower than the author's well-known position, describe the excerpt and note in the appendix that the broader view exists.
- Keep comparisons symmetric and text-based. Don't import a framework from another work to bridge two readings.
- If the user wants a document they'll keep, deliver it in the format they ask for (Markdown by default, or Word/PDF if they name it).
- Check the course's AI-use policy if the summary will feed graded work, and remind the user once if it requires disclosure.
