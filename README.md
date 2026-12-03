# Essay Team

A Claude Code skill that splits essay work across five sub-agents instead of one chat doing everything:

```
source-finder → source-checker → essay-writer → humanizer → marker ⟲ (fix → humanize → re-mark)
```

| Agent | Job |
|---|---|
| `source-finder` | Finds ~10 academic sources on the question (via OpenAlex, each checked against Google Scholar) |
| `source-checker` | Verifies every source exists and says what's claimed; removes made-up citations |
| `essay-writer` | Plans section by section against the mark scheme, then drafts using only verified sources |
| `humanizer` | Removes AI-writing patterns using the bundled [humanizer](https://github.com/blader/humanizer) skill (based on [Wikipedia's Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)), keeping every citation |
| `marker` | Marks the draft against the mark scheme out of 100, saying where marks are lost and why |

Referencing is always **Harvard (Cite Them Right)**, and every source must come from **Google Scholar**.

## Install

In Claude Code:

```
/plugin marketplace add Segujja8/essay-team
/plugin install essay-team@essay-team
```

Recommended: connect the **OpenAlex** connector (Connectors menu) for reliable academic search and citation checking. Without it, the agents fall back to web search.

### Manual install
Copy `agents/*.md` into `~/.claude/agents/`, and `skills/essay-team/`, `skills/humanizer/` and `skills/lecture-podcast/` into `~/.claude/skills/`.

## Use

Open Claude Code in a folder containing your essay files and run:

```
/essay-team @essay-question.pdf @mark-scheme.pdf @example-essay.pdf words=2500 target=70
```

Output files: `sources.md`, `checked-sources.md`, `plan.md`, drafts, `humanizer-report.md`, `marking-N.md`.

## Bonus skill: Lecture Podcast

For students who learn by listening. Upload your lecture slides and `/lecture-podcast` turns them into a 10–20 minute revision podcast in British English:

- Filters out icebreakers, admin and filler, and keeps the theories, definitions and arguments
- Explains each idea in plain English, then critically analyses it: strengths, weaknesses, other perspectives and real-world examples
- Ends with key takeaways and a five-question knowledge check, with pauses to think
- Keeps what the slides say separate from the tutor's own analysis, and never invents references

You get an **M4A audio file** (made with the Mac's built-in British voice), the **script** and a **revision sheet** with slide numbers. If the **Google Drive** connector is on, all three go into a `Lecture Podcasts` folder in your Drive. You can then play the episodes in the Drive app on your phone, offline too, or add the notes to **NotebookLM**.

```
/lecture-podcast @week-3-slides.pdf
```

Audio needs macOS. On other systems you get the narration-ready script for any text-to-speech app.

## Academic integrity

Check your university's policy on AI use and declare AI help where required. The marker's score is an estimate, not a real grade. Read and edit the draft yourself; the argument should be yours.

## Credits

`skills/humanizer/` is [blader/humanizer](https://github.com/blader/humanizer) v4.0.0 by Siqi Chen, MIT License (see `skills/humanizer/LICENSE`).

## License

MIT © 2026 Segujja8. See [LICENSE](LICENSE). The bundled `skills/humanizer/` keeps its own MIT license.
