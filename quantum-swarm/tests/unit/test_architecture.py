"""Import-boundary guards. Grow these as layers get code."""
import ast
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "quantum_swarm"
ROOT = SRC.parents[1]
LLM_MODULES = {"anthropic", "openai", "langchain", "langgraph", "litellm"}


def _imports(pkg: Path):
    for f in pkg.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Import):
                yield f, [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                yield f, [("." * node.level) + (node.module or "")]


def test_risk_and_execution_never_import_llm_clients():
    for layer in ("risk", "execution", "config"):
        for f, names in _imports(SRC / layer):
            for n in names:
                assert n.split(".")[0] not in LLM_MODULES, f"{f} imports {n}"


def test_production_never_imports_research():
    for f, names in _imports(SRC):
        if "research" in f.parts:
            continue
        for n in names:
            assert "research" not in n, f"{f} imports research module {n}"


def test_json_schemas_are_current():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "export_json_schemas.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
