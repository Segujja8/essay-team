# Data sources: lawful access and integration status

This page records what each source offers, the basis for using it, and the state of the adapter.
Licences and services change: **check each provider's current terms before production use.** Statements
below reflect the project's understanding at the time of writing and are not legal advice.

Status key: **Functional** (tested end to end) · **Implemented, unverified** (written to published docs and
tested against fixture responses, not yet run against the live service; run `make smoke`) ·
**Not implemented** (placeholder that raises an error).

| Source | Nations | What it gives | Access / licence | Adapter | Status |
|---|---|---|---|---|---|
| HM Land Registry Price Paid Data (bulk CSV) | England, Wales | Sold prices, date, postcode, type, tenure, new-build | Free download, OGL v3 with attribution | `ppd_database` via `scripts/ingest_ppd.py` | **Functional** (ingestion + PostGIS radius queries tested) |
| HM Land Registry PPD (SPARQL) | England, Wales | Same, queried live | Public endpoint, OGL v3 | `land_registry_ppd` | **Functional** (live-checked 2026-12-08). Finds sales in postcodes within 2 km via postcodes.io; each sale is placed at its postcode centroid |
| UK House Price Index | All four | Monthly index by local authority/region | OGL v3 (HM Land Registry, ONS, RoS, LPS) | `ukhpi` | **Functional** (live-checked 2026-12-08). Published about 2 months late, so the latest published month is used |
| ONS Postcode Directory | All four | Postcode centroids, LA codes | Free download, OGL (NI postcodes carry extra terms) | `ingest_postcode_centroids` | **Functional** |
| postcodes.io | All four | Geocoding, nation, local authority | Free API built on ONS data | `postcodes_io` | **Functional** (live-checked 2026-12-08) |
| EPC register (England & Wales) | England, Wales | Ratings, floor area (used for £/sqm) | Free registration + API key; address fields have separate copyright terms | `epc_england_wales` | Implemented, unverified (MHCLG has been migrating this service: confirm the endpoint) |
| Environment Agency flood monitoring API | England | Whether a point lies in or near a flood warning area | Free, OGL v3 | `ea_flood_monitoring` | **Functional** (live-checked 2026-12-08). Flags properties in or within 50 m of a flood *warning* area; catchment-wide *alert* areas are noted but not scored. Proxy only: the long-term flood risk rating is **not** integrated and is reported as missing |
| planning.data.gov.uk | England | Article 4 areas, conservation areas, listed buildings, flood zones | Free API, OGL v3; coverage varies by planning authority | `planning_data_gov_uk` | **Functional** (live-checked 2026-12-08). Empty results are treated as **unknown** |
| Listings CSV (your licensed feed export) | All | Listings | Whatever licence you hold | `csv_listings` | **Functional** |
| Rents CSV (your licensed dataset, or ONS PIPR area figures) | All | Rental evidence | Licence of the file | `csv_rents` | **Functional** |
| Property portals / licensed aggregators | All | Live listings, rents | Commercial agreement; portal terms prohibit scraping | `licensed_listing_feed`, `licensed_rental_data` | Not implemented |
| Registers of Scotland | Scotland | Transaction prices | RoS data products are licensed/paid; aggregate statistics are free | `registers_of_scotland` | Not implemented |
| Northern Ireland sales (LPS/NISRA) | NI | Aggregate NI House Price Index; no open transaction-level data | Aggregate statistics only | `ni_lps_sales` | Not implemented |
| SEPA / NRW / DfI Rivers flood maps | Scotland / Wales / NI | Flood risk | Check each body's terms | `sepa_flood`, `nrw_flood`, `dfi_rivers_flood` | Not implemented |
| Local authority HMO & licensing registers | All | Licensed HMOs, selective/additional licensing schemes | Public registers exist but there is no single national API | — | Not implemented (risk agent states rules and flags as unverified) |
| Auction legal packs | All | Special conditions, fees, title issues | Usually behind registration with the auction house; use only with permission | Manual upload → `/documents/legal-pack/extract` | **Functional** (keyword fallback; LLM extraction when enabled) |
| Mock provider | Fictional | Everything | Synthetic (postcode area ZZ) | `mock` | **Functional**, always labelled synthetic |

## Coverage gaps that matter

* **Scotland and Northern Ireland valuations** need a licensed transaction source. Without one, the
  Comparable Sales Analyst returns no valuation (status `missing`) and the discount component scores 0.
* **Floor area** is not in PPD. It must be joined from the EPC register; until the EPC adapter is verified
  and a matching job is run, valuations fall back to adjusted-price comparables (lower confidence).
* **Rents**: there is no open, property-level rent dataset. ONS Price Index of Private Rents gives
  area-level figures that can be loaded through `csv_rents` (flag them as `area_statistic`); accurate
  property-level rents need a licensed source or your own evidence.
* **HMO room rents** are not available from any configured source, so HMO cash flow is reported as
  unknown unless you supply `monthly_rent` via `user_inputs`.

## Rules the code enforces

* Rate limiting and retries per host (`UKPI_HTTP_MAX_REQUESTS_PER_SECOND`, default 2/s), honouring
  `Retry-After`; descriptive User-Agent; no circumvention of authentication or robots controls.
* Credentials only from environment variables; none are committed.
* Attribution: OGL sources require attribution such as "Contains HM Land Registry data © Crown copyright
  and database right". The provider catalogue carries each licence string for display in reports.

## Data protection (UK GDPR)

* The system processes property addresses and prices, not information about sellers or tenants. Do not
  ingest names, contact details or tenancy information from legal packs into structured fields; the
  extraction schema has no fields for personal data.
* If you deploy for others, document a lawful basis (typically legitimate interests), set a retention
  period for listing snapshots and legal-pack text, and restrict access to the database.
