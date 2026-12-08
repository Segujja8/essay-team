# UK Property Intelligence

A modular system that finds, values, analyses and ranks residential property investment opportunities
across England, Wales, Scotland and Northern Ireland. Six agents work in sequence:

1. **Property Finder** filters listings by your criteria and flags price reductions, duplicates,
   auctions and refurbishment projects.
2. **Comparable Sales Analyst** values each property from time-adjusted comparable sales, with a range
   and a confidence score. It also estimates rent from rental evidence.
3. **Financial Analyst** models purchase costs (SDLT, LBTT or LTT with surcharges), finance, running
   costs, yields, cash flow, cash-on-cash return and break-even points under optimistic, realistic and
   pessimistic scenarios. It also covers flip and BRR.
4. **Property Risk Analyst** checks leases, ground rent, service charges, flood, EPC, cladding, planning,
   Article 4, licensing, rental demand, auction legal packs and structural risk. It separates verified
   data from estimates and missing information.
5. **Investment Scoring Agent** gives an explainable 0–100 score with configurable weights, plus a separate
   data-confidence score, ranked by strategy.
6. **Reporting & Monitoring** produces reports, a ranked dashboard, saved searches, scheduled scans,
   price-drop and opportunity alerts, CSV export and history.

> **Not financial, tax or legal advice.** Outputs are screening estimates. Verify everything with a
> surveyor, solicitor, mortgage broker and tax adviser before you act.

## Honesty rules built into the code

* **No fabricated data.** Prices, sold transactions, service charges and rents come from a provider or
  from you. If a value is unavailable it is reported as `missing`, never guessed.
* **Every important figure carries provenance:** source, URL, retrieval date, status
  (`verified/reported/estimated/user_input/missing/synthetic`) and confidence.
* **Missing information is not low risk.** Unknown risk items are penalised, missing score components
  score zero, and the confidence score falls.
* **Integration status is explicit** for every data adapter (see below and `GET /api/v1/providers`).
* **Demo data is synthetic** (fictional postcode area `ZZ`) and labelled as such in the API, reports and UI.

## Integration status

| Capability | Adapter | Status |
|---|---|---|
| Synthetic demo data (all capabilities) | `mock` | Functional |
| Listings from a CSV you are licensed to use | `csv_listings` | Functional |
| Rents from a CSV you are licensed to use | `csv_rents` | Functional |
| HM Land Registry Price Paid Data, bulk CSV loaded into PostGIS | `ppd_database` | Functional |
| ONS Postcode Directory centroids | ingestion script | Functional |
| Auction legal pack / lease text extraction (uploaded by you) | API endpoint | Functional (keyword extraction); LLM extraction optional |
| postcodes.io, Land Registry PPD (live SPARQL), UK HPI, EA flood monitoring, planning.data.gov.uk | various | Functional (checked against the live services on 2026-12-08) |
| EPC register (England & Wales) | `epc_england_wales` | **Implemented, not yet verified** (needs a free API key) |
| Licensed listing feeds, licensed rental data, Registers of Scotland, NI sales, SEPA/NRW/DfI flood | stubs | **Not implemented** |

The EPC adapter was written against the published documentation and tested with fixtures, but has not
been run live because it needs an API key. Run `make smoke` after adding one. Public APIs change, so re-run
the smoke test now and then. There is no public API for UK property portals and their
terms prohibit scraping, so live listings need a licensed feed. Details: [docs/data-sources.md](docs/data-sources.md).

## Quick start

### Docker Compose
```bash
cp .env.example .env
docker compose up --build -d
docker compose exec api python /scripts/seed_demo.py   # synthetic demo runs
```
Dashboard: http://localhost:3000 · API docs: http://localhost:8000/docs

### Without Docker
```bash
# Backend (Python 3.11+). SQLite works for a quick look; PostgreSQL + PostGIS for real use.
cd backend
pip install -e ".[dev]"
export UKPI_DATABASE_URL=sqlite:///./ukpi.db          # or postgresql+psycopg://...
alembic upgrade head                                    # PostGIS columns are added only on PostgreSQL
uvicorn app.main:app --reload

# Frontend (Node 20+)
cd ../frontend && npm install && npm run dev
```

### Try it
```bash
curl -s -X POST localhost:8000/api/v1/searches/run -H 'content-type: application/json' \
  -d '{"criteria": {"postcode": "ZZ1 1AA", "radius_miles": 5, "max_price": 250000, "strategy": "buy_to_let"}}'
```
Or analyse a single property you found yourself, using live data: open **Analyse a property** in the
dashboard, or `POST /api/v1/properties/analyse`. More examples in [docs/api.md](docs/api.md).

## Using real data (England & Wales)

1. Download HM Land Registry Price Paid Data (CSV) and the ONS Postcode Directory.
2. `make ingest-ppd POSTCODES=ONSPD.csv PPD="pp-2024.csv pp-2025.csv"`
3. In `.env` set `UKPI_SOLD_PROVIDERS=ppd_database`, `UKPI_GEOCODER=postcodes_io`, `UKPI_HPI_PROVIDER=ukhpi`,
   and the EPC, flood and planning providers. Register for an EPC API key.
4. Provide listings via `UKPI_LISTINGS_CSV_PATH` (export from a licensed feed) and rents via
   `UKPI_RENTS_CSV_PATH`. CSV formats are in `backend/tests/fixtures/listings.csv` and the
   `CsvRentProvider` docstring.
5. Run `make smoke` to check the live adapters.

Add attribution where licences require it, e.g. "Contains HM Land Registry data © Crown copyright and
database right 2026. Licensed under the Open Government Licence v3.0."

## Configuration

| File | Contents |
|---|---|
| `.env` (`UKPI_*`) | database, Redis, provider selection, credentials, rate limits, LLM, alert thresholds |
| `backend/config/tax_rates.yaml` | SDLT, LBTT (+ADS), LTT bands with effective and review dates |
| `backend/config/cost_assumptions.yaml` | finance, fees, operating costs, refurbishment rates, scenario deltas |
| `backend/config/scoring.yaml` | weights per strategy (default 25/20/15/15/10/10/5), scoring curves, caps |

Weights and cost assumptions can also be overridden per request (`options.weight_override`,
`options.cost_overrides`). Your own figures (`options.user_inputs`, e.g. rent, service charge, lease
length) take priority over estimates and are marked `user_input`.

**Check tax rates before relying on them.** They were last reviewed on the date in `tax_rates.yaml`, and
the calculator warns when that review is more than 180 days old.

## Testing

```bash
make test        # unit + API tests on SQLite (fast)
make test-pg     # also PostGIS integration tests: export UKPI_TEST_DATABASE_URL=postgresql+psycopg://...
make lint        # ruff + TypeScript type-check
```
The suite covers tax bands against hand-calculated cases, the finance model, each agent, the pipeline,
API endpoints, alerts, PPD ingestion, adapter parsing with HTTP fixtures, LLM fallbacks and migrations.

## Repository layout

```
backend/
  app/
    agents/       six agents + orchestrator
    calc/         deterministic tax, mortgage, finance, lease maths
    providers/    adapter interfaces, mock, open-data, CSV, stubs, registry
    services/     persistence, ingestion, search runner
    api/          FastAPI routes and schemas
    db/           SQLAlchemy models and sessions
    llm/          optional Claude extraction / explanation with fallbacks
    tasks/        Celery app and scheduled scans
    domain/       enums, provenance DataPoint, domain models, geo helpers
  alembic/        migrations (PostGIS geography columns + GiST indexes)
  config/         YAML: tax rates, cost assumptions, scoring
  tests/
frontend/         Next.js + TypeScript dashboard
scripts/          mock-data generator, demo seeder, PPD ingestion, live smoke test
data/mock/        synthetic data (fictional ZZ postcodes)
docs/             architecture, data sources, API, deployment, roadmap
```

## Documentation

* [Architecture, agents and database schema](docs/architecture.md)
* [Data sources and lawful access](docs/data-sources.md)
* [REST API](docs/api.md) and [OpenAPI spec](docs/openapi.json)
* [Deployment](docs/deployment.md)
* [Roadmap](docs/roadmap.md)
* [Original project brief and handover prompt](docs/project-brief.md)

## Known limitations

* No live listings source is connected. Use a licensed feed or CSV import.
* Scotland and Northern Ireland have no transaction-level sold data source, so valuations there return
  "missing" until a licensed source is added.
* Location/demand and exit-liquidity score components use simple proxies with low confidence.
* Lease extension costs are an illustrative estimate, not a valuation.
* The API has no authentication. Do not expose it publicly without adding some.
* Docker Compose files are written but were not run in the build environment.
