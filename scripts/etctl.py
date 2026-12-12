#!/usr/bin/env python3
"""etctl: control script for the Essay Team model-routing layer.

  check       validate config/models.yaml and print the routing table
  build       generate gateway/ files (LiteLLM config, Claude Code env, budget)
  install     build, then install agents + skills into ~/.claude with per-agent routing
  uninstall   remove what `install` added and restore backed-up files
  start-run   open a budgeted run (the per-run cap applies to it)
  status      spend for the current run and this month
  end-run     close the current run

Only config/models.yaml names models or providers. Keys come from the environment
or from a .env file at the repository root.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install -r requirements.txt")

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "config" / "models.yaml"
GATEWAY = REPO / "gateway"
PROFILES = ("cloud", "hybrid", "local", "native")
ROUTERS = ("litellm-direct", "aliases")
SLOTS = ("opus", "sonnet", "haiku")
GROUP = "et-{}"


# ---------------------------------------------------------------- config

def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand(text: str) -> str:
    def sub(m):
        val = os.environ.get(m.group(1))
        if val:
            return val
        if m.group(2) is not None:
            return m.group(2)
        raise SystemExit(f"config: ${{{m.group(1)}}} is not set and has no default")
    return _VAR.sub(sub, text)


def load_config(path: Path = CONFIG, profile: str | None = None) -> dict:
    load_dotenv(REPO / ".env")
    cfg = yaml.safe_load(expand(path.read_text()))
    if profile:
        cfg["profile"] = profile
    validate(cfg)
    return cfg


def provider_of(model: str) -> str:
    return model.split("/", 1)[0]


def deployments(cfg: dict, tier: str) -> list[str]:
    t = cfg["tiers"][tier]
    prof = cfg["profile"]
    if prof == "cloud":
        return list(t["cloud"])
    if prof == "hybrid":
        return list(t["cloud"]) + [t["local"]]
    if prof == "local":
        return [t["local"]]
    return []


def agent_tier(cfg: dict, agent: str) -> str | None:
    """The tier an agent really runs on (alias mode shares Claude Code's 3 slots)."""
    if cfg.get("router") == "aliases":
        am = cfg["alias_mode"]
        slot = am["agents"].get(agent)
        return am["slots"][slot] if slot else None
    return cfg["agents"].get(agent)


def background_tier(cfg: dict) -> str:
    return cfg["alias_mode"]["slots"]["haiku"] if cfg.get("router") == "aliases" else "background"


def is_local(cfg: dict, model: str) -> bool:
    return bool(cfg["providers"].get(provider_of(model), {}).get("local"))


def validate(cfg: dict) -> None:
    errs = []
    if cfg.get("profile") not in PROFILES:
        errs.append(f"profile must be one of {PROFILES}, got {cfg.get('profile')!r}")
    if cfg.get("router") not in ROUTERS:
        errs.append(f"router must be one of {ROUTERS}, got {cfg.get('router')!r}")
    tiers = cfg.get("tiers", {})
    for name in ("orchestrate", "background"):
        if name not in tiers:
            errs.append(f"tiers.{name} is required")
    for agent, tier in cfg.get("agents", {}).items():
        if tier not in tiers:
            errs.append(f"agents.{agent} uses unknown tier {tier!r}")
    for tname, t in tiers.items():
        if not t.get("cloud"):
            errs.append(f"tiers.{tname}.cloud needs at least one model")
        for m in list(t.get("cloud", [])) + [t.get("local", "")]:
            if m and provider_of(m) not in cfg.get("providers", {}):
                errs.append(f"tiers.{tname}: provider {provider_of(m)!r} of {m!r} is not in providers")
    if cfg.get("router") == "aliases":
        am = cfg.get("alias_mode") or {}
        for slot in SLOTS:
            if (am.get("slots") or {}).get(slot) not in tiers:
                errs.append(f"alias_mode.slots.{slot} must name a tier")
        for agent in cfg.get("agents", {}):
            if (am.get("agents") or {}).get(agent) not in SLOTS:
                errs.append(f"alias_mode.agents.{agent} must be one of {SLOTS}")
    b = cfg.get("budget", {})
    for k in ("per_run", "monthly", "usd_per_gbp"):
        try:
            if float(b.get(k, "x")) <= 0:
                raise ValueError
        except ValueError:
            errs.append(f"budget.{k} must be a positive number")
    if not errs:
        errs += independence_errors(cfg)
    if errs:
        raise SystemExit("config/models.yaml has problems:\n  - " + "\n  - ".join(errs))


def independence_errors(cfg: dict) -> list[str]:
    ind = cfg.get("independence", {})
    if not ind.get("enforce") or cfg["profile"] == "native":
        return []
    d_models = deployments(cfg, agent_tier(cfg, ind["drafter"]))
    errs = []
    for v in ind.get("verifiers", []):
        for m in deployments(cfg, agent_tier(cfg, v)):
            if is_local(cfg, m):
                clash = m in d_models
                why = "the same local model"
            else:
                clash = provider_of(m) in {provider_of(x) for x in d_models if not is_local(cfg, x)}
                why = f"the same provider ({provider_of(m)})"
            if clash:
                errs.append(
                    f"independence: {v} could run on {m}, {why} as {ind['drafter']}. "
                    "Pick a different provider/model for the verifier tier."
                )
    return errs


# ---------------------------------------------------------------- prices

def model_price(cfg: dict, model: str) -> dict:
    if is_local(cfg, model):
        return {"in": 0.0, "out": 0.0}
    override = (cfg.get("prices") or {}).get(model)
    if override:
        return {"in": float(override["in_per_m"]) / 1e6, "out": float(override["out_per_m"]) / 1e6}
    try:
        import litellm
    except ImportError:
        raise SystemExit("litellm is needed to look up prices: pip install -r requirements.txt")
    table = litellm.model_cost
    for key in (model, model.split("/", 1)[-1]):
        info = table.get(key)
        if info and info.get("input_cost_per_token") is not None:
            return {"in": info["input_cost_per_token"], "out": info.get("output_cost_per_token", 0.0)}
    raise SystemExit(
        f"No price known for {model}. Add it under `prices:` in config/models.yaml "
        "(in_per_m / out_per_m in USD) so the budget guard can estimate it."
    )


def tier_prices(cfg: dict) -> dict:
    out = {}
    for tier in cfg["tiers"]:
        ps = [model_price(cfg, m) for m in deployments(cfg, tier)]
        out[GROUP.format(tier)] = {
            "in": max(p["in"] for p in ps),
            "out": max(p["out"] for p in ps),
        }
    out["*"] = out[GROUP.format("orchestrate")]
    return out


# ---------------------------------------------------------------- generation

def litellm_params(cfg: dict, model: str) -> dict:
    prov = cfg["providers"][provider_of(model)]
    p = {"model": model}
    if prov.get("key_env"):
        p["api_key"] = f"os.environ/{prov['key_env']}"
    if prov.get("base_env"):
        p["api_base"] = f"os.environ/{prov['base_env']}"
    if prov.get("local"):
        p["num_ctx"] = int(prov.get("num_ctx", 32768))
    return p


def litellm_config(cfg: dict, mock: bool = False) -> dict:
    model_list, fallbacks = [], []
    for tier in cfg["tiers"]:
        group = GROUP.format(tier)
        deps = deployments(cfg, tier)
        names = [group] + [f"{group}~fb{i}" for i in range(1, len(deps))]
        for name, model in zip(names, deps):
            params = litellm_params(cfg, model)
            if mock:
                params["mock_response"] = f"[mock {model}] ok"
            model_list.append({"model_name": name, "litellm_params": params})
        if len(names) > 1:
            fallbacks.append({group: names[1:]})
    # Anything Claude Code asks for by another name goes to the orchestrate tier.
    star = litellm_params(cfg, deployments(cfg, "orchestrate")[0])
    if mock:
        star["mock_response"] = "[mock *] ok"
    model_list.append({"model_name": "*", "litellm_params": star})
    return {
        "model_list": model_list,
        "router_settings": {"fallbacks": fallbacks, "num_retries": 1},
        "litellm_settings": {
            "callbacks": "budget_guard.proxy_handler_instance",
            "drop_params": True,
        },
        "general_settings": {"master_key": "os.environ/LITELLM_MASTER_KEY"},
    }


def gateway_url(cfg: dict) -> str:
    g = cfg["gateway"]
    return f"http://{g['host']}:{g['port']}"


def env_script(cfg: dict) -> str:
    orch, bg = GROUP.format("orchestrate"), GROUP.format(background_tier(cfg))
    lines = [
        "# Generated by scripts/etctl.py build. Source it before starting Claude Code:",
        "#   source gateway/claude-env.sh",
        f'export ESSAY_TEAM_HOME="{REPO}"',
        f'export ET_STATE_DIR="${{ET_STATE_DIR:-$HOME/.essay-team}}"',
    ]
    if cfg["profile"] == "native":
        lines.append("# profile: native. Claude Code talks to Anthropic directly; nothing else to set.")
        return "\n".join(lines) + "\n"
    lines += [
        f'export ANTHROPIC_BASE_URL="{gateway_url(cfg)}"',
        'export ANTHROPIC_AUTH_TOKEN="$LITELLM_MASTER_KEY"',
        f'export ANTHROPIC_MODEL="{orch}"',
    ]
    if cfg["router"] == "aliases":
        slots = cfg["alias_mode"]["slots"]
        lines += [f'export ANTHROPIC_DEFAULT_{s.upper()}_MODEL="{GROUP.format(slots[s])}"' for s in SLOTS]
    else:
        lines += [
            f'export ANTHROPIC_DEFAULT_OPUS_MODEL="{orch}"',
            f'export ANTHROPIC_DEFAULT_SONNET_MODEL="{orch}"',
            f'export ANTHROPIC_DEFAULT_HAIKU_MODEL="{bg}"',
        ]
    return "\n".join(lines) + "\n"


def budget_json(cfg: dict) -> dict:
    b = cfg["budget"]
    rate = float(b["usd_per_gbp"]) if b.get("currency", "GBP") == "GBP" else 1.0
    data = {
        "currency": b.get("currency", "GBP"),
        "usd_per_unit": rate,
        "per_run_usd": round(float(b["per_run"]) * rate, 6),
        "monthly_usd": round(float(b["monthly"]) * rate, 6),
        "est_output_tokens": int(b.get("est_output_tokens", 4096)),
        "profile": cfg["profile"],
    }
    if cfg["profile"] != "native":
        data["prices"] = tier_prices(cfg)
    return data


def state_dir() -> Path:
    return Path(os.environ.get("ET_STATE_DIR", Path.home() / ".essay-team")).expanduser()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(f"  wrote {path.relative_to(REPO) if path.is_relative_to(REPO) else path}")


def build(cfg: dict, out: Path = GATEWAY, mock: bool = False) -> None:
    print(f"Building gateway files (profile={cfg['profile']}, router={cfg['router']})")
    if cfg["profile"] != "native":
        write(out / "litellm.config.yaml", yaml.safe_dump(litellm_config(cfg, mock), sort_keys=False))
        if out.resolve() != GATEWAY.resolve():
            # LiteLLM loads the callback module from the config file's folder.
            shutil.copy2(GATEWAY / "budget_guard.py", out / "budget_guard.py")
    write(out / "claude-env.sh", env_script(cfg))
    sd = state_dir()
    write(sd / "budget.json", json.dumps(budget_json(cfg), indent=2) + "\n")


# ---------------------------------------------------------------- install

def render_agent(cfg: dict, text: str, agent: str) -> str:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise SystemExit(f"agents/{agent}.md has no frontmatter")
    front, body = m.group(1), text[m.end():]
    tier = agent_tier(cfg, agent)
    if cfg["profile"] == "native" or tier is None:
        model = "inherit"
    elif cfg["router"] == "aliases":
        model = cfg["alias_mode"]["agents"][agent]
    else:
        model = GROUP.format(tier)
    if re.search(r"^model:.*$", front, re.M):
        front = re.sub(r"^model:.*$", f"model: {model}", front, flags=re.M)
    else:
        front += f"\nmodel: {model}"
    return f"---\n{front}\n---\n{body}"


def install(cfg: dict, target: Path, dry_run: bool = False) -> None:
    build(cfg)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target / ".essay-team-backup" / stamp
    manifest = {"installed": [], "backup": str(backup)}
    plan: list[tuple[Path, str | None, Path | None]] = []
    for src in sorted((REPO / "agents").glob("*.md")):
        plan.append((target / "agents" / src.name, render_agent(cfg, src.read_text(), src.stem), None))
    for skill in ("essay-team", "humanizer", "lecture-podcast"):
        for src in sorted((REPO / "skills" / skill).rglob("*")):
            if src.is_file():
                plan.append((target / "skills" / skill / src.relative_to(REPO / "skills" / skill), None, src))

    for dest, text, src in plan:
        print(f"  {'would install' if dry_run else 'install'} {dest}")
        if dry_run:
            continue
        new = text if text is not None else None
        if dest.exists():
            same = (dest.read_text() == new) if new is not None else (dest.read_bytes() == src.read_bytes())
            if not same:
                bdest = backup / dest.relative_to(dest.anchor)
                bdest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, bdest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if new is not None:
            dest.write_text(new)
        else:
            shutil.copy2(src, dest)
        manifest["installed"].append(str(dest))
    if not dry_run:
        sd = state_dir()
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "install-manifest.json").write_text(json.dumps(manifest, indent=2))
        print(f"Installed {len(manifest['installed'])} files. Backups (if any): {backup}")
        if cfg["profile"] != "native":
            print("Next: start the gateway (docs/SETUP.md), `source gateway/claude-env.sh`, then `claude`.")


def uninstall() -> None:
    sd = state_dir()
    mpath = sd / "install-manifest.json"
    if not mpath.exists():
        raise SystemExit("Nothing to uninstall (no install-manifest.json).")
    manifest = json.loads(mpath.read_text())
    backup = Path(manifest["backup"])
    for p in map(Path, manifest["installed"]):
        b = backup / p.relative_to(p.anchor)
        if b.exists():
            shutil.copy2(b, p)
            print(f"  restored {p}")
        elif p.exists():
            p.unlink()
            print(f"  removed {p}")
    mpath.unlink()


# ---------------------------------------------------------------- runs & spend

def _read(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def ledger() -> list[dict]:
    p = state_dir() / "ledger.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def start_run(label: str, cap: float | None) -> None:
    sd = state_dir()
    budget = _read(sd / "budget.json", None)
    if budget is None:
        raise SystemExit("No budget.json. Run `etctl.py build` first.")
    current = _read(sd / "current_run.json", None)
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or "essay"
    if current and current.get("label") == slug:
        print(f"Resuming run {current['run_id']}")
        return status()
    if current:
        raise SystemExit(f"Run {current['run_id']} is still open. Close it with `etctl.py end-run` first.")
    cap_usd = cap * budget["usd_per_unit"] if cap else budget["per_run_usd"]
    run = {
        "run_id": f"{dt.date.today().isoformat()}-{slug}-{secrets.token_hex(2)}",
        "label": slug,
        "cap_usd": cap_usd,
        "started": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    sd.mkdir(parents=True, exist_ok=True)
    (sd / "current_run.json").write_text(json.dumps(run, indent=2))
    print(f"Started run {run['run_id']} with a cap of {cap_usd / budget['usd_per_unit']:.2f} {budget['currency']}")


def summarise(as_json: bool = False) -> dict:
    sd = state_dir()
    budget = _read(sd / "budget.json", {"usd_per_unit": 1.0, "currency": "USD", "monthly_usd": 0, "per_run_usd": 0})
    run = _read(sd / "current_run.json", {})
    rows = ledger()
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    rate, cur = budget["usd_per_unit"], budget["currency"]
    run_rows = [r for r in rows if run and r.get("run_id") == run.get("run_id")]
    by_tier: dict[str, float] = {}
    for r in run_rows:
        by_tier[r.get("tier") or "?"] = by_tier.get(r.get("tier") or "?", 0.0) + r["cost_usd"]
    month_usd = sum(r["cost_usd"] for r in rows if r["ts"].startswith(month))
    out = {
        "currency": cur,
        "run_id": run.get("run_id"),
        "run_spent": round(sum(r["cost_usd"] for r in run_rows) / rate, 4),
        "run_cap": round(run.get("cap_usd", budget["per_run_usd"]) / rate, 2) if run else None,
        "run_by_tier": {k: round(v / rate, 4) for k, v in sorted(by_tier.items())},
        "run_requests": len(run_rows),
        "month": month,
        "month_spent": round(month_usd / rate, 4),
        "month_cap": round(budget["monthly_usd"] / rate, 2),
    }
    return out


def status(as_json: bool = False) -> None:
    s = summarise()
    if as_json:
        print(json.dumps(s, indent=2))
        return
    c = s["currency"]
    if s["run_id"]:
        print(f"Run {s['run_id']}: {s['run_spent']:.2f} of {s['run_cap']:.2f} {c} ({s['run_requests']} requests)")
        for t, v in s["run_by_tier"].items():
            print(f"  {t:16} {v:.4f} {c}")
    else:
        print("No run open.")
    print(f"Month {s['month']}: {s['month_spent']:.2f} of {s['month_cap']:.2f} {c}")
    agent_tiers = set(s["run_by_tier"]) - {"et-orchestrate", "et-background", "*", "?"}
    if s["run_requests"] >= 20 and not agent_tiers:
        print("Note: every request in this run went to the main-session tier. If agents have run,\n"
              "per-agent routing isn't reaching the gateway: set `router: aliases` in config/models.yaml\n"
              "and run `etctl.py install` again (see docs/SETUP.md, 'Check per-agent routing').")


def end_run() -> None:
    sd = state_dir()
    run = _read(sd / "current_run.json", None)
    if not run:
        raise SystemExit("No run open.")
    s = summarise()
    s["ended"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with (sd / "runs.jsonl").open("a") as f:
        f.write(json.dumps(s) + "\n")
    (sd / "current_run.json").unlink()
    print(f"Closed run {run['run_id']}: {s['run_spent']:.2f} {s['currency']} spent.")


# ---------------------------------------------------------------- check

def check(cfg: dict) -> None:
    print(f"profile={cfg['profile']}  router={cfg['router']}")
    if cfg["profile"] == "native":
        print("native: no gateway; every agent uses Claude Code's own model (model: inherit).")
        return
    prices = tier_prices(cfg)
    print(f"{'agent':16} {'tier':12} {'models (primary → fallbacks)':60} $/M in/out (worst case)")
    rows = [(a, agent_tier(cfg, a)) for a in cfg["agents"]] + [("(main session)", "orchestrate"), ("(background)", background_tier(cfg))]
    for agent, tier in rows:
        p = prices[GROUP.format(tier)]
        print(f"{agent:16} {tier:12} {' → '.join(deployments(cfg, tier)):60} {p['in']*1e6:.2f}/{p['out']*1e6:.2f}")
    print("independence: OK" if cfg.get("independence", {}).get("enforce") else "independence: not enforced")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="etctl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--profile", choices=PROFILES, help="override the profile in models.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, default=GATEWAY)
    b.add_argument("--mock", action="store_true", help="mock responses (offline tests only)")
    i = sub.add_parser("install")
    i.add_argument("--target", type=Path, default=Path.home() / ".claude")
    i.add_argument("--dry-run", action="store_true")
    sub.add_parser("uninstall")
    s = sub.add_parser("start-run")
    s.add_argument("--label", required=True)
    s.add_argument("--cap", type=float, help="cap for this run, in the budget currency")
    st = sub.add_parser("status")
    st.add_argument("--json", action="store_true")
    sub.add_parser("end-run")
    a = ap.parse_args(argv)

    if a.cmd in ("check", "build", "install"):
        cfg = load_config(a.config, a.profile)
        if a.cmd == "check":
            check(cfg)
        elif a.cmd == "build":
            build(cfg, a.out, a.mock)
        else:
            install(cfg, a.target, a.dry_run)
    elif a.cmd == "uninstall":
        uninstall()
    elif a.cmd == "start-run":
        start_run(a.label, a.cap)
    elif a.cmd == "status":
        status(a.json)
    elif a.cmd == "end-run":
        end_run()


if __name__ == "__main__":
    main()
