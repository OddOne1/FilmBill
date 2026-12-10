# P3b — billing plans, second slice

**In plain words.** Three things the first billing-plan slice left out. (1) An advance can now be a fixed amount, for example 1 500 net, instead of a percentage; the percentage stays the default. (2) The final invoice has a box "Changes and additions" for extra work and corrections since the quote; the quote's own lines above it stay locked. (3) The first invoice of a plan can still be changed while it is a draft; once it is finalized, the later invoices are made from its lines, not from the quote. Migration 0049 is included.

## What was built
* Engine `billed_amount` (`billing/calc/engine.py`): a fixed net amount spread over the tax categories in proportion to their net, to the cent, largest remainder. D270.
* Plan items take a percentage **or** an amount (mixing is allowed); a plan whose earlier invoices are not below the service is refused with a sentence. The plan editor has "Share in %" / "Fixed amount, net" per row; the PDF says "Diese Rechnung (€ 1.500,00 netto)". D270.
* Section B: `POST /invoices/{id}/additions` opens the group "Änderungen und Ergänzungen" on a draft final invoice; its lines go in through the ordinary line routes, can be negative and carry their own discount %. Everything else on that invoice stays locked, with the reason. An empty group is not printed. D271.
* The first invoice is editable while a draft; finalizing locks the baseline; later invoices are copied from it; the plan screen's forecast uses it; a non-blocking finalize warning says the service differs from the quote. D272.
* Web: share/amount choice; a "Changes and additions" panel on the invoice page; the invoice page reads `lines_locked_reason`, `additions_open`, `plan_baseline_changed` from the server and says why controls are off.
* Docs: SCOPE D270–D272, `docs/manual-test-checklist.md` section 13, prompt 60.

## Verification
**Run and observed (local, real PostgreSQL 16 and Redis):** plan tests 49 passed (24 of P3, 25 new; one P3 test was changed because the first invoice is now editable); engine property loop (300 random documents) passed; web suite 1449 passed (117 files); `tsc --noEmit` clean; `alembic upgrade head`, `alembic check` ("No new upgrade operations detected"), downgrade to 0048, upgrade again, downgrade to base all ran clean; the isolation case for `POST /invoices/{doc_id}/additions` is part of the suite.
**Mutation checks with a real FAIL line:** (1) no largest-remainder step → `test_a_fixed_amount_is_spread_over_the_tax_categories_to_the_cent` FAILED; (2) the final invoice lets any line be edited → `test_the_baseline_lines_of_the_final_invoice_stay_fixed_and_so_does_the_addition_group` FAILED; (3) later invoices copied from the quote instead of the first invoice → `test_finalizing_the_first_invoice_locks_the_baseline_and_later_invoices_are_made_from_it` FAILED; (4) web: lines editable although the server says locked → two tests in `invoice-additions.test.tsx` FAILED.
**Oracle, not a copy of the code:** what an addition adds to the service is compared with what the same line adds on an ordinary invoice from an equal quote, because the quote's document-level discounts and surcharges apply to additions.
**Statically checked only:** the PDF layout of the new wording and of the additions group (checked through the HTML the Gotenberg stub receives, as in P3); `next lint` shows the 4 problems main already has.
**Not checked:** the screens in a browser; a rendered PDF; migration 0049 on the server's data; the full API suite locally to the end (CI is the full run).

## Assumptions (please overrule)
* [Guessing] A fixed amount is **net**. A gross amount is a later option.
* [Guessing] Section B only on the final invoice; an addition on an advance or partial would be billed in parts and then deducted wrongly.
* [Likely] Document-level discounts and surcharges of the quote apply to the additions too. SCOPE §8.1's "declare A, B or both" is not built.
* [Guessing] German group title "Änderungen und Ergänzungen".
* A changed first invoice shows only a note that the service differs from the quote, not a line-by-line diff. "Cancel the first invoice by Storno to unlock the baseline" (§8.1) is not built.

## Open from §8.1
Due moments that act by themselves; "A, B or both" for document adjustments; gross amounts; baseline diff; Storno-unlocks-baseline.
