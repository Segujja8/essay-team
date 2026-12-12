"""Offline tests for the Essay Team scripts. Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))

import openalex_check  # noqa: E402
import verify_citations  # noqa: E402

# REST-shaped record built from the real OpenAlex entry W2016614869 (fetched 12 Dec 2026).
BOULIANNE = {
    "id": "https://openalex.org/W2016614869",
    "doi": "https://doi.org/10.1080/1369118x.2015.1008542",
    "title": "Social media use and participation: a meta-analysis of current research",
    "publication_year": 2015,
    "is_retracted": False,
    "cited_by_count": 1949,
    "authorships": [{"author": {"display_name": "Shelley Boulianne"}}],
}


def fake_fetch(path, params=None):
    if path.startswith("/works/doi:10.1080/1369118X.2015.1008542"):
        return BOULIANNE
    if path.startswith("/works/doi:10.1177/0002764213479375"):
        return dict(BOULIANNE, title="Unpacking the use of social media for protest behavior",
                    publication_year=2013, is_retracted=True,
                    authorships=[{"author": {"display_name": "Sebastián Valenzuela"}}])
    if path == "/works":
        return {"results": []}
    return None


class OpenAlexCheck(unittest.TestCase):
    def test_verdicts(self):
        rows = openalex_check.run((FIX / "checked-sources.md").read_text(), fetcher=fake_fetch)
        verdicts = [r["verdict"] for r in rows]
        self.assertEqual(verdicts, ["✓ found", "✗ not found", "✗ retracted"])

    def test_parse_title_and_doi(self):
        refs = openalex_check.parse_refs((FIX / "checked-sources.md").read_text())
        self.assertEqual(refs[0]["surname"], "boulianne")
        self.assertEqual(refs[0]["doi"], "10.1080/1369118X.2015.1008542")
        self.assertTrue(refs[0]["title"].startswith("Social media use"))


class VerifyCitations(unittest.TestCase):
    def _check(self, name):
        return verify_citations.check((FIX / name).read_text(), (FIX / "checked-sources.md").read_text())

    def test_good_draft_passes(self):
        res = self._check("draft-good.md")
        self.assertEqual(sum(len(v) for v in res["problems"].values()), 0, res["problems"])

    def test_bad_draft_problems(self):
        p = self._check("draft-bad.md")["problems"]
        self.assertEqual(p["missing_from_reference_list"], ["Smith et al. (2021)"])
        self.assertEqual(len(p["not_verified"]), 1)
        self.assertIn("Harrington", p["not_verified"][0])
        self.assertEqual(len(p["never_cited"]), 1)
        self.assertEqual(len(p["wording_differs"]), 1)
        self.assertTrue(p["order"])
        self.assertTrue(p["needs_source"])

    def test_access_date_ignored(self):
        # draft-good uses a different access date for Boulianne and still passes
        self.assertFalse(self._check("draft-good.md")["problems"]["wording_differs"])


class Etctl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import yaml  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("PyYAML not installed")
        import etctl
        cls.etctl = etctl

    def cfg(self, profile="cloud", router="litellm-direct"):
        c = self.etctl.load_config(profile=profile)
        c["router"] = router
        return c

    def test_render_direct(self):
        text = (ROOT / "agents" / "marker.md").read_text()
        out = self.etctl.render_agent(self.cfg(), text, "marker")
        self.assertIn("model: et-mark", out)
        self.assertEqual(out, self.etctl.render_agent(self.cfg(), out, "marker"))  # idempotent

    def test_render_aliases_and_native(self):
        text = (ROOT / "agents" / "essay-writer.md").read_text()
        al = self.etctl.render_agent(self.cfg(router="aliases"), text, "essay-writer")
        self.assertIn("model: opus", al)
        native = self.etctl.render_agent(self.cfg(profile="native"), al, "essay-writer")
        self.assertEqual(native, text)

    def test_alias_env_maps_slots(self):
        env = self.etctl.env_script(self.cfg(router="aliases"))
        self.assertIn('ANTHROPIC_DEFAULT_OPUS_MODEL="et-write"', env)
        self.assertIn('ANTHROPIC_DEFAULT_SONNET_MODEL="et-mark"', env)
        self.assertIn('ANTHROPIC_MODEL="et-orchestrate"', env)

    def test_prompt_body_unchanged(self):
        for f in (ROOT / "agents").glob("*.md"):
            text = f.read_text()
            body = lambda t: t.split("\n---\n", 1)[1]
            for router in ("litellm-direct", "aliases"):
                out = self.etctl.render_agent(self.cfg(router=router), text, f.stem)
                self.assertEqual(body(out), body(text), f.name)

    def test_independence_enforced(self):
        c = self.cfg()
        c["tiers"]["mark"]["cloud"] = ["anthropic/claude-opus-5-5"]
        self.assertTrue(self.etctl.independence_errors(c))
        c = self.cfg(router="aliases")
        c["alias_mode"]["agents"]["marker"] = "opus"   # marker shares the writer's slot
        self.assertTrue(self.etctl.independence_errors(c))
        c = self.cfg(profile="local")
        c["tiers"]["mark"]["local"] = c["tiers"]["write"]["local"]
        self.assertTrue(self.etctl.independence_errors(c))

    def test_no_model_names_outside_config(self):
        """Guardrail: model IDs live only in config/models.yaml."""
        import re
        pat = re.compile(r"claude-(opus|sonnet|haiku)-\d|gpt-\d|gemini-\d|deepseek-v\d|qwen\d|mistral-small")
        for f in list((ROOT / "scripts").glob("*.py")) + list((ROOT / "gateway").glob("*.py")) + list((ROOT / "agents").glob("*.md")) + list((ROOT / "skills" / "essay-team").glob("*.md")):
            self.assertIsNone(pat.search(f.read_text()), f"model name hardcoded in {f}")


if __name__ == "__main__":
    unittest.main()
