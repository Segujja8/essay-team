"""Geographic helpers: postcode normalisation, distance, nation heuristics."""

from __future__ import annotations

import math
import re

from app.domain.enums import Nation
from app.domain.models import GeoPoint

_POSTCODE_RE = re.compile(r"^([A-Z]{1,2}[0-9][A-Z0-9]?)\s*([0-9][A-Z]{2})$")

_SCOTLAND = {"AB", "DD", "DG", "EH", "FK", "G", "HS", "IV", "KA", "KW", "KY", "ML", "PA", "PH", "TD", "ZE"}
_WALES = {"CF", "LD", "LL", "NP", "SA"}  # SY, CH, HR, TD straddle borders; resolve with a geocoder


def normalise_postcode(pc: str) -> str:
    raw = re.sub(r"\s+", "", pc.upper())
    m = _POSTCODE_RE.match(raw)
    if not m:
        return pc.strip().upper()
    return f"{m.group(1)} {m.group(2)}"


def postcode_outward(pc: str) -> str:
    return normalise_postcode(pc).split(" ")[0]


def postcode_area(pc: str) -> str:
    m = re.match(r"^[A-Z]{1,2}", normalise_postcode(pc))
    return m.group(0) if m else ""


def nation_from_postcode(pc: str) -> tuple[Nation, bool]:
    """Best-effort nation from postcode area. Returns (nation, certain)."""
    area = postcode_area(pc)
    if area == "BT":
        return Nation.NORTHERN_IRELAND, True
    if area in _SCOTLAND:
        return Nation.SCOTLAND, area != "TD"
    if area in _WALES:
        return Nation.WALES, area != "LL"
    return Nation.ENGLAND, area not in {"SY", "CH", "HR", "GL", "TD", "LD"}


def haversine_miles(a: GeoPoint, b: GeoPoint) -> float:
    r = 3958.7613
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp = p2 - p1
    dl = math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def normalise_address(addr: str) -> str:
    s = addr.upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    replacements = {
        r"\bFLAT\b": "FLAT",
        r"\bAPARTMENT\b": "FLAT",
        r"\bAPT\b": "FLAT",
        r"\bROAD\b": "RD",
        r"\bSTREET\b": "ST",
        r"\bAVENUE\b": "AVE",
        r"\bLANE\b": "LN",
        r"\bDRIVE\b": "DR",
        r"\bCLOSE\b": "CL",
    }
    for pat, rep in replacements.items():
        s = re.sub(pat, rep, s)
    return re.sub(r"\s+", " ", s).strip()
