# REST API

Interactive docs: `http://localhost:8000/docs` (Swagger UI) and `/redoc`. The full OpenAPI schema is
committed at [openapi.json](openapi.json) (regenerate with
`python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > ../docs/openapi.json`
from `backend/`).

Errors use one envelope: `{"error": {"code": "not_found", "message": "...", "detail": {}}}`.
Validation errors return 422 in FastAPI's standard format.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health`, `/ready` | Liveness; readiness (checks the database) |
| POST | `/api/v1/searches/run` | Run Agents 1–6 for a search and persist a ranked run |
| POST | `/api/v1/properties/analyse` | Analyse one property you entered yourself (Agents 2–6, live data, no listing feed needed) |
| GET | `/api/v1/runs`, `/api/v1/runs/{id}` | Runs and their ranked results |
| GET | `/api/v1/runs/{id}/export.csv` | CSV export |
| GET/POST | `/api/v1/saved-searches` | List / create saved searches (with scan interval and alert thresholds) |
| GET/PATCH/DELETE | `/api/v1/saved-searches/{id}` | Manage one |
| POST | `/api/v1/saved-searches/{id}/run?background=false` | Run now (sync) or enqueue on Celery |
| GET | `/api/v1/saved-searches/{id}/runs` | Run history |
| GET | `/api/v1/analyses?run_id=&sort=score\|confidence\|discount\|yield\|cash_flow\|price` | Dashboard rows (latest run by default) |
| GET | `/api/v1/analyses/{id}` | Full JSON report |
| GET | `/api/v1/analyses/{id}/report.md` | Markdown report |
| GET | `/api/v1/properties/{id}/history` | Asking-price history, analyses over time, provenance ledger |
| GET | `/api/v1/alerts`, POST `/api/v1/alerts/{id}/read` | Alerts |
| POST | `/api/v1/calc/finance` | Three-scenario model on your own inputs |
| POST | `/api/v1/calc/tax` | SDLT / LBTT / LTT |
| GET | `/api/v1/providers` | Provider catalogue with integration status and licences |
| GET | `/api/v1/config` | Active scoring weights, cost assumptions, tax rates |
| POST | `/api/v1/documents/legal-pack/extract` | Extract facts from legal-pack or lease text |

## Examples

```bash
# Search (mock data by default)
curl -s -X POST localhost:8000/api/v1/searches/run -H 'content-type: application/json' -d '{
  "criteria": {"postcode": "ZZ1 1AA", "radius_miles": 5, "max_price": 250000,
               "property_types": ["terraced", "flat"], "min_bedrooms": 2,
               "strategy": "buy_to_let", "min_gross_yield_pct": 6},
  "options": {"buyer": {"additional_property": true},
              "cost_overrides": {"financing": {"mortgage_rate_pct": 4.6, "deposit_pct": 25}},
              "weight_override": {"discount": 30, "yield": 25},
              "user_inputs": {"MOCK-SYNTHTOWN-004": {"monthly_rent": 1150, "service_charge_annual": 1800}}}
}'

# One property you found yourself (unknown fields can be left out; they are reported as missing)
curl -s -X POST localhost:8000/api/v1/properties/analyse -H 'content-type: application/json' -d '{
  "property": {"address": "12 Example Street, Leeds", "postcode": "LS4 2BB", "property_type": "terraced",
               "bedrooms": 3, "tenure": "freehold", "asking_price": 185000, "monthly_rent": 1100},
  "strategy": "buy_to_let"}'

# Tax
curl -s -X POST localhost:8000/api/v1/calc/tax -H 'content-type: application/json' \
  -d '{"price": 300000, "nation": "wales", "buyer": {"additional_property": true}}'

# Saved search scanned daily, alert on score >= 70 or a 3% price drop
curl -s -X POST localhost:8000/api/v1/saved-searches -H 'content-type: application/json' -d '{
  "name": "Synthtown BTL", "criteria": {"postcode": "ZZ1 1AA", "radius_miles": 5},
  "interval_minutes": 1440, "alert_min_score": 70, "alert_min_price_drop_pct": 3}'
```

`SearchCriteria` fields: `min_price`, `max_price`, `postcode`, `location_text`, `radius_miles`,
`property_types[]`, `min_bedrooms`, `max_bedrooms`, `tenures[]`, `min_gross_yield_pct`,
`min_discount_pct`, `strategy` (`buy_to_let|flip|brr|hmo|residential`), `include_auctions`,
`auctions_only`, `refurbishment_only`, `nations[]`.

Yield and discount filters run after analysis. Properties whose yield or discount is **unknown** are
excluded and counted in `excluded_counts.yield_unknown` / `discount_unknown` rather than passed through.

`/properties/analyse` gives the property a stable id from its address and postcode, so analysing the same
property again (for example after a price cut) adds to its price and score history.
