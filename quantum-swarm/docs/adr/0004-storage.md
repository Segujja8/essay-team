# ADR-0004: SQLite first, PostgreSQL-compatible schema

**Status:** Accepted (Phase 1)

## Decision
SQLite (WAL mode) for Phases 1–11. Schema uses portable types (TEXT for
UUIDs, decimals stored as TEXT to avoid float rounding, ISO-8601 UTC
timestamps). Large historical bar sets may be cached as Parquet files
alongside the DB.

## Consequences
- Zero hosting cost.
- Audit log immutability is enforced with SQLite triggers; on PostgreSQL the
  same will use triggers plus a restricted role.
