# Essay Team

A free Claude Code plugin for university students. It has two tools:

- **`/essay-team`**: five AI agents that take an essay question and mark scheme through sources, drafting, editing and marking.
- **`/lecture-podcast`**: turns your lecture slides into an audio revision podcast you can play on your phone.

## What each part does

```
source-finder → source-checker → essay-writer → humanizer → marker ⟲ (fix → humanize → re-mark)
```

| Bot | Job | Key features |
|---|---|---|
| `source-finder` | Finds the reading | Searches OpenAlex for about 10 academic sources on your question. Every one must be listed on Google Scholar. Each comes with a full Harvard reference, a link and its citation count. |
| `source-checker` | Catches fake sources | Checks every reference against OpenAlex in one batch and flags made-up or retracted ones. Confirms each source says what's claimed. Removes anything that fails. |
| `essay-writer` | Plans like a UK lecturer and examiner, then writes | Analyses your brief, essay description and marking rubric, and weighs three thesis options. Builds a paragraph-by-paragraph plan aimed at 70–80%+, with a rubric alignment table, a strict self-critique and a first-class checklist. Then drafts using only checked sources (or plan-only if you want to write it yourself). |
| `humanizer` | Makes it read naturally | Removes 26 AI-writing patterns, using [blader/humanizer](https://github.com/blader/humanizer) and [Wikipedia's Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing). Never touches a citation, keeps the word count within 5%, and can match a sample of your own writing. |
| `marker` | Grades it | Marks out of 100 against your mark scheme with UK bands (First, 2:1, 2:2), shows where marks are lost and checks the Harvard referencing. The team repeats fix → re-mark until your target grade, up to 4 rounds. |
| `lecture-podcast` | Turns slides into audio | Cuts filler, explains each idea in plain English and analyses it critically. Makes a 10–20 minute British-English podcast with a 5-question quiz and a revision sheet with slide numbers, and saves them to Google Drive for your phone or NotebookLM. |

Referencing is always **Harvard (Cite Them Right)**, and every essay source must come from **Google Scholar**. The essay team pauses after the first draft so you can add your own edits and voice.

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

Output files: `sources.md`, `checked-sources.md`, `plan.md`, drafts, `humanizer-report.md`, `marking-N.md` (plus `openalex-check.md` and `citation-check.md` when the gateway is set up).

## Optional: any model, with spending caps

You can run each agent on a different model (Anthropic, OpenAI, Google, DeepSeek, xAI or free local models through Ollama) and set hard £ limits per essay and per month. Everything is set in one file, `config/models.yaml`, and `/essay-team` works the same way as before.

| Agent | Default tier | Why |
|---|---|---|
| source-finder | research (cheap, good at tool use) | many search calls |
| source-checker | verify (**different provider from the writer**) | independent check |
| essay-writer | write | the main drafting work |
| humanizer | edit (cheap) | line editing |
| marker | mark (**different provider from the writer**) | a model doesn't mark its own work |

It also adds two checks that don't use any AI model: `scripts/openalex_check.py` (do the sources exist, are any retracted) and `scripts/verify_citations.py` (do the citations and the reference list match the verified sources).

Setup, local models, budgets and rollback: **[docs/SETUP.md](docs/SETUP.md)**. If you skip it, nothing changes.

## Bonus skill: Lecture Podcast

For students who learn by listening. Upload your lecture slides and `/lecture-podcast` turns them into a 10–20 minute revision podcast in British English:

- Filters out icebreakers, admin and filler, and keeps the theories, definitions and arguments
- Explains each idea in plain English, then critically analyses it: strengths, weaknesses, other perspectives and real-world examples
- Ends with key takeaways and a five-question knowledge check, with pauses to think
- Keeps what the slides say separate from the tutor's own analysis, and never invents references

You get an **M4A audio file** (read by a natural English voice from England), the **script** and a **revision sheet** with slide numbers. If the **Google Drive** connector is on, all three go into a `Lecture Podcasts` folder in your Drive. You can then play the episodes in the Drive app on your phone, offline too, or add the notes to **NotebookLM**.

```
/lecture-podcast @week-3-slides.pdf
```

**For the most natural voice**, download a free Premium voice once: System Settings → Accessibility → Spoken Content → System voice → Manage Voices… → English (United Kingdom) → **Jamie (Premium)** (male) or **Serena (Premium)** (female). The podcast uses it automatically. Audio needs macOS. On other systems you get the narration-ready script for any text-to-speech app.

## Academic integrity

Check your university's policy on AI use and declare AI help where required. The marker's score is an estimate, not a real grade. Read and edit the draft yourself; the argument should be yours.

## Credits

`skills/humanizer/` is [blader/humanizer](https://github.com/blader/humanizer) v4.0.0 by Siqi Chen, MIT License (see `skills/humanizer/LICENSE`).

## License

MIT © 2026 Segujja8. See [LICENSE](LICENSE). The bundled `skills/humanizer/` keeps its own MIT license.
