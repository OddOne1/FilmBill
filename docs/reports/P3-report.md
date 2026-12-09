# P3 — bill a quote in parts

**In plain words.** On a finalized quote you can now set up a billing plan, for example 50 % on acceptance and the rest on delivery, or three instalments. FilmBill makes one invoice per step. Each invoice shows the whole service; the final one subtracts what was billed before, with its VAT, so the invoices always add up to the quote to the cent. Migration 0048 is included.

## What was built
* Engine: `billed_share`, `balance_after` (`billing/calc/engine.py`); the final invoice subtracts the earlier VAT instead of recomputing it.
* Plan per quote with 2–20 steps (D262), created from a 50/50 suggestion or typed freely.
* Chain (D264): a step can only be invoiced after the earlier one is finalized; lines are locked; a draft can be discarded; a credit note waits until later invoices are cancelled, and mirrors what the invoice billed; a credited advance is not deducted.
* PDF and screen: titles, whole service, share, deduction block (D263).
* Docs: SCOPE D262–D264, `docs/manual-test-checklist.md` section 11.

## Verification
**Run and observed:** see the closing numbers in the commit; plan tests 24 passed; calc property tests 16 passed; isolation matrix 1178 passed (the one Gotenberg-only case fails here as before); web 1436 passed, `tsc` and `eslint` clean.
* Mutation checks with real FAIL lines: composer sends only part of the plan (web test fails); credit-note mirror not negated (`test_a_credited_advance_is_not_deducted` fails). A one-invoice plan was accepted until a test caught it; fixed.

**Statically checked only:** the PDF layout of the new blocks was checked through the HTML the Gotenberg stub receives, not as a rendered PDF.
**Not checked:** the screens in a browser; a rendered PDF; migration 0048 on the server's data.

## Assumptions (please overrule)
* [Guessing] German wording of the titles (Anzahlungsrechnung, Teilrechnung, Schlussrechnung) and of "abzüglich bereits berechnet".
* [Guessing] Due moments are labels, nothing runs by itself.
* [Guessing] Only percentages, no fixed amounts.
* [Likely] Deducting the earlier VAT as SCOPE §8.1 describes is what the Steuerberater expects; to be confirmed.
* **Deviation from §8.1** (D264): lines of every plan invoice are fixed; extras go into a separate invoice. Section B is the next slice.
