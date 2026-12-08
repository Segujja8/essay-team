"""Placeholders for sources that need a commercial licence, a data-sharing agreement, or more work.

They exist so the architecture, configuration and provider catalogue are complete, but every
call raises :class:`ProviderNotImplemented`. They are reported as ``not_implemented`` by
``GET /api/v1/providers`` and must not be described as working.
"""

from __future__ import annotations

from app.core.errors import ProviderNotImplemented
from app.domain.enums import Nation
from app.providers.base import (
    Capability,
    FloodProvider,
    IntegrationStatus,
    ListingProvider,
    ProviderInfo,
    RentProvider,
    SoldPriceProvider,
)

E, W, S, NI = Nation.ENGLAND, Nation.WALES, Nation.SCOTLAND, Nation.NORTHERN_IRELAND


class _Stub:
    info: ProviderInfo

    def _raise(self, *a, **k):
        raise ProviderNotImplemented(f"{self.info.name} is not implemented: {self.info.notes}")


class LicensedListingFeedProvider(_Stub, ListingProvider):
    info = ProviderInfo(
        key="licensed_listing_feed",
        name="Licensed portal / aggregator listings feed",
        capabilities=(Capability.LISTINGS,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(E, W, S, NI),
        licence="Commercial agreement required",
        requires_credentials=True,
        notes=(
            "Major portals do not offer open APIs and their terms prohibit scraping. Obtain a licensed "
            "feed (portal data partnership or a licensed aggregator API), then implement this adapter. "
            "Until then use csv_listings with a licensed export."
        ),
    )
    search = _Stub._raise


class LicensedRentalDataProvider(_Stub, RentProvider):
    info = ProviderInfo(
        key="licensed_rental_data",
        name="Licensed rental market data API",
        capabilities=(Capability.RENT,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(E, W, S, NI),
        licence="Commercial agreement required",
        requires_credentials=True,
        notes="Adapter skeleton only. ONS Price Index of Private Rents is area-level and can be loaded via csv_rents.",
    )
    rental_evidence = _Stub._raise


class RegistersOfScotlandProvider(_Stub, SoldPriceProvider):
    info = ProviderInfo(
        key="registers_of_scotland",
        name="Registers of Scotland sales data",
        capabilities=(Capability.SOLD,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(S,),
        licence="RoS data products are licensed/paid; check RoS terms",
        requires_credentials=True,
        notes="Scottish transaction-level prices are not available under an open API; needs a RoS data licence.",
    )
    sold_near = _Stub._raise


class NorthernIrelandSalesProvider(_Stub, SoldPriceProvider):
    info = ProviderInfo(
        key="ni_lps_sales",
        name="Northern Ireland property sales (LPS / NISRA)",
        capabilities=(Capability.SOLD,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(NI,),
        licence="Transaction-level data not openly published; NI HPI statistics are aggregate only",
        notes="Use NI House Price Index (aggregate) for trend only; transaction comps need a licensed source.",
    )
    sold_near = _Stub._raise


class SepaFloodProvider(_Stub, FloodProvider):
    info = ProviderInfo(
        key="sepa_flood",
        name="SEPA flood maps (Scotland)",
        capabilities=(Capability.FLOOD,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(S,),
        licence="Check SEPA terms",
        notes="Not yet integrated.",
    )
    assess = _Stub._raise


class NrwFloodProvider(_Stub, FloodProvider):
    info = ProviderInfo(
        key="nrw_flood",
        name="Natural Resources Wales flood risk",
        capabilities=(Capability.FLOOD,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(W,),
        licence="OGL (check dataset terms)",
        notes="Not yet integrated.",
    )
    assess = _Stub._raise


class DfiRiversFloodProvider(_Stub, FloodProvider):
    info = ProviderInfo(
        key="dfi_rivers_flood",
        name="DfI Rivers flood maps (Northern Ireland)",
        capabilities=(Capability.FLOOD,),
        status=IntegrationStatus.NOT_IMPLEMENTED,
        coverage=(NI,),
        licence="Check DfI terms",
        notes="Not yet integrated.",
    )
    assess = _Stub._raise
