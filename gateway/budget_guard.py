"""Essay Team budget guard: a LiteLLM proxy callback.

Before each request it estimates the cost and refuses the request if it would take
spend past the per-run or monthly cap. After each successful request it records the
real cost in a ledger. No database is needed: everything is plain files in the state
directory (ET_STATE_DIR, default ~/.essay-team):

  budget.json       caps and per-tier prices, written by `etctl.py build`
  current_run.json  the active run, written by `etctl.py start-run`
  ledger.jsonl      one line per completed request

Refusals use HTTP 400 on purpose: Claude Code retries 429 and 5xx errors, but stops
on a 400, which is the safe behaviour when money has run out.
"""

from __future__ import annotations

import datetime as _dt
import fcntl
import json
import os
from pathlib import Path

from fastapi import HTTPException
from litellm.integrations.custom_logger import CustomLogger

BUDGET_ERROR = "ESSAY_TEAM_BUDGET_EXCEEDED"


def state_dir() -> Path:
    return Path(os.environ.get("ET_STATE_DIR", Path.home() / ".essay-team")).expanduser()


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def read_ledger(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def spend(rows: list[dict], run_id: str | None, month: str) -> tuple[float, float]:
    run = sum(r.get("cost_usd", 0.0) for r in rows if run_id and r.get("run_id") == run_id)
    mon = sum(r.get("cost_usd", 0.0) for r in rows if str(r.get("ts", "")).startswith(month))
    return run, mon


def estimate_cost(data: dict, prices: dict, est_output_tokens: int) -> float:
    """Upper-bound-ish estimate: about 4 characters per input token."""
    group = data.get("model", "")
    p = prices.get(group) or prices.get("*") or {"in": 0.0, "out": 0.0}
    payload = json.dumps(
        [data.get("system"), data.get("messages"), data.get("tools")], default=str
    )
    in_tokens = len(payload) / 4
    out_tokens = min(int(data.get("max_tokens") or est_output_tokens), est_output_tokens)
    return in_tokens * p["in"] + out_tokens * p["out"]


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


class BudgetGuard(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        sd = state_dir()
        budget = _read_json(sd / "budget.json", None)
        if budget is None:
            raise HTTPException(
                status_code=400,
                detail={"error": f"{BUDGET_ERROR}: no budget.json in {sd}. Run `etctl.py build` first."},
            )
        run = _read_json(sd / "current_run.json", {})
        run_id = run.get("run_id")
        rows = read_ledger(sd / "ledger.jsonl")
        month = _now().strftime("%Y-%m")
        run_spent, month_spent = spend(rows, run_id, month)
        est = estimate_cost(data, budget.get("prices", {}), budget.get("est_output_tokens", 4096))
        rate = budget.get("usd_per_unit", 1.0)
        cur = budget.get("currency", "USD")

        def fmt(usd: float) -> str:
            return f"{usd / rate:.2f} {cur}"

        if run_id:
            cap = run.get("cap_usd", budget["per_run_usd"])
            if run_spent + est > cap:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": (
                            f"{BUDGET_ERROR}: run '{run_id}' has spent {fmt(run_spent)} of its "
                            f"{fmt(cap)} cap; the next request (about {fmt(est)}) would go over. "
                            "Stop and save progress. Raise the cap or resume later."
                        )
                    },
                )
        if month_spent + est > budget["monthly_usd"]:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": (
                        f"{BUDGET_ERROR}: this month has spent {fmt(month_spent)} of the "
                        f"{fmt(budget['monthly_usd'])} monthly cap. Stop and save progress."
                    )
                },
            )
        return data

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        slo = kwargs.get("standard_logging_object") or {}
        cost = kwargs.get("response_cost")
        if cost is None:
            cost = slo.get("response_cost") or 0.0
        meta = (kwargs.get("litellm_params") or {}).get("metadata") or {}
        sd = state_dir()
        sd.mkdir(parents=True, exist_ok=True)
        run = _read_json(sd / "current_run.json", {})
        tier = slo.get("model_group") or meta.get("model_group")
        model = slo.get("model") or kwargs.get("model") or ""
        in_tok = slo.get("prompt_tokens") or 0
        out_tok = slo.get("completion_tokens") or 0
        if not cost and (in_tok or out_tok):
            # LiteLLM reports 0 for models missing from its price list (and for mocks).
            # Never log paid tokens as free: fall back to the tier price in budget.json.
            p = _read_json(sd / "budget.json", {}).get("prices", {}).get(tier or "*") or {}
            cost = in_tok * p.get("in", 0.0) + out_tok * p.get("out", 0.0)
        row = {
            "ts": _now().isoformat(timespec="seconds"),
            "run_id": run.get("run_id"),
            "tier": tier,
            "model": model,
            "provider": slo.get("custom_llm_provider") or model.split("/", 1)[0],
            "in_tokens": in_tok,
            "out_tokens": out_tok,
            "cost_usd": float(cost or 0.0),
        }
        with (sd / "ledger.jsonl").open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(json.dumps(row) + "\n")
            fcntl.flock(f, fcntl.LOCK_UN)


proxy_handler_instance = BudgetGuard()
