"""Partial billing in the calculation engine (P3): `billed_share` and `balance_after`.

The property that matters is not one number but the identity every plan has
to keep: **the advance invoices plus the final invoice add up to the service,
net and VAT, to the cent**, whatever the percentages and however many tax
categories. The cases below include the ones that make a naive implementation
drift by a cent: a share that does not divide the net, two rates, and VAT that
would round differently if it were recomputed on the balance.
"""

from decimal import Decimal as D

import pytest

from apps.api.billing.calc import CalcError, TaxRefTotal, VatResult, apply_vat, balance_after, billed_share
from apps.api.billing.calc.engine import CalcResult

RATES = {"AT20": D("20"), "AT10": D("10"), "AT0": D("0")}


def service(nets: dict[str, str]) -> VatResult:
    """A service's VAT result built the way `apply_vat` builds it."""
    rows = []
    net_total = vat_total = D("0")
    for ref in sorted(nets):
        net = D(nets[ref])
        # One rounding of the sum, as the engine does it.
        vat = (net * RATES[ref] / D("100")).quantize(D("0.01"), rounding="ROUND_HALF_UP")
        rows.append(TaxRefTotal(tax_ref=ref, net=net, rate=RATES[ref], vat=vat, gross=net + vat))
        net_total += net
        vat_total += vat
    return VatResult(by_tax_ref=tuple(rows), net=net_total, vat=vat_total, gross=net_total + vat_total)


def as_previous(result: VatResult) -> dict[str, tuple[D, D]]:
    return {row.tax_ref: (row.net, row.vat) for row in result.by_tax_ref}


def test_fifty_percent_of_each_category_is_taxed_like_an_invoice():
    whole = service({"AT20": "10000.00", "AT10": "2000.00"})
    half = billed_share(whole, D("50"), RATES)
    assert [(r.tax_ref, str(r.net), str(r.vat)) for r in half.by_tax_ref] == [
        ("AT10", "1000.00", "100.00"),
        ("AT20", "5000.00", "1000.00"),
    ]
    assert (half.net, half.vat, half.gross) == (D("6000.00"), D("1100.00"), D("7100.00"))


@pytest.mark.parametrize(
    "nets,percents",
    [
        ({"AT20": "33333.33"}, ["50"]),
        ({"AT20": "33333.33"}, ["30", "30", "20"]),
        ({"AT20": "1234.57", "AT10": "999.99"}, ["33.3333", "33.3333"]),
        ({"AT20": "0.05"}, ["50"]),
        ({"AT20": "7777.77", "AT10": "1.01", "AT0": "250.00"}, ["10", "25.5", "14.25"]),
    ],
)
def test_advances_plus_the_final_invoice_add_up_to_the_service_to_the_cent(nets, percents):
    whole = service(nets)
    advances = [billed_share(whole, D(p), RATES) for p in percents]
    final = balance_after(whole, [as_previous(a) for a in advances])
    for ref in {r.tax_ref for r in whole.by_tax_ref}:
        total = lambda result: next((r for r in result.by_tax_ref if r.tax_ref == ref), None)  # noqa: E731
        net = sum((total(a).net for a in advances), D("0")) + total(final).net
        vat = sum((total(a).vat for a in advances), D("0")) + total(final).vat
        want = total(whole)
        assert (net, vat) == (want.net, want.vat), (ref, net, vat, want)
    assert sum((a.gross for a in advances), D("0")) + final.gross == whole.gross


def test_the_vat_of_the_balance_is_subtracted_not_recomputed():
    # 20 % of 0.05 is 0.01 on the whole, 0.01 on each half (0.025 rounds up
    # twice). Recomputing the balance's VAT would give 0.00 and lose a cent
    # of tax; subtracting gives the cent the service owes.
    whole = service({"AT20": "0.05"})
    half = billed_share(whole, D("50"), RATES)
    final = balance_after(whole, [as_previous(half)])
    assert half.by_tax_ref[0].net == D("0.03") and half.by_tax_ref[0].vat == D("0.01")
    assert final.by_tax_ref[0].net == D("0.02")
    assert final.by_tax_ref[0].vat == D("0.00")
    assert half.vat + final.vat == whole.vat == D("0.01")


def test_a_category_only_an_earlier_invoice_had_shows_as_a_negative_row():
    whole = service({"AT20": "100.00"})
    earlier = {"AT10": (D("40.00"), D("4.00")), "AT20": (D("50.00"), D("10.00"))}
    final = balance_after(whole, [earlier])
    rows = {r.tax_ref: (r.net, r.vat) for r in final.by_tax_ref}
    assert rows == {"AT10": (D("-40.00"), D("-4.00")), "AT20": (D("50.00"), D("10.00"))}
    assert final.net == D("10.00") and final.vat == D("6.00")


def test_what_an_earlier_invoice_had_credited_is_deducted_only_in_part():
    whole = service({"AT20": "1000.00"})
    advance = billed_share(whole, D("50"), RATES)
    credited = {"AT20": (D("-100.00"), D("-20.00"))}  # a partial credit note against it
    remaining = {"AT20": (advance.by_tax_ref[0].net + credited["AT20"][0], advance.by_tax_ref[0].vat + credited["AT20"][1])}
    final = balance_after(whole, [remaining])
    assert final.by_tax_ref[0].net == D("600.00") and final.by_tax_ref[0].vat == D("120.00")


@pytest.mark.parametrize("bad", ["0", "-5", "100.0001", "250"])
def test_a_share_outside_zero_to_one_hundred_is_refused(bad):
    with pytest.raises(CalcError):
        billed_share(service({"AT20": "100.00"}), D(bad), RATES)


def test_a_share_that_arrived_as_a_float_is_refused():
    with pytest.raises(CalcError):
        billed_share(service({"AT20": "100.00"}), 50.0, RATES)  # type: ignore[arg-type]


def test_a_hundred_percent_share_equals_the_service():
    whole = service({"AT20": "1234.56", "AT10": "78.90"})
    full = billed_share(whole, D("100"), RATES)
    assert [(r.tax_ref, r.net, r.vat) for r in full.by_tax_ref] == [(r.tax_ref, r.net, r.vat) for r in whole.by_tax_ref]
    assert full.gross == whole.gross


def test_a_credit_note_negates_the_lines_and_the_share_still_applies():
    negative = service({"AT20": "-1000.00"})
    half = billed_share(negative, D("50"), RATES)
    assert half.net == D("-500.00") and half.vat == D("-100.00")
