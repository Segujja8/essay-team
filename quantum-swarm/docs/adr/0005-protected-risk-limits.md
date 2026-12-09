# ADR-0005: Hash-locked risk limits with hard ceilings in code

**Status:** Accepted (Phase 1)

## Decision
Two layers of protection:
1. **Hard ceilings in code** (`config/risk_limits.py::HARD_CEILINGS`). The YAML
   can only make limits *tighter*. E.g. per-trade risk can never exceed 1%,
   leverage can never be enabled from config in Phases 1–11.
2. **Hash lock.** `config/risk_limits.lock` stores the SHA-256 of the YAML.
   The loader refuses to start if they differ. Updating the lock requires the
   `approve-limits` CLI with a human principal different from the one who
   proposed the change; both are recorded in `limit_change_requests` and
   the audit log.

The hash lock stops accidental and agent-driven edits. It does not stop
someone with shell access; OS permissions and (later) signing with a key held
outside the host cover that.
