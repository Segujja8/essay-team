from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.orm import sessionmaker

from app.db import models as m
from app.db.session import get_engine
from app.llm.client import LegalPackFindings, LLMClient, template_explanation
from app.tasks.scans import due_saved_searches

DOC = "The lease has 84 years remaining. Ground rent is £250 per annum."


class FakeMessages:
    def __init__(self, findings, stop="end_turn"):
        self.findings, self.stop = findings, stop
        self.kwargs = None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop, parsed_output=self.findings)


def llm_with(findings, stop="end_turn"):
    c = LLMClient()
    c.enabled = True
    c._client = SimpleNamespace(messages=FakeMessages(findings, stop))
    return c


def test_llm_extraction_uses_structured_output_and_checks_quotes():
    f = LegalPackFindings(lease_years_remaining=84, ground_rent_annual=250,
                          quotes=["84 years remaining", "invented quote not in document"])
    c = llm_with(f)
    res = c.extract_legal_pack(DOC)
    assert res.method.startswith("llm:") and res.findings.lease_years_remaining == 84
    assert c._client.messages.kwargs["output_format"] is LegalPackFindings
    assert any("not found verbatim" in w for w in res.warnings)


def test_llm_refusal_falls_back_to_keywords():
    res = llm_with(None, stop="refusal").extract_legal_pack(DOC)
    assert res.method == "keyword_fallback" and res.findings.lease_years_remaining == 84
    assert any("fallback" in w for w in res.warnings)


def test_llm_disabled_by_default():
    assert LLMClient().enabled is False


def test_template_explanation_mentions_missing_and_synthetic():
    txt = template_explanation({"address": "1 X", "asking_price": 100000, "fair_value": None, "score": 40,
                                "confidence": 20, "missing": ["monthly_rent"], "synthetic": True})
    assert "not enough comparable" in txt and "monthly_rent" in txt and "synthetic" in txt


def test_due_saved_searches():
    engine = get_engine("sqlite://")
    m.Base.metadata.drop_all(engine)
    m.Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    with sessionmaker(bind=engine)() as db:
        db.add_all([
            m.SavedSearch(name="never run", criteria={}, interval_minutes=60),
            m.SavedSearch(name="recent", criteria={}, interval_minutes=60, last_run_at=now - timedelta(minutes=5)),
            m.SavedSearch(name="stale", criteria={}, interval_minutes=60, last_run_at=now - timedelta(hours=2)),
            m.SavedSearch(name="manual", criteria={}, interval_minutes=None),
            m.SavedSearch(name="inactive", criteria={}, interval_minutes=60, active=False),
        ])
        db.commit()
        assert sorted(s.name for s in due_saved_searches(db, now)) == ["never run", "stale"]
