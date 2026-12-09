"""Write JSON Schema files for every contract into ./schemas.

    python scripts/export_json_schemas.py          # write
    python scripts/export_json_schemas.py --check  # fail if files are stale (CI)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from quantum_swarm.contracts import ALL_PAYLOADS, AgentEnvelope  # noqa: E402


def render() -> dict[str, str]:
    out = {}
    for model in (AgentEnvelope, *ALL_PAYLOADS):
        schema = model.model_json_schema(mode="serialization")
        out[f"{model.__name__}.schema.json"] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    return out


def main() -> int:
    target = ROOT / "schemas"
    target.mkdir(exist_ok=True)
    files = render()
    if "--check" in sys.argv:
        stale = [n for n, c in files.items() if not (target / n).exists() or (target / n).read_text() != c]
        if stale:
            print("Stale schemas:", ", ".join(stale))
            return 1
        print("Schemas up to date.")
        return 0
    for name, content in files.items():
        (target / name).write_text(content)
    print(f"Wrote {len(files)} schemas to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
