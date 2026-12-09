from quantum_swarm.agents.registry import AGENTS, Permission, validate_registry
from quantum_swarm.contracts import ALL_PAYLOADS
from quantum_swarm.contracts.enums import Department


def test_registry_has_no_governance_violations():
    assert validate_registry() == []


def test_exactly_25_agents_with_sequential_ids():
    assert sorted(AGENTS) == [f"A{i:02d}" for i in range(1, 26)]


def test_department_sizes_match_brief():
    sizes = {d: sum(1 for a in AGENTS.values() if a.department is d) for d in Department}
    assert sizes == {
        Department.MARKET_INTELLIGENCE: 6, Department.QUANT_RESEARCH: 6,
        Department.INDEPENDENT_VERIFICATION: 5, Department.RISK_MANAGEMENT: 4,
        Department.MANAGEMENT_EXECUTION: 4,
    }


def test_every_output_has_a_contract():
    names = {p.__name__ for p in ALL_PAYLOADS}
    for a in AGENTS.values():
        assert set(a.outputs) <= names, a.agent_id


def test_risk_agents_never_call_llm():
    for a in AGENTS.values():
        if a.department is Department.RISK_MANAGEMENT or Permission.SUBMIT_ORDER in a.permissions:
            assert Permission.CALL_LLM not in a.permissions
