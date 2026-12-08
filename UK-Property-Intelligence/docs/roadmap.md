# Implementation roadmap

## Phase 0 – Design (done)
Architecture, schema, provider interfaces, provenance model, scoring and finance specifications.

## Phase 1 – MVP (this release)
| Area | Status |
|---|---|
| Deterministic SDLT / LBTT / LTT (incl. surcharges, FTB relief, non-resident) | Done, tested against hand-calculated cases |
| Three-scenario finance model, break-evens, ICR, flip, BRR, lease extension (illustrative) | Done, tested |
| Agents 1–6 and orchestrator | Done, tested on synthetic data |
| Provenance ledger, price history, saved searches, scheduled scans, alerts, CSV/Markdown export | Done, tested |
| PostgreSQL + PostGIS schema and migrations | Done, tested on PostGIS 3.4 / PostgreSQL 16 |
| Next.js dashboard (ranking, report, saved searches/alerts, sources) | Done, built and checked in a browser |
| Mock data, CSV listing/rent import, PPD bulk ingestion | Functional |
| Open-data adapters: postcodes.io, PPD SPARQL, UK HPI, EA flood, planning.data | Functional, live-checked 2026-12-08 |
| EPC adapter | Implemented, **unverified live** (needs an API key) |
| LLM legal-pack extraction and explanations | Implemented with fallbacks; live API path tested with a fake client only |
| Docker Compose | Written; **not run** in the development environment (no Docker daemon available) |

## Phase 2 – Real data for England & Wales
1. Register for an EPC API key, run `make smoke` and promote the EPC adapter once it passes.
2. EPC ↔ PPD address matching job to attach floor areas (and bedroom estimates) to sold transactions.
3. Long-term flood risk (EA Risk of Flooding from Rivers and Sea / surface water) adapter.
4. Licensed listings feed adapter (after a commercial agreement); keep `csv_listings` as fallback.
5. Rental evidence: ONS PIPR loader for area context plus a licensed property-level source.
6. Local authority licensing schemes and HMO registers (start with the largest BTL markets).

## Phase 3 – Scotland & Northern Ireland
RoS licensed data adapter; Scottish EPC data; SEPA flood maps; NI transaction data if a licensed source
exists; LBTT/LTT/SDLT historic rate tables for back-testing.

## Phase 4 – Quality & product
* Back-test the valuation model against held-out sales; calibrate confidence scores.
* Proper demand metrics (time-to-let, rental listing velocity) to replace the evidence-count proxy.
* Authentication, multi-user saved searches, email/webhook alert delivery.
* Map view (PostGIS tiles), comparables on a map, portfolio tracking.
* LLM extraction evaluation set from real (consented) legal packs.
