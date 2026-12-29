# 92 — Hide amounts: a switch in the top bar

Written by Claude from the Ocular review; Mathias agreed idea 2 on 2026-12-29 ("1-3 Build"). Web only, no migration, no API change. All of CLAUDE.md applies.

1. **Switch**: an eye button in the top bar, before Search. Remembered in this browser (`filmbill.hideAmounts`), stays on until switched off, follows another tab. Not a permission: anybody can switch it back.
2. **Masked** (`lib/money.ts`): every formatted amount reads `••••`, margin percentages too (`formatMargin`); amounts shown unformatted go through `maskAmount`. Quantities, days, VAT and discount percentages stay.
3. **Blurred** (`globals.css`): every decimal field except those marked `data-plain`, fields marked `data-money`, and previews of documents, receipts and e-mails (`data-document`). The field being typed in stays readable.
4. **New screens**: format through `lib/money.ts`; mark a decimal field that holds no money `data-plain`; mark a money field without `inputmode="decimal"` `data-money`.

Not covered: text a person typed (notes, line descriptions, the body of an e-mail being written), sentences the server writes with a figure in them (a warning or a refusal), downloaded PDFs and CSVs.
