from datetime import date

import pytest

from app.calc.tax import BuyerProfile, calculate_transaction_tax
from app.domain.enums import Nation

INVESTOR = BuyerProfile(additional_property=True)
MAIN = BuyerProfile(additional_property=False)
FTB = BuyerProfile(additional_property=False, first_time_buyer=True)
ON = date(2026, 12, 1)


@pytest.mark.parametrize(
    "price,nation,buyer,expected",
    [
        (300_000, Nation.ENGLAND, INVESTOR, 20_000),
        (300_000, Nation.NORTHERN_IRELAND, INVESTOR, 20_000),
        (1_000_000, Nation.ENGLAND, MAIN, 43_750),
        (400_000, Nation.ENGLAND, FTB, 5_000),
        (550_000, Nation.ENGLAND, FTB, 17_500),  # over FTB cap -> standard rates
        (39_999, Nation.ENGLAND, INVESTOR, 0),  # below higher-rates threshold
        (200_000, Nation.SCOTLAND, INVESTOR, 17_100),
        (400_000, Nation.SCOTLAND, MAIN, 13_350),
        (200_000, Nation.SCOTLAND, FTB, 500),
        (300_000, Nation.WALES, INVESTOR, 19_950),
        (300_000, Nation.WALES, MAIN, 4_500),
    ],
)
def test_transaction_tax(price, nation, buyer, expected):
    assert calculate_transaction_tax(price, nation, buyer, ON).total == expected


def test_non_resident_surcharge():
    res = calculate_transaction_tax(300_000, Nation.ENGLAND, BuyerProfile(non_uk_resident=True), ON)
    assert res.total == 26_000
    assert res.surcharges["non_resident"] == 6_000


def test_historic_date_warns():
    res = calculate_transaction_tax(300_000, Nation.ENGLAND, INVESTOR, date(2023, 1, 1))
    assert any("precedes" in w for w in res.warnings)


def test_negative_price_rejected():
    with pytest.raises(ValueError):
        calculate_transaction_tax(-1, Nation.ENGLAND, INVESTOR)
