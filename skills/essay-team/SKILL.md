---
name: essay-team
description: Turn an essay question and mark scheme into checked sources, a plan, a first draft and marker feedback, then loop mark → fix → re-mark until the target grade. Use when the user types /essay-team or asks to run their essay team on a new essay question.
argument-hint: "@essay-question.pdf @mark-scheme.pdf [@example-essay.pdf] [target=70] [words=2500]"
---

# Essay Team

Run a team of five sub-agents, each with a single job, instead of one chat doing everything. Each agent passes files to the next, so there is no copy-pasting back and forth.

```
source-finder → source-checker → essay-writer → humanizer → marker ⟲ (fix → humanize → re-mark)
```

## 0. Set up
- Gather the inputs from the arguments or the working folder: **degree and subject**, **year of study**, the **essay question**, the **essay description**, the **assignment brief**, the **marking rubric / mark scheme**, the **word count**, the **referencing style**, any **lecture materials or essential readings**, and any **example essays**.
- Read every assessment document in full. Tell the user which documents you reviewed. If the question, description, brief or rubric is missing, incomplete or unreadable, ask for it before starting.
- Ask any essential clarifying questions in one go (for example a conflict between the question and the rubric, or a referencing style other than Harvard). Then proceed.
- If the user wants **a plan only** (no essay written), run steps 1–3 with essay-writer in **plan-only** mode and stop after `plan.md`.
- Settings (use the default when not given): target mark **70** (a First), maximum **4** mark/fix rounds, word count from the question or mark scheme (otherwise ask).
- **Referencing is always Harvard style, and every source must come from Google Scholar.** These are fixed rules (see "Referencing rules" below), not defaults. Pass them to every agent you launch.

## Gateway, budget and resume (only when `$ESSAY_TEAM_HOME` is set)
If `echo $ESSAY_TEAM_HOME` prints a path, this install uses the model-routing gateway. Then:
- **Start:** run `python3 "$ESSAY_TEAM_HOME/scripts/etctl.py" start-run --label "<short essay title>"`. Running it again with the same label resumes the same run and budget.
- **Spend:** after each step, run `python3 "$ESSAY_TEAM_HOME/scripts/etctl.py" status` and add the run spend to your progress report.
- **Budget stop:** if any agent or request fails with `ESSAY_TEAM_BUDGET_EXCEEDED`, stop at once. Don't retry and don't launch more agents. Write `run-status.md` with the last completed step, the files produced and the spend, and tell the user they can raise the cap (`start-run --cap`) or resume later.
- **Resume:** if the user says `resume`, check which outputs already exist (`sources.md`, `checked-sources.md`, `plan.md`, drafts, `marking-N.md`) and continue from the first missing step.
- **Wrap-up:** run `python3 "$ESSAY_TEAM_HOME/scripts/etctl.py" end-run` and report the total spend.
If `$ESSAY_TEAM_HOME` is empty, skip all of this and the script steps marked *(gateway)* below.

## Referencing rules (mandatory)
**Search tool: OpenAlex connector.** source-finder searches with OpenAlex (`search_works`, `get_work`), and source-checker verifies every reference in one batch with OpenAlex `resolve_references`, which flags made-up citations as `none`. If the OpenAlex connector isn't connected, tell the user it can be added from the Connectors menu, then fall back to web search.

**Google Scholar only**
- Every source must be found on, and listed by, Google Scholar (`https://scholar.google.com/scholar?q=<title>`). Record each source's Scholar search link in `sources.md`.
- Don't use sources from general web search, blogs, Wikipedia, news sites or AI-generated lists unless the same work is also indexed on Google Scholar.
- If Google Scholar blocks automated access, confirm the exact title on Scholar through WebSearch (for example `"<exact title>" scholar.google.com`) or via the DOI. Mark any work that can't be confirmed as `? Scholar listing unconfirmed`, and tell the user to check that link manually.

**Harvard style**
- In-text citations go in the sentence: (Boulianne, 2015) / Boulianne (2015) argues… / (Valenzuela, 2013, p. 925) for quotes. Two authors: (Smith and Jones, 2020). Three or more: (Smith et al., 2020). Same author and year: 2015a, 2015b.
- The reference list is titled **Reference list**. It is ordered alphabetically by first author's surname and contains only works cited in the text.
- Journal article: Surname, I. (Year) 'Article title', *Journal Name*, Volume(Issue), pp. x–y. Available at: https://doi.org/... (Accessed: DD Month YYYY).
- Book: Surname, I. (Year) *Title*. Edition. Place: Publisher.
- Chapter: Surname, I. (Year) 'Chapter title', in Editor, I. (ed.) *Book title*. Place: Publisher, pp. x–y.
- Report: Organisation (Year) *Title*. Place: Publisher. Available at: URL (Accessed: DD Month YYYY).
- Use the Harvard (Cite Them Right) format unless the user's university guide says otherwise. If they upload a university referencing guide, follow that version.
- Work in the current folder. Create `essay-N/` if earlier essays are already in the folder.

## 1. Find sources: `source-finder`
Launch the `source-finder` agent with the question, mark scheme and target count (10).
It writes `sources.md`: academic sources with links.

## 2. Check sources: `source-checker`
*(gateway)* First run `python3 "$ESSAY_TEAM_HOME/scripts/openalex_check.py" sources.md --out openalex-check.md`. This is an automated existence check with no AI model. If it can't reach OpenAlex, carry on without it.
Launch the `source-checker` agent on `sources.md` (and `openalex-check.md` if it exists).
It opens every source and checks it actually says what source-finder claimed. It writes `checked-sources.md` and removes anything made up.
If fewer than 6 sources are verified, run source-finder again for the gaps and then re-check, before moving on.

## 3. Plan and draft: `essay-writer`
Launch the `essay-writer` agent with all the assessment documents (description, brief, rubric, question), the degree, year and word count, lecture materials, `checked-sources.md` and any example essays.
Acting as a UK lecturer and examiner, it writes `plan.md` in 12 parts:
1. brief analysis
2. rubric breakdown
3. learning outcomes
4. question analysis
5. three thesis options and the recommended one
6. argument progression
7. a paragraph-by-paragraph plan (14 points per paragraph)
8. word allocation
9. reading strategy
10. rubric alignment table
11. a strict examiner self-critique and revisions
12. a first-class checklist

It then writes `essay-draft.md` from that plan.
If essay-writer reports evidence gaps, run source-finder and source-checker for them before drafting.

## 3b. Humanize: `humanizer`
Launch the `humanizer` agent on `essay-draft.md`, passing `checked-sources.md` and any sample of the user's own writing (ask once whether they have one, such as a past essay; it helps match their voice).
It loads the **humanizer** skill ([blader/humanizer](https://github.com/blader/humanizer) v4, based on Wikipedia's "Signs of AI writing") and applies its 26 patterns: not-X-but-Y contrasts, one-line closers, forced triads, dashes, inflated claims, AI words, -ing tack-ons, borrowed authority, bold labels and chatbot leftovers. It replaces vague claims with specifics from the sources. Citations, meaning and word count stay the same. It writes `essay-draft-v1-humanized.md` and `humanizer-report.md`.

Show the user the plan summary and the humanizer's top fixes. Then **pause and offer them the chance to edit the draft** (the student's own edits and voice come next). If they say "continue", go on.

## 4. Mark → fix → re-mark loop
Repeat up to the maximum number of rounds:
1. *(gateway)* Run `python3 "$ESSAY_TEAM_HOME/scripts/verify_citations.py" <latest draft> --sources checked-sources.md --out citation-check.md`. This is an automated citation check with no AI model.
   Then launch the `marker` agent on the latest draft (prefer the user's edited version if they give one), passing `citation-check.md` if it exists. It writes `marking-N.md` with a mark out of 100.
2. If the mark is at least the target, stop.
3. Otherwise launch `essay-writer` in revision mode with `marking-N.md`. It writes `essay-draft-vN.md`.
4. Launch `humanizer` on the revised draft, since revisions bring AI patterns back. The next round marks the humanized version.

Report progress as a table after each round:

| Draft | Marker | Band | Next |
|-------|--------|------|------|
| 1 | 58/100 | 2:2 | fix, re-mark |
| 2 | 63/100 | 2:1 | fix, re-mark |

If the mark stops improving (≤1 point gain across two rounds), stop and tell the user which feedback needs their own input (for example original argument, personal examples or data).

## 5. Wrap up
Summarise: final mark and band, total spend *(gateway)*, files produced (`sources.md`, `checked-sources.md`, `plan.md`, drafts, `humanizer-report.md`, `marking-*.md`), how many sources were verified or removed, and any `[NEEDS SOURCE]` flags left.
If the user wants a Word file, convert the final draft with `pandoc essay-draft-vN.md -o essay-final.docx` (if pandoc is installed).

## Ground rules
- Cite only sources marked verified by source-checker. All of them must come from Google Scholar and be referenced in Harvard style. Never invent references.
- The marker's score is an estimate and not a real grade. Say so in the wrap-up.
- Remind the user once, briefly, to check their university's AI-use policy and declare AI help where it is required.
