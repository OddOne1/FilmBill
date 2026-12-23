# 87 — FIN3: quotes and invoices move into Finance

Written by Claude from Mathias's answer of 2026-12-23: "I would put it in Finance. and actually move quotes and invoices there as well, so there are basically 4 big pages inside that then, Finance Overview, Quotes, Invoices and Receipts". Web only, no migration. All of CLAUDE.md applies.

1. **One sidebar entry, Finance**, replacing Quotes, Invoices and Finance (D314).
2. **One tab row** (Overview, Quotes, Invoices) on the three list pages, desktop and phone, from one list in `lib/finance-pages.ts`. The page's own tabs (invoice kinds, finance groupings) become the smaller second row.
3. **Permissions decide per page.** The entry opens the first page the person may see: no finance permission is needed to reach quotes or invoices. A lone tab is not drawn.
4. **No address moves.** The Quotes and Invoices tabs inside a project stay as they are.

Not built: Receipts (joins the list when it exists, no empty page before).
