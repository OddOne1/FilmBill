"""EPC / GiroCode payment QR (SCOPE §14, approved 2026-09-16).

The "Quick Response Code: Guidelines to Enable the Data Capture for the
Initiation of a SEPA Credit Transfer" (EPC069-12, BCD version 002, character
set 1 = UTF-8): twelve lines a banking app reads to fill in a transfer. This
module only builds the text; the renderer draws it. Pure: no database.

A code is made only when a transfer can really be made from it: euro only
(the format has no other currency), an IBAN with correct check digits, a
payee name and an amount above zero. Anything else returns `None` and the
invoice prints without a code rather than with one a bank would refuse.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from ....core.iban import InvalidIBAN, validate_iban

NAME_MAX = 70
REMITTANCE_MAX = 140
#: The standard allows 331 bytes in all.
PAYLOAD_MAX_BYTES = 331


def _line(value: Optional[str], limit: int) -> str:
    """One field: no line breaks (they would shift every later field), cut to its length."""
    return " ".join((value or "").split())[:limit]


def epc_payload(
    *,
    name: Optional[str],
    iban: Optional[str],
    bic: Optional[str],
    amount: Decimal,
    currency: str,
    remittance: str,
) -> Optional[str]:
    if currency != "EUR" or amount is None or Decimal(amount) <= 0:
        return None
    try:
        account = validate_iban(iban or "")
    except InvalidIBAN:
        return None
    payee = _line(name, NAME_MAX)
    if not payee:
        return None
    bic_clean = "".join((bic or "").split()).upper()
    if len(bic_clean) not in (8, 11):
        bic_clean = ""  # optional inside the EEA since version 002
    lines = [
        "BCD",
        "002",
        "1",
        "SCT",
        bic_clean,
        payee,
        account,
        f"EUR{Decimal(amount):.2f}",
        "",  # purpose code
        "",  # structured reference: we use the free text below
        _line(remittance, REMITTANCE_MAX),
        "",  # information for the payer
    ]
    payload = "\n".join(lines)
    return payload if len(payload.encode("utf-8")) <= PAYLOAD_MAX_BYTES else None
