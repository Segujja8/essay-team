from __future__ import annotations

from app.db.session import get_db
from app.providers.registry import ProviderSet
from app.services.search import default_providers


def get_providers() -> ProviderSet:
    return default_providers()


__all__ = ["get_db", "get_providers"]
