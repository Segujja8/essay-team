from app.agents.comparables import ComparableSalesAnalyst, weighted_quantile
from app.agents.finder import PropertyFinder, is_duplicate
from app.domain.enums import DataStatus, Nation, PropertyType
from app.domain.models import SearchCriteria
from tests.conftest import TODAY


def test_finder_dedupes_and_flags(providers):
    res = PropertyFinder(providers).find(SearchCriteria(radius_miles=50))
    assert res.synthetic
    assert res.excluded_counts.get("duplicate", 0) >= 3
    ids = [f.listing.provider_listing_id for f in res.found]
    assert not any(i.endswith("-AGENT-B") for i in ids)
    assert any(f.price_reduction_pct for f in res.found)
    assert any("Auction listing." in f.flags for f in res.found)


def test_finder_filters(providers):
    crit = SearchCriteria(postcode="ZZ1 1AA", radius_miles=10, max_price=200_000,
                          property_types=[PropertyType.FLAT])
    res = PropertyFinder(providers).find(crit)
    assert res.centre is not None
    for f in res.found:
        assert f.listing.asking_price.value <= 200_000
        assert f.listing.property_type == PropertyType.FLAT
        assert f.listing.nation == Nation.ENGLAND


def test_is_duplicate_symmetric(mock):
    ls = {x.provider_listing_id: x for x in mock.search(SearchCriteria(radius_miles=50), None)}
    a = ls["MOCK-SYNTHTOWN-003"]
    b = ls["MOCK-SYNTHTOWN-003-AGENT-B"]
    assert is_duplicate(a, b) and is_duplicate(b, a)


def test_weighted_quantile():
    assert weighted_quantile([1, 2, 3], [1, 1, 1], 0.5) == 2
    assert weighted_quantile([1, 2, 3], [0.1, 0.1, 10], 0.5) == 3


def test_valuation_on_mock(providers, mock):
    listing = mock.search(SearchCriteria(radius_miles=50), None)[0]
    geo = mock.geocode(listing.postcode)
    agent = ComparableSalesAnalyst([mock], mock, today=TODAY)
    v = agent.value(listing, geo.region)
    assert v.fair_value.known and v.fair_value.status == DataStatus.SYNTHETIC
    assert v.low <= v.fair_value.value <= v.high
    assert 0 < v.confidence <= 1
    assert v.discount_pct is not None
    assert any("SYNTHETIC" in f for f in v.flags)
    used = [c for c in v.comparables if not c.excluded]
    assert len(used) >= 3 and all(c.hpi_adjusted for c in used)


def test_valuation_insufficient_comps(mock):
    listing = mock.search(SearchCriteria(radius_miles=50), None)[0]
    agent = ComparableSalesAnalyst([], None, today=TODAY)
    v = agent.value(listing, None)
    assert not v.fair_value.known and v.confidence == 0 and v.discount_pct is None
    assert any("Insufficient" in f for f in v.flags)


def test_rent_estimate(mock):
    listing = mock.search(SearchCriteria(radius_miles=50), None)[0]
    r = ComparableSalesAnalyst([mock], mock, today=TODAY).estimate_rent(listing, [mock])
    assert r.monthly_rent.known and r.n_evidence >= 3
    assert r.low <= r.monthly_rent.value <= r.high
