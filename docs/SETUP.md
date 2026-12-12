# Model routing setup

Essay Team can run each agent on a different model, from any provider or from local
models, through a LiteLLM gateway with hard spending caps. You keep using Claude Code
and `/essay-team` exactly as before.

```
Claude Code ──► LiteLLM gateway (127.0.0.1:4000) ──► Anthropic / OpenAI / Google / DeepSeek / xAI / Ollama
                 │  per-agent tiers + fallbacks
                 └─ budget_guard.py: refuses requests past the £ caps, logs real cost
```

If you don't want any of this, do nothing: the plugin still works as before (`profile: native`).

## 1. Install

```bash
git clone https://github.com/Segujja8/essay-team && cd essay-team
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then add your keys and a LITELLM_MASTER_KEY
```

If you installed the plugin from the marketplace, uninstall it first
(`/plugin uninstall essay-team@essay-team`), because `etctl install` puts its own copies
of the agents in `~/.claude`.

## 2. Choose models (one file)

Edit `config/models.yaml`, or override values in `.env`:

| What | Where |
|---|---|
| cloud / hybrid / local / native | `profile:` or `ET_PROFILE` |
| model for one tier | `tiers.<tier>.cloud` / `.local`, or e.g. `ET_WRITE_MODEL` |
| which agent uses which tier | `agents:` |
| £ caps | `budget:` or `ET_BUDGET_PER_RUN`, `ET_BUDGET_MONTHLY` |

Check it:

```bash
python3 scripts/etctl.py check
```

This prints the routing table and refuses a config where the marker or source-checker
could run on the same provider as the essay-writer (fallbacks included).

## 3. Install the agents and start the gateway

```bash
python3 scripts/etctl.py install                     # writes ~/.claude/agents, ~/.claude/skills
set -a; source .env; set +a
cd gateway && litellm --config litellm.config.yaml --port 4000   # leave running
```

In a second terminal, from your essay folder:

```bash
source /path/to/essay-team/gateway/claude-env.sh
claude
/essay-team @essay-question.pdf @mark-scheme.pdf words=2500
```

`etctl install` backs up anything it replaces. `python3 scripts/etctl.py uninstall` puts
it all back.

## 4. Spending

- Each `/essay-team` run opens a budgeted run (`etctl start-run`). Default cap is **£2**.
  The monthly cap (default **£20**) covers everything through the gateway.
- Before each request the guard estimates its cost and refuses it if it would pass a
  cap. Claude Code gets an HTTP 400 `ESSAY_TEAM_BUDGET_EXCEEDED`, which it doesn't
  retry. The orchestrator then stops and writes `run-status.md`. Every file finished so
  far stays in your folder.
- To carry on, raise the cap (`etctl start-run --label "<same title>" --cap 3`) or wait,
  then tell Claude Code `resume`.
- `python3 scripts/etctl.py status` shows spend for the run (by tier) and the month.
- The estimate assumes up to 4,096 output tokens per request, so a single request can go
  slightly over the cap (pence, not pounds). Spend is tracked in USD and shown in GBP
  using `usd_per_gbp`, so keep that rate roughly current.
- State lives in `~/.essay-team/` (`ledger.jsonl`, `runs.jsonl`). Delete `ledger.jsonl`
  to reset the monthly total.
- With `profile: native` nothing goes through the gateway, so no caps apply.

## 5. Local models (no API fees)

```bash
# install Ollama from ollama.com, then:
ollama pull qwen3:32b
ollama pull qwen3:14b
ollama pull qwen3:8b
ollama pull mistral-small3.2:24b
ET_PROFILE=local python3 scripts/etctl.py install
```

Then restart the gateway. Rough memory guide: 8B models about 6 GB, 14B about 10 GB,
24 to 32B about 20 GB or more. Swap in smaller models in `.env` (`ET_LOCAL_LARGE=...`) if
your machine can't hold them.

What to expect: Claude Code sends a long system prompt and relies on tool calls. Local
models are much weaker at both, so source-finding and source-checking are the most
likely to stumble. `hybrid` is the practical middle ground: cloud first, local only if
every cloud option fails. The gateway sets `num_ctx` to 32,768 for Ollama models.

## 6. Check per-agent routing (do this once)

Claude Code is meant to send each agent's `model:` value (`et-write`, `et-mark`, ...) to
the gateway. This could only be tested offline here, so confirm it on your machine:

1. Run any essay through the source-checker step.
2. `python3 scripts/etctl.py status` should list `et-research` and `et-verify` as well as
   `et-orchestrate`.
3. If you only see `et-orchestrate`, your Claude Code version only accepts the built-in
   names. Set `ET_ROUTER=aliases` in `.env`, run `etctl install` again and restart
   Claude Code. Alias mode shares three slots (see `alias_mode` in `models.yaml`) and
   still keeps the writer and the verifiers on different providers.

## 7. Smoke test

```bash
scripts/smoke_test.sh --mock                                    # offline, no keys
scripts/smoke_test.sh                                           # cloud, then local Ollama
scripts/smoke_test.sh --b-env ET_WRITE_MODEL=deepseek/deepseek-v4-pro   # two cloud providers
python3 -m unittest discover tests                              # script unit tests
```

The real-mode test sends two tiny requests (well under 1p). Its budget check is refused
before anything is sent.

## Verification that doesn't use a model

- `scripts/openalex_check.py sources.md`: looks up every reference on OpenAlex (DOI,
  then title) and flags not found, mismatched and retracted works. The orchestrator runs
  it before source-checker.
- `scripts/verify_citations.py draft.md`: checks that in-text citations, the reference
  list and `checked-sources.md` all match. The orchestrator runs it before each marking
  round and gives the report to the marker.

## About Claude Code Router

CCR v3 (3.1.x) keeps its settings in a SQLite database edited through its web UI, and
it routes subagents with a tag that the main model writes each time it starts an agent.
That makes routing depend on the model's choice rather than on this config, and CCR has
no spending caps. So this setup talks to LiteLLM directly. If you like CCR's UI, you can
still add LiteLLM (`http://127.0.0.1:4000/v1/chat/completions`, key `LITELLM_MASTER_KEY`)
as a provider in CCR. The budget guard keeps working, because every request still
passes through LiteLLM.

## Rollback

- `python3 scripts/etctl.py uninstall` restores your previous `~/.claude` files.
- `ET_PROFILE=native` gives the original behaviour without uninstalling.
- The `v1.1.0` git tag is the version before this refactor.
