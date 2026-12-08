# Deployment

## Docker Compose (single host)

```bash
cp .env.example .env          # edit providers/credentials
docker compose up --build -d  # db (PostGIS), redis, api, worker, beat, web
docker compose exec api python /scripts/seed_demo.py   # optional synthetic demo data
```

* API: http://localhost:8000 (docs at `/docs`) · Dashboard: http://localhost:3000
* The `api` container runs `alembic upgrade head` before starting.
* `beat` enqueues due saved searches every 5 minutes; `worker` runs them.
* `NEXT_PUBLIC_API_URL` is baked into the web image at build time (`web.build.args`). Set it to the public
  API URL when deploying behind a domain, and add that origin to `UKPI_CORS_ORIGINS`.

## Production checklist

* **Database:** managed PostgreSQL 15+ with the PostGIS extension available; daily backups; run migrations
  as a release step (`alembic upgrade head`), not on every container start, if you run several replicas.
* **Secrets:** inject `UKPI_EPC_API_KEY`, `UKPI_ANTHROPIC_API_KEY` and database credentials from a secret
  manager. Never bake them into images.
* **Scaling:** the API is stateless (scale horizontally). Run exactly one `beat` instance. Scale `worker`
  with provider rate limits in mind: the rate limiter is per process, so total request rate =
  workers × concurrency × `UKPI_HTTP_MAX_REQUESTS_PER_SECOND`. Lower the per-process limit accordingly.
* **Reverse proxy/TLS:** terminate TLS at a load balancer or nginx/Caddy; forward `X-Request-ID`.
* **Authentication:** the MVP API has **no authentication**. Put it behind an authenticating proxy or add
  OAuth/OIDC before exposing it beyond a private network.
* **Observability:** logs are JSON on stdout (ship to your log stack). `/health` for liveness, `/ready` for
  readiness. Provider calls log provider, URL, status and latency.
* **Data refresh:** schedule monthly PPD ingestion (`scripts/ingest_ppd.py` with the monthly update file,
  which carries add/change/delete records) and ONSPD refreshes when ONS publishes them.
* **Tax rates:** review `config/tax_rates.yaml` after every UK Budget, Scottish Budget and Welsh Budget;
  update `last_reviewed`. The calculator warns when the review date is more than 180 days old.

## CI

`.github/workflows/ci.yml` runs on every push and pull request:
* backend: ruff, pytest (including PostGIS integration tests against a `postgis/postgis` service),
  `alembic upgrade head` and `alembic check` (model/migration drift);
* frontend: `npm ci`, TypeScript type-check, `next build`.

## Local development without Docker

```bash
cd backend && pip install -e ".[dev]"
export UKPI_DATABASE_URL=postgresql+psycopg://ukpi:ukpi@localhost:5432/ukpi
alembic upgrade head && uvicorn app.main:app --reload
celery -A app.tasks.celery_app:celery_app worker -B --loglevel=INFO   # optional
cd ../frontend && npm install && npm run dev
```
