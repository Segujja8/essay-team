#!/usr/bin/env bash
# Smoke test: the same request through two provider setups, then a budget refusal.
#
#   scripts/smoke_test.sh                 real: profile cloud, then profile local (Ollama)
#   scripts/smoke_test.sh --b-env ET_WRITE_MODEL=deepseek/deepseek-v4-pro
#                                         real: cloud, then cloud with writer on DeepSeek
#   scripts/smoke_test.sh --mock          offline: no keys, no network, mock replies
#
# Real mode sends 2 short requests (well under 1p). The budget step is refused
# before anything is sent. Needs: pip install -r requirements.txt
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
LITELLM="${LITELLM_BIN:-litellm}"
PORT="${SMOKE_PORT:-4099}"
MOCK=""; B_PROFILE="local"; B_ENV=""
while [ $# -gt 0 ]; do
  case "$1" in
    --mock) MOCK="--mock"; B_PROFILE="cloud"; B_ENV="${B_ENV:-ET_WRITE_MODEL=deepseek/deepseek-v4-pro}";;
    --b-profile) B_PROFILE="$2"; shift;;
    --b-env) B_ENV="$2"; B_PROFILE="cloud"; shift;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
  shift
done

WORK="$(mktemp -d)"; PID=""
cleanup() { [ -n "$PID" ] && kill "$PID" 2>/dev/null || true; rm -rf "$WORK"; }
trap cleanup EXIT
[ -f "$ROOT/.env" ] && set -a && . "$ROOT/.env" && set +a
export LITELLM_MASTER_KEY="${LITELLM_MASTER_KEY:-sk-smoke-$RANDOM}"
if [ -n "$MOCK" ]; then
  for k in ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY DEEPSEEK_API_KEY; do export "$k=${!k:-mock}"; done
  export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
fi

start_gateway() {  # $1 = leg name, rest = env assignments for etctl
  local leg="$1"; shift
  export ET_STATE_DIR="$WORK/$leg/state"
  env "$@" "$PY" "$ROOT/scripts/etctl.py" --profile "$PROFILE" build $MOCK --out "$WORK/$leg/gw" >/dev/null
  (cd "$WORK/$leg/gw" && exec "$LITELLM" --config litellm.config.yaml --port "$PORT" >"$WORK/$leg.log" 2>&1) &
  PID=$!
  for _ in $(seq 1 90); do
    curl -sf "http://127.0.0.1:$PORT/health/liveliness" >/dev/null 2>&1 && return 0
    kill -0 "$PID" 2>/dev/null || { cat "$WORK/$leg.log"; echo "gateway failed to start" >&2; exit 1; }
    sleep 1
  done
  echo "gateway did not become healthy" >&2; exit 1
}
stop_gateway() { kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; PID=""; }

ask() {  # Anthropic-format request, the same format Claude Code sends
  curl -s -o "$WORK/resp.json" -w '%{http_code}' "http://127.0.0.1:$PORT/v1/messages" \
    -H "x-api-key: $LITELLM_MASTER_KEY" -H "content-type: application/json" -H "anthropic-version: 2023-06-01" \
    -d '{"model":"et-write","max_tokens":20,"messages":[{"role":"user","content":"Reply with the single word: ready"}]}'
}

leg() {  # $1 = leg name, $2 = profile, $3 = optional env assignment
  local name="$1"; PROFILE="$2"; local extra="${3:-}"
  echo "== Leg $name: profile=$PROFILE ${extra}"
  if [ -n "$extra" ]; then start_gateway "$name" "$extra"; else start_gateway "$name" "ET_PROFILE=$PROFILE"; fi
  "$PY" "$ROOT/scripts/etctl.py" start-run --label "smoke-$name" >/dev/null
  local code; code="$(ask)"
  sleep 1
  local model; model="$("$PY" -c "import json,sys;rows=[json.loads(l) for l in open(sys.argv[1])];print(rows[-1]['model'])" "$ET_STATE_DIR/ledger.jsonl" 2>/dev/null || echo '?')"
  echo "   HTTP $code via $model: $(head -c 160 "$WORK/resp.json")"
  [ "$code" = "200" ] || { echo "FAIL: leg $name did not answer"; tail -20 "$WORK/$name.log"; exit 1; }
  eval "MODEL_$name=\"$model\""
  stop_gateway
}

leg A cloud
leg B "$B_PROFILE" "$B_ENV"
if [ "$MODEL_A" = "$MODEL_B" ]; then echo "FAIL: both legs used $MODEL_A"; exit 1; fi
echo "PASS: switched et-write from $MODEL_A to $MODEL_B with no code change"

echo "== Budget: a run capped at 0.000001 must be refused before anything is sent"
PROFILE=cloud; start_gateway C "ET_PROFILE=cloud"
"$PY" "$ROOT/scripts/etctl.py" start-run --label smoke-cap --cap 0.000001 >/dev/null
code="$(ask)"
if [ "$code" = "400" ] && grep -q ESSAY_TEAM_BUDGET_EXCEEDED "$WORK/resp.json"; then
  echo "PASS: refused with HTTP 400 ESSAY_TEAM_BUDGET_EXCEEDED (Claude Code will not retry a 400)"
else
  echo "FAIL: expected a budget refusal, got HTTP $code: $(cat "$WORK/resp.json")"; exit 1
fi
[ -f "$ET_STATE_DIR/ledger.jsonl" ] && { echo "FAIL: refused request was logged as spend"; exit 1; }
stop_gateway
echo "All smoke tests passed."
