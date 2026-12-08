"""Adapters for open UK government data services.

Status (live check on 2026-12-08 with ``scripts/smoke_test_providers.py`` and a full pipeline run
for Leeds postcodes): postcodes.io, Land Registry PPD (SPARQL), UK HPI, EA flood monitoring and
planning.data.gov.uk worked against the live services and are marked ``FUNCTIONAL``. The EPC
adapter needs an API key and has not been checked live, so it stays ``IMPLEMENTED_UNVERIFIED``.
Unit tests use fixture responses shaped like the live ones. Re-run the smoke test periodically:
public APIs change.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.domain.enums import Nation, PropertyType, Tenure
from app.domain.geo import normalise_postcode
from app.domain.models import EpcRecord, FloodAssessment, GeoPoint, PlanningConstraint, SoldTransaction
from app.providers.base import (
    Capability,
    EpcProvider,
    FloodProvider,
    Geocoder,
    GeocodeResult,
    HpiProvider,
    IntegrationStatus,
    PlanningProvider,
    ProviderInfo,
    SoldPriceProvider,
)
from app.providers.http import PoliteClient

E, W, S, NI = Nation.ENGLAND, Nation.WALES, Nation.SCOTLAND, Nation.NORTHERN_IRELAND
OGL = "Open Government Licence v3.0 (attribution required)"

_COUNTRY = {"England": E, "Wales": W, "Scotland": S, "Northern Ireland": NI}


def _now() -> datetime:
    return datetime.now(UTC)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# --------------------------------------------------------------------------- postcodes.io
class PostcodesIoGeocoder(Geocoder):
    info = ProviderInfo(
        key="postcodes_io",
        name="postcodes.io (ONS Postcode Directory)",
        capabilities=(Capability.GEOCODE,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(E, W, S, NI),
        licence="postcodes.io is MIT; underlying ONS data OGL v3 (NI postcode data has additional terms)",
        homepage="https://postcodes.io",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.base = get_settings().postcodes_io_url.rstrip("/")
        self.http = PoliteClient(self.info.key, transport=transport)

    def geocode(self, postcode: str) -> GeocodeResult | None:
        pc = normalise_postcode(postcode)
        try:
            data = self.http.get_json(f"{self.base}/postcodes/{pc.replace(' ', '')}")
        except Exception as exc:  # 404 for unknown postcodes
            if "404" in str(exc):
                return None
            raise
        r = data.get("result")
        if not r or r.get("latitude") is None:
            return None
        return GeocodeResult(
            postcode=r["postcode"],
            location=GeoPoint(lat=r["latitude"], lon=r["longitude"]),
            nation=_COUNTRY.get(r.get("country"), E),
            admin_district=r.get("admin_district"),
            region=slugify(r["admin_district"]) if r.get("admin_district") else None,
            source=self.info.key,
            extra={"lsoa": r.get("lsoa"), "codes": r.get("codes", {})},
        )

    MAX_RADIUS_M = 2000  # postcodes.io limit for reverse lookups
    MAX_LIMIT = 100

    def nearby_postcodes(self, location: GeoPoint, radius_m: float) -> list[tuple[str, GeoPoint]]:
        """Postcodes (with centroids) within ``radius_m`` of a point, nearest first (max 2 km, 100 results)."""
        data = self.http.get_json(f"{self.base}/postcodes", params={
            "lon": location.lon, "lat": location.lat,
            "radius": int(min(radius_m, self.MAX_RADIUS_M)), "limit": self.MAX_LIMIT,
        })
        return [(r["postcode"], GeoPoint(lat=r["latitude"], lon=r["longitude"]))
                for r in (data.get("result") or []) if r.get("latitude") is not None]


# --------------------------------------------------------------------------- HM Land Registry
_PPD_TYPE = {
    "detached": PropertyType.DETACHED,
    "semi-detached": PropertyType.SEMI_DETACHED,
    "terraced": PropertyType.TERRACED,
    "flat-maisonette": PropertyType.FLAT,
    "otherPropertyType": PropertyType.OTHER,
}


class LandRegistryPpdSparqlProvider(SoldPriceProvider):
    """HM Land Registry Price Paid Data via the public SPARQL endpoint (England & Wales).

    PPD has no coordinates, floor areas or bedroom counts. Nearby postcodes (and their centroids)
    come from postcodes.io, which caps the search at 2 km / 100 postcodes; each sale is located at
    its postcode centroid. Floor area must be joined from the EPC register. For production
    volumes and wider radii prefer the bulk CSV loader (``app.services.ingest``) + PostGIS.
    """

    info = ProviderInfo(
        key="land_registry_ppd",
        name="HM Land Registry Price Paid Data (SPARQL)",
        capabilities=(Capability.SOLD,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(E, W),
        licence=OGL + "; contains HM Land Registry data © Crown copyright and database right",
        homepage="https://landregistry.data.gov.uk/app/qonsole",
        notes="Standard-price residential sales (category A). No coordinates/floor area.",
    )

    QUERY = """
PREFIX lrppi: <http://landregistry.data.gov.uk/def/ppi/>
PREFIX lrcommon: <http://landregistry.data.gov.uk/def/common/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT ?tx ?amount ?date ?postcode ?paon ?saon ?street ?town ?ptype ?estate ?newbuild WHERE {
  VALUES ?postcode { %(postcodes)s }
  ?addr lrcommon:postcode ?postcode .
  ?tx lrppi:propertyAddress ?addr ;
      lrppi:pricePaid ?amount ;
      lrppi:transactionDate ?date ;
      lrppi:propertyType ?ptypeUri ;
      lrppi:estateType ?estateUri ;
      lrppi:newBuild ?newbuild ;
      lrppi:transactionCategory <http://landregistry.data.gov.uk/def/ppi/standardPricePaidTransaction> .
  OPTIONAL { ?addr lrcommon:paon ?paon }
  OPTIONAL { ?addr lrcommon:saon ?saon }
  OPTIONAL { ?addr lrcommon:street ?street }
  OPTIONAL { ?addr lrcommon:town ?town }
  BIND(STRAFTER(STR(?ptypeUri), "common/") AS ?ptype)
  BIND(STRAFTER(STR(?estateUri), "common/") AS ?estate)
  FILTER(?date >= "%(since)s"^^xsd:date)
}
ORDER BY DESC(?date)
LIMIT %(limit)d
"""
    BATCH = 50  # postcodes per query; exact-postcode lookups are indexed and fast
    _POSTCODE_RE = re.compile(r"[A-Z]{1,2}[0-9][A-Z0-9]? [0-9][A-Z]{2}")

    def __init__(self, transport: httpx.BaseTransport | None = None, limit: int = 500,
                 geocoder: PostcodesIoGeocoder | None = None) -> None:
        self.url = get_settings().land_registry_sparql_url
        self.http = PoliteClient(self.info.key, transport=transport, headers={"Accept": "application/sparql-results+json"})
        self.geocoder = geocoder or PostcodesIoGeocoder(transport=transport)
        self.limit = limit
        self._nearby_cache: dict[tuple, list[tuple[str, GeoPoint]]] = {}

    def _postcodes_near(self, postcode: str, location: GeoPoint | None, radius_miles: float) -> list[tuple[str, GeoPoint | None]]:
        if location is None:
            g = self.geocoder.geocode(postcode)
            if g is None:
                return [(postcode, None)]
            location = g.location
        key = (round(location.lat, 5), round(location.lon, 5), round(radius_miles, 2))
        if key not in self._nearby_cache:
            self._nearby_cache[key] = self.geocoder.nearby_postcodes(location, radius_miles * 1609.344)
        found = list(self._nearby_cache[key])
        if postcode not in {p for p, _ in found}:
            found.insert(0, (postcode, location))
        return found

    def sold_near(self, *, postcode, location, radius_miles, since, property_types=None) -> list[SoldTransaction]:
        """Sales in postcodes whose centroid lies within the radius (capped at 2 km by postcodes.io)."""
        postcode = normalise_postcode(postcode)
        if not self._POSTCODE_RE.fullmatch(postcode):
            return []
        nearby = [(p, loc) for p, loc in self._postcodes_near(postcode, location, radius_miles)
                  if self._POSTCODE_RE.fullmatch(p)]  # only well-formed postcodes reach the query
        centroid = dict(nearby)
        now = _now()
        out: list[SoldTransaction] = []
        seen: set[str] = set()
        for i in range(0, len(nearby), self.BATCH):
            values = " ".join(f'"{p}"' for p, _ in nearby[i:i + self.BATCH])
            q = self.QUERY % {"postcodes": values, "since": since.isoformat(), "limit": self.limit}
            data = self.http.get_json(self.url, params={"query": q})
            for b in data.get("results", {}).get("bindings", []):
                v = {k: b[k]["value"] for k in b}
                tx_id = _transaction_id(v["tx"])
                if tx_id in seen:
                    continue
                seen.add(tx_id)
                ptype = _PPD_TYPE.get(v.get("ptype", ""), PropertyType.OTHER)
                if property_types and ptype not in property_types:
                    continue
                addr = ", ".join(x for x in [v.get("saon"), v.get("paon"), v.get("street"), v.get("town")] if x)
                out.append(SoldTransaction(
                    source=self.info.key,
                    transaction_id=tx_id,
                    price=int(float(v["amount"])),
                    date=date.fromisoformat(v["date"][:10]),
                    postcode=v["postcode"],
                    address=addr,
                    property_type=ptype,
                    tenure=Tenure.FREEHOLD if v.get("estate") == "freehold" else Tenure.LEASEHOLD,
                    new_build=v.get("newbuild") == "true",
                    location=centroid.get(v["postcode"]),  # postcode centroid, not the exact building
                    retrieved_at=now,
                ))
        out.sort(key=lambda t: t.date, reverse=True)
        return out


def _transaction_id(uri: str) -> str:
    """'.../transaction/<ID>/current' -> '<ID>'."""
    parts = [p for p in uri.split("/") if p]
    if parts and parts[-1] == "current":
        parts = parts[:-1]
    return parts[-1] if parts else uri


class UkHpiProvider(HpiProvider):
    """UK House Price Index via HM Land Registry linked-data JSON (all four nations).

    Region keys are UKHPI region slugs (usually the local authority name slugified,
    e.g. 'manchester', 'city-of-edinburgh'). Results are cached per process.
    """

    info = ProviderInfo(
        key="ukhpi",
        name="UK House Price Index (HM Land Registry / ONS)",
        capabilities=(Capability.HPI,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(E, W, S, NI),
        licence=OGL,
        homepage="https://landregistry.data.gov.uk/app/ukhpi",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.base = "https://landregistry.data.gov.uk/data/ukhpi/region"
        self.http = PoliteClient(self.info.key, transport=transport)
        self._cache: dict[tuple[str, str], float | None] = {}

    def index(self, region: str, month: date) -> float | None:
        key = (region, month.strftime("%Y-%m"))
        if key not in self._cache:
            try:
                data = self.http.get_json(f"{self.base}/{region}/month/{key[1]}.json")
                topic = data.get("result", {}).get("primaryTopic")
                # unpublished months come back as 200 with primaryTopic "elda:missingEndpoint"
                val = topic.get("housePriceIndex") if isinstance(topic, dict) else None
                self._cache[key] = float(val) if val is not None else None
            except Exception:
                self._cache[key] = None
        return self._cache[key]


# --------------------------------------------------------------------------- EPC register
class EpcOpenDataCommunitiesProvider(EpcProvider):
    """Domestic EPC register for England & Wales (requires free registration for an API key).

    Note: MHCLG has been migrating EPC data services; confirm the current endpoint and set
    UKPI_EPC_API_BASE_URL accordingly. Scotland's EPC register is separate (not implemented).
    """

    info = ProviderInfo(
        key="epc_england_wales",
        name="Energy Performance of Buildings Register (England & Wales)",
        capabilities=(Capability.EPC,),
        status=IntegrationStatus.IMPLEMENTED_UNVERIFIED,
        coverage=(E, W),
        licence="OGL v3 for non-address data; address data subject to Royal Mail/OS terms - see register terms",
        homepage="https://epc.opendatacommunities.org",
        requires_credentials=True,
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        s = get_settings()
        if not (s.epc_api_email and s.epc_api_key):
            raise ProviderNotConfigured("EPC provider requires UKPI_EPC_API_EMAIL and UKPI_EPC_API_KEY")
        self.base = s.epc_api_base_url.rstrip("/")
        self.http = PoliteClient(
            self.info.key, auth=(s.epc_api_email, s.epc_api_key), headers={"Accept": "application/json"},
            transport=transport,
        )

    def by_postcode(self, postcode: str) -> list[EpcRecord]:
        data = self.http.get_json(f"{self.base}/domestic/search", params={"postcode": normalise_postcode(postcode),
                                                                           "size": 100})
        now = _now()
        out = []
        for r in (data or {}).get("rows", []):
            area = r.get("total-floor-area")
            insp = r.get("inspection-date")
            out.append(EpcRecord(
                source=self.info.key,
                lmk_key=r.get("lmk-key"),
                address=r.get("address") or ", ".join(filter(None, [r.get("address1"), r.get("address2")])),
                postcode=r.get("postcode", postcode),
                current_rating=r.get("current-energy-rating", "").upper(),
                potential_rating=(r.get("potential-energy-rating") or "").upper() or None,
                total_floor_area_sqm=float(area) if area not in (None, "") else None,
                inspection_date=date.fromisoformat(insp[:10]) if insp else None,
                retrieved_at=now,
            ))
        return out


# --------------------------------------------------------------------------- Environment Agency
class EnvironmentAgencyFloodProvider(FloodProvider):
    """EA Real-Time Flood Monitoring API: is the point inside a flood alert/warning area?

    This is a PROXY for flood exposure, not the long-term flood risk rating. Long-term risk
    (Risk of Flooding from Rivers and Sea / Surface Water) is a separate dataset and is not
    integrated, so ``long_term_risk`` is always None (treated as missing). England only.
    """

    info = ProviderInfo(
        key="ea_flood_monitoring",
        name="Environment Agency flood monitoring (flood areas)",
        capabilities=(Capability.FLOOD,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(E,),
        licence=OGL,
        homepage="https://environment.data.gov.uk/flood-monitoring/doc/reference",
        notes="Flood alert/warning area membership only; no long-term risk rating.",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.base = get_settings().ea_flood_url.rstrip("/")
        self.http = PoliteClient(self.info.key, transport=transport)

    # Flood ALERT areas (notation contains "WA") cover whole catchments, so being inside one says
    # little. Flood WARNING areas ("FW") are drawn around specific properties expected to flood.
    SEARCH_KM = 0.05  # postcode centroids are approximate, so look 50 m around the point

    def assess(self, location: GeoPoint) -> FloodAssessment:
        data = self.http.get_json(f"{self.base}/id/floodAreas",
                                  params={"lat": location.lat, "long": location.lon, "dist": self.SEARCH_KM})
        items = data.get("items", [])
        warning = [i for i in items if "FW" in (i.get("notation") or "")]
        alert = [i for i in items if i not in warning]
        if warning:
            detail = "In or within 50 m of an EA flood WARNING area: " + ", ".join(i.get("label", "") for i in warning[:3])
        elif alert:
            detail = ("Not near an EA flood warning area. Inside catchment-wide flood ALERT area(s) only ("
                      + ", ".join(i.get("label", "") for i in alert[:3]) + "), which says little about this property.")
        else:
            detail = "Not within an EA flood alert or warning area"
        return FloodAssessment(
            source=self.info.key,
            in_warning_area=bool(warning),
            long_term_risk=None,
            detail=detail,
            retrieved_at=_now(),
        )


# --------------------------------------------------------------------------- planning.data.gov.uk
_PLANNING_DATASETS = {
    "article-4-direction-area": "article_4_direction",
    "conservation-area": "conservation_area",
    "listed-building-outline": "listed_building",
    "flood-risk-zone": "flood_risk_zone",
    "tree-preservation-zone": "tree_preservation",
}


class PlanningDataProvider(PlanningProvider):
    """planning.data.gov.uk entity search by point (England, partial LPA coverage).

    Coverage is incomplete: absence of a record does NOT prove absence of a constraint.
    ``complete_coverage = False`` makes the risk agent treat an empty result as unknown.
    """

    complete_coverage = False
    info = ProviderInfo(
        key="planning_data_gov_uk",
        name="Planning Data (MHCLG) - Article 4, conservation areas, listed buildings",
        capabilities=(Capability.PLANNING,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(E,),
        licence=OGL,
        homepage="https://www.planning.data.gov.uk",
        notes="Local planning authority coverage varies by dataset.",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.base = get_settings().planning_data_url.rstrip("/")
        self.http = PoliteClient(self.info.key, transport=transport)

    def constraints(self, location: GeoPoint) -> list[PlanningConstraint]:
        params: list[tuple[str, Any]] = [("longitude", location.lon), ("latitude", location.lat), ("limit", 100)]
        params += [("dataset", d) for d in _PLANNING_DATASETS]
        data = self.http.get_json(f"{self.base}/entity.json", params=params)
        now = _now()
        return [
            PlanningConstraint(
                source=self.info.key,
                kind=_PLANNING_DATASETS.get(e.get("dataset", ""), e.get("dataset", "unknown")),
                name=e.get("name") or e.get("reference") or "unnamed",
                reference=e.get("reference"),
                detail=e.get("description"),
                retrieved_at=now,
            )
            for e in data.get("entities", [])
        ]
