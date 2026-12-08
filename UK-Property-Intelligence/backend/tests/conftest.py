from datetime import date

import pytest

from app.providers.mock.provider import MockProvider
from app.providers.registry import ProviderSet

TODAY = date(2026, 12, 1)  # mock data is generated relative to this date


@pytest.fixture(scope="session")
def mock() -> MockProvider:
    return MockProvider()


@pytest.fixture(scope="session")
def providers(mock) -> ProviderSet:
    return ProviderSet(listings=[mock], sold=[mock], rent=[mock], epc=[mock], flood=[mock], planning=[mock],
                       geocoder=mock, hpi=mock)
