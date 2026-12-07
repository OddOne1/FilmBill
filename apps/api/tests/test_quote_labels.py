"""The quote's printed words, dates and amounts (Q1). Pure: no database.

Formatting only — the module moves characters, it computes nothing — so these
pin the exact strings a customer reads in each language.
"""

from datetime import date
from decimal import Decimal

import pytest

from apps.api.billing.documents.quote import labels as L


@pytest.mark.parametrize(
    "value, lang, expected",
    [
        ("1234.56", "de", "€ 1.234,56"),
        ("1234.56", "en", "€1,234.56"),
        ("1234.5", "de", "€ 1.234,50"),
        ("0", "en", "€0.00"),
        ("1234567.89", "de", "€ 1.234.567,89"),
        ("-12", "de", "−€ 12,00"),
        ("-12", "en", "−€12.00"),
        (Decimal("999.995"), "de", "€ 1.000,00"),
    ],
)
def test_money(value, lang, expected):
    assert L.fmt_money(value, "EUR", lang) == expected


def test_money_in_another_currency_names_it():
    assert L.fmt_money("10", "CHF", "de") == "CHF 10,00"


@pytest.mark.parametrize(
    "value, lang, expected",
    [(date(2026, 7, 14), "de", "14.07.2026"), (date(2026, 7, 14), "en", "14 July 2026"), ("2026-01-02", "en", "2 January 2026"), (None, "de", "")],
)
def test_dates(value, lang, expected):
    assert L.fmt_date(value, lang) == expected


def test_percent_and_quantities():
    assert L.fmt_percent("20", "de") == "20 %"
    assert L.fmt_percent("20", "en") == "20%"
    assert L.fmt_percent("7.5000", "de") == "7,5 %"
    assert L.fmt_number("3.5000", "de") == "3,5"
    assert L.fmt_number("12500", "en") == "12,500"


def test_every_label_has_both_languages_and_they_differ_where_words_do():
    for key, texts in L.LABELS.items():
        assert set(texts) == {"de", "en"}, key
        assert texts["de"] and texts["en"], key
    assert L.label("quote", "de") == "Angebot" and L.label("quote", "en") == "Quote"
    assert L.label("vat_line", "en", rate="20%", base="€100.00") == "VAT 20% on €100.00"


def test_units_are_singular_and_plural():
    assert L.unit_label("day", Decimal("1"), "de") == "Tag"
    assert L.unit_label("day", Decimal("2"), "de") == "Tage"
    assert L.unit_label("day", Decimal("2"), "en") == "days"


def test_an_unknown_language_prints_german():
    assert L.language_of("fr") == "de"
    assert L.fmt_money("1", "EUR", None) == "€ 1,00"
