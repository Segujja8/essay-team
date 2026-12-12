#!/usr/bin/env python3
"""Check that every reference in sources.md / checked-sources.md exists, using the
OpenAlex REST API directly (no AI model, no connector, no WebSearch).

For each reference it looks up the DOI, or searches the title if there is no DOI,
then compares title, year and first author, and flags retracted works.

Usage:
  openalex_check.py sources.md [--out openalex-check.md]
Optional environment: OPENALEX_API_KEY, OPENALEX_MAILTO (polite pool; leave unset
to send no contact details).
Exit code 0 = all found, 1 = something not found / mismatched / retracted, 2 = error.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.openalex.org"
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s)>\]]+", re.I)
ENTRY_RE = re.compile(r"^\s*(?:\d+\.|[-*•])\s+(?P<ref>[^()\n]+?\s*\((?P<year>\d{4})[a-z]?\).*)$", re.M)
TITLE_RE = re.compile(r"\(\d{4}[a-z]?\)\s*(?:'(?P<q>[^']+)'|‘(?P<q2>[^’]+)’|\*(?P<b>[^*]+)\*)")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"\s+", " ", s)).strip()


def parse_refs(text: str) -> list[dict]:
    m = re.search(r"^#+\s*Verified sources.*$", text, re.I | re.M)
    if m:
        text = text[m.end():]
    refs = []
    for em in ENTRY_RE.finditer(text):
        ref = em.group("ref").strip()
        tm = TITLE_RE.search(ref)
        title = (tm.group("q") or tm.group("q2") or tm.group("b")) if tm else None
        doi = DOI_RE.search(ref)
        refs.append({
            "ref": ref,
            "year": int(em.group("year")),
            "surname": norm(ref.split(",")[0]).split(" ")[-1] if "," in ref else norm(ref.split("(")[0]),
            "title": title,
            "doi": doi.group(0).rstrip(".,;") if doi else None,
        })
    return refs


def fetch(path: str, params: dict | None = None) -> dict | None:
    params = dict(params or {})
    if os.environ.get("OPENALEX_API_KEY"):
        params["api_key"] = os.environ["OPENALEX_API_KEY"]
    if os.environ.get("OPENALEX_MAILTO"):
        params["mailto"] = os.environ["OPENALEX_MAILTO"]
    url = f"{API}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": "essay-team-openalex-check/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    return None


def lookup(ref: dict, fetcher=fetch) -> dict | None:
    if ref["doi"]:
        w = fetcher(f"/works/doi:{urllib.parse.quote(ref['doi'], safe='/')}")
        if w:
            return w
    if ref["title"]:
        res = fetcher("/works", {"filter": f"title.search:{ref['title'][:200]}", "per-page": "5"})
        best, best_sim = None, 0.0
        for w in (res or {}).get("results", []):
            sim = difflib.SequenceMatcher(None, norm(ref["title"]), norm(w.get("title") or "")).ratio()
            if sim > best_sim:
                best, best_sim = w, sim
        return best
    return None


def judge(ref: dict, w: dict | None) -> tuple[str, str]:
    if not w:
        return "✗ not found", "No OpenAlex record for the DOI or title."
    notes = []
    sim = difflib.SequenceMatcher(None, norm(ref["title"] or ""), norm(w.get("title") or "")).ratio() if ref["title"] else None
    year_ok = w.get("publication_year") in (ref["year"], ref["year"] - 1, ref["year"] + 1)
    authors = " ".join(norm((a.get("author") or {}).get("display_name", "")) for a in w.get("authorships", [])[:5])
    author_ok = bool(ref["surname"]) and ref["surname"] in authors
    if w.get("is_retracted"):
        return "✗ retracted", "OpenAlex marks this work as retracted. Remove it."
    if sim is not None and sim < 0.75:
        notes.append(f"title differs (OpenAlex: '{w.get('title')}')")
    if not year_ok:
        notes.append(f"year differs (OpenAlex: {w.get('publication_year')})")
    if not author_ok:
        notes.append("first author not found in OpenAlex authors")
    link = w.get("doi") or w.get("id")
    if not notes:
        return "✓ found", f"{link} · cited by {w.get('cited_by_count', 0)}"
    if sim is not None and sim >= 0.75 and (year_ok or author_ok):
        return "~ found · details differ", "; ".join(notes) + f" · {link}"
    return "✗ mismatch", "; ".join(notes) + f" · {link}"


def run(text: str, fetcher=fetch) -> list[dict]:
    rows = []
    for ref in parse_refs(text):
        try:
            verdict, note = judge(ref, lookup(ref, fetcher))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            verdict, note = "? lookup failed", f"{type(e).__name__}: {e}"
        rows.append({"ref": ref["ref"], "verdict": verdict, "note": note})
    return rows


def report(rows: list[dict], name: str) -> str:
    ok = sum(r["verdict"].startswith("✓") for r in rows)
    out = [f"# OpenAlex check: {name}", "", f"Automated check (no AI model): {ok} of {len(rows)} found and matching.", "",
           "| # | Reference | Verdict | Notes |", "|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        ref = r["ref"].replace("|", "\\|")
        out.append(f"| {i} | {ref[:140]}{'…' if len(ref) > 140 else ''} | {r['verdict']} | {r['note'].replace('|', '/')} |")
    out += ["", "_Existence only: whether each source supports its claim is still checked by source-checker._"]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    try:
        text = a.sources.read_text()
    except OSError as e:
        print(f"cannot read {a.sources}: {e}", file=sys.stderr)
        return 2
    rows = run(text)
    if not rows:
        print("No references found to check.", file=sys.stderr)
        return 2
    rep = report(rows, a.sources.name)
    if a.out:
        a.out.write_text(rep)
    print(rep)
    return 0 if all(r["verdict"].startswith(("✓", "~")) for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
