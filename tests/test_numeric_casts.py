"""A numeric cast takes off separators and a currency mark, and leaves words alone."""

import pytest

from creel.extract.transforms import cast_value


@pytest.mark.parametrize(
    "text",
    [
        *("3 million", "3M", "1e6", "Q1 2020", "2nd", "12 km", "v1.2", "about 40"),
        *("May 2020", "MAY 2020", "ABC 123", "1,000 USD EUR", "USD", "", "n/a"),
        *("TOP 10", "ALL 5", "Try 3", "5 cup", "Bob 3", "mad 2", "php 7.4"),
        *("USDT 5", "XUSD 5", "USD 5 EUR", "1,000 USD/year", "5 euros"),
    ],
)
@pytest.mark.parametrize("to", ["int", "float", "number"])
def test_text_with_words_is_left_as_it_is(text, to):
    assert cast_value(text, to) == text


@pytest.mark.parametrize(
    "text",
    [
        *("USD 1,000", "1,000 USD", "usd 1000", "USD1000", "1000EUR", "CHF 1,000"),
        *("$1,000", "$ 1000", "1,000 €", "£1000", "US$1,000", "1000", " 1,000 "),
        *("1 000", "1000.0", "TRY 1,000", "(USD 1,000)", "US $1,000", "DEM 1000"),
        *("Rs. 1,000", "Rs.1000", "1000 kr", "1000 kr.", "1000 zł", "MX$1,000", "1000円"),
    ],
)
def test_amounts_are_read(text):
    assert cast_value(text, "int") == 1000


def test_signs_and_decimals():
    assert cast_value("-$1,234.50", "float") == -1234.5
    assert cast_value("EUR -3", "number") == cast_value("-EUR 3", "number") == -3
    assert cast_value("USD.50", "float") == cast_value("Rs. .50", "float") == 0.5
    assert cast_value(".5", "float") == 0.5
    assert cast_value("12%", "number") == 12
