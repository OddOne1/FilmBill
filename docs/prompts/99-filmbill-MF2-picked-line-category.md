# 99 — A picked line keeps its catalog category

A bug found while building MF1. No migration (`document_lines.item_id` already exists). All of CLAUDE.md applies.

1. `quote_service.add_picked` sets `item_id` for catalog items (not for locations). Invoices, copies and revisions already carry it over.
2. Nothing is priced from the link: name, price, discount and VAT class stay copies (D348). A budget made from a quote does not take the link over.
3. No backfill: lines picked earlier stay "No category", because matching them by name would be a guess.
