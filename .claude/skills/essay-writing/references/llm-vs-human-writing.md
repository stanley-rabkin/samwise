# How LLM essays differ from human and academic writing, and what to do about it

Research notes on how LLM-written essays differ from essays by human authors and academics. Use this as the checklist for the pre-delivery pass in SKILL.md.

Purpose: better writing, not hiding AI use. The patterns below make text generic, impersonal and formulaic, and readers notice. The SKILL.md rules still hold: drafts are reference drafts, courses that require AI-use disclosure get it, and we never call output "human-passing" or tune it against detectors.

Evidence labels:
- STRONG: large corpus or several independent studies agree.
- MODERATE: a few studies agree, or one solid study, but genre or model limits apply.
- SINGLE: one study or preprint. Use as a hint.
- FOLKLORE: editor or practitioner observation without a corpus study behind it.
- MIXED: studies disagree.

Most studies tested GPT-3.5, GPT-4 or GPT-4o and Llama, not Claude. Claude shares the instruction-tuning that seems to cause most of these patterns (Reinhart 2025), so treat them as likely, not proven, for Claude.

## Grammar and density

1. **Noun-heavy, packed sentences.** Instruction-tuned models used present participial clauses 2 to 5 times as often as humans and nominalizations 1.5 to 2 times as often (GPT-4o: participial clauses about 5.3x, nominalizations about 2.1x, "that" clauses as subjects about 2.6x, phrasal coordination about 1.9x). Base models matched humans closely, so the authors blame instruction tuning. Reinhart et al., PNAS 2025, Biber's 66 features on about 8,300 paired texts across genres. Herbold et al. 2023 also found more nominalizations in ChatGPT essays. STRONG.
   Counter: put the action in a verb ("the bank cut lending", not "a reduction in lending occurred"). Cut the trailing ", highlighting...", ", underscoring...", ", reflecting..." clause at the end of a sentence. If the point matters, give it its own sentence with a subject and a verb. If it doesn't, delete it.

2. **Too few passives, not too many.** GPT-4o used agentless passives at about half the human rate (Reinhart 2025). SINGLE (one study, but large).
   Counter: do not purge every passive. In academic writing a passive is right when the agent is unknown or beside the point ("the law was amended in 2017").

3. **Style words.** In 15 million PubMed abstracts, 2024 brought an excess of style words, mostly verbs (66%) and adjectives (14%): "delves" ran 28 times its expected rate, "underscores" 13.8x, "showcasing" 10.7x, and "potential", "findings" and "crucial" rose among common words. Kobak et al., Science Advances 2025 (arXiv 2406.07016). Reinhart 2025 found "camaraderie", "tapestry", "intricate" and "palpable" at over 100 times human rates in GPT-4o. Juzek and Ward (COLING 2025) found mixed evidence that human-feedback training causes the overuse. STRONG for the words, MODERATE for the cause.
   Counter: keep the ban list in SKILL.md, but the real fix is a specific noun or verb from the source material. "Revenue fell 12% (Smith)" needs no "crucial".

4. **Vocabulary variety.** GPT-4 essays scored higher lexical diversity than student essays, GPT-3.5 lower (Herbold 2023). Human news writing was more varied than six LLMs (Munoz-Ortiz et al., Artificial Intelligence Review 2024). MIXED.
   Counter: don't swap synonyms to avoid repetition. Repeat the key term exactly each time, the way academics hold a defined term steady. Variety should come from content, not a thesaurus.

## Rhythm and shape

5. **Uniform sentence lengths.** Humans varied sentence length more: higher spread within a paragraph, bigger jumps between consecutive sentences, and more sentences under 11 words and over 34 words. Desaire et al., Cell Reports Physical Science 2023 (Science Perspectives articles vs ChatGPT). Munoz-Ortiz 2024 found LLM news sentences bunched in a narrow range while human ones scattered. Several smaller studies agree. MODERATE to STRONG (consistent, but each study is narrow, and the same paper warns length alone proves nothing).
   Counter: let content set the length. The verdict gets a short sentence. A qualified causal chain gets a long one. Don't impose a pattern like short-long-short, which is just a new uniformity.

6. **Paragraph shape.** In Desaire 2023 human paragraphs had more sentences and more words than ChatGPT's. Herbold 2023 found AI essays split each argument into its own neat paragraph, with every conclusion starting "In conclusion" and every opening a general statement of the topic. SINGLE each, but they point the same way.
   Counter: vary paragraph length by job. A paragraph that carries the main evidence can run 120 to 150 words. A turn in the argument can be two sentences. Don't give every body paragraph the same claim, example, explanation, link template.

7. **Template openings and closings.** See item 6. Herbold 2023: all ChatGPT conclusions began "In conclusion", and openers restated the prompt's concepts. SINGLE (90 student essays, 2023 models).
   Counter: open on the claim, a specific case or a number from the sources. End by extending the argument (an implication, a limit, what follows next), not by summarizing the body.

## Stance and voice

8. **Weak stance and little authorial presence.** This is the most consistent finding in the essay research, and it cuts against the folk idea that AI "hedges too much". ChatGPT argumentative essays used fewer modals and epistemic markers than students (Herbold 2023). They used far fewer interactional markers (hedges, boosters, attitude markers) and read more impersonal (Jiang and Hyland, English for Specific Purposes 2025). Student essays showed more epistemic stance, cause-and-effect links and authorial presence, while ChatGPT leaned on noun and preposition bundles for abstract description and structure (Jiang and Hyland, Applied Linguistics 2025). A third Jiang and Hyland paper (Written Communication 2025) reports fewer engagement markers; I saw only its abstract in search results. MODERATE to STRONG for student argumentative essays (several studies, but mostly one research group). Abstract and research-article studies are MIXED: some find ChatGPT uses more attitude markers and self-mentions in abstracts.
   Counter: commit. State the position, in first person where the assignment allows it. Calibrate: hedge a specific empirical claim the evidence leaves open ("the data suggest"), and boost what the evidence settles ("the figures show"). Use an attitude word when you hold the attitude ("surprisingly", "the weaker argument"). Address the reader now and then, with a real question or "consider". Never balance two sides and walk away without a verdict.

9. **Structure markers do the work that reasoning should.** ChatGPT relies on transitions, frame markers and pointers to its own structure (Jiang and Hyland 2025; a 2026 study of 100 vs 100 linguistics research articles by Pham found heavy frame-marker use in ChatGPT texts). Herbold 2023 found ChatGPT-4 used fewer discourse markers because it splits points into paragraphs instead of linking them. Desaire 2023 found humans used more "however", "but", "although", "because" and "this". MODERATE (genre-dependent, and abstracts disagree).
   Counter: drop signposts that restate the outline ("This essay will first... then..."; "Having discussed X, we now turn to Y"). Keep one orienting sentence in a long paper if the reader needs it (Pinker in The Sense of Style counts over-signposting and metadiscourse as soggy prose but warns that none at all leaves the reader lost; I read summaries, not the book). Link ideas with real logical words, because, but, although, so, which carry a claim about the relation.

10. **Contrast frames ("not X but Y", "rather than", "X, not Y").** In ACL-style NLP papers, "rather than" ran about 7 times its 2019 rate in 2026 (0.99 vs 0.13 per 1,000 words) and "X, not Y" about 4 times. GPT-generated papers used "rather than" even more, and Claude models used it in nearly every paper they wrote. The uses readers found annoying tended to present the rejected option as a straw man. The authors suspect preference training rewards a disavowal in one answer without counting its cost across a text. Zamaraeva et al., arXiv 2610.10092, October 2026. SINGLE (preprint, two author-annotators, regex counts, Claude set labeled by one annotator).
   Counter: say what a thing is. Use a contrast only when someone real holds the rejected view, and name who. One per section at most.

11. **Triplets and parallel lists.** The "rule of three" is listed by Wikipedia's "Signs of AI writing" advice page, which calls itself editor observations, not rules. Reinhart 2025 found GPT-4o uses phrasal coordination about 1.9 times as often as humans, which fits but does not prove it. FOLKLORE, with weak support.
   Counter: list as many items as the evidence has. Two or four is fine. If you wrote three adjectives in a row, keep the one that is true and specific.

12. **Em dashes.** Wikipedia's advice page now lists them only as a historical sign. Desaire 2023 found humans used more dashes and hyphens than ChatGPT in their sample. FOLKLORE, and the one study points the other way.
   Counter: This skill's rule (no em dashes) settles it. Use a period or a comma.

## Content

13. **Fewer specifics.** Human science writing had more numbers, more proper nouns, more "et al." and parentheses, while ChatGPT wrote vaguer "researchers" and "others" (Desaire 2023). Instruction tuning pushes toward an informational but generic register (Reinhart 2025; Berber Sardinha, Applied Corpus Linguistics 2024, abstract only). An early Munoz-Ortiz version found LLM news used more numbers, so this is genre-dependent. MODERATE.
   Counter: name the author, the year, the figure, the case. Every paragraph should hold at least one thing only this paper's sources could supply.

14. **Sameness across writers.** Stories written with AI ideas were rated better but were more similar to each other than stories by humans alone (Doshi and Hauser, Science Advances 2024). STRONG for that experiment, MODERATE as applied to essays.
   Counter: build the argument from what the user alone brings: their position, their examples from class, their work experience where the assignment allows it (and nothing they asked to keep out). If the thesis could be written by anyone in the class, sharpen it.

15. **Polish is not the gap.** Teachers rated ChatGPT essays above student essays on every criterion, most of all language mastery (Herbold 2023). So grammar is not what's missing. Argument, stance, motive and specific evidence are.
   Counter: spend revision time on the thesis and evidence, not on surface smoothing.

16. **Detectors are not a standard.** Seven GPT detectors flagged more than half of non-native speakers' TOEFL essays as AI and were near-perfect on US eighth-grade essays, because they reward rare word choice (Liang et al., Patterns 2023). STRONG for that audit. Plain vocabulary is not a fault. Never write for a detector score.

## How human academics build an argument (guidance, not corpus findings)
- **Thesis early and arguable**, plus a motive: why the question matters or which view it corrects (Gordon Harvey's "Elements of the Academic Essay", Harvard; handout was blocked, known from search summaries and standard teaching).
- **Counterargument placement:** before the thesis, where the other view is the motive, or as a section just before the conclusion. Never in the conclusion (Harvard Writing Center counterargument page and Harvey handout, via search summaries; Brandeis writing program agrees). LLMs tend to bolt on a "While some may argue" paragraph near the end or balance both sides throughout.
- **Paragraph unity:** one controlling idea per paragraph. The topic sentence can open, sit in the middle or close the paragraph. Every example gets explained, not left hanging (UNC Writing Center).
- **Claim, evidence, reasoning:** the reasoning sentence says why this evidence supports this claim. It is the step AI drafts skip most, because they move from a figure straight to a summary word like "highlights".
