.PHONY: up down migrate seed test test-pg lint web-build mock-data ingest-ppd smoke

up:            ## Start the full stack
	docker compose up --build -d
down:
	docker compose down
migrate:
	cd backend && alembic upgrade head
seed:          ## Load synthetic demo runs
	cd backend && python ../scripts/seed_demo.py
mock-data:     ## Regenerate synthetic mock data
	python scripts/generate_mock_data.py
test:
	cd backend && pytest
test-pg:       ## Include PostGIS integration tests (needs UKPI_TEST_DATABASE_URL)
	cd backend && pytest -m "postgres or not postgres"
lint:
	cd backend && ruff check app tests ../scripts
	cd frontend && npm run typecheck
web-build:
	cd frontend && npm run build
ingest-ppd:    ## make ingest-ppd POSTCODES=ONSPD.csv PPD="pp-2025.csv"
	cd backend && python ../scripts/ingest_ppd.py --postcodes $(POSTCODES) --ppd $(PPD)
smoke:         ## Live check of open-data adapters (needs internet)
	cd backend && python ../scripts/smoke_test_providers.py
