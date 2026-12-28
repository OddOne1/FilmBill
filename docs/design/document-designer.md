# One designer for every outgoing document — design

**Status: proposal, 2026-12-18. DD1 built 2026-12-20 (SCOPE D300) on the recommended defaults after Mathias said to continue all open topics; the rest is not built. The questions in §12 stay open and the recommendations are working assumptions.** Items marked **[Guessing]** are proposals, **[Likely]** has a reason next to it, **[Certain]** was read in the code on 2026-12-18 (`main` at `fafcf3a`).

## 0. Where this comes from

This is not a new idea. It is **SCOPE §7 and roadmap phase P4**, which Mathias wrote at the start of the build: *"Grid designer, envelope presets, flow region, per-type/language layouts, Design settings page"*, with the acceptance *"Yon layout rebuilt in designer; pixel-diff vs P2 default ≤ tolerance; multi-page items table"* (§13), and the reference sketch `docs/reference/invoice-layout-mathias-v1.png`. D162 (2026-11-28) says the same in one sentence: *"Every piece of paper — call sheets now, quotes, invoices and letters later — comes from one design system."* D1 built that system for **sheet mode** (call sheets). **Letter mode — quotes, invoices, credit notes, letters — was deliberately left for "the documents phase" (D162, D171) and never built.** What this document adds to the original plan is one thing: **email and other messages** (§5), which SCOPE §5.5b only describes as "document email templates per type × language, with variables".

## 1. What exists today [Certain]

**The engine** (`apps/api/billing/documents/`, pure, 4,300 lines): blocks on a page, a theme, one renderer returning one self-contained HTML page; Gotenberg turns it into a PDF. Sheet mode = rows on a 12-column grid, widths in columns/mm/percent/fill, containers (flow and free, three levels deep), rule R1 (fixed blocks side by side, or one flowing block alone), fixed blocks never split, flowing blocks split with a repeating header, the footer "Page x of y" through Gotenberg's footer page. Themes (named palette, two font roles, seven named text styles, bundled OFL fonts), four colour overrides per block, automatic and manual titles, an allow-list sanitiser, no remote URL anywhere in the output, SVG refused, Gotenberg restricted.

**The screens** (`apps/web/components/design/`, 4,300 lines): Settings → Branding → Design, tabs *Themes* and *Sheet layouts*, a block palette, a canvas with native HTML5 drag and drop, a settings panel, a preview iframe showing the backend HTML, a PDF preview.

**Storage:** `document_themes`, `document_layouts` (`kind` is `sheet`; **`letter` is already allowed by the check constraint and reserved**), `document_assets`. Permissions `design.view` / `design.edit`. Call sheets copy a layout into the sheet (`source_layout_id`) and snapshot rows and theme in each revision.

**Blocks:** header, free text, contacts table, container, and the call sheet's crew table, key times, schedule, locations, hotels, emergency, custom table.

## 2. How quotes, invoices and credit notes are rendered today [Certain]

* **One fixed layout in code** (D229): `billing/documents/quote/render.py`, `render_quote(data, theme, fonts, assets)`. It does not read `document_layouts` at all. It uses only the company's **default theme** (colours, fonts, text styles) and the Branding **logo**. Everything else — DIN 5008 Form B window (85 × 45 mm at 20/45 mm), information block, title, items table with group rows, totals, validity/payment block, EPC QR, three-column footer — is Python.
* **The data comes from `quote_service.print_data()`**: a plain dict with every number already computed by the calc engine. It is what finalize **snapshots** (`document_versions.snapshot`). The renderer computes nothing (rule 2).
* **Finalize** (`quote_service`, the function at line ~2359 whose docstring says "Number, render, store, snapshot"): render → `pdf_from_rendered` (Gotenberg Chromium) → for invoices and credit notes `einvoice_service.render`: **`pdfa.to_pdfa3b`** (our own PDF/A-3b declaration with pypdf, page content untouched) → the **Factur-X XML** (`billing/einvoice/cii.py`, built from the snapshot **data**, never from the HTML) embedded through Gotenberg's factur-x route → a separate XRechnung file for Leitweg-ID customers. The stored PDF is hash-checked on every download and **never re-rendered**.
* **What is not stored:** which layout or theme produced a finalized PDF. `document_versions` keeps the data snapshot and the PDF, not the layout. SCOPE hard rule 4 says snapshots include "layout version"; for call sheets that is done, for quotes and invoices it is not.
* **Only four things produce a PDF:** call sheets, quotes, invoices, credit notes. There is no PDF for dunning notices, order confirmations, delivery or packing lists, equipment lists or the overtime sheet.

## 3. What keeps the PDF/A-3 and the e-invoice valid

The good news first: **the XML is built from data, not from the picture, so any layout is compatible with the XML as long as it shows the same facts.** The page only has to stay a valid PDF/A-3b and agree with the XML. Five rules the designer must obey (each becomes a test):

1. **Only bundled fonts, all embedded.** PDF/A needs every font embedded; a user-chosen font family is limited to the bundled list (D169). Custom font upload stays out of scope until the licence question is answered. **Test:** the Mustang/veraPDF validator (`tests/test_einvoice_validator.py`, fails not skips in CI) runs over **a designed layout**, not only over the default one.
2. **No remote anything, no JavaScript, no SVG** — already true of the engine (D168) and carried over to every new block. Images are re-encoded PNG/JPEG/WebP only.
3. **Legally required content cannot be designed away** — D170: the fields an invoice must carry by law are **locked blocks**: they can be moved within their zone and restyled through the theme and the four colour overrides, never removed. The block registry gets a `locked_for` property (document types the block is mandatory for); the validator refuses to save a layout assigned to *invoice* or *credit note* that lacks one, with a plain sentence naming the block. **[Likely]** the mandatory set, from §11 UStG as far as SCOPE already records it (§7.1b "required additions"): sender and recipient block, document data (number, date, **service period**), the items table, totals with **VAT per rate/category**, the reverse-charge or other legal notes, the deduction table on final invoices (§8.1: "mandatory whenever linked advance invoices exist"), payment information, the footer's company/legal/bank columns, page numbers on multi-page documents. **Needs Steuerberater confirmation (SCOPE §17); I only have secondary sources.**
4. **Page and XML agree.** Because both come from the same snapshot, they agree as long as the locked blocks print the snapshot's values and nothing else. A designer-made text block may use variables (§6) but may not contain amounts typed by hand; calculated figures come only from the data blocks.
5. **The stored PDF stays final.** Changing a layout never touches a finalized document. At finalize the layout and theme actually used are **snapshotted on the version** (rule 4; new column, §7) so a later question "why does this PDF look like that" is answerable, and a reprint for comparison is possible.

## 4. The design: letter mode on the existing engine

**The engine does not need a second system.** Letter mode is, in the engine's own terms, a page with these properties, all of which exist except the first three:

| Letter mode needs | In the engine today |
|---|---|
| **Data-bound document blocks** (below) | missing — only the call sheet's blocks exist |
| **Envelope presets** (DIN 5008 Form A/B, C5/C6, Swiss, US #10) as locked zones | missing; a **free container** of fixed mm size already gives a rectangle with exact positioning, so a preset is a *locked free container* placed at the window's coordinates |
| **Page scope** per block (first / following / all / last) | missing; needed for "letterhead on page 1 only", "footer on every page" |
| Flow region = items table + totals across pages | **exists**: a flowing block alone in its row (R1), header row repeats, rows never split |
| Fixed blocks that never split (totals, payment block) | exists |
| Footer columns and "Page x of y" | partly: the Gotenberg footer page exists; the quote's three-column footer is hard-coded in `quote/render.py:footer_html` |
| Per-type × per-language layouts (§7.3) | missing; `document_layouts` has no assignment |

**New blocks, bound to `print_data()`** (all take the snapshot dict, so draft preview, finalized render and reprints use the same path): `letterhead` (logo + sender line), `address_window` (return line + recipient, locked to the preset), `document_data` (the information block: number, date, valid-until/due, service period, customer no., project, contact, PO), `document_title` (number + subject), `intro_text` / `closing_text` (rich text with variables), `items_table` (columns from SCOPE §7.2: name, description/serial, amount, days, price, discount, VAT, sum — each shown/hidden/renamed, group rendering style as in the reference: group bold underlined with sum, device indented, unit row italic, kit bold italic), `totals` (sum positions, discount, net, VAT per rate, gross), `deductions` (earlier invoices), `legal_notes`, `payment_block` (terms + EPC QR), `signature`, `footer_columns` (company · legal · bank, as in the sketch; empty fields leave their line out as today). The generic blocks stay: header, free text, container, custom image, line/box shapes.

**Default layouts ship in code** (read-only, one per document type × language where wording differs): they are `render_quote`'s current output expressed as a layout. **The first slice proves this with a parity test**: for a set of real finalized documents (the fixtures the quote/invoice tests already build), the designed default and today's `render_quote` produce the same PDF text, same page count and visually identical pages within a pixel tolerance. This is P4's acceptance sentence. Only after parity does `render_quote` become a thin wrapper and the old template go away. A company with no assignment keeps getting the default, so nothing changes for anyone until they design.

**Assignment (SCOPE §7.3):** `document_layout_assignments` — company, document type (`quote`, `invoice`, `credit_note`, `call_sheet`, later more), language (`de`, `en`, or any), layout. Lookup: exact language, then "any", then the code default. Archiving a layout in use is refused with the sentence naming where it is used (as assets already are).

**Sample data in the designer:** the preview today uses generated sample rows. For documents the preview needs a **real document picker** ("Preview with quote Q-2026-014") besides generic sample data, so a person sees their own item groups, kits and VAT lines. The picker is company-scoped and permission-checked (404 across companies, rule 6).

**Document types are registered, not hard-coded:** a type declares its data provider (a function returning the snapshot dict), its required locked blocks, its default layout and its email message (§5). Adding the equipment list, the packing list, a dunning letter or the overtime sheet later is a registration plus a default layout, not a change to the designer.

## 5. Email and other communication

**What exists** [Certain]: two kinds of mail. (a) **System mail** (login codes, invite, password reset, security notice, backup code): Jinja templates in `apps/api/templates/email/` extending `base.html` (fixed purple card, hosted logo URL). (b) **Document mail** (quote, invoice, credit note, call sheet, and the dunning reminders): wording per document type × language is editable text with variables (`fill_text`, `variables_for`), turned into HTML by `html_from_text` (a few `<p>`s in Arial, no logo, no layout), the PDF attached. The send window (checkout style, address chips) is built.

**The proposal: the same design system, a second output target.** A layout gets a `kind`: `sheet`, `letter`, **`email`**. An *email layout* is a short stack of rows (no grid, no free containers, no absolute positions: email clients cannot do them) of blocks that already exist in spirit: `logo/header`, `message_body` (the editable wording, with variables), `document_summary` (type, number, amount due, due date, a button), `button` (link), `free_text`, `signature` (the sender's), `image`, `divider`, `footer` (company legal lines, the same footer data as the letter). Theme colours and text styles apply as they do on paper.

**This amends SCOPE §7.3's "There is never a second renderer."** Paper and email cannot share HTML: email needs table layout, inline CSS, no `@font-face`, no `data:` images in Gmail/Outlook, a 600 px column, a plain-text alternative. So the honest rule is: **one block registry, one theme, one data path, one sanitiser; each block has a `render_page` and, where it makes sense, a `render_email`; the preview is always the exact bytes that are sent or printed.** A block without `render_email` is not offered in the email designer. [Guessing] This is the smallest change that keeps the promise that matters (preview = output). Needs Mathias's yes (Q1).

**Email-specific decisions, each with a reason:**
* **Fonts:** the theme's bundled font is first in the stack with a web-safe fallback behind it (works in Apple Mail, falls back in Gmail/Outlook). Embedded fonts in email are unreliable. [Likely]
* **Images:** inline as **CID attachments** (`multipart/related`), not hosted URLs. Today's `email_logo_url()` points at an unauthenticated URL on the app, which fails for an installation not reachable from the internet (the TrueNAS test server is behind a tunnel) and is blocked by "load remote images" defaults anyway. [Likely]
* **Plain-text part** generated from the same blocks, always. **Size:** the HTML kept under Gmail's ~102 KB clipping point; a check warns.
* **Dark mode:** the preview shows light and dark; colours are chosen so both stay legible. [Guessing]
* **Sanitiser and no-remote-URL rule** apply unchanged (links only `http(s)`/`mailto`); no tracking pixels, ever (the existing `html_from_text` already promises this).
* **Building it ourselves, not MJML.** MJML is MIT licensed, so it would pass the open-source rule (D273), but it is a Node tool and the API is Python; the email block set is small (eight blocks). Self-built tables, tested against the Apple-Mail/Gmail/Outlook rules we know. [Guessing — revisit if the block set grows.]
* **Testing limit:** I cannot render in real mail clients here. The tests assert structure (tables, inline styles, no `<script>`, no `url(` that is not `data:` in page mode / no remote URL in email, CID images present and referenced, plain-text part non-empty). Real-client appearance is "not checked" until Mathias sends himself a test to Apple Mail on the phone and to a Gmail/Outlook address.

**Which messages** (a message type = a kind of mail the app sends; each has its own assignment, per language, like a document): quote, invoice, credit note, call sheet, reminder level 1–3, crew confirmation (the other thread's link-by-mail), and **system mail**. **[Guessing]** System mail gets the *theme and logo only*: colours, fonts and the company logo through the same theme, with the fixed wording and locked code block, because a login code mail with a mangled code is a support incident and system mail is per installation, not per company (Q5).

**Text messages (SMS/WhatsApp) for crew confirmation** belong to the other thread, which has the open-source caveat (WhatsApp is not open). The designer only supplies a plain **text** message type: wording with variables and a length counter, no layout. Not in the first builds.

**Built 2026-12-23 (DD4a, SCOPE D324):** the email layouts for quotes, invoices and credit notes, as described above with these differences: blocks are a single stack (no rows), there is no dark-mode preview, the summary card carries no button, and system mail keeps its fixed layout. Payment reminders followed (DD4b, SCOPE D325), then call sheet and crew mails (DD4c, SCOPE D326). Login and account mails take the Branding logo and colour only (DD4d, SCOPE D327). Purchase orders print through the letter designer (DD5a, SCOPE D328); sending them to the supplier is DD5b (SCOPE D329). The equipment list and the delivery note are DD6a (SCOPE D331); the order confirmation is DD6b (SCOPE D332); the reminder letter is DD6c (SCOPE D333); the overtime sheet is DD6d (SCOPE D334). Code: `apps/api/billing/documents/mail/`, `services/mail_layout_service.py`, routes under `/documents/mail`, Settings → Design → Emails. **Not checked:** how real mail programs show it.

## 6. Variables and wording

Existing per-type wording with variables stays the source for the *words* (`variables_for`). The designer places them: the `message_body`, `intro_text`, `closing_text` and `free_text` blocks insert `{{variable}}` tokens from the type's list, shown as chips in the editor. Unknown variables are refused on save with a sentence; a missing value prints nothing (never the literal braces). Variable text is escaped. Amounts are variables of the snapshot already formatted by `labels.py` (rule 1/2: the designer never computes money).

## 7. Storage and migrations

One migration per slice, next free number at the time (parallel threads: rebase, single head).

* `document_layout_assignments` (company, `doc_type`, `language` nullable, `layout_id`, unique active per company/type/language). Company scoped, audited.
* `document_layouts.kind` extended with `email` (constraint change); `page` JSON gets `preset` (envelope) and page-scope on blocks; `schema_version` bumped with a migration of stored JSON (none exists for letter yet).
* `document_versions`: **`layout_snapshot` JSONB nullable** (rows, page, theme, layout id and version; NULL for everything finalized before). Same for `call_sheet_revisions` if not already complete (they store rows and theme already).
* `KNOWN_PROJECT_TABLES` and the purge/delete lists are unaffected (nothing here hangs off a project); the test that compares models to migrations (rule 17d) covers the new columns.

## 8. The designer and the phone

**Decided by Mathias, 2026-12-18:** every screen must work on the phone **except the higher-level settings such as the designer**. So the designer is **not** built for phone editing; an earlier brief asked for it, and this section replaces that.

What this means [Certain for what exists, Guessing for the proposal]:

* Today the editor is three columns from the `lg` breakpoint and moves blocks by native HTML5 drag and drop, with a keyboard/button path for every move (`layout-ops.ts`). That stays as is. Nothing in DD1-DD5 adds touch work.
* **A disabled or unusable screen must say why (rule 17c).** Below the `lg` breakpoint the Design screens show one sentence ("The designer needs a larger screen. Open it on a computer or an iPad.") and the read-only list of themes and layouts, instead of a squeezed editor. Small, built once in DD2.
* **What a phone does see of this work is the output, not the tool:** the PDFs, and the **email preview in a phone-width frame** (the designer's email preview shows how the mail looks on a phone, because that is where customers read it). Email layouts are narrow, single-column and 600 px by construction.
* The tap-first editor, bottom sheets and touch free-frames from the first draft of this section are **dropped**. If a mobile app comes later (Mathias mentioned one), the designer is not part of it.

## 9. Slices

Each is a normal prompt (`docs/prompts/Pn-*.md`), green CI on its own, SCOPE decision numbers at the time. Sizes are rough [Guessing].

| # | Slice | What a person sees | Size |
|---|---|---|---|
| **DD1** | **Letter mode in the engine + default layouts + parity.** Document blocks, envelope preset, page scope, footer block, locked blocks, `layout_snapshot`, assignments; the quote/invoice/credit note default layout reproduces today's PDF; `render_quote` delegates. **No screen change.** | Nothing changes — on purpose. The risk slice: PDF/A-3 + Factur-X validator over default **and** a deliberately odd layout. | large |
| **DD2** | **Document layouts in the Design screen**: a *Letter layouts* tab (or "Documents"), document-type picker, envelope preset choice, locked blocks shown with a lock and a sentence, assignment per type × language, preview with a real document or sample data. Below `lg` it shows the §8 sentence instead of the editor. | Mathias rebuilds the Yon layout in the designer (P4 acceptance). | large |
| **DD3** | *(dropped: the designer is not built for phones, §8.)* | | |
| **DD4** | **Email designer**: `email` kind, the eight blocks, CID images, plain-text part, preview (light/dark, phone width), assignments per message type × language, document mail and reminders move onto it. System mail: theme and logo only. | Invoice mail with logo, summary card and button. | large |
| **DD5** | **More document types** through the registry, in the order Mathias picks (Q8): dunning letter PDF, order confirmation, delivery/packing list, equipment/rental list, overtime sheet. | Each is a registration + default layout + required-block list. | per type |
| later | Custom font upload (licence question), per-customer or per-project layout override, text-message kind, template sharing between companies, plugs/weather/map blocks. | | |

**Built 2026-12-28 (DD6a to DD6e, SCOPE D331 to D335):** equipment list and delivery note, order confirmation, reminder letter, overtime sheet and plain letter, each a designer document type. **DD7 (D336):** the order confirmation, delivery note, equipment list and plain letter are emailed through the send window, each with its own texts and optional email layout.

## 10. Verification plan (applies to every slice, rule 13)

* **Parity** (DD1): designed default vs `render_quote`, text and page count equal, pixel diff within a stated tolerance, on every document type and both languages, multi-page items table included.
* **Validity** (DD1, DD4, DD5): Mustang/veraPDF over a designed invoice and credit note; the e-invoice XML for the same snapshot unchanged byte for byte after the layout changes (the layout must never affect the XML).
* **Locked blocks:** a layout missing a mandatory block is refused with the sentence; mutation: remove the check, see a real FAIL line (rule 12).
* **Snapshot:** finalize stores the layout actually used; changing the assignment afterwards leaves the stored PDF and snapshot untouched.
* **Isolation** (rule 6): every new router has a cross-company 404 test; assignments, previews with another company's document or asset answer 404.
* **Self-containment:** the existing no-remote-URL test runs over every new block and over hostile input; email has its own variant.
* **Phone:** a test that the Design screen at a phone width shows the sentence and no editor; the email preview frame is 390 px wide. Real devices = **not checked**.
* Floors: closing commit raises both CI floors (rule 17e).

## 11. Risks

* **DD1 is the dangerous one.** It touches the path every invoice takes through finalize. Mitigation: parity test before the switch-over, the old template kept until parity is green on all fixtures, the validator in CI.
* **A designer that can remove a legally required field.** Mitigation: locked blocks, validated on save *and* at finalize (a layout assigned before a rule tightened is refused at finalize with a sentence rather than printing an invalid invoice).
* **Email clients differ and cannot be tested here.** Mitigation: conservative table HTML, structural tests, a manual checklist for Mathias.
* **Scope creep from "any other outgoing communication".** Mitigation: the registry (§4) — a new type is a registration, not a designer change.

## 12. Questions for Mathias

*Question 10 of the first version (phone editing) is answered by §8 and removed; numbering below is unchanged otherwise.*

Each has a recommended answer; silence means the recommendation.

1. **Email is a second output target of the same designer** (shared blocks, theme, data and sanitiser; its own HTML because email cannot use the paper's), which changes SCOPE §7.3's "never a second renderer". OK? *Recommend yes.*
2. **Build order:** letter mode for quotes/invoices/credit notes first (DD1–DD2), then email (DD4). Or email first? *Recommend letter first: it is the original P4 and the riskier engine change, and email depends on the same layout storage.*
3. **Layouts are assigned per document type × language** (SCOPE §7.3). Do you also want an override **per customer or per project** (e.g. a client who needs their PO number in a fixed spot)? *Recommend later, not now.*
4. **Locked fields on invoices and credit notes** (§3 rule 3): may be moved and restyled, never removed. Quotes get fewer locks (nothing legal beyond sender, recipient, number, date, items, totals). OK? And can the Steuerberater look at the list before DD1 ships (SCOPE §17)? *Recommend yes to both.*
5. **System emails** (login code, invite, password reset): theme and logo only, fixed wording, locked code. Or full design too? *Recommend theme and logo only.*
6. **Email fonts and images:** web-safe fallback behind the theme font, and logos as inline attachments rather than a link to the app. OK? *Recommend yes.*
7. **Which messages in DD4:** quote, invoice, credit note, call sheet, reminders 1–3 and crew confirmation mail. Anything to add or drop?
8. **Which further paper after invoices** (DD5), in your order: dunning letter, order confirmation, delivery/packing list, equipment/rental list, overtime sheet, something else? *Recommend dunning letter, then equipment/rental list.*
9. **Envelope presets:** DIN 5008 Form B is built into today's quote (positions read from a drawing, "check on a real print", D229). Which windows do you actually print on: Form A, Form B, or something else? Austrian window envelopes are the case that matters. *Recommend Form B kept as default, others later.*
10. ~~Phone editing~~ — answered: the designer is exempt (§8).
11. **Old documents:** changing a layout affects drafts and **new** finalizes only; a finalized PDF is never re-rendered. OK? *Recommend yes (it is hard rule 3).*
12. **Text messages (SMS/WhatsApp) for crew confirmation:** leave entirely to the crew-confirm thread for now? *Recommend yes.*
