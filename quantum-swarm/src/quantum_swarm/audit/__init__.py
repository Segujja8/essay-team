"""Audit helpers (re-exported from storage.db in Phase 1)."""
from ..storage.db import append_audit, verify_audit_chain

__all__ = ["append_audit", "verify_audit_chain"]
