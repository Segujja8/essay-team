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
- Gather the inputs from the arguments or the working folder: the **essay question**, the **mark scheme**, and any **example essays**. If either the question or the mark scheme is missing, ask for it before starting.
- Settings (use the default when not given): target mark **70** (a First), maximum **4** mark/fix rounds, word count from the question or mark scheme (otherwise ask).
- **Referencing is always Harvard style, and every source must come from Google Scholar.** These are fixed rules (see "Referencing rules" below), not defaults. Pass them to every agent you launch.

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
Launch the `source-checker` agent on `sources.md`.
It opens every source and checks it actually says what source-finder claimed. It writes `checked-sources.md` and removes anything made up.
If fewer than 6 sources are verified, run source-finder again for the gaps and then re-check, before moving on.

## 3. Plan and draft: `essay-writer`
Launch the `essay-writer` agent with the mark scheme, `checked-sources.md` and any example essays.
It writes `plan.md` (section by section, matched to the mark scheme) and `essay-draft.md`.

## 3b. Humanize: `humanizer`
Launch the `humanizer` agent on `essay-draft.md`, passing `checked-sources.md` and any sample of the user's own writing (ask once whether they have one, such as a past essay; it helps match their voice).
It loads the **humanizer** skill ([blader/humanizer](https://github.com/blader/humanizer) v4, based on Wikipedia's "Signs of AI writing") and applies its 26 patterns: not-X-but-Y contrasts, one-line closers, forced triads, dashes, inflated claims, AI words, -ing tack-ons, borrowed authority, bold labels and chatbot leftovers. It replaces vague claims with specifics from the sources. Citations, meaning and word count stay the same. It writes `essay-draft-v1-humanized.md` and `humanizer-report.md`.

Show the user the plan summary and the humanizer's top fixes. Then **pause and offer them the chance to edit the draft** (the student's own edits and voice come next). If they say "continue", go on.

## 4. Mark → fix → re-mark loop
Repeat up to the maximum number of rounds:
1. Launch the `marker` agent on the latest draft (prefer the user's edited version if they give one). It writes `marking-N.md` with a mark out of 100.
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
Summarise: final mark and band, files produced (`sources.md`, `checked-sources.md`, `plan.md`, drafts, `humanizer-report.md`, `marking-*.md`), how many sources were verified or removed, and any `[NEEDS SOURCE]` flags left.
If the user wants a Word file, convert the final draft with `pandoc essay-draft-vN.md -o essay-final.docx` (if pandoc is installed).

## Ground rules
- Cite only sources marked verified by source-checker. All of them must come from Google Scholar and be referenced in Harvard style. Never invent references.
- The marker's score is an estimate and not a real grade. Say so in the wrap-up.
- Remind the user once, briefly, to check their university's AI-use policy and declare AI help where it is required.
