# Architecture

## Goals and principles

1. **Deterministic numbers.** Valuation, tax, finance and scoring are plain Python with unit tests and
   hand-checked examples. LLMs never produce a number that feeds a calculation.
2. **Provenance everywhere.** Every important value is a `DataPoint` with `value`, `status`, `source`,
   `source_url`, `retrieved_at`, `confidence` and `note`. Status is one of
   `verified | reported | estimated | user_input | missing | synthetic`.
3. **Missing is not safe.** Missing inputs are never replaced with favourable defaults. They are listed,
   penalised in the score, and reduce the separate data-confidence score.
4. **Honest integrations.** Each data adapter declares `functional`, `implemented_unverified` or
   `not_implemented`, exposed at `GET /api/v1/providers` and in the UI.
5. **Lawful data access only.** No scraping, no bypassing access controls; licensed or open data only.

## System overview

```
                 ┌──────────────────────── Next.js dashboard (TypeScript) ───────────────────────┐
                 │  search form · ranked table · property report · saved searches/alerts · sources │
                 └───────────────────────────────────────┬─────────────────────────────────────────┘
                                                         │ REST (JSON / CSV / Markdown)
┌────────────────────────────────────────── FastAPI (app.main) ──────────────────────────────────────┐
│ routes: searches · runs · analyses · properties · alerts · calc · providers · config · documents    │
│ middleware: request id, structured JSON logs, error envelope                                        │
└───────────────┬───────────────────────────────────────────────┬─────────────────────────────────────┘
                │ services.search.run_and_save                  │ tasks (Celery worker + beat, Redis)
                ▼                                               ▼
┌──────────────────────────────── Orchestrator (agents.pipeline) ────────────────────────────────────┐
│ 1 PropertyFinder → 2 ComparableSalesAnalyst (value + rent) → 3 FinancialAnalyst → 4 RiskAnalyst →  │
│ 5 InvestmentScoringAgent → 6 Reporting (JSON/Markdown/CSV, explanations, alerts)                    │
└───────────────┬──────────────────────────────────────────┬──────────────────────────────────────────┘
                │ capability interfaces                     │ deterministic calculators
                ▼                                           ▼
┌──────── providers/ (adapters) ────────┐   ┌────────── calc/ ───────────┐   ┌──── llm/ ────┐
│ mock · postcodes_io · land_registry   │   │ tax (SDLT/LBTT/LTT)        │   │ legal-pack   │
│ ukhpi · epc · ea_flood · planning     │   │ mortgage · finance · lease │   │ extraction,  │
│ csv_listings · csv_rents · ppd_db     │   └────────────────────────────┘   │ explanations │
│ stubs for licensed sources            │                                     └──────────────┘
└───────────────────────────────────────┘
                │
                ▼
      PostgreSQL + PostGIS (properties, listings, price history, provenance ledger, sold transactions,
      saved searches, runs, analyses, alerts)
```

## The six agents

| # | Agent | Module | Type | Output |
|---|---|---|---|---|
| 1 | Property Finder | `agents/finder.py` | deterministic | filtered, de-duplicated listings with flags (price reduced, auction, refurb, cross-listed) |
| 2 | Comparable Sales Analyst | `agents/comparables.py` | deterministic | fair value, P25–P75 range, £/sqm, confidence, discount, comparables table, flags; rent estimate |
| 3 | Financial Analyst | `agents/financial.py` + `calc/` | deterministic | 3 scenarios: costs, tax, mortgage, cash flow, yields, CoC, break-evens, ICR, flip/BRR |
| 4 | Property Risk Analyst | `agents/risk.py` | rules + optional LLM extraction | risk items with severity and data status; risk score; coverage |
| 5 | Investment Scoring Agent | `agents/scoring.py` | deterministic | 0–100 score with per-component points; separate confidence score |
| 6 | Reporting & Monitoring | `agents/reporting.py`, `services/persistence.py`, `tasks/scans.py` | deterministic + optional LLM prose | JSON/Markdown reports, CSV, alerts, history |

### Valuation method (Agent 2)
1. Expanding search: radius 0.5 → 1 → 2 → 3 miles, look-back 18 → 36 months, until ≥ 8 candidates.
2. Same type group (flat/maisonette vs house); new builds excluded.
3. Time-adjust with the area's house price index (UK HPI): `price × HPI(now) / HPI(sale month)`.
4. Similarity weight = distance × recency × bedrooms × floor area × exact type × tenure factors.
5. Outliers removed with a median-absolute-deviation filter (> 3 robust SD).
6. Value = weighted median £/sqm × subject floor area (if ≥ 3 comps have areas), otherwise weighted
   median adjusted price of same-bedroom comps. Range = weighted P25–P75.
7. Confidence (0–1) blends sample size, dispersion, distance, recency, method and HPI availability.
   Fewer than 3 comparables → **no valuation** (status `missing`), not a guess.

### Financial model (Agent 3)
`calc/finance.py` runs optimistic/realistic/pessimistic scenarios defined in `config/cost_assumptions.yaml`
(rent change, voids, rate change, refurb overrun, exit value, maintenance). It includes deposit, mortgage
(interest-only or repayment), SDLT/LBTT/LTT with surcharges, solicitor/survey/lender/broker fees, auction
premium and admin fees, refurbishment, lease extension, service charge, ground rent, insurance,
maintenance, letting/management, voids, compliance, HMO/selective licensing, HMO bills. Outputs gross and
net yield, monthly cash flow, cash-on-cash, total cash required, break-even rent, break-even interest rate,
break-even void weeks, lender ICR stress test and maximum loan by ICR; flip profit/ROI and BRR cash left in.

Net yield = net operating income ÷ (price + purchase costs + refurbishment).

### Scoring (Agent 5)
Weights (default, per brief): discount 25, yield 20, cash flow 15, location & demand 15, risk 10,
capital growth 10, exit 5. Strategy profiles in `config/scoring.yaml` re-weight for flip, BRR, HMO and
residential. Each component maps a metric through a piecewise-linear curve to 0–100. A missing input
scores `missing_component_score` (0) and confidence 0. Score is capped at 75 if the pessimistic scenario
has negative monthly cash flow (cash-flow strategies). Confidence = weighted mean of component confidences.

Location/demand and exit components currently use proxies (depth of rental evidence; recent comparable
sales count) and carry low confidence. They are labelled as proxies in reports.

## Database schema

| Table | Purpose | Key columns |
|---|---|---|
| `properties` | physical property | address, address_normalised, postcode, nation, uprn, lat/lon, **geom geography(Point)** (generated, GiST), type, beds, tenure, is_synthetic |
| `listings` | one per provider listing | property_id, provider, provider_listing_id (unique together), asking_price, sale_method, auction_date, first/last_seen_at, raw JSONB |
| `listing_prices` | asking-price history | listing_id, price, observed_at, source |
| `data_points` | provenance ledger | property_id, analysis_id, field, value_num/value_text, status, source, source_url, retrieved_at, confidence, note |
| `sold_transactions` | registry sales (bulk-loaded PPD) | source + transaction_id (unique), price, date, postcode, address, type, tenure, new_build, lat/lon, **geom** (generated, GiST), floor area, record_status |
| `postcode_locations` | postcode centroids (ONSPD) | postcode, lat, lon, source |
| `saved_searches` | monitoring definitions | criteria JSONB, options JSONB, interval_minutes, alert thresholds, active, last_run_at |
| `search_runs` | each execution | saved_search_id, criteria, status, n_results, excluded_counts, provider_errors, synthetic, error |
| `analyses` | per-property result per run | run_id, property_id, listing_id, rank, strategy, score, confidence, headline metrics, summary JSONB, report JSONB, engine_version |
| `alerts` | price-reduction / opportunity alerts | saved_search_id, listing_id, analysis_id, alert_type, message, payload, read_at |

Migrations live in `backend/alembic/versions`. The ORM deliberately does not map `geom`; the migration
creates it as a generated column so the same models run on SQLite in unit tests, while PostgreSQL uses
`ST_DWithin` for radius queries (`services/ingest.DatabaseSoldProvider`). `alembic check` runs in CI.

## Provider adapters

Interfaces in `providers/base.py`: `ListingProvider`, `SoldPriceProvider`, `RentProvider`, `EpcProvider`,
`FloodProvider`, `PlanningProvider`, `Geocoder`, `HpiProvider`. Adapters are selected per capability with
comma-separated keys in environment variables (`UKPI_SOLD_PROVIDERS=ppd_database,...`). Agents filter
providers by nation coverage, so Scottish or Northern Irish properties are never valued with English data.
`providers/http.PoliteClient` applies per-host rate limiting, retries with backoff (honouring
`Retry-After`), timeouts, a descriptive User-Agent and structured logging of every call.

See [data-sources.md](data-sources.md) for each source's legal basis and status.

## LLM usage

`llm/client.py` (Anthropic SDK, model configurable, default `claude-opus-5-5`):
* **Legal pack / lease extraction** with structured output into a Pydantic schema. Quotes are checked
  verbatim against the source text; findings are status `estimated` and must be verified by a solicitor.
* **Plain-English explanations** that may only restate figures from the deterministic summary.
* Disabled unless `UKPI_LLM_ENABLED=true` and a key is set. Deterministic keyword extraction and template
  explanations are used otherwise, and on any API error or refusal.

## Error handling and logging

* `core/errors.py`: `AppError` hierarchy → JSON envelope `{"error": {"code", "message", "detail"}}`.
  Provider failures (`ProviderError`, `ProviderNotConfigured`, `ProviderNotImplemented`) are caught per
  provider; a run records them in `search_runs.provider_errors` instead of failing outright.
* `core/logging.py`: structlog JSON logs with request ids, provider call timings and status codes.
