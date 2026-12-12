#!/usr/bin/env python3
"""Deterministic Harvard citation check. No model involved.

Compares an essay draft against checked-sources.md and reports:
  1. in-text citations with no matching entry in the draft's Reference list
  2. Reference list entries that are never cited in the text
  3. Reference list entries that are not in the verified section of checked-sources.md
  4. Reference list entries that differ from the verified wording
  5. Reference list not in alphabetical order
  6. [NEEDS SOURCE] flags still in the text

Usage:
  verify_citations.py DRAFT.md [--sources checked-sources.md] [--out citation-check.md]
Exit code 0 = no problems, 1 = problems found, 2 = could not read input.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

NAME = r"[A-Z][A-Za-z'’\-]+(?:\s(?:van|von|de|der|da|du|le|la)\s[A-Z][A-Za-z'’\-]+)?"
YEAR = r"(?:\d{4}[a-z]?|n\.d\.)"
# (Boulianne, 2015) / (Smith and Jones, 2020, p. 5) / (Smith et al., 2020; Jones, 2019a)
PAREN = re.compile(r"\(([^()]*?\b" + YEAR + r"\b[^()]*?)\)")
PAREN_ITEM = re.compile(
    r"^\s*(?:see\s+|e\.g\.,?\s+|cf\.\s+)?(?P<author>.+?),\s*(?P<year>" + YEAR + r")(?:,\s*pp?\.\s*[\d–\-]+)?\s*$"
)
# Boulianne (2015) / Smith and Jones (2020) / Smith et al. (2020, p. 5)
NARRATIVE = re.compile(
    r"(?P<author>" + NAME + r"(?:\s(?:and|&)\s" + NAME + r"|\set al\.)?)[’']?s?\s\((?P<year>" + YEAR + r")(?:,\s*pp?\.\s*[\d–\-]+)?\)"
)
REF_HEAD = re.compile(r"^#{0,6}\s*\**\s*(reference list|references|bibliography)\s*\**\s*:?\s*$", re.I | re.M)
REF_ENTRY_KEY = re.compile(r"^(?P<author>[^()]+?)\s*\((?P<year>" + YEAR + r")\)")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def first_surname(author: str) -> str:
    """'Smith, J. and Jones, K.' / 'Smith et al.' / 'World Health Organization' -> key."""
    a = re.split(r"\bet al\b|\band\b|&", author)[0]
    a = a.split(",")[0]
    return norm(a.replace("’", "'"))


def key(author: str, year: str) -> tuple[str, str]:
    return first_surname(author), year.lower()


def split_body_refs(text: str) -> tuple[str, list[str]]:
    m = None
    for m in REF_HEAD.finditer(text):
        pass  # use the last heading, in case the intro mentions "references"
    if not m:
        return text, []
    body, tail = text[: m.start()], text[m.end():]
    entries = []
    for line in tail.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            break
        line = re.sub(r"^(?:[-*•]|\d+\.)\s+", "", line)
        entries.append(line)
    return body, entries


def in_text_citations(body: str) -> list[tuple[str, str, str]]:
    found = []
    for m in PAREN.finditer(body):
        for item in m.group(1).split(";"):
            im = PAREN_ITEM.match(item)
            if im and re.search(r"[A-Za-z]", im.group("author")):
                found.append((*key(im.group("author"), im.group("year")), item.strip()))
    for m in NARRATIVE.finditer(body):
        found.append((*key(m.group("author"), m.group("year")), m.group(0)))
    return found


def verified_entries(sources_text: str) -> list[str]:
    """Entries under '## Verified sources' in checked-sources.md (or every numbered entry)."""
    m = re.search(r"^#+\s*Verified sources.*$", sources_text, re.I | re.M)
    section = sources_text[m.end():] if m else sources_text
    out = []
    for line in section.splitlines():
        s = line.strip()
        mm = re.match(r"^(?:\d+\.|[-*•])\s+(.*)$", s)
        if mm and REF_ENTRY_KEY.match(mm.group(1).strip("*")):
            out.append(mm.group(1).strip())
    return out


def entry_key(entry: str) -> tuple[str, str] | None:
    m = REF_ENTRY_KEY.match(entry.strip("* "))
    return key(m.group("author"), m.group("year")) if m else None


def strip_access(entry: str) -> str:
    """Compare references without markdown emphasis and the access date (which changes)."""
    e = re.sub(r"[*_]", "", entry)
    e = re.sub(r"\(Accessed:[^)]*\)", "", e)
    return norm(e).rstrip(". ")


def check(draft: str, sources: str | None) -> dict:
    body, refs = split_body_refs(draft)
    cites = in_text_citations(body)
    ref_keys = {}
    for r in refs:
        k = entry_key(r)
        if k:
            ref_keys.setdefault(k, r)
    cited = {(a, y) for a, y, _ in cites}
    problems: dict[str, list[str]] = {k: [] for k in (
        "missing_from_reference_list", "never_cited", "not_verified",
        "wording_differs", "order", "needs_source", "no_reference_list")}
    if not refs:
        problems["no_reference_list"].append("No 'Reference list' heading with entries was found.")
    seen = set()
    for a, y, raw in cites:
        if (a, y) not in ref_keys and (a, y) not in seen:
            problems["missing_from_reference_list"].append(raw)
            seen.add((a, y))
    for k, r in ref_keys.items():
        if k not in cited:
            problems["never_cited"].append(r)
    if sources is not None:
        ver = {}
        for v in verified_entries(sources):
            k = entry_key(v)
            if k:
                ver.setdefault(k, v)
        for k, r in ref_keys.items():
            if k not in ver:
                problems["not_verified"].append(r)
            elif strip_access(r) != strip_access(ver[k]):
                problems["wording_differs"].append(f"{r}\n      verified: {ver[k]}")
    order = [entry_key(r) for r in refs if entry_key(r)]
    if order != sorted(order):
        problems["order"].append("Reference list is not in alphabetical order by first author.")
    n = len(re.findall(r"\[NEEDS SOURCE\]", body))
    if n:
        problems["needs_source"].append(f"{n} [NEEDS SOURCE] flag(s) left in the text.")
    return {"citations": len(cites), "unique_cited": len(cited), "references": len(refs), "problems": problems}


LABELS = {
    "no_reference_list": "No reference list",
    "missing_from_reference_list": "Cited in the text but missing from the Reference list",
    "never_cited": "In the Reference list but never cited",
    "not_verified": "Not in the verified list (checked-sources.md)",
    "wording_differs": "Reference wording differs from the verified version",
    "order": "Order",
    "needs_source": "Unsupported claims",
}


def report(res: dict, draft_name: str) -> str:
    total = sum(len(v) for v in res["problems"].values())
    lines = [
        f"# Citation check: {draft_name}",
        "",
        f"Automated check (no AI model). {res['citations']} in-text citations "
        f"({res['unique_cited']} unique), {res['references']} reference-list entries.",
        "",
        f"**Result: {'PASS' if total == 0 else f'{total} problem(s)'}**",
        "",
    ]
    for k, items in res["problems"].items():
        if items:
            lines.append(f"## {LABELS[k]}")
            lines += [f"- {i}" for i in items]
            lines.append("")
    lines.append("_Limits: this checks matching and format, not whether a source supports the claim. "
                 "Unusual citation formats can be missed; the marker still reviews referencing._")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft", type=Path)
    ap.add_argument("--sources", type=Path, default=None, help="checked-sources.md (default: next to the draft)")
    ap.add_argument("--out", type=Path, default=None, help="write the Markdown report here")
    a = ap.parse_args(argv)
    try:
        draft = a.draft.read_text()
    except OSError as e:
        print(f"cannot read draft: {e}", file=sys.stderr)
        return 2
    src_path = a.sources or a.draft.parent / "checked-sources.md"
    sources = src_path.read_text() if src_path.exists() else None
    res = check(draft, sources)
    text = report(res, a.draft.name)
    if sources is None:
        text += f"\n_Note: {src_path.name} not found, so references were not compared with the verified list._\n"
    if a.out:
        a.out.write_text(text)
    print(text)
    return 0 if sum(len(v) for v in res["problems"].values()) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
