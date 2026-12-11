---
name: cover-letter
description: Use when the user asks for a cover letter for any job, internship or program ("cover letter for X", "help me with my X cover letter", "write a CL for X"), or wants an existing cover letter fixed. Builds it in the user's own Google Docs template, in their voice and a fixed paragraph order, and exports a PDF.
---

# Cover letter

Letters fail most often for the same reasons: a new layout instead of the user's template, a new paragraph order, a tone that doesn't sound like the user, and too much about a side project. The rules below exist to prevent that. Follow them exactly.

## Setup (once per user)
Fill these in before first use, for example in a `config.md` next to this file:
- `<YOUR NAME>`, `<YOUR ADDRESS>`, `<YOUR PHONE>`, `<YOUR EMAIL>` for the header.
- `<YOUR SCHOOL>`, `<YOUR MAJOR>`, `<YOUR YEAR>` (e.g. "a junior at ... studying Economics").
- `<YOUR RESUME FILE>`: path to the latest resume PDF. This is the only source for facts and numbers.
- `<YOUR TEMPLATE DOC ID>` and `<YOUR COVER LETTER FOLDER ID>`: a Google Doc of a letter you already like, and the Drive folder to save copies in.
- **Reference letter:** put one letter you actually submitted, after your own edits, at `example-letter.md` in this folder. If it exists, read it first and match its order, length and voice. Where it differs from a rule below, the example wins.

## 1. Gather (before writing a word)
- **The posting.** Get the exact role title, team, location and 2-3 specifics about what the team does. Search the web if the user didn't paste it. Never name a product or team you haven't verified.
- **The user's facts.** Use only `<YOUR RESUME FILE>` and the user's past letters. Every number must appear there. Describe each role exactly as the resume does (if the resume says a role covered two areas, name both; never shorten it to one).
- **Prior letter for this firm?** Search Drive (`title contains '<Firm>'`) and the user's local cover-letter folder. If one exists, rewrite it in the template; don't start a new layout.

## 2. Layout: the user's Google Docs template
Copy the template doc; never build from HTML or a new design:
- Template: Google Doc `<YOUR TEMPLATE DOC ID>`, folder `<YOUR COVER LETTER FOLDER ID>`.
- Drive `copy_file` with a title like `<Lastname>_<Firstname>_CoverLetter_<Firm>`.
- Typical shape (match whatever the template has): header (name, address, phone, email), date, firm name, "Dear <Firm> Hiring Team," (or "Recruiting Team"), body paragraphs with a blank line between, "Sincerely," / `<YOUR NAME>`. Times New Roman 12, 1-inch margins, one page.
- Edit with the Docs connector: read the doc, then for each paragraph delete its text `[start, end-1]` and insert the new text, working from the highest index down, guarded by the current revision id. Keep the blank separator paragraphs.

## 3. Order (always this)
1. **Intro:** "I am applying for the <exact role> at <Firm>." Then one sentence on who the user is (year, school, major) and the career goal. Then one or two sentences on what specifically about this firm or team draws them, ideally closing on the team's actual work in concrete terms (for example, "What stands out to me is how the team <does its specific work>.").
2. **Most recent experience:** the latest internship or job, in the resume's own words for the role and group. Two concrete resume items picked for this role. Then "Before that, ..." with earlier experience in one sentence. Optionally one sentence tying the work to the role.
3. **School:** one or two clubs, leadership roles or student funds from the resume. Pick what fits the role. End with what it taught them, in plain words.
4. **Fit / why:** name one honest gap and present it as part of the reason for applying (for example, "I have not yet worked on <X>, which is a big reason this role appeals to me."). The rest of the paragraph must match the role and firm (see "Fit the role" below). This is the only place for side projects, and only when they match the role. No repo or project links unless the user approved them. A side project works best as a short story: what the user built, why, and what it taught them that matters for this role. No failure anecdotes, no technical detail beyond a clause.
5. **Close:** a short line about wanting to learn more about the firm, then thanks (for example, "I would welcome the chance to learn more about <Firm>, and I appreciate your time."). In more formal settings, a line offering to talk also works. Use the user's own past close if they have one.

## Fit the role
The order and voice stay fixed, but what goes into each paragraph has to suit the role and the firm. The reference letter is a model for structure and voice, not for its content. Before writing, decide what this reader cares about and pick facts for that:
- **Match side projects to the role.** For roles in a traditional industry, keep the letter to relevant work: internships, jobs and clubs in that field. For the fit paragraph, use the gap plus what the user wants to learn about the team's actual work (from the posting). Leave out side projects that don't connect to the role.
- **Tech, product or startup roles:** a relevant side project can fit there.
- **Pick resume items for this posting:** an analytical role leads with analysis work, a client-facing role with client work, an operations role with leadership roles. Don't reuse the same two bullets every time.
- Match the firm's own words for its group and the work it does (from the posting), and match the close to the setting.

## 4. Voice
- Plain, first person, confident without selling. Contractions are fine (I'm, I'd, haven't). Short to medium sentences.
- No buzzwords ("passionate", "leverage", "eager to contribute", "fervor"), no exclamation points, no semicolons, at most one em dash.
- No stories about tools breaking, no product-pitch paragraphs. The letter is about the user's work first.
- Keep anything the user hasn't approved for writing out of the letter.
- These voice rules govern text you write. When the user edits a letter themselves, their wording is final: don't polish it back into your style. Point out only real problems such as a wrong fact, a broken sentence or a line that contradicts the one before it.

## 5. Check and deliver
- Export with Drive `download_file_content` (`exportMimeType: application/pdf`), read the PDF, confirm one page and that the header and spacing match the template.
- Save the PDF to an output folder, e.g. `outbox/YYYY-MM-DD-<firm>-cover-letter/<Lastname>_<Firstname>_CoverLetter_<Firm>.pdf`.
- Reply with the Doc link (the user can edit it there) and the PDF path, plus one line on any fact you could not verify. No long change list.
