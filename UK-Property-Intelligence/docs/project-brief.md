# Project brief and handover

This file keeps the original brief this project was built from, plus a short prompt for carrying the work on
in a new Claude conversation (for example in the Claude desktop app).

## Handover prompt (paste this into a new conversation)

```text
I'm working on UK-Property-Intelligence, a UK property investment analysis system. The code is in the
GitHub repo segujja8/essay-team, branch claude/uk-property-intelligence-qqnhpi, folder UK-Property-Intelligence.
Read README.md, docs/architecture.md, docs/data-sources.md and docs/roadmap.md first.

Current state:
- Six agents (finder, comparables, financial, risk, scoring, reporting) in Python/FastAPI, PostgreSQL+PostGIS,
  Celery, Next.js dashboard, Docker Compose, CI. 71 tests pass.
- Working live: postcodes.io, Land Registry sold prices (SPARQL), UK HPI, EA flood monitoring,
  planning.data.gov.uk. EPC adapter needs an API key and is unverified.
- "Analyse a property" page/endpoint values a property the user types in, using live data.
- Not implemented: licensed listing feed, licensed rental data, Registers of Scotland, NI sales,
  SEPA/NRW/DfI flood. Docker Compose has not been run yet.

Rules: never fabricate prices, sales, service charges or rents; record source, date and confidence for every
important figure; never describe unfinished integrations as working; no scraping or bypassing access limits.

Next step I want: <describe it here>
```

## Original brief

Act as a senior full-stack software engineer, AI systems architect, data engineer and UK property market analyst.

Build a production-ready, modular GitHub repository called UK-Property-Intelligence, designed to discover, analyse and rank property investment opportunities across England, Scotland, Wales and Northern Ireland.

Agent 1 — Property Finder

Search available property listings using user-defined criteria:

* Minimum and maximum purchase price
* Location, postcode and search radius
* Property type and number of bedrooms
* Freehold or leasehold
* Minimum rental yield
* Minimum estimated discount below market value
* Investment strategy: buy-to-let, flip, BRR, HMO or residential purchase
* Auction and refurbishment opportunities

Detect price reductions, duplicate listings and potentially undervalued properties.

Agent 2 — Comparable Sales Analyst

Analyse historical property transactions using reliable UK data sources.

* Find comparable sold properties.
* Compare location, floor area, bedrooms, property type and tenure.
* Adjust for transaction dates and market conditions.
* Calculate price per square metre.
* Estimate fair market value.
* Calculate the potential discount below market value.
* Provide valuation ranges and confidence scores.
* Identify unreliable or insufficient comparables.

Agent 3 — Financial Analyst

Calculate the complete cost of purchasing, owning and operating each property.

Include:

* Deposit and mortgage repayments
* SDLT, LBTT or LTT, depending on jurisdiction
* Additional property tax surcharges
* Solicitor and survey fees
* Auction fees
* Refurbishment costs
* Service charges and ground rent
* Lease extension costs where relevant
* Insurance and maintenance
* Letting and management fees
* Rental void periods
* Licensing and compliance costs
* Estimated rental income
* Gross and net rental yield
* Monthly cash flow
* Cash-on-cash return
* Total capital required
* Break-even calculations

Run optimistic, realistic and pessimistic financial scenarios.

Agent 4 — Property Risk Analyst

Investigate potential risks, including:

* Short leases
* Escalating ground rent
* High service charges
* Flood risk
* EPC ratings
* Cladding and building safety
* Planning restrictions
* Local rental demand
* HMO licensing requirements
* Article 4 directions
* Auction legal pack information
* Structural and refurbishment risks

Distinguish verified information from estimates and missing information.

Agent 5 — Investment Scoring Agent

Assign each property an explainable investment score from 0 to 100.

Use configurable scoring weights covering:

* Discount below market value: 25%
* Rental yield: 20%
* Cash flow: 15%
* Location and rental demand: 15%
* Property risk: 10%
* Capital growth potential: 10%
* Exit strategy: 5%

Calculate a separate data-confidence score. Never treat missing information as evidence of low risk.

Rank properties according to the user’s investment strategy.

Agent 6 — Reporting and Monitoring

Generate individual property investment reports and a ranked dashboard.

Support saved searches, scheduled property scans, price reduction alerts, investment opportunity alerts, CSV exports and historical tracking.

Data Sources

Investigate lawful access to:

* HM Land Registry
* Registers of Scotland
* Northern Ireland property statistics and available transaction data
* UK House Price Index
* EPC registers
* ONS
* Environment Agency and devolved flood-risk services
* Local authority planning and licensing data
* Licensed property listing APIs
* Licensed rental market data

Respect API limits, licensing requirements, website terms and data protection laws. Do not bypass access restrictions.

Technical Architecture

Use:

* Python
* FastAPI
* PostgreSQL with PostGIS
* Redis and Celery
* Next.js and TypeScript
* Docker Compose
* Pytest
* GitHub Actions

Use deterministic Python calculations for financial modelling and scoring. Use LLM agents for extracting unstructured information, interpreting documents and generating explanations.

Development Requirements

Include:

* Modular agent architecture
* Configurable data-provider adapters
* REST API
* Interactive property dashboard
* Database migrations
* Environment variable configuration
* Automated tests
* Structured logging
* Error handling
* Mock data for local development
* Comprehensive README
* API documentation
* Deployment instructions

Never fabricate property prices, sold transactions, service charges or rental estimates. Record the source, retrieval date and confidence of every important data point.

Start by designing the architecture, database schema, repository structure and implementation roadmap. Then build a working MVP incrementally, testing each module before proceeding.

Do not describe unfinished integrations as functional.
