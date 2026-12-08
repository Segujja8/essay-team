"""Provider registry: builds configured adapters per capability from settings."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailed
from app.core.logging import get_logger
from app.domain.enums import Nation
from app.providers.base import (
    EpcProvider,
    FloodProvider,
    Geocoder,
    HpiProvider,
    ListingProvider,
    PlanningProvider,
    Provider,
    RentProvider,
    SoldPriceProvider,
)
from app.providers.files import CsvListingProvider, CsvRentProvider
from app.providers.mock.provider import MockProvider
from app.providers.open_data import (
    EnvironmentAgencyFloodProvider,
    EpcOpenDataCommunitiesProvider,
    LandRegistryPpdSparqlProvider,
    PlanningDataProvider,
    PostcodesIoGeocoder,
    UkHpiProvider,
)
from app.providers.stubs import (
    DfiRiversFloodProvider,
    LicensedListingFeedProvider,
    LicensedRentalDataProvider,
    NorthernIrelandSalesProvider,
    NrwFloodProvider,
    RegistersOfScotlandProvider,
    SepaFloodProvider,
)

log = get_logger(__name__)


def _db_sold_provider() -> type[Provider]:
    from app.services.ingest import DatabaseSoldProvider

    return DatabaseSoldProvider


CATALOGUE: dict[str, type[Provider]] = {
    cls.info.key: cls
    for cls in (
        MockProvider,
        PostcodesIoGeocoder,
        LandRegistryPpdSparqlProvider,
        UkHpiProvider,
        EpcOpenDataCommunitiesProvider,
        EnvironmentAgencyFloodProvider,
        PlanningDataProvider,
        CsvListingProvider,
        CsvRentProvider,
        LicensedListingFeedProvider,
        LicensedRentalDataProvider,
        RegistersOfScotlandProvider,
        NorthernIrelandSalesProvider,
        SepaFloodProvider,
        NrwFloodProvider,
        DfiRiversFloodProvider,
        _db_sold_provider(),
    )
}


def register_provider(cls: type[Provider]) -> None:
    CATALOGUE[cls.info.key] = cls


@dataclass
class ProviderSet:
    listings: list[ListingProvider] = field(default_factory=list)
    sold: list[SoldPriceProvider] = field(default_factory=list)
    rent: list[RentProvider] = field(default_factory=list)
    epc: list[EpcProvider] = field(default_factory=list)
    flood: list[FloodProvider] = field(default_factory=list)
    planning: list[PlanningProvider] = field(default_factory=list)
    geocoder: Geocoder | None = None
    hpi: HpiProvider | None = None

    def for_nation(self, providers: list, nation: Nation) -> list:
        return [p for p in providers if nation in p.info.coverage]

    @property
    def synthetic(self) -> bool:
        everything = [*self.listings, *self.sold, *self.rent, self.geocoder, self.hpi]
        return any(p is not None and p.info.synthetic for p in everything)


def _keys(raw: str) -> list[str]:
    return [k.strip() for k in raw.split(",") if k.strip()]


def build_providers(settings: Settings | None = None) -> ProviderSet:
    s = settings or get_settings()
    instances: dict[str, Provider] = {}

    def get(key: str, base: type) -> Provider:
        if key not in CATALOGUE:
            raise ValidationFailed(f"Unknown provider '{key}'", detail={"known": sorted(CATALOGUE)})
        if key not in instances:
            instances[key] = CATALOGUE[key]()
        inst = instances[key]
        if not isinstance(inst, base):
            raise ValidationFailed(f"Provider '{key}' does not implement {base.__name__}")
        return inst

    ps = ProviderSet(
        listings=[get(k, ListingProvider) for k in _keys(s.listing_providers)],
        sold=[get(k, SoldPriceProvider) for k in _keys(s.sold_providers)],
        rent=[get(k, RentProvider) for k in _keys(s.rent_providers)],
        epc=[get(k, EpcProvider) for k in _keys(s.epc_providers)],
        flood=[get(k, FloodProvider) for k in _keys(s.flood_providers)],
        planning=[get(k, PlanningProvider) for k in _keys(s.planning_providers)],
        geocoder=get(s.geocoder, Geocoder) if s.geocoder else None,
        hpi=get(s.hpi_provider, HpiProvider) if s.hpi_provider else None,
    )
    log.info("providers_built", configured=sorted(instances))
    return ps
