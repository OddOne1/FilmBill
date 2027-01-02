# Build log

One line per Claude Code prompt: number · title · prompt file · commit · status.
The prompt files are the specification; this is the record of what was built
from them. `docs/SCOPE.md` is where the product is decided.

| # | Title | Prompt | Commit | Status |
|---|---|---|---|---|
| — | Scope, durable contract and phase prompts | — | `df4b5f6` | done |
| P0a | New repo from the FreeFrame platform core | [`02-filmbill-P0a-repo-from-freeframe.md`](02-filmbill-P0a-repo-from-freeframe.md) | `3349695` | done — see notes |
| P0a-fix | Post-login 404 and leftover FreeFrame branding | [`05-filmbill-P0a-fix-login-redirect-and-branding.md`](05-filmbill-P0a-fix-login-redirect-and-branding.md) | `90173fe` | done — see notes |
| P0b-0 | Port FreeFrame §199–§206: the account-security layer | [`07-P0b-0-port-auth.md`](07-P0b-0-port-auth.md) | `7cf9069` | done — see notes |
| P0b-0b | SMTP security modes (ported with P0b-0, decided separately) | [`07-P0b-0-port-auth.md`](07-P0b-0-port-auth.md) | `7cf9069` | done — see notes |
| P0b-1 | Companies, memberships, `X-Company-Id` scoping, permissions, per-role 2FA | [`09-P0b-1-companies.md`](09-P0b-1-companies.md) | `eba7b5f` | done — see notes |
| P0b-2 | Money, generated API types, company settings screens | [`12-P0b-2-money-codegen-settings.md`](12-P0b-2-money-codegen-settings.md) | `d767fbf` | done — see notes |
| CI-fix | The CI web flake: a readiness gate that waited for static chrome | [`14-ci-web-flake.md`](14-ci-web-flake.md) | `e68d879` | done — see notes |
| dev-mail | Dev mail was never delivered: SMTP mode `none` for Mailpit | [`16-dev-mail-smtp-none.md`](16-dev-mail-smtp-none.md) | `fe6730e` | done — see notes |
| server-test | A LAN-only test instance on the TrueNAS server | [`17-server-test-instance.md`](17-server-test-instance.md) | `eb9f4dd` | done — see notes |
| minio-fork | Replace the withdrawn MinIO images; weekly image-reference guard | [`18-minio-fork-and-image-guard.md`](18-minio-fork-and-image-guard.md) | `45dacb5` | done — see notes |
| P0b-3 | Healthcheck, IBAN uniqueness, CI real-DB guard, number series, audit events, backup modes, rule consolidation | [`19-filmbill-P0b-3.md`](19-filmbill-P0b-3.md) | `b8e10b3`…`0c186df` | done — see notes |
| restore-sudo | The printed restore command could not read its own dump | [`20-backup-restore-needs-sudo-gunzip.md`](20-backup-restore-needs-sudo-gunzip.md) | `af9bbc7` | done — see notes |
| P1a | Tax: data model, region packs, the proposal engine, API, screens | [`21-filmbill-P1a-tax.md`](21-filmbill-P1a-tax.md) | `57d9b5a`…`154160c` | done — see notes |
| P1a-2 | A company adds its own rates and no-tax cases | [`22-filmbill-P1a-2-user-rates.md`](22-filmbill-P1a-2-user-rates.md) | `f84ca55`…`6c7a37f` | done — see notes |
| P1b | Change country, then parties (customers, suppliers, contacts) | [`23-filmbill-P1b-parties.md`](23-filmbill-P1b-parties.md) | `f0f9a1c`…`dfe7399` | done — see notes |
| P1b-2 | Tax IDs as their own thing, pluggable verification, scheduled re-checks | [`24-filmbill-P1b-2-tax-ids.md`](24-filmbill-P1b-2-tax-ids.md) | `ed4cfde`…`2dc1a3d` | done — see notes |
| A1 | Lean catalog and the pure calculation engine | [`25-filmbill-A1-catalog-calc-engine.md`](25-filmbill-A1-catalog-calc-engine.md) | `032d77a`…`3c784fd` | done — see notes |
| A2 | Projects, production days and the Budget sheet | [`26-filmbill-A2-projects-days-budget.md`](26-filmbill-A2-projects-days-budget.md) | `d676093`…`22dbc88` | done — see notes |
| B1 | Cost planning: committed, actual and cost-to-complete | [`27-filmbill-B1-cost-tracking.md`](27-filmbill-B1-cost-tracking.md) | `ff47f99`…closing commit | done — see notes |
| B1.1 | Plain labels, mark finished, closing a budget, extras | [`28-filmbill-B1.1-finish-close-extras.md`](28-filmbill-B1.1-finish-close-extras.md) | `598a1bc`…closing commit | done — see notes |
| B1.2 | Adjustments by kind and section, production fee preset, country dropdown, clearer messages | [`29-filmbill-B1.2-adjustments-fee-country-messages.md`](29-filmbill-B1.2-adjustments-fee-country-messages.md) | `30ac390`…closing commit | done — see notes |
| B2a | The project calendar: strips instead of a day table | [`30-filmbill-B2a-project-calendar.md`](30-filmbill-B2a-project-calendar.md) | `ecc1491`…closing commit | done — see notes |
| B2b | Crew and gear records: crew as flagged parties, devices with serial numbers | [`31-filmbill-B2b-crew-and-gear-records.md`](31-filmbill-B2b-crew-and-gear-records.md) | `b9110e3`…closing commit | done — see notes |
| P1b-4 | Contacts rework: person names, sole proprietors, direct tax-ID entry, Contacts layout, people inside organisations | [`32-filmbill-P1b4-contacts-rework.md`](32-filmbill-P1b4-contacts-rework.md) | `ce142a0`…closing commit | done — see notes |
| UI-1 | Sidebar expanded, notifications popup, no Crew menu item, calendar always six weeks | [`33-filmbill-UI1-nav-notifications-calendar-weeks.md`](33-filmbill-UI1-nav-notifications-calendar-weeks.md) | `031da04`…closing commit | done — see notes |
| B2b-2 | Gear completion: rental prices on the device, add-units popup, dependencies, alternatives, size, weight and a picture | [`34-filmbill-B2b2-gear-completion.md`](34-filmbill-B2b2-gear-completion.md) | `0fc9ab9`…closing commit | done — see notes |
| R1 + B2c-1 | Crew roles and rates; crew assignments on the calendar (scheduled, then booked) | [`35-filmbill-R1-B2c1-crew-roles-rates-assignments.md`](35-filmbill-R1-B2c1-crew-roles-rates-assignments.md) | `4ccab1e`…closing commit | done — see notes |
| B2c-2 | Gear bookings on strips: availability, overbooking with alternatives, dependencies | [`36-filmbill-B2c2-gear-bookings.md`](36-filmbill-B2c2-gear-bookings.md) | `4015a84`…closing commit | done — see notes |
| R2 | Team members (people with a login) can also be crew | [`37-filmbill-R2-team-members-as-crew.md`](37-filmbill-R2-team-members-as-crew.md) | `a4707d1`…closing commit | done — see notes |
| L1 | Locations, hotels and hospitals as records, used on strips, days and crew | [`38-filmbill-L1-locations-and-hotels.md`](38-filmbill-L1-locations-and-hotels.md) | `5aa1e88`…closing commit | done — see notes |
| L1b | Locations inside the project, map links, hotel stays with confirmations, hospitals via OpenStreetMap | [`39-filmbill-L1b-project-locations-hotel-stays-hospitals.md`](39-filmbill-L1b-project-locations-hotel-stays-hospitals.md) | `19c921d`…closing commit | done — see notes |
| D1 | The document design engine, sheet mode: theme, blocks, containers, preview, PDF | [`39-filmbill-D1-document-design-engine.md`](39-filmbill-D1-document-design-engine.md) | `beebdd6`…closing commit | done — see notes |
| CAT-1 | Catalog and Gear become one: one equipment item with ownership, tabs per kind, Settings, planners, People on a role | [`40-filmbill-CAT1-catalog-and-gear-become-one.md`](40-filmbill-CAT1-catalog-and-gear-become-one.md) | `9b46c16`…closing commit | done — see notes |
| C1 | The call sheet: bound blocks, an editable sheet, released revisions with a PDF | [`41-filmbill-C1-call-sheet.md`](41-filmbill-C1-call-sheet.md) | `4cc4cc0`…closing commit | done — see notes |
| DD1 | Letter mode in the engine: quotes, invoices and credit notes from a layout, default layout identical to the old template, assignments, layout snapshot per version | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file; started from the design doc, Mathias 2026-12-20) | _this PR_ | done — see SCOPE D300 |
| DD2 | Letter layouts through the API: create, preview, assign per document type and language (screens not yet built) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 127 (f08587b) | backend done — see SCOPE D307 |
| DD2b | A favourite theme per document type (migration 0073) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 128 (f2fc626) | backend done — see SCOPE D308 |
| DD2c | Free placement of letter blocks on a 12-column grid, in the engine and API | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 129 (7962577) | done — see SCOPE D309 |
| DD2d | Settings → Design: Documents tab (drag and resize), favourite theme picker in Themes | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 130 (a8099c4) | done — see SCOPE D310 |
| DD2e | Title size and position, totals set apart, preset texts and footer shown in the designer preview | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 131 (a7785e1) | done — see SCOPE D311 |
| DD2f | Preset note under the legal notes and an own text block, editable per document (migration 0074) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 132 (366bea0) | done — see SCOPE D312 |
| DD2g | Item columns: hide and reorder per layout, legally needed ones stay on invoices | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 133 (32c9f4a) | done — see SCOPE D313 |
| DD2h | Logo box of fixed size: scale, stretch, crop, own picture per layout | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 136 (de2fad5) | done — see SCOPE D315 |
| DD2i | Totals set apart on the standard page too | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 136 (de2fad5) | done — see SCOPE D316 |
| DD2j | Saved texts per box and language with a main one, picked on the document (migration 0076) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 138 (d316ef0) | done — see SCOPE D319 |
| DD2k | Placeholders in document texts, form of address on Contacts, greeting by name (migration 0077) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 140 (a0a2946) | done — see SCOPE D320 |
| DD2l | A main language per project, which new documents and messages start in (migration 0078) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 141 (e1ad8d6) | done — see SCOPE D321 |
| DD2m | Letter or compact head, chosen per document and previewed in the designer (migration 0079) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 142 (8879839) | done — see SCOPE D322 |
| DD4a | Email designer for quote, invoice and credit note emails: stacked blocks, logo and theme, pictures inside the message, phone preview (migration 0080) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 144 (8160c98) | done — see SCOPE D324 |
| DD4b | Payment reminder emails can have their own email layout, with the open amount in the summary (migration 0081) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 145 (89c20e9) | done — see SCOPE D325 |
| DD4c | Call sheet and crew emails can have an email layout: job facts in the summary, a button to the person's own page (migration 0082) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 146 (c7f2981) | done — see SCOPE D326 |
| DD4d | Login and account mails take the Branding accent colour | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 147 (8229ef1) | done — see SCOPE D327 |
| DD5a | Purchase orders have a PDF, designed in the document designer and stored at issue (migration 0083) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 148 (0e8ce5c) | done — see SCOPE D328 |
| DD5b | An issued purchase order can be emailed to the supplier, with its own email layout and wording (migration 0084) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 149 (7d74d73) | done — see SCOPE D329 |
| DD5c | A purchase order can have its own intro and closing text (migration 0085) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 150 (bef9644) | done — see SCOPE D330 |
| DD6a | The project's gear prints as an equipment list and a numbered delivery note (migration 0086) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 151 (3444299) | done — see SCOPE D331 |
| DD6b | An accepted quote gives a numbered order confirmation (migration 0087) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 152 (9891788) | done — see SCOPE D332 |
| DD6c | A payment reminder can carry a reminder letter (migration 0088) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 152 (9891788) | done — see SCOPE D333 |
| DD6d | An approved overtime sheet prints as a PDF and can go with the invoice (migration 0089) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 152 (9891788) | done — see SCOPE D334 |
| DD6e | A plain letter to a contact, on the company's letterhead (migration 0090) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 152 (9891788) | done — see SCOPE D335 |
| DD7 | Email an order confirmation, delivery note, equipment list or letter (migration 0091) | [`docs/design/document-designer.md`](../design/document-designer.md) (no prompt file) | PR 154 (0539ce4) | done — see SCOPE D336 |
| UI2 | Item page layout, item names in English and German, a picture on every item, one booking row for crew and gear | [`42-filmbill-UI2-item-page-names-pictures-booking-rows.md`](42-filmbill-UI2-item-page-names-pictures-booking-rows.md) | `019d8c8`…closing commit | done — see notes |
| UI3 | Simple cost entry on the budget, budgets archived, hover information, country dialog, the Calendar tab, calmer planners, My schedule by day type | [`43-filmbill-UI3-budget-entries-calendar-polish-planners.md`](43-filmbill-UI3-budget-entries-calendar-polish-planners.md) | `a460e58`…closing commit | done — see notes |
| M1 | Mail you can see: a mail log, the settings in effect with Use server defaults, mail status, one reset answer for every address | [`55-filmbill-M1-mail-visibility.md`](55-filmbill-M1-mail-visibility.md) | `3cc3b82`…closing commit | done — see notes |
| 44 / E-fixes | Hospital search causes and servers, map-link address and merge dialog, restaurant bookings, hotel stays on the crew row, call/wrap sources, My schedule links | [`44-filmbill-E-fixes-hospitals-map-import-hotel-stays-times.md`](44-filmbill-E-fixes-hospitals-map-import-hotel-stays-times.md) | `26d414c`…closing commit | done — see notes |
| Q1 | The quote from a budget: draft editing, gap-free numbering at finalize, a stored DE/EN PDF in the envelope window, accept/decline/withdraw, versions with the same number | [`53-filmbill-Q1-quote-from-budget.md`](53-filmbill-Q1-quote-from-budget.md) | `955cf1e`…closing commit | done — see notes |
| Q2 | The quote editor you can work in: the totals diagnosed (the budget's own factor, nothing in the budget changed), delete, one order with moves and drag, add from the catalog, quotes without a budget, a budget from a quote, iPad layout, payment terms as a choice | [`56-filmbill-Q2-quote-editing-free-quotes-catalog-picking.md`](56-filmbill-Q2-quote-editing-free-quotes-catalog-picking.md) | `93e14dc`…closing commit | done — see notes |
| Q3 | Email a finalized quote: one message with the stored PDF attached, a composer with the company's wording, "Finalize & …" (only finalize / download / write the email), the mail log, the quote's Emails list, a failure that is never silent | [`54-filmbill-Q3-email-a-quote.md`](54-filmbill-Q3-email-a-quote.md) | `closing commit` | done — see notes |
| I1 | Invoices and credit notes, first slice: an invoice from a quote or from nothing, numbered AR-… at finalize with a stored PDF, payments by hand with a derived status, a credit note (KR-…) that mirrors the invoice to the cent; the quote editor serves all three | [`57-filmbill-I1-invoices-and-credit-notes.md`](57-filmbill-I1-invoices-and-credit-notes.md) | `04435b0`…closing commit | done — see [report](../reports/I1-report.md) |
| I2 | Email an invoice and a credit note with the quote's composer and worker; the company's wording per document type in Settings; addresses as bubbles with a cross | [`58-filmbill-I2-email-invoices.md`](58-filmbill-I2-email-invoices.md) | `closing commit` | done — see [report](../reports/I2-report.md) |
| P3 | Billing plans: bill a quote in parts — advance and partial invoices by percentage, a final invoice that bills the rest and deducts the earlier ones, per tax category, to the cent; chain lock; discard a draft | [`59-filmbill-P3-billing-plans.md`](59-filmbill-P3-billing-plans.md) | `c92280b` | done — see [report](../reports/P3-report.md) |
| P3b | Billing plans, second slice: a fixed net amount instead of a percentage, Section B (changes and additions) on the final invoice, the first invoice's fixed block editable while it is a draft | [`60-filmbill-P3b-billing-plans-amounts-additions.md`](60-filmbill-P3b-billing-plans-amounts-additions.md) | `closing commit` | done — see [report](../reports/P3b-report.md) |
| LANG1 | Display language: switch the whole app between English and German per user (self-built i18n, cookie + profile, shell translated, Appearance setting); screens follow in later slices | [`61-filmbill-LANG1-display-language.md`](61-filmbill-LANG1-display-language.md) | _this PR_ | slice 1 done — shell only, see notes |
| P5-e | E-invoice and PDF/A-3: Factur-X (EN 16931) inside invoices and credit notes, XRechnung file for Leitweg-ID customers, validated with Mustang and veraPDF | [`66-filmbill-P5-einvoice-pdfa.md`](66-filmbill-P5-einvoice-pdfa.md) | this PR | done — [report](../reports/P5-report.md) |
| DEL1 | Delete what was never issued: draft quotes, invoices and credit notes, unreleased call sheets, projects with nothing finalized (Archive instead otherwise) | [`62-filmbill-DEL1-delete-drafts-and-projects.md`](62-filmbill-DEL1-delete-drafts-and-projects.md) | _this PR_ | done — D285, migration 0054 |
| DASH1 | Dashboard foundation: a widget layout per person and company, edit mode, widgets Shortcuts, Notifications, My schedule | [`62-filmbill-DASH1-dashboard-foundation.md`](62-filmbill-DASH1-dashboard-foundation.md) | _this PR_ | slice 1 done — see notes |
| MS1 | Multi-stop projects, slice 1: stops, moves with preview and confirm | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | 0f99e4d | merged (PR 50, migration 0056, D286) |
| MS2-3 | Multi-stop projects, slices 2 and 3: stops panel, stop picker, Move window, per-stop filtering of budgets, quotes, invoices, strips and call sheets, figures per stop and for the project | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | 21d0d75 | merged (PR 62) |
| MS4 | Multi-stop projects, slices 4 and 5 and Duplicate stop: a billing-plan milestone names its stop, the stop name in default titles, subjects and call sheet titles, Duplicate stop | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | 8454c95, 6ad96c7 | merged (PRs 64, 68; migration 0058) |
| MS5 | Multi-stop projects: calendar strip panel — Move/Duplicate by date removed (drag covers it), Remove strip last, Move… to a stop as a button | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | 2ab1217 | merged (PR 69) |
| MS6 | Multi-stop projects: choose the stop when creating a quote from the project's Quotes tab | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | abd3000 | merged (PR 75) |
| MS7 | Multi-stop projects: split the rest of an overall quote's billing plan by stop, in proportion (groups named like the stops, else the stops' own quotes) | [`63-filmbill-MS-stops.md`](63-filmbill-MS-stops.md) | pending | in review |
| DASH2 | Dashboard To-dos: a derived "needs attention" list (overdue and due invoices, expiring and unanswered quotes, stale drafts, unconfirmed crew), hide for a week, one project or the whole company | [`67-filmbill-DASH2-dashboard-todos.md`](67-filmbill-DASH2-dashboard-todos.md) | _this PR_ | done |
| DASH3 | Dashboard Calendar: a month with project days (planners) or own booked days (everybody else) and the due dates of open invoices and quotes, one project or the whole company | [`68-filmbill-DASH3-dashboard-calendar.md`](68-filmbill-DASH3-dashboard-calendar.md) | _this PR_ | done |
| DASH4 | Dashboard Budget overview: spent against the estimate per currency, over-budget budgets first, one project or the whole company; the budgets' own cost view, nothing recomputed | [`69-filmbill-DASH4-dashboard-budget-overview.md`](69-filmbill-DASH4-dashboard-budget-overview.md) | _this PR_ | done |
| DASH5 | Dashboard fixes after the first test: sizes work, whole-header drag, project in title, schedule bubbles, no Shortcuts widget, full width | [`70-filmbill-DASH5-dashboard-fixes.md`](70-filmbill-DASH5-dashboard-fixes.md) | _this PR_ | done |
| DEL2 | Delete withdrawn quotes and never-sent invoices (owner/admin, audited), numbering reset for quotes and invoices, draft-invoice delete goes to the invoices, Repeat date hint | [`71-filmbill-DEL2-delete-numbered-and-reset.md`](71-filmbill-DEL2-delete-numbered-and-reset.md) | _this PR_ | done |
| TT1 | Time tracker: hours per person and day from start and end, project working-hours settings (all-in, 8, 10, 12 or other), overtime offered as a draft quote on the stop | [`72-filmbill-TT1-time-tracker.md`](72-filmbill-TT1-time-tracker.md) | _this PR_ | pending
| CAL1 | Calendar sync, first step: what goes into my calendar (global choice and per-project override) and a secret ICS feed | [`73-filmbill-CAL1-calendar-feeds.md`](73-filmbill-CAL1-calendar-feeds.md) | _this PR_ | pending
| CAL2 | Calendar sync: real-time push into a connected calendar, Google first (OAuth), one engine for any CalDAV calendar | [`74-filmbill-CAL2-calendar-push.md`](74-filmbill-CAL2-calendar-push.md) | _this PR_ | pending
| CT1 | Contacts: roles & rates fix (limit 500 → 422), no Crew roles field, Save under Roles & rates, Date added column, per-user column order | [`75-filmbill-CT1-contacts-roles-and-columns.md`](75-filmbill-CT1-contacts-roles-and-columns.md) | _this PR_ | pending
| FIN1 | Finance overview: revenue (paid invoices), cost and margin per category, item, person, customer and project; quotes only on request | [`76-filmbill-FIN1-finance-overview.md`](76-filmbill-FIN1-finance-overview.md) | `466fc3b` | done — see SCOPE D338 |
| TT2 | Overtime sheet: per-day overtime by the law of the company's country (AT/DE rule files), approved before it is added to a draft invoice; per project time tracking switch; replaces TT1's draft-quote overtime | [`79-filmbill-TT2-overtime-sheet.md`](79-filmbill-TT2-overtime-sheet.md) | _this PR_ | pending |
| PO1 | Purchase orders, first slice: draft/issued/cancelled orders with a gap-free number, commitments on issue, Orders tab on the budget, glossary word "Pre-allocated" | [`83-filmbill-PO1-purchase-orders.md`](83-filmbill-PO1-purchase-orders.md) | _this PR_ | pending |
| PO1b | Purchase orders show net, VAT and gross (tax code per line, engine VAT, frozen on issue); the budget stays net | [`84-filmbill-PO1b-order-vat.md`](84-filmbill-PO1b-order-vat.md) | _this PR_ | pending |
| BVA1 | Budget vs actual per project and stop: sold (quote, or a locked budget), billed, cost, margin and status on every stop and on a money card at the top of the Overview; table on desktop, cards on a phone | [`81-filmbill-BVA1-budget-vs-actual.md`](81-filmbill-BVA1-budget-vs-actual.md) | _this PR_ | pending |
| NUM1 | Project in numbers: a card on the Overview with shoot days, travel days, stops, people, gear, places, hotel nights, call sheets and the viewer's own days (counts only, each part by the viewer's rights) | [`85-filmbill-NUM1-project-in-numbers.md`](85-filmbill-NUM1-project-in-numbers.md) | _this PR_ | pending |
| LOOK-B | Look B ("Soft and friendly") as editable theme tokens: Night and Sand and navy as defaults under the colour selector, soft radius scale, pill buttons, self-hosted Figtree (web only) | [`86-filmbill-LOOK-B-theme.md`](86-filmbill-LOOK-B-theme.md) | _this PR_ | pending |
| FIN3 | Quotes and invoices move into Finance: one menu entry, tabs Overview, Quotes, Invoices (web only) | [`87-filmbill-FIN3-finance-grouping.md`](87-filmbill-FIN3-finance-grouping.md) | | open |
| FIN3a | Bug fix: the side menu highlights the current page again (web only) | (no prompt file) | | open |
| FIN3b | Bug fix: tints and coloured borders show on warning and error boxes, tags and dividers (web only) | (no prompt file) | | open |
| V1 | Document vault: folders, upload, versions, access, trash, search; Documents page and project Files sub tab (migration 0092) | [`88-filmbill-V1-document-vault.md`](88-filmbill-V1-document-vault.md) | `6375df9` | done — see SCOPE D337 |
| V2 | Document vault: kinds as data (Settings → Documents), hourly in-app expiry reminders, no-longer-needed, the shoot check; fixes the file sheet editing the oldest version (migration 0093) | [`89-filmbill-V2-vault-kinds-and-expiry.md`](89-filmbill-V2-vault-kinds-and-expiry.md) | `466fc3b` | done — see SCOPE D338 |
| RC1 | Receipts inbox: phone capture, Finance → Receipts, book as a cost entry (net typed by a person) or mark done; who paid; crew see only their own (migration 0094) | [`90-filmbill-RC1-receipts.md`](90-filmbill-RC1-receipts.md) | _this PR_ | pending |
| COMP1 | Company-wide calendars on the dashboard: Company, Projects & info, People, Equipment, Mine | [`77-filmbill-COMP1-company-calendars.md`](77-filmbill-COMP1-company-calendars.md) | _this PR_ | pending |
| COMP2 | The dashboard calendars in a person's own calendar app: crew and equipment as sync categories, one address per calendar | [`78-filmbill-COMP2-calendar-addresses.md`](78-filmbill-COMP2-calendar-addresses.md) | _this PR_ | pending |
| CL1 | Crew confirm links, slices 1–4: a no-login page where crew say yes or no to a job (a yes books nobody since D317) (API migration 0067, public page, producer chips and Copy link, approved call sheets migration 0068); "you're booked" / "not this time" emails (migration 0075, D318); automatic reminders open | [`80-filmbill-CL1-crew-confirm-links.md`](80-filmbill-CL1-crew-confirm-links.md) | _this PR_ | pending |
| PH1 | Phone usability: audit of every screen, rules P1–P12, slices PH1–PH10; PH1 = the phone shell (sidebar becomes a drawer, 16 px form fields) | [`../design/phone-usability.md`](../design/phone-usability.md) | _this PR_ | pending |
| P0b | Foundations: companies, roles, number series, audit, money, codegen | [`03-filmbill-P0b-foundations.md`](03-filmbill-P0b-foundations.md) | — | superseded — split into P0b-0, P0b-1, P0b-2 |
| N1 | Notes and @mentions on a project, a stop or a day | [`82-filmbill-N1-notes-and-mentions.md`](82-filmbill-N1-notes-and-mentions.md) | `6a51e95` | done — see notes |
| N2 | Tasks of a project (Overview card, My tasks widget, starter tasks) and the daily reminder | [`84-filmbill-N2-tasks-and-daily-reminder.md`](84-filmbill-N2-tasks-and-daily-reminder.md) | `pending` | done — see notes |

---

## server-test — a LAN-only test instance on the TrueNAS server

New files only: `docker-compose.server-test.yml`, `.env.server-test.example`,
`scripts/gen-server-test-env.sh`, `scripts/server-test-preflight.sh`,
`scripts/server-test-backup.sh`, `docs/deploy/server-test.md`, and two test
modules. The dev and prod compose files are untouched.

**Isolation (rule 18).** Fixed `name: filmbill-v2`; every built image tagged
`filmbill-v2-<service>:test`, a name no registry serves; the Watchtower-disable
label on every service; its own network; no `external:` network or volume, no
Traefik or Cloudflare labels. Every published port binds to `${LAN_IP}` and
never `0.0.0.0`. Only `web`, `api`, `minio` and `mailpit` publish at all —
Postgres, Redis, Gotenberg and the workers stay internal.

**Why four ports and not the three the prompt listed.** `NEXT_PUBLIC_API_URL`
is baked into the web bundle at build time and production gets `/api` from
Traefik, which this stack does not have. Publishing the API (`API_PORT`, 8100)
and building the bundle against `http://${LAN_IP}:${API_PORT}` is what dev
already does and needs no reverse proxy; auth is a bearer token and no cookie
is marked `Secure`, so the cross-origin pair costs nothing. Recorded because
the prompt named three ports and this is a deliberate departure.

**Three bugs the smoke run found, all in this new file, all already solved in
`docker-compose.prod.yml` — found only because the smoke test ran the PROD
images rather than dev's:**
  1. `beat` crash-looped on `[Errno 13] Permission denied:
     'celerybeat-schedule'`. The prod image runs as `appuser` and cannot write
     `/workspace`; dev gets away with it as root over a bind mount. Needs
     `-s /tmp/celerybeat-schedule`, which prod has always carried.
  2. `worker` and `email_worker` sat `(unhealthy)` forever. The prod image's
     own `HEALTHCHECK` is the API's `curl .../health`; a Celery process serves
     no HTTP. Prod overrides it per service with `celery inspect ping`, and
     `beat` with a broker-connection probe. So does this file now.
  3. The pre-flight reported every port "free" and PASSED on a host with
     neither `ss` nor `netstat` — the worst available answer for the one step
     whose job is not colliding with FreeFrame. It now refuses and says which
     tool to install.

**Step 0 findings on plain `http://<LAN IP>`.** Cookies carry `SameSite=Lax`
and no `Secure`, so sessions work; no HSTS, no forced https, no service
worker, no WebAuthn, no `crypto.subtle`/`randomUUID`. One real break, fixed:
`handleCopyInviteLink` called `navigator.clipboard.writeText` unguarded, and
`navigator.clipboard` is `undefined` outside a secure context — the button
threw before setting its own "Copied" state, so it did nothing and said
nothing (rule 17c). It now shows the link to copy by hand.

**Reported, not fixed.** `apps/api/Dockerfile.prod`'s `HEALTHCHECK` probes
`http://localhost:8000/health` — the same `localhost`/IPv6 trap that left the
dev web service at FailingStreak 213. Every compose file overrides it, so
nothing is broken today, but an image whose own healthcheck is wrong is a trap
for the next service that forgets to override. And
`test_declared_dependencies.py`'s stdlib list is missing `stat`, so importing
it fails that test; worked around here by not importing it.

**2026-12-08 — the Cloudflare Tunnel.** Mathias points a tunnel
(`https://filmbill.yon.studio`) at port 3100. The bundle had
`NEXT_PUBLIC_API_URL=http://192.168.1.100:8100` compiled in, so on the tunnel
Safari blocked every API call (mixed content + CORS) and sign-in showed
"Failed to send code" — no mail was ever requested. Port 3100 is now a Caddy
`proxy` (`deploy/server-test/Caddyfile`) that routes `/api/*` to the API with
the prefix stripped, like production's Traefik, and the bundle is built with
`/api`. Caddy sets `X-Real-IP` from `Cf-Connecting-Ip`/`X-Forwarded-For` so
rate limits stay per person. Optional `PUBLIC_URL` sets the address in emailed
links. Not run here (no Docker daemon): the proxy itself is checked only on
the server.

**2026-12-10 — tunnel follow-up.** Checked live through
`https://filmbill.yon.studio`: `/api/health` answers 200 and no built script
mentions a LAN address, so the 2026-12-08 proxy fix is deployed and sign-in
reaches the API. The one place still handing a browser a LAN address was the
presigned MinIO link for booking confirmations and released call sheet PDFs
(`download_attachment`, `revision_pdf`); both now return a
`/files/object/...` link on the API (10 minutes), which the web resolves against
`NEXT_PUBLIC_API_URL`. API tests follow the link and compare the bytes.
Not checked: the download in Safari through the tunnel.

## P0a — notes

**Source.** FreeFrame commit `929f5f5306b54958c9c4f11bd1a283c8255eff76` ("2FA
part 2 of 2: settings UI, and two backend gaps found tracing it", 2026-09-19) —
the last commit of the 2FA work before the desktop app, which is out of scope.
Files only, no git history, exported with `git archive` so only tracked files
could come across. Recorded in `NOTICE` with the list of what was copied.

**What P0a delivers.** Accounts (password + magic code), TOTP/email two-factor
with backup codes, invites, first-run setup, users and admin, notifications,
email through Mailpit in dev, site settings and branding, a Design placeholder,
the object proxy, and `GET /health/pdf` rendering through Gotenberg. One
Alembic baseline, five tables. No business features.

**Decisions that differ from the prompt, and why.**

- **The tag allowlist is `auth, admin, setup, users, notifications, events,
  email-settings, site-settings, files, health`.** The prompt anticipated
  `branding` and `me`; neither survived, and `files` is new. FreeFrame's
  `branding` router was project branding and watermarking — both media; the
  Branding *page* is powered by `/site-settings`, which is kept. Its `me`
  router served only `/me/assets` and `/me/folders`; `/me/notifications` lives
  on under the `notifications` tag. `files` is the object proxy that replaces
  `hls_proxy`, minus everything HLS, because avatars and brand images still
  have to reach a browser without making the bucket browser-facing.
- **Notification categories are empty on purpose.** FreeFrame's six were about
  comments, uploads and asset status. Inventing billing-flavoured names for
  switches that gate nothing would recreate the bug that module exists to
  prevent. The email-frequency control stays live; categories arrive with the
  events they describe.
- **`pnpm` workspace at the repo root**, replacing FreeFrame's npm-workspaces
  field plus a per-app pnpm lockfile. `packages/design-tokens` is inlined into
  `app/globals.css`; it existed to share tokens with the desktop app.

**Fixes made to kept modules** (each has a test):

- SMTP could not reach a plaintext server at all — `smtp_use_tls=False` opened
  an implicit-TLS connection. Three transports now: STARTTLS, implicit TLS on
  port 465, plain otherwise. Found by pointing dev mail at Mailpit.
- An emailed second factor was mailed to the same inbox that had just supplied
  a magic code as the *first* factor. The pending token now records which
  primary credential produced it, and the emailed factor is refused — for the
  automatic send, the explicit fallback, and mid-login enrolment — when that
  was a magic code.
- `GET /auth/invite/{token}` never set `org_name`, so the invite-accept screen
  rendered its headline as an empty line.
- The dev web container had no `API_INTERNAL_URL`, so every server-side
  settings fetch silently fell back to an address that is nothing inside that
  container: the login page rendered the bundled logo and learned `require_2fa`
  only after first paint.
- The baseline migration declared eight columns nullable that the models make
  NOT NULL. Caught by `alembic check`, which now runs in CI.
- `PATCH /admin/users/{id}/disable-2fa` had no button on either side of the
  port, so the documented recovery for a user who lost every factor was a curl
  command. Added to the admin user table, confirmed before it fires.
- The route middleware's setup check answered `next()` and returned, so the
  token check below it never ran on any request without the `fb_setup_done`
  cookie — every first request after a deploy. Nothing leaked (the API still
  refused), but the gate did not gate.
- `app/page.tsx` redirected `/` to `/projects`, a route that no longer exists,
  and shadowed the real dashboard at `/`. Removed; `(dashboard)/page.tsx` owns
  `/` now.
- The `ff_*` → `fb_*` rename (cookies, localStorage) had been missed in the
  first pass: `middleware.ts`, `lib/auth.ts`, the theme store and the
  collapse-state keys still used FreeFrame's names.

**Acceptance.** A–D ran green. E ran green against the live stack over HTTP;
the two browser-rendered halves of E were not observed in a browser, because
the Chrome extension was not connected — see the P0a report.

---

## P0a-fix — notes

**The 404.** The dashboard home is `app/(dashboard)/page.tsx`, i.e. `/`, but
five call sites still sent people to FreeFrame's `/projects`: three in
`components/auth/login-form.tsx` (finished password login, first-password set,
post-2FA-enrolment), `app/(auth)/login/page.tsx`'s `from` fallback, and
`hooks/use-auth.ts`. All now `/`; the `from` parameter still wins when it is
set. Every other post-auth redirect was walked and already pointed at a live
route: setup completion → `/login`, invite acceptance → `/`, middleware's
gate → `/login` and `/setup`, `/settings` → `/settings/profile`.

**The test** is `apps/web/__tests__/post-auth-redirects.test.tsx`. It drives
each flow through the UI and asserts against what actually reached
`router.replace` / `router.push` / `NextResponse.redirect` — not against the
source text (CLAUDE.md rule 11). The allowed set is read off the App Router
tree at run time, handling route groups and `[token]`, so a deleted page fails
the test rather than the user. Two mutations were run, each producing a real
FAIL line: pointing `login-form.tsx:126` back at `/projects`, and deleting
`app/(dashboard)/settings/branding/page.tsx`.

**Branding.** Auth tagline → "Invoicing and production resources"; root
`description` → "Self-hosted invoicing, accounting and production resources".
The five `public/logo*` files are re-rendered from DM Sans SemiBold, the app's
own font, with transparent backgrounds at the pixel dimensions the FreeFrame
files had.

**Two judgement calls on the artwork, both departures from the prompt:**

- **The three square files carry an `FB` monogram, not the wordmark.**
  `logo-icon.png`, `logo-icon-dark.png` and `logo.png` are 1311×1311 and are
  displayed at 28px (sidebar) and 32px (favicon). "FilmBill" is a 4.3:1
  wordmark; centred in a square at 28px its letters are ~6px tall, which is a
  smudge rather than a mark. Same typeface, same weight. The wide file
  (`logo-full.png`, the auth screen) and `logo.svg` carry the full wordmark as
  specified.
- **`logo-full.png` is drawn in the accent blue `#5b8def`.** The prompt's
  fallback for a raster `<img>` is "the dark-on-light and light-on-dark pair
  the existing names imply" — but `logo-full.png` has no paired name, and the
  auth screen it sits on is `#ffffff` in light theme and `#0d0d10` in dark.
  The accent clears 3:1 against both at that size, and it needs no change to
  `app/(auth)/layout.tsx`'s `<Image>`, keeping "the file names so nothing else
  needs touching" true. `logo-icon.png` is the accent for the same reason and
  one more: `app/layout.tsx` uses it as the DEFAULT FAVICON when no custom one
  is set, so it has to read on a light browser tab strip as well as in the
  dark-theme sidebar. Rendered in the light ink its role in the sidebar would
  suggest, it was invisible in a light tab bar. `logo-icon-dark.png` keeps the
  dark ink `[data-theme="light"]` wants; the components' light/dark switching
  is untouched.

**A FreeFrame sweep outside comments and test docstrings** found no remaining
user-visible string, alt text, page title, email template or manifest entry.
What is left is provenance, and deliberate: `NOTICE`, `LICENSES/`, `README`,
`CLAUDE.md`, `docs/`, and code comments recording where a module came from.

**CI's web `Test` step was intermittently red, and was before this change** —
it failed on `cc6f2b7` and `1a333f3` too, with every other job green in those
runs. The cause is `branding-draft.test.tsx`, not anything in this prompt, and
it is fixed here because a red `main` cannot tell Mathias whether the next
change broke something.

Its `renderPage()` helper awaited the "Workspace name" HEADING. That heading is
static chrome: it is on screen before the settings fetch resolves, and the page
has no loading state — `useSiteSettings` simply returns `orgName: 'FilmBill'`
until data arrives. So every test that set `org_name: 'Acme'` and then reached
for a control that only exists once the fetched name differs from the default
was racing the fetch with a SYNCHRONOUS `getByRole`, and lost whenever React's
commit came late. It surfaced as `Unable to find ... /reset name and colors/i`,
which points nowhere near the cause — the same shape of misdirection the
helper's existing comment already warns about for the SWR cache.

Reproduced by giving the mocked `get` a 20ms delay: 4 of 14 fail, with CI's
exact message. The helper now waits for the settings themselves — the name
field, plus the dark-logo slot for the tests that change only a logo. With the
fix, the file is green at 20ms, 50ms and 120ms of injected delay.

The one wall-clock wait this prompt added (the setup wizard's 1.8s success
panel) is jumped with fake timers rather than slept through: 2079ms to 128ms.
`lib/__tests__/auth-refresh.test.ts` still spends ~1.2s apiece in five tests
waiting out the retry backoff; that is real but was not the failure, and is
left alone.

**Found while running acceptance, not fixed (out of scope):** the API suite
passes only because the rate limiter fails open when Redis is unreachable.
Run inside `filmbill_api`, where `redis:6379` *is* reachable, 36 tests 429.
`test_setup_superadmin.py` alone makes 7 POSTs to `/setup/create-superadmin`,
which is limited to 3 per 600s, and no fixture clears `rl:*` between tests.
Nothing here caused it — this change touches `apps/web` only — but the suite
is not asserting what it looks like it asserts on those 36.

---

## P0b-0 — notes

**Source.** FreeFrame `30afb86..d5d5b2e` (§199–§206), read at
`~/Claude/Projects/FreeFrame/Freeframe/repo`. `30afb86` is the commit P0a's
`git archive` was taken from, so it is the true merge base.

**Method: three-way merge, not retyping.** For each of the 77 files, base =
FreeFrame@30afb86, theirs = FreeFrame@d5d5b2e, ours = FilmBill. Run through
`git merge-file`, which works on plain files — no remote, no fetch, no
history contact, so CLAUDE.md's "never write to the FreeFrame folder, do not
add it as a remote" holds. 34 files were new, 23 merged clean, 20 conflicted
(46 hunks) and were resolved by hand.

**§ citations are kept, qualified.** 378 references to FreeFrame's
§-numbered history came across. P0a stripped all of them; FilmBill's own 11
`§` references are to `SCOPE.md`. Deleting them outright would have meant
rewording ~160 comments inside security code for no functional gain, so the
mechanical markers (`# §199 — text`) were dropped and every surviving
in-prose citation was qualified to `FreeFrame §NNN`. That is a findable
pointer — `NOTICE` says where FreeFrame is — rather than a dead number.
Reversible with one substitution if you would rather they were gone.

**What was cut on the way in** (prompt §2). Some of these arrived through
*clean* merge regions rather than conflicts, which is the part worth
remembering — a conflict-free merge is not a reviewed one:

- `@freeframe/design-tokens`, re-added to `package.json` because upstream
  moved the line and the merge read that as an addition.
- `GuestUser` / `guest_users`, a share-link model. Caught by `alembic check`
  as a table with no migration, not by reading.
- Transcription and LUT types in `types/index.ts`; `PlatformStorageSection`
  on the admin page; the per-project `role` on invite acceptance; the
  `/share/xyz` case in the ported middleware test, which directly
  contradicted FilmBill's own `middleware.test.ts`.
- `ff_*` → `fb_*` across cookies and localStorage (18 occurrences), and
  `-p freeframe` in a runbook comment.
- `/projects` as the stand-in protected route in two ported tests — the same
  dead route P0a-fix removed from the login flow.

**Migrations are FilmBill's own.** FreeFrame's three arrived with its
revision ids and a `down_revision` of `add_two_factor_method`, a revision
this repo has never had. Renumbered onto the baseline as
`0002_user_token_version`, `0003_email_smtp_security`,
`0004_account_security_gate`. `alembic upgrade head`, `alembic check` and
`alembic downgrade base` all run clean on an empty database.

**Two defects the port itself introduced**, both found by tests rather than
by reading:

- `routers/admin.py` called `datetime.now(timezone.utc)` with no import —
  the merge took the new call and not the new import line. Surfaced as a 500
  from `clear-account-gate`.
- `services/auth_service.py` came out with `decode_2fa_pending_claims`
  defined twice and `decode_2fa_pending_token` gone, because upstream
  reordered the two functions. A duplicate-definition check over the staged
  tree is what found it; nothing else would have, since the second def
  silently wins.

**One defect this prompt's own tooling introduced.** The product rename was
applied to Python *string literals* via `tokenize`, to avoid rewriting the
comments that record provenance. Docstrings are string literals too, so 17
sentences describing FreeFrame became claims about FilmBill
("FilmBill enriched each row with a per-project role summary"). Restored
against HEAD. Only user-facing copy — email subjects, `MAIL_CODE_COPY`, the
authenticator issuer default — keeps the rename.

**Pre-existing, fixed in passing:** `login-form.tsx` carried
`// ─── Two-factor state (FreeFrame-FreeFrame) ───`, a garbled P0a rename.

**Counts.** API 537 passed (331 before, and see §0 below); web 338 passed
(233 before); lint, `tsc --noEmit` and `pnpm build` clean.

### §0 — the API suite was lying, and now is not

Run where `redis:6379` is unreachable both limiters fail open and the suite
reported 327 passed. Run inside `filmbill_api`, **30 of those 327 returned
429** instead of what they asserted. Fixed before any other code, in
`9d4cd5b`: the suite gets Redis database 15, and an autouse fixture clears
the `rl:` and `grl:` counters between tests. The limiter itself is untouched,
so a 429 from here on is real, and `test_rate_limiter_is_live.py` is the
guard against that fixture quietly becoming an off switch.

Honest counts: **30 failed / 297 passed → 537 passed** with Redis reachable,
533 passed / 4 skipped without.

### Mutations, each with a real FAIL line

| Mutation | Caught by |
|---|---|
| Skip the `tv` check | `test_token_version.py` — 5 failures incl. `test_a_protected_route_rejects_it` |
| Compute the gate from a client flag | `test_no_client_supplied_claim_can_turn_the_gate_off[extra0]` |
| Reset mail falls back to the login address | `test_no_backup_address_means_no_reset_mail_at_all`, `test_an_unverified_backup_address_receives_nothing` |
| Enrolment branch renders `magic_code.html` | `test_code_email_copy.py` — 5 failures incl. `test_enrolment_says_the_code_cannot_sign_you_in` |
| Re-auth code into the enrolment pool | `test_the_code_lands_in_the_CHALLENGE_pool` + 2 |
| Digits-only strip on the backup-code field | `backup-code-entry.test.tsx` — 6 failures incl. `does NOT strip letters or the dash — the whole bug` |

The first attempt at the reset-mail mutation (`user.backup_email or
body.email`) was **not** caught, and correctly so: the guard above it returns
early, so the line is unreachable and the edit was a no-op. Recorded because
an uncaught no-op reads exactly like a gap in the tests (CLAUDE.md rule 12).

## P0b-0b — notes

**SMTP security modes: ported.** The prompt asked for a deliberate decision.

FilmBill's P0a already fixed the underlying bug — FreeFrame read
`smtp_use_tls=False` as implicit TLS, so a plaintext relay was unreachable —
but fixed it by *inferring* the mode from the port number
(`implicit_tls = smtp_port == 465`). That heuristic is wrong for implicit TLS
on a non-standard port and wrong for a plaintext server on 465.

Ported because: it replaces a heuristic with an explicit stored setting; it
arrives with its own 323-line test file; FilmBill's email system *is*
FreeFrame's, so leaving it out would strand `email_service.py` in permanent
divergence and make every future port conflict there; and it is a settings
feature on a module P0a already keeps 1:1.

Carries `0003_email_smtp_security`, `services/email_config.py`,
`smtp_security` on `email_settings`, and `test_smtp_security_modes.py`.
`smtp_use_tls` is kept and still read, so nothing already configured changes
behaviour on upgrade.

## P0b-1 — notes

Full report: [`10-P0b-1-outcome.md`](10-P0b-1-outcome.md).

**What landed.** Three tables (`companies`, `company_bank_accounts`,
`company_memberships`) in migration `0005`, six company roles, a
twelve-key permission map, and eight endpoints under one new `companies` tag.
The active company travels in `X-Company-Id` and nowhere else; `apps/web`
attaches it in `lib/api` centrally, so no call site sets it.

**Two ladders, kept apart.** `User.role` runs the installation; company
authority lives only in `CompanyMembership`. A superadmin who is not a member
gets the same 404 a stranger does — asserted in
`test_a_superadmin_is_not_a_member_of_every_company`. The one bridge is that a
superadmin may CREATE a company, which makes them its Owner.

**Path shape.** `/companies` (plural) is the two operations with no company
context — list yours, create one. `/company/...` (singular) is everything that
acts inside the company the header names. No company id ever appears in both a
path and a header, so there is no request in which the two can disagree.

**Permissions module: the rewritten `services/permissions.py`**, not a new
`core/permissions.py` — the prompt allowed either and asked which. The FastAPI
dependencies (`current_membership`, `require`) are in
`middleware/company.py`, beside `middleware/auth.py`, which is where this
codebase keeps request-scoped dependencies.

**The two 2FA lines went in as specified**, and `routers/auth.py:231`
(`send_magic_code`) was left alone — issuing a credential and accepting one
are separate levers, and gating issuance per person would refuse a
role-required user the very code they need in order to enrol. Mutation 3
proves a test fails if that changes.

**The new tests run against real Postgres.** A MagicMock session cannot prove
that a query filters by `company_id` — it returns what it was told for every
filter and for none, so a cross-company test written against `mock_db` passes
against a router with the scoping deleted (CLAUDE.md 17b). New `pg_*` fixtures
build a scratch database and point the app's own `SessionLocal` at it, because
the account gate and setup guard open their own sessions. They skip where
there is no Postgres; CI has one.

**The isolation case list is derived from the OpenAPI document**, filtered to
the `companies` tag, and every operation must appear in the case table — so an
endpoint added under that tag without a case fails the file rather than
escaping the suite.

**Two test files were fixed, both for the right reason.** Three 2FA files were
patching `apps.api.routers.auth.require_2fa_enabled` — the router's import,
not the policy — so once `_login_outcome` started asking
`two_factor_required_for`, the patch stopped reaching the login branch and six
tests failed loudly. Replaced with `conftest.require_2fa()`, which sets both
readers and keeps the real `two_factor_required_for` in the path. And
`test_setup_superadmin.py` read the new user as "the last thing `add` was
called with", which is now the membership; it picks by type instead.

**Deferred, as instructed: per-company branding** (logo, colours, fonts for
documents). It is coupled to companies and tempting, but it touches the
branding router and the settings shell and nothing in P0b needs it. It lands
with the layout work in **P4**.

**Known gap, flagged for P0b-2:** creating a company has an endpoint
(`POST /companies`) but no screen. The company-settings UI is P0b-2 and the
prompt says not to start on it, so the browser walkthrough creates the two
acceptance companies through `/docs`. `CompanyBankAccount` is likewise
modelled and migrated but has no endpoint yet, for the same reason.

**Counts.** API **615 passed** (537 at P0b-0), web **361 passed / 41 files**
(338 / 37). `tsc`, `next lint` and `next build` clean. `alembic upgrade head`
→ `check` → `downgrade base` → `upgrade head` clean on a scratch database. All
six required mutations produced real FAIL lines.

**Not checked:** the whole browser walkthrough — it needs
`docker compose down -v`, which the permission classifier refuses, so it needs
a human at the Mac. Nothing pushed to any registry (rule 18).

## P0b-2 — notes

Full report: [`13-P0b-2-outcome.md`](13-P0b-2-outcome.md).

**Money.** `apps/api/core/money.py` — `Money` / `Quantity` as `Decimal`,
serialised as strings, **JSON numbers refused with a 422** (a double has
already lost the value; an integer is accepted because it survives intact).
Trailing zeros preserved, non-finite values refused, and `quantize_amount` /
`quantize_qty` pass an explicit local `Context` to `quantize` so no library can
change FilmBill's rounding through the global one. Half-UP, not Python's
default half-EVEN. `AmountColumn()` / `QtyColumn()` are functions, not shared
type instances.

`lib/money.ts` formats only, everything a string end to end via
`Intl.NumberFormat`'s string argument. The ESLint override on that one file
bans **all** arithmetic rather than the brief's "arithmetic on non-string
operands": ESLint selectors have no type information, so that distinction
cannot be expressed without guessing in both directions. Strictly stronger, and
free — formatting needs no arithmetic. `.eslintrc.json` became `.eslintrc.js`
so the reason could sit next to the rule.

**Codegen.** `pnpm gen:api` dumps the schema by IMPORTING the app (no server, no
database, no network — verified with `--network none` and no env) and runs
`openapi-typescript` into `apps/web/types/api.gen.ts`. New CI job
`api-types-are-generated` regenerates and `git diff --exit-code`s it;
demonstrated failing on an unregenerated schema field. `gen:api:docker` exists
for a machine with no API Python environment, which is every Mac here.

`types/index.ts` is now a naming layer over the generated types. Four things
stayed hand-written and each says why in the file: `LoginResponse` (a union
FastAPI cannot declare), `SmtpSecurity` (deliberately narrower than the API,
which types it loosely so the router can answer a readable 400 instead of
pydantic's 422), `PasswordStrength` (computed in the browser), and the
`ACCOUNT_SETUP_REQUIRED` const.

**Four schema bugs the generated types found**, every one a case of the
generator being right:
- `User.deleted_at` never existed — the hand-written interface claimed a field
  `/auth/me` has never sent. Exactly the drift rule 10 exists for.
- `preferences`, `theme_colors` and `ActivityLogResponse.payload` generated as
  `Record<string, never>` — a map that can hold nothing. A bare `dict` emits an
  OpenAPI object with no value type, and `dict[str, Any]` is **not** enough
  either (Pydantic sees `Any` as no constraint). Fixed with a shared
  `JsonObject` alias.
- `EmailSettingsUpdate` requires the two `*_clear` flags; the admin page now
  sends them explicitly as `false`, which is what Save means.

**The company screens.** Settings → Company is a group of five: General,
Bank accounts, Accounting, Security, Members. Creating a company is
`/settings/company/new`, reached from **"New company…"** in the switcher — which
now shows for a superadmin with one company, and with none, because otherwise
the second company can only be created from a URL you have to know. **That
closes P0b-1's reported hole**: its acceptance had to go through Swagger.

IBAN validation is server-side only (`apps/api/core/iban.py`: structure,
per-country length, ISO 7064 MOD-97-10, no network). No TypeScript copy — a
second implementation of mod-97 would be a second thing to keep in step, and
the one that matters is the one the database sits behind. An unknown country
code passes on checksum alone, so a self-hosted install somewhere the registry
has not heard of can still enter its own account.

Bank accounts are gated on `company.settings.edit` for **reads** as well as
writes — stricter than `company.view`, because an IBAN is the detail a
convincing invoice fraud needs. Exactly one default, enforced server-side in
one transaction; demoting the only default is refused with the action that does
work named.

The Accounting selectors are **stored and read by nothing** (SCOPE §10, D13),
and the screen says so in a banner. A control that secretly does nothing is a
false statement to the user — the same bug as a notification category that
gates nothing.

The Security screen states the lockout consequence **before** the save: it
names the roles being added, **names the members** who hold them without a
second factor, says plainly when nobody is at risk, and relabels the button
"Save and require two-factor". Ten jsdom tests on that warning alone.

**The suite was reading its answer off its surroundings — fixed.**
`SetupGuardMiddleware` opens its own `SessionLocal`, so the ambient
`DATABASE_URL` decided the result: no tables → the guard fails open and
everything passes; tables and no superadmin → **503 on everything, 258
failures**; one superadmin row → passes again. All three observed from the same
commit within an hour. Same shape as the Redis problem P0b-0 §0 fixed, and
worse: the passing configuration is the one where the middleware never runs, so
**P0b-1's reported 615 was obtained in it**. `conftest.client` now sets
`setup_guard._setup_complete` explicitly and restores it; `SessionLocal` is
deliberately left alone (patching it broke a gate test, because the shared mock
handed the gate the wrong user). New **`test_setup_guard.py`** drives the real
middleware — nothing tested it before. Deterministic after: 705 with and
without a superadmin in the ambient database.

**Confirmed for §5:** the bank-account endpoints joined the parametrised
isolation test automatically — all four were caught as "no isolation case" the
first time it ran. The OpenAPI-derived case list needed no change; the row
*substitution* did, since `{membership_id}` was hard-coded. It is now a table,
with a test for the one silent failure mode left (an unmapped placeholder
leaves `{bank_account_id}` in the URL and the endpoint 404s for the wrong
reason).

**Counts.** API **705 passed** (615 at P0b-1), web **391 passed / 43 files**
(361 / 41). `tsc`, `next lint`, `next build` clean, all five company routes in
the build. `alembic upgrade head` → `check` → `downgrade base` → `upgrade head`
→ `check` clean on a scratch database. All four required mutations produced real
FAIL lines; the ESLint rule and the codegen drift check were each demonstrated
failing and then reverted.

Live on the dev stack: migration `0006` applied, setup created the first
company with the accounting defaults and an owner membership, a valid IBAN
stored normalised and auto-defaulted, a wrong check digit refused with its
readable sentence, an invalid selector 422'd.

**Not checked:** the browser walkthrough (needs `down -v`, which the permission
classifier refuses — steps in the report). None of the five screens was opened
in a browser. No `NUMERIC` column ships yet — nothing stores an amount until
P1, so the column helpers are asserted on precision and scale, not
round-tripped through Postgres. Nothing pushed to any registry (rule 18).

## CI-fix — the web flake — notes

Prompt: [`14-ci-web-flake.md`](14-ci-web-flake.md). Diagnosed by Cowork on
2026-10-01; the cause in that prompt was correct and is confirmed here by a
reproduction.

**The bug was the test's readiness gate, not the component.**
`logo-never-clears.test.tsx` gated on `findByText('Workspace name')` — an `<h2>`
that paints on the first render — then reached synchronously, with `getByRole`
and no retry, for a button that only exists once `/site-settings` has resolved
(`hasResettableBranding` is derived from the fetched org name, which is
`'FilmBill'` until then). The gate waited for something that does not depend on
the data; the assertion needed something that does. macOS won that race every
time; Linux and GitHub's runners did not. Growing the suite (338 → 361 → 391)
only moved the odds, which is why #16 looked like a fix.

**Reproduced before being touched**, with a 20ms delay on the `get` mock — which
also surfaced a **second** racy test in the same file that CI had never shown
(`darkSlotSrc()` read a slot with no `<img>` yet and threw).

The gate now has three clauses: the fetch has resolved at all; the committed
name is in its field; and the committed logo is in its slot. The first is the
one `branding-draft.test.tsx` was missing and is why it was added there too —
on a fixture whose values equal the pre-fetch defaults (a fresh install) the
other two are already true mid-flight, so every `queryBy…().toBeNull()` after
the gate passed **vacuously**, exactly as it would against a page that never
loaded.

**Sweep:** of 43 web test files, only three exercise a real SWR hook —
this one, `branding-draft` (correct gate since P0a-fix, now hardened), and
`sidebar-logo-ssr`, which deliberately leaves the fetch pending forever and
asserts the first paint. Everything else mocks its data hook with a synchronous
object or already awaits, so its `getBy` calls are correct and were left alone.
Two queries in the fixed file became `findBy` as defence in depth; the suite was
**not** converted wholesale, because `findBy` on something that should already
be present hides a slow regression. No sleep, no timeout, no `retry:`.

**`pnpm ci:web`** (`scripts/ci-web-local.sh`) runs lint, typecheck, test and
build on Linux in `node:20` with pnpm 9.12.3, from a clean `git archive HEAD`
export. Run against the parent commit it reproduced CI's failure to the
character — `1 failed | 390 passed (391)`, same test, same line — and against
the fix it is green end to end. It warns when `apps/web` has uncommitted
changes, since it tests HEAD and so would CI. Its empty-array guard exists
because macOS ships bash 3.2, where `"${arr[@]}"` on an empty array is an error
under `set -u`; found by running the script on the Mac it is for.

CLAUDE.md gains **rule 17e** for the class and a Local development note.

**Counts.** Web 391 passed / 43 files, ten consecutive local runs all 391.
Green at injected fetch delays of 20, 50 and 120ms. Container pipeline green.

**Open: CI #22 was not observed** — nothing has been pushed from here. Run
`git push origin main` and check the four jobs.

---

## Open items, unrelated to the above

**Red dependabot PR runs: #2, #3, #4, #9, #11, #21.** `setup-python` 5→7,
`setup-buildx` 3→4, `lucide-react`, `pydantic`. On PR branches, some red since
2026-09-20, and **not** the flake fixed above — recorded here so a future
reader does not mistake one for the other. Nothing in this change touches them.

## dev-mail — notes

Prompt: [`16-dev-mail-smtp-none.md`](16-dev-mail-smtp-none.md).

**No dev mail had ever been delivered.** The dev compose set
`SMTP_USE_TLS: "false"` and nothing else, and `smtp_security_from` maps a false
boolean to **implicit_tls** — deliberately, because that is what the boolean has
always DONE and P0b-0 would not silently switch off anybody's production
encryption. So the client opened an SMTP_SSL socket to Mailpit's plaintext port
1025 and every send died with `[SSL: WRONG_VERSION_NUMBER] wrong version
number`, which reads like a certificate problem. Reproduced before the prompt
existed; the fix is `SMTP_SECURITY: "none"` in the `&api_env` block, which
`worker`, `email_worker` and `beat` inherit.

**P0b-0 fixed the mechanism and its acceptance never exercised the dev compose
against Mailpit.** That is the whole reason the gap survived it: the three-mode
setting, the transport selection and a 323-line test file all landed and were
correct, while the one file that decides what dev actually connects with was
never part of the check. The mapping itself is untouched here, and no
production default changed.

**It invalidated an acceptance step in three walkthroughs.** P0b-0, P0b-1 and
P0b-2 all say a code or an invite link "arrives in Mailpit". None would have.
Each outcome doc now carries a one-line note saying so.

**`SMTP_USE_TLS` stays in the block**, and the comment says why. It is still
read — `apps/api/config.py` declares it, `email_config.resolve_mail_config`
reads it into `MailConfig.smtp_use_tls` (both the row and no-row branches),
`routers/email_settings.py` reports it, and the admin screen writes it back in
sync with the mode. Dropping it from dev would make dev inherit the library
default `True` and *report* "TLS on" for a plaintext connection — the same class
of quiet mismatch as the bug.

**`.env.example` gained a documented, commented `SMTP_SECURITY`.** There was no
"set `SMTP_USE_TLS=false` for a plaintext relay" line to correct; the trap was
the **omission** — the boolean was the only encryption knob documented, so a
self-hoster with a plaintext relay reaches for `false` and hits the same wall.
`SMTP_USE_TLS=true` is unchanged. `docker-compose.prod.yml` carries no SMTP
settings at all (they come from the operator's `.env`), so nothing there was
touched; with no `SMTP_SECURITY` in `.env` production resolves to `starttls`,
which is right for Microsoft 365.

**Tests** — `apps/api/tests/test_dev_mail_config.py`, three layers:
1. the compose file is parsed as YAML (the parser resolves the anchor) and its
   `api` values pushed through the real `Settings` → `resolve_mail_config` path,
   asserting mode `none`, host `mailpit`, port 1025. Runs anywhere, needs no
   Docker. A control test asserts the same values resolve to `implicit_tls`
   without the explicit mode, so the line is shown to be load-bearing rather
   than merely present;
2. `worker`, `email_worker` and `beat` resolve to the same mail config as
   `api` — the anchor is a promise, and a service given its own
   `environment:` block silently stops inheriting;
3. a real delivery, both through `EmailService` and through the real
   `send_invite_email` Celery task, read back out of **Mailpit's own API** by
   recipient. **Skips loudly** with a named reason where Mailpit is
   unreachable, which is what CI will do.

Layer 3 configures its send **from the compose file**, not from the test
runner's environment. First written the other way it failed with "Name or
service not known" in a harness that set no `SMTP_HOST` — a failure that says
nothing about the bug.

**`PyYAML` is now declared** in `apps/api/requirements.txt`. The repo's own
`test_declared_dependencies.py` caught the new import as transitive-only, which
is exactly its job.

**Mutations, real FAIL line each:** removing `SMTP_SECURITY` from the block
(3 failures, naming the mode and the fix); giving `email_worker` its own env
block without it (1 failure, naming the service and both resolved values).
The new file also fails against the **parent commit's** compose file (rule 12),
checked by putting `git show HEAD:docker-compose.dev.yml` in place.

**Counts.** API **714 passed** (705 at P0b-2) with the dev stack reachable;
**10 passed / 2 skipped** for the two new files where Mailpit is absent, which
is the CI shape. Both probe messages were confirmed present in Mailpit by
querying its API directly.

**One more instance for the P0b-3 consolidation, not added to CLAUDE.md 17b as
instructed:** a component's *effective configuration* was never asserted
anywhere, so the one file that decides it drifted from the mechanism that reads
it. Same family as the ambient-`DATABASE_URL` finding — the thing that was true
in the tests was not the thing that was true in the stack.

### Report-only: `filmbill_web` shows (unhealthy) while serving fine

Diagnosed, **not fixed** (out of scope here).

The healthcheck is `wget -q --spider http://localhost:3000`. Inside the
container `/etc/hosts` maps `localhost` to both `127.0.0.1` **and** `::1`;
BusyBox wget tries the IPv6 address first, and Next's dev server binds
`0.0.0.0:3000` — IPv4 only (`netstat` confirms, and `http://[::1]:3000` is
refused). So the probe has never succeeded: `FailingStreak: 213`.

`http://127.0.0.1:3000` answers 307 → `/login` → 200, and BusyBox wget follows
the redirect, so the path is fine once the address is literal.

**Proposed fix:** change the probe to `http://127.0.0.1:3000`. Optionally probe
`/login`, which returns 200 directly and does not depend on redirect-following.
Nothing else in the stack `depends_on` web's health, so the only cost so far
has been a misleading `(unhealthy)` in `docker compose ps` — which is its own
problem, since it trains people to ignore the column.

## minio-fork — the withdrawn MinIO images, and a guard against the next one

Prompt: [`18-minio-fork-and-image-guard.md`](18-minio-fork-and-image-guard.md).
Decision by Mathias 2026-10-07; remote verified as `OddOne1/filmbill` before
any work, as the prompt required.

**The premise, re-checked independently here.** `docker manifest inspect` on
`minio/minio:RELEASE.2024-09-13T20-26-02Z` and `minio/mc:latest` both fail;
`pgsty/minio:RELEASE.2026-08-04T00-00-00Z` resolves. The pinned tags had
stopped existing and **nothing failed**, because every machine that ran the
stack already had the layers cached — a green smoke test on a warm Docker
cache says nothing about a fresh host.

**The swap.** `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` in both
`docker-compose.dev.yml` and `docker-compose.server-test.yml`, pinned, service
name unchanged. Verified in the image rather than assumed: `curl` is present
(`wget`, `nc` and busybox are **not**), `minio --version` reports that exact
release under AGPLv3, and the container still runs as uid 0 — which is what
`docs/deploy/server-test.md`'s bind-mount ownership instruction depends on.
The healthcheck uses `127.0.0.1`, not `localhost`: dev's old one said
`localhost`, which resolves to `::1` first while MinIO binds IPv4. It happened
to work, and "happened to" is the same trap that has `filmbill_web` reporting
`(unhealthy)` after 213 probes.

**`minio-init` was never load-bearing.** Removing it needed no `depends_on`
substitution, because **nothing ever declared `depends_on: minio-init`** — api
and worker already waited on `minio: condition: service_healthy`, in both
files. The init job raced the API rather than preceding it, so the bucket has
in fact always been created by the API's own `ensure_bucket_exists`. That is
now the only thing that creates it, and it is idempotent.

**What the API did if S3 was unreachable: it refused to start.**
`ensure_bucket_exists` ran in FastAPI's `lifespan` with no guard, and an
unreachable endpoint raises `EndpointConnectionError` — a `BotoCoreError`,
**not** a `ClientError`, so none of the existing `except` clauses caught it.
Uvicorn logs "Application startup failed" and exits: in dev a dead stack
needing a manual `up`, and on the server-test instance, where the API is
`restart: unless-stopped`, a crash loop whose restart noise hides the cause —
while the `/health` endpoint you would use to diagnose it is the thing that did
not start.

Compose ordering alone is *nearly* enough (it gates on `service_healthy`), but
not for the gap between "health endpoint answers" and "server accepts an API
call", nor for a restart racing MinIO coming back. So: connection failures are
now retried for ~30s and the API then starts **degraded** with a loud ERROR
line, rather than not at all. A `ClientError` is still raised — a 403, a bad
region or a wrong key is configuration that is wrong rather than late, and no
waiting fixes it.

The retry needed its own botocore config. **Measured, not assumed:** with
botocore's defaults (60s connect timeout, 3 internal retries) one unreachable
attempt took ~7 seconds, so "10 attempts 3s apart" would have hung startup for
97s while the comment claimed 30. `_PROBE_CONFIG` cuts the probe to ~2s per
try; real uploads keep the generous defaults. Re-measured after: 32.4s.

### The guard

`scripts/image_references.py` parses every `image:` in every compose file and
every Dockerfile `FROM`, skips locally built `filmbill-*` tags, and resolves
the rest with `docker manifest inspect` (which pulls no layers).
`.github/workflows/image-references.yml` runs it **weekly**, on
`workflow_dispatch`, and on changes to compose files, Dockerfiles or the script
itself — deliberately **not** on every push: a registry lookup depends on
Docker Hub being up, and a job that goes red for reasons the author cannot act
on is a job people learn to ignore. The path filter covers every way a
reference changes from inside the repository; the weekly run covers the way it
changed from outside, which is what actually happened.

**A rate-limited registry is not a withdrawn image, and `docker manifest
inspect` exits 1 for both.** Found the hard way: running `--check` a few times
in a row exhausted Docker Hub's anonymous quota, and the first version of the
script then reported `redis:7-alpine` and `traefik:v2.11` as BROKEN. Measured
stderr tells them apart —

| | stderr | verdict |
|---|---|---|
| throttled | `toomanyrequests: You have reached your unauthenticated pull rate limit` | INCONCLUSIVE, retried |
| withdrawn | `denied: requested access… / unauthorized: authentication required` | MISSING, not retried |

— so `classify()` returns three verdicts, retries only the transient one, and
fails on an inconclusive run with a message naming the rate limit. Failing
rather than passing there is deliberate: a false red costs a glance and a
re-run, a false green is the bug that started all this and it hid for weeks.

32 tests for the parser (`apps/api/tests/test_image_references.py`): compose
`image:` with and without a tag, registry host with a port, digest pins,
quoted values, the word "image" in a comment or command (must **not** match),
`${VAR}` references reported as unresolvable rather than skipped, multi-stage
`FROM … AS` with stage names excluded, `ARG`-defaulted and `ARG`-undefaulted
base images, `--platform=` flags, `FROM scratch`, lowercase `from`. Plus the
three-verdict classification, including a **live** check that
`minio/minio:RELEASE…` really classifies as MISSING, so the recorded stderr
strings are not the only evidence (17b). And one test asserts the parser still
finds this repository's own references — without it, a regex that stopped
matching would report "every image reference resolves" forever, a false green
one level up from the original.

**Mutation, real FAIL line:** `axllent/mailpit:v99.99.99-does-not-exist` →
exit 1, `MISSING` naming the reference and `docker-compose.dev.yml`. Reverted.

### Two test defects the work exposed

Neither was caused by the MinIO change; both were found because this run
declared more of its environment than previous ones.

- **`test_declared_dependencies.py`** reported `image_references` as an
  undeclared PyPI package called "image-references". `scripts/*.py` module
  names are now derived into its `LOCAL` set, so the next repo-local tool a
  test imports needs no edit.
- **`test_smtp_security_modes.py::test_the_response_reports_both_stored_and_effective`**
  asserted the effective mode was one of two values and passed only because no
  environment it had run in defined `SMTP_SECURITY`. With the dev stack's own
  `SMTP_SECURITY=none` present it failed: `assert 'none' in ('starttls',
  'implicit_tls')`. The behaviour was right; the test was reading its expected
  value off its surroundings. It now patches the env side explicitly and
  asserts `starttls` exactly once. **Another instance of the ambient-config
  family** — see the harness-traps note below.

### Verification

Covered in the report; the parts worth recording here:

- **Cold cache (a):** `pgsty/minio` deleted locally, and the next `up` really
  pulled it — the first attempt hit `429 Too Many Requests` (my own
  `manifest inspect` calls had used the quota), the retry succeeded. Still
  cached and not clearable without breaking the stack: `postgres:15-alpine`,
  `redis:7-alpine`, `gotenberg/gotenberg:8.21.1` (2.48GB),
  `axllent/mailpit:v1.21.8`, `node:20`, `node:20-alpine`, `python:3.11-slim`,
  and the locally built `filmbill-*` images.
- **No init job (b):** on a scratch MinIO with an empty volume, no bucket
  existed; the API's `ensure_bucket_exists` created it, `put_object` stored an
  object and MinIO itself listed both. `filmbill_miniodata` untouched.
- **Existing volume (c):** the real dev volume holds the `filmbill` bucket but
  **no objects**, so there was nothing of the old MinIO's to read back. The
  underlying question was answered directly instead, which the warm cache made
  possible: the still-cached `minio/minio` wrote an object to a scratch volume,
  the fork then started on that same volume and read it back — both through
  `mc` and through the API's own boto3 client. On-disk format is compatible.
- **Effective-config tests (e):** all 20 pass with the real `docker compose
  config` loader and needed **no changes** — they never named `minio-init`.
  They need the Docker CLI *and* Python 3.11, which no single environment here
  had: the API image has no `docker`, and the Mac's `python3` is 3.9 and cannot
  even load the conftest. Run by mounting the static Linux Docker CLI and
  compose plugin (from download.docker.com and GitHub, not Hub) plus the socket
  into the API image.
- **Suites (f):** API **774 passed, 7 skipped** — all 7 one reason, the API
  image has neither `ss` nor `netstat` for the pre-flight's port checks. Web
  **391 passed / 43 files**, lint and typecheck clean.

### For the P0b-3 harness-traps file

**Ninth instance of the 17b family:** a warm local Docker cache hid two
withdrawn images, so a green smoke test said nothing about a fresh host — the
check that was missing asked the local daemon's cache rather than the registry.
(A tenth, found in passing: a test that asserted the effective SMTP mode was
one of two values and passed only because no environment it ran in set the
third.)

---

## P0b-3 — healthcheck, IBAN uniqueness, number series, audit events

Seven commits, each green on its own, in the prompt's order.

**Part 1 — healthchecks (`b8e10b3`).** `filmbill_web` had reported
`(unhealthy)` for 213 consecutive probes while serving every request
correctly: `wget -q --spider http://localhost:3000` had never once succeeded,
because `/etc/hosts` maps `localhost` to `::1` as well and BusyBox wget tries
that first while Next binds IPv4 only. Fixed in `docker-compose.dev.yml`
(web, gotenberg, mailpit), `docker-compose.prod.yml` (gotenberg, api, web)
and `apps/api/Dockerfile.prod`. The Dockerfile one had broken nothing because
every compose file overrides it — which is exactly why it mattered.
`/login` rather than `/` because `/` is a redirect. `docker-compose.server-test.yml`
already had both and is unchanged.

**Part 2 — one IBAN once per company (`0d566f4`).** Three layers:
normalisation on every write path, a read-then-409 in the router for the
MESSAGE (it names the existing account, and reads sensibly when there is no
label — the usual case), and `UNIQUE (company_id, iban)` as the actual rule.
Migration 0007 normalises first and then adds the constraint; duplicates fail
it with every pair listed and nothing deleted or merged. Two implementation
notes: the `try` has to wrap the whole write, because SQLAlchemy emits the
INSERT at `db.flush()` and not at `db.commit()`; and only the IBAN
constraint is translated, because mapping every IntegrityError to 409 would
hide a foreign-key failure behind a message about IBANs.

**Part 3 — a real-database test that does not run fails in CI (`19699aa`).**
`conftest._no_postgres` skips locally and `pytest.fail`s when `CI` is set.
Every test requesting `pg_engine`/`pg_db`/`pg_client` is marked `realdb`
automatically from its fixtures — 130 of them — and a new CI step asserts
that count is a pass count and not a skip count. The gutted-suite floor went
250 → 750.

**Part 4 — number series (`bc57f80`).** `services/number_series.py` is the
only place a document number is formatted, validated or incremented.
`allocate_number` locks the series row, never commits, and records every
number issued in `number_allocations`. Back-dating is allowed with a warning
(D45) and on a yearly series draws from the earlier period's own counter.
Continuous numbering is per series (D46), and the asymmetry of the two
switches is the specification. Migration 0008 backfills the eight defaults,
written out IN the migration — alembic runs with `apps/api` on `sys.path`, so
the service's relative imports fail there, and a migration that imports
today's code changes its own meaning at every refactor.

**Part 5 — audit events (`05e8a19`).** Append-only by trigger, including a
statement-level trigger for TRUNCATE, which a row trigger does not cover.
Tamper-evident against the application, not tamper-proof (D44). IBANs masked
(D43). `audit.record` writes in the caller's transaction, so a rolled-back
change leaves no event.

**Part 6 — backup modes and the restore line (`76420d0`).** Dumps 600,
directory 700, `sudo` on every printed compose line, and Step 9 of the deploy
doc is now a drill that proves a restore with a row you can recognise.
**Incomplete — see `restore-sudo` below:** tightening the dump to 0600
root-owned broke the printed restore one stage earlier than this part looked,
and the test for it asserted the printed text contained the word `sudo`.

**Part 7 — documentation (`0c186df`, this commit).** CLAUDE.md 17b–17e
consolidated into one rule; fifteen instances moved to
`docs/engineering/test-harness-traps.md`; SCOPE §16 gains D40–D46 and §17
gains question 8 for the Steuerberater.

**One deviation from the prompt, deliberate and flagged.** Part 5 asked for
**403** when a member lacks `audit.view`. It answers **404**:
`middleware/company.py::require` gives every authorisation failure in this
layer one body, so that no endpoint can leak the difference by being written
slightly differently from its neighbour, and fracturing that invariant for
one endpoint's status code was not a call to make unasked. The security
property is identical — no access, and the menu entry is gated on the same
permission. Changing it is one dependency, in one file, if Mathias prefers
403.

---

## restore-sudo — the printed restore command could not read its own dump

One commit. Prompt: [`20-backup-restore-needs-sudo-gunzip.md`](20-backup-restore-needs-sudo-gunzip.md).

**What was wrong.** P0b-3 Part 6 made the dump `0600` inside a `0700`
root-owned directory — correct, it holds every bcrypt hash and every IBAN in
the clear — and put `sudo` on every *compose* line it printed. The stage
before those is `gunzip -c <file>`, which reads the file, and it had no
`sudo`. Observed on the TrueNAS host on 2026-10-20:
`gunzip -c <file> | head -3` → `Permission denied`;
`sudo gunzip -c <file> | head -3` → SQL. So the restore command the script
printed failed in its first stage for the very user it was printed for.

The nastier half: a pipeline's exit status is its **last** command's, so
`gunzip` refusing and `psql` succeeding on an empty stream is a restore that
looks like it worked and delivered nothing.

**Why the Part 6 test did not catch it (CLAUDE.md 17b).**
`test_every_printed_compose_line_has_sudo` asserted the printed text contained
`sudo`. It did. Nothing ever ran the printed pipeline, and certainly not under
the condition that makes it fail — a dump the invoking user cannot read. A
word existed; a command did not work. Instance 16 in
`docs/engineering/test-harness-traps.md`.

**The fix.** `scripts/server-test-backup.sh` prints `sudo gunzip -c <file>`.
In `docs/deploy/server-test.md` Step 9, every command that reads, lists or
globs inside `backups/` is root's: `sudo sh -c 'chmod 600 …/*.sql.gz'`,
`sudo ls -l …`, and the drill's probe check became
`sudo sh -c 'zcat "$(ls -1t …/*.sql.gz | head -1)"' | grep -c BACKUP-PROBE`.
A bare `sudo chmod 600 …/backups/*.sql.gz` is the line Mathias actually ran
and it fails with *"no matches found"*, having changed no file, because **his**
shell expands the glob before `sudo` exists. Step 9's invocation line also
gained `sudo` — the script needs the Docker socket and writes into a
root-owned `DATA_DIR`, so it could only ever have worked as root, and the doc
said otherwise.

**The test executes the printed command.**
`test_the_printed_restore_command_reads_the_dump_and_delivers_it` extracts the
pipeline from the script's own stdout, runs it with `bash -c` against a stub
`PATH` holding a fake `sudo` (sets a flag, execs its arguments) and a `gunzip`
wrapper that refuses with `gzip: <file>: Permission denied` unless that flag
is set, and compares what reached the stub `psql` with what the stub
`pg_dump` wrote — byte for byte, not "something arrived".
`test_without_sudo_the_gunzip_stage_is_refused` runs the same pipeline with
the `sudo` stripped and asserts the refusal really happens, so the double
cannot pass by being kinder than the server. It also pins the silent-success
shape: `returncode == 0` with an empty stream.

Four mutations, each a real FAIL line, each reverted: the printed `sudo`
removed (→ `gzip: …: Permission denied`, the server's own message); the
`gunzip` wrapper made permissive (→ the refusal test fails, as it must); the
doc's `chmod` line un-`sudo`ed; and the doc's `chmod` line given `sudo` but a
bare glob — the exact line that failed on the server.

**No rebuild on the server.** The script and the doc are plain files read from
the clone at `/mnt/HDDs/.../filmbill-v2-src`; nothing here is copied into an
image. `git pull` is the whole deployment.

---

## P1a — tax data, region packs and the proposal engine

Six commits, each green on its own, in the prompt's order. Prompt:
[`21-filmbill-P1a-tax.md`](21-filmbill-P1a-tax.md).

P1 is delivered in four prompts, each ending in something Mathias can click
(D47): **P1a tax**, then P1b parties, P1c catalog, P1d resource tables. Tax
is first because a party's default treatment and an item's tax class are both
references into these tables.

**Part 1 — the data model (`57d9b5a`).** `tax_codes`, `tax_classes`,
`tax_rules`, all company-scoped, plus migration 0010 with a backfill. The
rate is a NUMERIC(18,4) **percent** (20.0000, not 0.2) — it is the number on
the invoice, in the pack and in the UVA, and storing the factor would mean
every screen multiplied by 100 and one of them eventually would not. `code`
and `category` are immutable after creation because a document line
snapshots them (rule 3). Three CHECK constraints, the load-bearing one being
`category NOT IN ('Z','E','AE','K','G','O') OR rate = 0`: "exempt at 20 %" is
a contradiction, not a configuration, and the application is not the only
thing that writes to this database. `apps/api/billing/` starts here as pure
Python, enforced by a subprocess that imports the package in a fresh
interpreter and asserts SQLAlchemy, FastAPI, Starlette and alembic are not in
`sys.modules`.

**Part 2 — region packs (`14af813`).** `at.yaml` (20/13/10/0), `de.yaml`
(19/7/0) and `eu_generic.yaml`, with both country packs `extends:
eu_generic` so the eight shipped rules and the treatment codes exist in one
place. The loader validates on load, because the failure mode of "rules are
data" is not a crash — it is a pack that loads, looks right, and holds a rule
that is merely never true. Seeding never overwrites, asserted on an edited
row; a company with **no country gets nothing**, and `PATCH /company` seeds it
the moment a country is first set, in the same transaction.

**Part 3 — the proposal engine (`bbf9260`).** `propose_tax` is pure: the
caller passes the tables in, so a tax decision is a table of inputs and
expected answers. 36 golden fixtures with every expectation written out as a
literal, built from the real packs. It never guesses — no country, no
matching rule, or an inactive resolved code gives `blocking: true` and
`rate: None`. Two things the tests found rather than confirmed: the shipped
rule set is **complete** (the vocabulary is closed, so all 48 combinations
per pack are enumerable and none blocks), and deactivating the reverse-charge
rule **blocks rather than charging VAT**. Five mutations, each a real FAIL
line.

**Part 4 — API and audit (`62e6b61`).** Five endpoints, 71 real-database
tests, **no new permission keys**: reads take `company.view`, writes
`company.settings.edit`. `tax_code.updated` wired with old and new values in
the caller's transaction. The propose endpoint is compared to the pure
function case by case, which is the only test that would notice the pack path
and the row path drifting — and it found one: the row path's NUMERIC(18,4)
made a reason read "applies at 20.0000 %" where the pack path said "20 %".

**Part 5 — the screens (`69aef12`).** Settings → Company → Tax, a Codes tab
and a Test-a-case tab. The screen decides no tax; the tests feed it a code
and a rate no client-side evaluator could have produced, and a mutation that
computes the rate locally fails. Nav entry gated on `company.view` so an
accountant or advisor can read the table, with editing gated separately and a
sentence instead of a dead button (17c).

**Part 6 — documentation (`154160c`).** SCOPE §16 gains D47–D50
and §17 gains question 9 for the Steuerberater, in German and English:
the AT/DE rates, the legal-note wording, and the two [Guessing] decisions
(override precedence, and unverified EU B2B VAT IDs).

**Two things flagged rather than decided.**

1. **The prompt contradicted itself on the Austrian reduced rate.** Its pack
   description said "reduced 13, reduced_2 10"; its golden fixtures said
   "class reduced → `AT-10`". The pack follows the fixtures and ordinary
   Austrian usage — `reduced` is 10 %, `reduced_2` is 13 % — and both codes
   exist either way, so a company whose advisor disagrees re-points one class
   and changes nothing else. §17 question 9(a) asks.
2. **`active` was spelled `is_active`.** The prompt named the column `active`
   on two tables; `CompanyBankAccount` and `NumberSeries` both use
   `is_active`, and four tables in one schema disagreeing is worse than a
   one-word deviation. Say the word and it is a migration and a rename.

---

## P1a-2 — a company adds its own rates and no-tax cases

Six commits, each green on its own, in the prompt's order. Prompt:
[`22-filmbill-P1a-2-user-rates.md`](22-filmbill-P1a-2-user-rates.md).

Mathias, 2026-10-23: *"this app is for users all over Europe: one or several
reduced rates, maybe several standard rates; the number is up to the user …
there must also be the option of no tax."* P1a's region pack is now a
starting point rather than the whole configuration. Decisions in SCOPE §16
**D51** (seven parts) and **D52**.

**Part 1 — create, edit, retire (`f84ca55`).** `POST /company/tax/rates`
makes a class and its `S` code in one transaction, with a generated
immutable key (`custom_1`) and a code defaulting to `<COUNTRY>-<rate>`.
`POST /company/tax/no-tax-cases` makes a rate-0 code in one of six
categories, with no class. `GET /company/tax/no-tax-categories` serves the
six with a sentence each in German and English. Migration 0011 adds
`tax_classes.is_active`; there is no DELETE route and a test asserts that on
the OpenAPI document. Thirty codes per company, a guard rather than a
product limit. New audit actions `tax_code.created`, `tax_class.created`,
`tax_class.updated`.

  Two defects the new tests found: `audit.SECRET_FIELDS` held a bare
  `"code"`, so `tax_code.created` logged `[redacted] → [redacted]` — an audit
  row that could not answer its own question; and the real-database fixtures
  shared one scratch-database name, so two concurrent pytest runs made the
  loser **skip 441 checks while exiting 0** (laptop-only, because CI runs one
  process and `_no_postgres` fails there). Both fixed, the second recorded as
  instance 17 in `docs/engineering/test-harness-traps.md`.

**Part 2 — the reference guard (`4bbde76`).** Deactivating a code or class
something still points at is refused with a 409 **naming the referrer**. The
alternative is silent: a deactivated code a rule still resolves to makes
every matching sale `blocking` with no indication why, surfacing in P2's
finalize. `@item` is deliberately not a class reference — counting it would
make every class permanently un-retirable. P1b, P1c and P2 register their own
sources at one registration point, proven by a test that registers one at
test time.

**Part 3 — packs (`6ca471e`).** `eu_generic` now ships **two** unset rates
(Standard and Reduced) and no `zero` class; `drop_codes` lets Austria and
Germany not inherit the two placeholders, which would otherwise be orphans
belonging to no section of the new screen. Austria gains the 4.9 %
foodstuffs rate, shipped off (D52). No migration: nothing needs a column and
no company has Austrian tax rows for a backfill to reach.

**Part 4 — engine proof (`3044278`).** 14 fixtures over rates a user typed,
end to end. **No engine change was needed** — the result, not the
assumption. Also pins D51(g) as a property of the pack data rather than as a
promise.

**Part 5 — the screen (`652decc`).** Two sections with a + button each, two
dialogs, row editing and retiring, the 409 shown with the referrer's name,
and selectors that offer only what can actually be proposed. One real bug
fixed: a refresh after a save unmounted the section and ate the server's own
notice.

**Part 6 — documentation (`6c7a37f`).** SCOPE §16 D51 and D52,
and §17 question 9(a) extended to ask about the 4.9 % rate.

**Flagged.** Two decisions are marked `[Guessing]` in D51 and are Claude's,
not Mathias's: the two-unset-rates start state for a country with no pack
(f), and that a custom no-tax case is never chosen automatically (g).

---

## P1b — change country, then parties

Six commits, each green on its own, in the prompt's order. Prompt:
[`23-filmbill-P1b-parties.md`](23-filmbill-P1b-parties.md). Decisions in
SCOPE §16 **D53–D58**, and §17 gains **question 10**.

**Part 0 — Change country (`f0f9a1c`).** The pack used to be installed once,
on first set; a later change installed nothing, so a company that mis-typed
`DE` and corrected it to `AT` kept German rates for ever. Now a plan →
confirm flow, non-destructive in five senses (D53), with `PATCH /company`
refusing a country change once tax rows exist. Two things found rather than
assumed: all three packs ship the **identical** eight rules, so a switch
changes no rule at all today; and re-pointing would have switched **on** a
0 % standard code, which would propose 0 % tax — hence the one asymmetry in
the pair rule. Two of the four mutations did not fail at first, because the
tests were written against a code that survives for a different reason.

**Part 1 — the tables and the resolver (`2d29662`).** Five tables, migration
0012, and `apps/api/billing/parties/` as pure Python with the same
import-boundary test as `billing/tax/`. The tree is three deep (D54); the
contact name never inherits; every resolved field carries its source; the
result is a detached immutable value object, and a test proves a previously
resolved recipient does not follow the organisation to its new office.
`party_vat_checks` is append-only like `audit_events`. Four findings: `auto`
cannot take part in inheritance; a cycle is structurally unreachable with
three types; the test teardown needed to learn about the second append-only
table; and a Postgres `ARRAY` column broke nine unrelated tests that build
the schema on SQLite.

**Part 2 — VAT IDs and VIES (`07f696a`).** The Commission publishes no REST
contract — the technical-information page is a JavaScript app, the OpenAPI
paths are 404 — so the shapes were **observed** with two probe requests and
pinned by a test. The finding that shaped the module: **a VIES error arrives
with HTTP 200**, so a client keyed on the status code would report a good
number as invalid. `unavailable` is never `invalid` (D56). Formats are data
in `region_packs/vat_formats.yaml` and the file says in capitals that they
are not official; Greece is `EL` to VIES and `GR` in ISO, tested to the wire.

**Part 3 — API, permissions, audit, registry (`32aa472`).** Fourteen
endpoints, no DELETE anywhere (asserted on the OpenAPI document), two new
permission keys (D58), party IBANs masked in audit rows, duplicates as
warnings, and a party's `tax_override` registered as a referrer of tax codes
so deactivating one names the customer. `/parties` is a top-level path, which
nearly cost the isolation suite fourteen endpoints — the selector had to
learn about it.

**Part 4 — the screens (`bd87a7f`).** A list, a detail page with six tabs and
a resolved panel that greys inherited values and names their origin, "take
buyer from a party" on the Tax screen, and a dev-only seed script whose
refusal has three independently tested gates and no override flag. One real
bug found: the Tax tab set an error and never rendered it.

**Part 5 — documentation (`dfe7399`).** SCOPE §16 D53–D58 and
§17 question 10 (is a VIES lookup enough evidence; how long may a stored
check be relied on; does a sole trader count as a business).

**Flagged.** `D58` (the party permission matrix) and the sole-trader clause
in `D55` are Claude's proposals, not Mathias's decisions. The VIES REST
request and response shapes are **observed, not documented** — if the
Commission changes them, the test that pins the endpoint and payload is what
will say so.

---

## P1b-2 — tax IDs, verification providers, scheduled re-checks

All six parts are done and pushed. Prompt:
[`24-filmbill-P1b-2-tax-ids.md`](24-filmbill-P1b-2-tax-ids.md). Decisions in
SCOPE §16 **D59–D68**, and §17 question 10 gains five parts.

**Part 1 — tax IDs become their own table (`ed4cfde`).** Migration 0013:
`party_tax_ids`, the data copied across, the existing checks repointed, and
`parties.vat_id` dropped in the same migration. Both check-digit algorithms
come from the issuing authority's own document (eCH-0097 V5.2.0 §2.4.2;
abr.business.gov.au/Help/AbnFormat) and are tested against that authority's
own worked example. Two tests were passing for the wrong reason and both were
found by mutation — the second one was trap 18 applied to itself: the first
attempt at the reverse-charge mutation survived because the Kleinunternehmer
fixture is domestic, where the flag changes nothing.

**Part 2 — providers and name matching (`89e3a80`).** Found by probing: the
VIES REST API reads `requesterMemberStateCode`/`requesterNumber` and
**silently ignores** the WSDL's spelling — the one every third-party package
suggests — which would have stored every check as `qualified` with no
consultation reference and nothing failing. Also found: VIES returns
`traderNameMatch`, its own verdict, which now beats our fuzzy comparison.
**No Swiss lookup provider** (D61), sourced rather than skipped.

**Part 3 — policy, scheduler, change detection (`11afc1d`).** The old
`test_p0a_schedules_nothing_and_says_so` pin did its job: the first beat entry
revealed that the `maintenance` queue had no consumer in any compose file —
the FreeFrame bug caught before shipping instead of four times after.
`SKIP LOCKED` proved with two real connections, and the test needed a
`lock_timeout` because without it the mutation hung rather than failed.

**Part 4 — the API (`524c3c6`).** Eleven endpoints, no DELETE, no new
permission keys. Three real bugs, each caught by something built to catch it:
an UPDATE on the append-only check table (refused by the 0012 trigger), a
leaked `VatFormatError` whose symptom was **the suite hanging on teardown**,
and `_check_response` never learning the fifteen new columns so every check
claimed `provider: "vies"`.

**Part 5 — the screens (`501a564`).** The Tax tab as an identifier list with
six chip states, both names side by side, a history drawer, Acknowledge and
Confirm manually; a Needs-attention tab; the ID-checks settings section. The
mutation that reads the chip instead of the API's flag fails on two tests.

**Part 6 — documentation (`1dafacd`).** SCOPE §16 D59–D68 and §17 question 10
extended with five parts.

**Flagged.** The check-policy defaults (D62) and the thresholds in
`name_match.yaml` are `[Guessing]`. The VIES REST request and response shapes
are **observed, not documented** — the tests that pin the field spellings are
what will say so if the Commission changes them. `ABN_LOOKUP_GUID` is
operator-supplied and FilmBill ships none.

---

## A1 — lean catalog and the pure calculation engine

**Part 1 — the engine (`032d77a`).** `apps/api/billing/calc`: lines, groups two
deep, adjustments (percent and amount, on the subtotal or compounding),
discounts, cost and margin per line and per group, VAT per tax category on the
sum of that category's nets, largest-remainder pro-rata allocation, and the
group display row. Pure: no SQLAlchemy and no FastAPI, asserted in a fresh
interpreter.

**Part 2 — the catalog over HTTP (`28649b3`).** Migration `0014_catalog`
(items, item_categories, item_rates, units, rental_factor_groups,
rental_factors); 23 operations under `/catalog` and `/calc` and no DELETE
anywhere; `catalog.view` and `catalog.edit`; the CSV import with a preview, a
plan digest and per-row refusals; `explain_factor`, which reports the row and
the rule as well as the number.

**Part 3 — the screens (`44dff5e`).** Seven screens under Catalog, including
"Try the engine", which asks `POST /calc/preview` on every change. No screen
computes money.

**Part 4 — documentation (`3c784fd`).** SCOPE §16 D69–D73 and the §13 slice plan
(A1, A2, B, C).

**Counts.** API **2275 passed** (1929 before A1), of which **931** are
`-m realdb` and none skip in CI; web **624 passed / 55 files**. Declared
environment: real PostgreSQL 15 and Redis, `python:3.11`; web on Linux in
`node:20` via `pnpm ci:web`. CI's floors were raised to 2200 and 900 in the
same phase (CLAUDE.md 17e).

**Flagged.**
- **D71, the rental factor lookup rule, is `[Guessing]` and an open question
  for Mathias**, not for the Steuerberater: six days with rows at five and seven
  bills as five. The endpoint and the screen report the rule as well as the
  factor so it can be disagreed with.
- **D73, the permission matrix, is `[Guessing]`.** The accountant being outside
  `catalog.edit` is the line most likely to be wrong in practice.
- **`cost_net` ignores a line discount**, on purpose: a discount changes what we
  charge and not what the thing cost us. It means a discounted line's margin
  falls, which is the intended reading, but it is a departure worth knowing
  about.
- **A CSV import will not create a category.** A row naming an unknown category
  is refused rather than inventing one, because a typo would otherwise become a
  permanent category.
- **An item's kind need not match its category's kind.** One rule for CRUD and
  for the import, chosen over a cross-check that would have had to differ
  between them.
- **`units.label_en` is nullable.** A company's own unit needs no English label,
  and filling it with the German one would be a lie in the English column.
- **Pre-existing and untouched:** `apps/api/tests/test_seed_dev_parties.py` has
  two tests that depend on the ambient `DATABASE_URL` naming a database in
  `scripts/seed_dev_parties.py`'s `DEV_DATABASE_NAMES` (`filmbill`,
  `filmbill_dev`, `postgres`). CI sets `filmbill_test`, so the seed writes
  nothing and both fail with `assert 2 == 0`. Reproduced, not fixed — widening
  the guard would weaken a safety check, and pointing the test at a dev-named
  database is Mathias's call (CLAUDE.md rule 17b).

## A2 — projects, production days and the Budget sheet

Full report: [`docs/reports/A2-report.md`](../reports/A2-report.md).

**Part 1 — projects and days (`02bc1e6`).** Migration `0015_projects_days_budgets`
(all seven tables); the `project` number series `PRJ-{YYYY}-{SEQ}`, seeded and
backfilled, allocated inside the create transaction; days unique per
`(project, date, type)` among active rows (partial index); a range endpoint;
`projects.view` / `projects.edit`; a party a project uses cannot be archived.
`services/calc_mapping.py` extracted from `/calc/preview`, and `percent_share`
added to the engine.

**Part 2 — the Budget (`c12c6b7`).** 26 operations, no DELETE. Sections two
deep, copied catalog rates with a difference marker, globals (`manual`,
`days:<type>`) resolved before the engine, adjustments, `GET .../calculated`
with the top sheet, lock/unlock, duplicate, the "Example (S1)" budget
(net 12,517.20), CSV export and a digest-checked import. `budgets.view` /
`budgets.edit`; staff hold neither.

**Part 3 — the screens (`6686dce`).** Projects list, project detail (Overview ·
Days · Budgets), the Budget sheet and Top sheet. No screen computes money.

**Part 4 — documentation (`22dbc88`).** SCOPE §16 D74–D80, §13 A2 marked and
B's scope noted.

**Counts.** API **2450 passed, 30 skipped** locally (2248 before A2), of which
**1124** are `-m realdb` (931 before); web **649 passed / 58 files** (624
before). Declared environment: `python:3.11` (`filmbill-api` image) against
the dev stack's real PostgreSQL 15 and Redis; web on Linux in `node:20` via
`pnpm ci:web`. CI floors raised to **2410** and **1095** in the closing
commit (CLAUDE.md 17e).

**Flagged.**
- **D76 and D77, the permission matrices, are `[Guessing]`.** Staff see
  projects and days but no budget endpoint at all.
- **D78: adjustments move the price only** (A1's engine contract, unchanged),
  so a contingency that is a real cost is a `fee` line.
- **The budget import's digest is required** (`expected_digest` query
  parameter); A1's catalog import takes its digest as a form field. Two
  spellings of the same rule — worth unifying when B touches either.
- **§13's note on B lists devices and scheduling**, which overlap slice C and
  P7/P9; recorded as the prompt named them, left for Mathias to place.
- **Only the Estimate phase exists.** Committed and Actual (D72) are B.

---

## B1 — cost planning: committed, actual and cost-to-complete

Full report: [`docs/reports/B1-report.md`](../reports/B1-report.md).

**What.** Commitments and actuals booked against a budget's sections and
lines (migration 0016), a line ETC, and `GET /budgets/{id}/tracking` — the
pure `billing/budget/tracking.py` over the same engine result `calculated`
uses. Phase switch on the sheet, line drawer, Costs tab, cost forecast on
the top sheet, an actuals CSV in and out. SCOPE D81–D88.

**Counts.** API **2626 passed, 30 skipped** (2459 before), `-m realdb`
**1244** (1133); web **668 / 59 files** (650). Declared environment:
`python:3.11` image against the dev stack's PostgreSQL 15 + Redis with
`CI=1`; web via `pnpm ci:web`. CI floors raised to **2580** and **1210**.

**Flagged.**
- **D83, the default `remaining` rule, is `[Guessing]`** — Mathias's
  decision. The API names the rule on every line.
- **D87:** an unallocated open order counts in `remaining` (the prompt said
  0) so `EFC = actual + remaining` holds everywhere; recorded to be overruled.
- **D85:** the lock stays manual until quotes exist; accepting a quote in P2
  will lock the linked budget.
- **Part 2b** added `GET /budgets/{id}/duplicates` so the warning can be
  shown before saving, as the prompt asks; surface 26 → 43 budget operations.
- The spend bar's widths are drawn from the API's numbers in the browser; it
  prints no figure.
- Not checked: a click-through in a real browser.

**CI.** Run #48 on `0d859e6`: success, all five jobs.

## B1.1 — plain labels, mark finished, closing a budget, extras

Full report: [`docs/reports/B1.1-report.md`](../reports/B1.1-report.md).

**What.** One glossary module for every budget word, info icons and a
worked example (EFC/ETC gone from the UI); "Mark finished" for a line and a
section; closing a locked budget after a review with a stale-digest guard
(migration 0017); extras as lines in a reserved section, only accepted ones
counting, baseline and with-extras totals (migration 0018). SCOPE D89–D93.

**Counts.** API **2700 passed, 30 skipped** (2626 before), `-m realdb`
**1316** (1244); web **710 / 63 files** (668). Same declared environment as
B1. CI floors raised to **2650** and **1280**.

**Flagged.**
- **D91 [open]:** a closed budget refuses every cost write, voids included.
- **D92 [open]:** extras need a budget that is not closed; the production
  fee applies to an accepted extra (S1: +500.00 → +540.00 net) — prompt 29.
- "Under plan, not finished" means spent below planned; a close note is at
  least three words.
- Not checked: a click-through in a real browser.

## B1.2 — adjustments by kind and section, production fee, countries, messages

Full report: [`docs/reports/B1.2-report.md`](../reports/B1.2-report.md).

**What.** Adjustments on a section or sub-section and on certain kinds, with
Equipment / Crew discount quick-adds (D94); the production fee as one
adjustment per budget with a company preset (migration 0019, D95) and a
per-extra choice through one engine concept, `role` / `exempt_from`
(migration 0020, D98); one country list, stored 2-letter, shown 3-letter,
validated by the API (D96); messages that name whose problem it is
(CLAUDE.md 17f, D97). D91 and D92 decided.

**Counts.** API **2789 passed, 30 skipped** (2700 before), `-m realdb`
**1385** (1316); web **751 / 67 files** (710). Same declared environment as
B1.1, with the DB host named `postgres` (the seed script refuses any other
name — two local failures were that, not the code). CI floors raised to
**2710** and **1345**.

**Flagged.**
- **No default production fee [Guessing]** (D95); example fee rows made
  before 0019 are not marked as the fee.
- Kosovo (XK) is in the list; tax-identifier countries are not validated
  against it (XI is a VIES prefix).
- Two older tests asserted the internal terms rule 17f removes ("§5.4",
  "expression language"); they now assert the action instead.
- Not checked: a click-through in a real browser.

## B2a — the project calendar: strips instead of a day table

Full report: [`docs/reports/B2a-report.md`](../reports/B2a-report.md).

**What.** Strips over days, days still the source of truth for counts
(migration 0021, D99); `days:<type>` counts distinct dates **[Guessing]** and
may be limited to one strip (D100); existing days turned into strips by the
run rule with no count moving (D101); travel/off as day overrides and every
day edited on its own (D102); the calendar screen with drag create / move /
resize, lanes and "+N", and the booked-days strip (D103). Not built: D104.

**Changed by Mathias during the run, after a local preview** (built from this
branch on his 1000m days migrated for real): no List view (prompt 30 asked
for a toggle); clicking a day opens it with its own type, location, start
and end time and notes; a booked-days strip under the calendar; every end
date starts at its start date (also on project, costs and audit-log fields).

**Counts.** API **2868 passed, 30 skipped** (2793 before), `-m realdb`
**1455** (1385); web **780 / 70 files** (751 / 67). Same declared
environment as B1.2. CI floors raised to **2790** and **1415**.

**Flagged.**
- Distinct-date counting is **[Guessing]**, open for Mathias (D100).
- "Start/end time" is the stored call/wrap time — [Likely] what was meant.
- Part 2's first run failed the central isolation matrix (no case for the
  new routes); fixed and folded into part 2 before any push.
- The preview found Chrome's Tab-inside-a-time-field losing unsaved times;
  time fields now also save on a complete entry.
- Not checked: Safari/Firefox, touch dragging, the server migration.

## B2b — crew and gear records

Full report: [`docs/reports/B2b-report.md`](../reports/B2b-report.md).

**What.** Crew are parties with a third flag (`is_crew`, migration 0022),
with no number when crew is their only hat, roles as tags, a Crew page with
quick add, CSV import/export (D105). Devices hold the planning quantity, and
units hold serial numbers, independently (migration 0023, D106). Units are
removed with the quantity question, ticked by default (D107), and carry
device and unit prices, seller and invoice number (D108). New keys
`devices.view` / `devices.edit` **[Guessing]**; purchase details only with
`budgets.view` (D109). Not built: D110.

**Changed by Mathias during the run** (asked because SCOPE §4.4 differed
from the prompt): a unit can have its own price, a seller and an invoice
number; six statuses (active, needs check, in repair, lost, retired, sold);
removing always records what happened in words. Built as part 2b. Crew
visibility levels are open (D111). Until then Crew needs `parties.view`,
so staff do not see crew (prompt acceptance step 5 does not hold).

**Counts.** API **2984 passed, 30 skipped** (2868 before), `-m realdb`
**1568** (1455); web **811 / 73 files** (780 / 70). Same declared
environment as B2a. CI floors raised to **2900** and **1525**.

**Flagged.**
- SCOPE §4.4 amended by D106–D108 (see the note at the top of §4.4).
- Seller, unit price and invoice number are optional (my default).
- Device category is free text, not a catalog category (my default).
- The full run of the first 2b commit found `btrim` in a CHECK breaking the
  one SQLite-built test file; fixed with `trim` and folded into 2b.
- The first real-DB run of part 1 collided with the full run on one
  scratch database (same PID in both containers); re-run alone, green.
- CI on main went red twice in the real-database step on a B1.2 test that
  read `[-1]` of an unordered audit query (heap reuse after the fixture's
  DELETEs); fixed by ordering on `created_at` — trap 20.
- Not checked: the pages in a real browser, the server migrations.

## P1b-4 — the contacts rework

Full report: [`docs/reports/P1b4-report.md`](../reports/P1b4-report.md).

**Built.** Names in parts with a derived display name and no automatic split
(migration 0024, D112); organisations' second line (D113); sole proprietors
as one record (migration 0025, D114); direct tax-ID entry with data-driven
kind detection and the note's honest wording (D115); Contacts as the UI word,
`/contacts` with redirects, "Phone & email" (D116); the full-width table, +N
chips, column drop and picker, internal columns for `parties.edit` withheld
by the API (D117); people and departments created inside an organisation,
"Add people now" in one transaction (D118). §17 Q11 for the Steuerberater.

**Numbers.** API 3097 passed / 30 skipped (2984 before); `-m realdb` 1647
(1568); web 858 / 76 files (811 / 73). CI floors raised to **3010** and
**1600**.

**Flagged.**
- No contact CSV exists; only the crew CSV took the new columns.
- Staff hold no `parties.view`; the role without the internal columns is the
  accountant. The detail page still shows readers the Tax tab (open, D117).
- "Add people now" writes one audit event; the people have none of their own.
- The wording guard reads the rendered screen, not source (rule 11).
- A full run beside the real-DB run failed the rate-limiter test: shared
  Redis between my two runs; alone it is green. Run them one at a time.
- Not checked: the layout in a real browser, the server migrations.

## UI-1 — sidebar, notifications popup, no Crew menu item, six-week calendar

Full report: [`docs/reports/UI1-report.md`](../reports/UI1-report.md).

**Built.** Sidebar expanded by default, choice stored under a versioned key
(D119); the bell beside Search with a badge and a compact popover instead of
the drawer (D120); no Crew menu item, `/crew` → `/contacts?tab=crew`, the
Crew tab carries quick add, CSV import/export, role filter and sort (D121);
`monthGrid`: always six weeks, the extra-week rule, Booked days under the
grid at its width (D122); Archive hidden behind `ARCHIVE_NAV_ENABLED = false`
until P5 (D123). Web only: no migration, no API change.

**Numbers.** API 3097 passed, 30 skipped (3097 / 30 before); `-m realdb` 1647
(1647); web 933 / 80 files (858 / 76). CI floors unchanged at **3010** and
**1600**, both already within 3 %.

**Flagged.**
- A tax advisor now sees only Dashboard in the sidebar until P5 (D123).
- The calendar has no ranged request; it loads the whole project, so the
  filler weeks draw from data already there.
- Not checked: the popup's position and Booked days' width in a real
  browser; the `/crew` redirect through a running server.

## B2b-2 — gear completion

Full report: [`docs/reports/B2b2-report.md`](../reports/B2b2-report.md).

**Built.** A device's Rental prices are its catalog item's day rates and
factor table, written through the catalog service; Set up rental price / Use
the existing 'X'; no "Rented out as" picker (D124). Tabs Details · Units ·
Dependencies · Alternatives; the Units list and the Add new item(s) popup,
one `device_unit.created_bulk` event (D125). Dependencies as data and
screens: migration 0026, loops refused with the chain named, the setup hint
with pre-multiplied quantities and origins (D126). Alternatives: migration
0027, ordered, one-directional, the reverse on request (D127). Weight and size
(D128) and one cover picture with a thumbnail, type decided by content
(D129): migration 0028. Booking with any of it is B2c.

**Numbers.** API 3191 passed, 30 skipped (3097 / 30 before); `-m realdb` 1740
(1647); web 957 / 80 files (933 / 80). CI floors **3010 → 3100** and
**1600 → 1690**.

**Flagged.**
- Staff read cost rates in the catalog itself (`catalog.view`); the device
  page hides them. Open (D124).
- Open: the "dependencies changed, review?" notice (D126).
- Stored pictures, like logos, are never deleted; the old key is in the
  audit event.
- Not checked: the popups, tabs and upload in a real browser; a real bucket.

---

## R1 + B2c-1 — crew roles and rates, crew on the calendar

Full report: [`docs/reports/R1-B2c1-report.md`](../reports/R1-B2c1-report.md).

**Built.** A crew person's roles are the catalog's labor items with an own
day rate per role; the effective rate is own, else the item's cost rate per
day; rates only for `budgets.view` (D130, [Guessing]). Matching tags are
offered as roles, one click each; quick add and the CSV import match role
names to labor items and keep the rest as tags; `day_rate` column (D131).
Migration 0029. Crew are added to a strip with every day that is not `off`,
untick days, own call and wrap, scheduled → booked by hand with a note,
declined, cancelled, reopen with a note, Mark selected as booked (D132);
clashes with other strips and unavailability warn, never block; the
availability grid (D133). Migration 0030. Staff see no crew (D134). Screens:
Roles & rates and Not available on the person, the Crew tab's role/rate
filters and Availability view, the strip panel's Crew section and picker,
the strip badge, Project → Crew (where crew are also added and booked, per strip — Mathias, 2026-11-27).

**Numbers.** API 3285 passed, 30 skipped (3191 / 30 before); `-m realdb`
1832 (1740); web 980 / 82 files (957 / 80). CI floors **3100 → 3190** and
**1690 → 1780**.

**Flagged.**
- Every role that sees crew also sees rates today; the rate gate is proven
  on a narrowed matrix and shows only once D111 separates them.
- Crew days do not follow a moved or shortened strip; the next save drops
  days left outside it.
- Not built (D135): gear booking (B2c-2), confirmation by link, call sheet,
  hotels, locations, weather, the budget cost link, travel pay, overtime.
- Not checked: the screens in a real browser.


## B2c-2 — gear bookings: availability, overbooking with alternatives, dependencies

Full report: [`docs/reports/B2c2-report.md`](../reports/B2c2-report.md).

**Built.** Devices are booked on strips with days like crew, `scheduled`
then `booked` by hand, `cancelled` with a note; the words replace §4.5's
"option / confirmed" in the UI (D136). Migration 0031. Availability per day
(`owned − scheduled − booked`, may be negative), the lowest day governing,
cancelled ignored, the edited booking never against itself — one pure module
with seven golden fixtures (D137). Overbooking warns and never blocks: every
save answers with the shortage, who holds the device and the alternatives
with their own availability. `always` dependencies are added with the
device, `ask` ones by popup, one level only; followers recalculate with the
parent's quantity, a dependent edited by hand stops following; removing a
parent asks about its dependents (D138). The overbooking popup: Swap, Book
anyway with a note, Cancel (D139). Strip badge "Gear: 6 booked · 2
scheduled", Project → Gear with the total weight (D140), Gear → Planner on
the planner grid now shared with crew, the device's Bookings tab.

**Numbers.** API 3371 passed, 30 skipped (3285 / 30 before); `-m realdb`
1902 (1832); web 1002 / 83 files (983 / 82). CI floors **3190 → 3270** and
**1780 → 1845**.

**Flagged.**
- Followers follow the parent's quantity only, not later changes of its days
  or status (default); a swap keeps the old dependents.
- The picker covers the strip's first to last day, off days included; the
  warning on save uses the booking's own days.
- Not built (D141): specific units, check-out and return, packing lists,
  kits, sub-renting, prices and documents, revenue and ROI, the
  "dependencies changed, review?" notice, budget lines from bookings.
- Not checked: the screens in a real browser.

## R2 — team members (people with a login) can also be crew

Full report: [`docs/reports/R2-report.md`](../reports/R2-report.md).

**Built.** A login is linked to at most one person contact per company
(`parties.user_id`, migration 0032); linking never merges anything (D142).
Settings → Team (the members page, renamed) gets a Crew column: Not crew /
Crew with role chips / Needs link; **Works as crew** links the one contact
with the login's primary email only when the admin confirms it, or creates
a crew contact from the login (tag "Team"); several matches are a choice
(D143). Members switch themselves on under the new user menu → **My crew
profile** and choose roles, never rates; their roles are self-reported
until an admin confirms (D144). A member whose email is already a contact
gets "A contact with your email already exists. An admin has to connect it
to your login." and the admins a notification (type `team`). Team members
are ordinary crew with a **Team** chip and a Team / Freelance filter (D145);
**My schedule** shows their own bookings only (D146).

**Numbers.** API 3427 passed, 30 skipped (3371 / 30 before); `-m realdb`
1957 (1902); web 1025 / 86 files (1002 / 83). CI floors **3270 → 3325** and
**1845 → 1899**.

**Flagged.**
- "Stop working as crew" is `POST /team/{user_id}/crew/stop`, not the
  prompt's DELETE: the existing no-DELETE guard for crew paths refused it.
- "Needs link" is derived (no link + a primary-email match), not stored.
- The tax advisor has no crew profile (`/me/crew…` is a 404).
- Not built (D147): own "not available" periods, name/email sync, members
  confirming bookings, confirmation by link, pay or timesheets, automatic
  unlink on revoke.
- Not checked: the screens in a real browser.

## L1 — locations, hotels and hospitals as records

Full report: [`docs/reports/L1-report.md`](../reports/L1-report.md).

**Built.** One `locations` table of four kinds — shoot, hotel, hospital,
other — with an address (B1.2 country dropdown), pasted coordinates (both
or neither, six decimals), phone, email, website, emergency phone, access
notes, notes and an on-site contact; archived, never deleted (D148,
migration 0033). Links to maps and directions are built by the API without
a key or a network call (`billing/planning/map_links.py`, D152). A strip has
a location, a day may have its own (effective = the day's, else the
strip's), a strip holds hotels and each crew person's hotel is picked from
them, with a **Route** link (D149, migration 0034). Hotels only for roles
that see crew (D150). A hospital's verification is cleared by an address or
phone change (D151). The old free text stays as "Old text" with **Create
location from this text** (D153). Sidebar **Locations** after Gear.

**Numbers.** API 3564 passed, 30 skipped (3427 / 30 before); `-m realdb`
2056 (1957); web 1050 / 87 files (1025 / 86). CI floors **3325 → 3458** and
**1899 → 1995**.

**Flagged.**
- A strip's or a day's location must be shoot or other; a hotel or a
  hospital there is refused with a sentence.
- With no hotels listed on a strip any hotel is accepted; taking one off
  the list leaves the people already sleeping there unchanged.
- The on-site contact's name is shown only with `parties.view`.
- `POST /locations/coordinates` reads a pasted pair without saving (what
  the form shows back); not in the prompt's list, added so the web never
  parses.
- Not built (D154): weather, nearest hospital, geocoding, static maps,
  several locations per day, call sheet and PDF, CSV import, copying a
  contact's address, travel time, gate codes (never stored).
- Not checked: the screens and the map links in a real browser.

## L1b — locations inside the project, map links, hotel guests, hospitals

Full report: [`docs/reports/L1b-report.md`](../reports/L1b-report.md).

**Built** (Mathias's review of L1, 2026-11-28). Locations live in each
project's **Locations** tab and are re-picked across projects; no sidebar
item (D155). A place has a set of uses — shooting location, hotel, hospital,
restaurant, other — and a strip or day needs the shooting use (D156). Pasted
Google/Apple Maps links fill position, name and address; short share links
are opened once; an OpenStreetMap map view (D157). Hotels list their guests
with their own dates, replacing L1's strip hotels and crew hotel (D158);
booking confirmations as a file or pasted text (D159). Hospitals are found
on OpenStreetMap per group of shooting locations within 30 km and added with
a click (D160). Migration 0035.

**Numbers.** API 3658 passed, 30 skipped (3564 / 30); `-m realdb` 2116
(2056); web 1051 / 87 files (1050 / 87). CI floors **3458 → 3549** and
**1995 → 2053**.

**Flagged.**
- API and web are one commit (`5c90c55`): the regenerated types tie them.
- The server needs outbound HTTPS to the short-link hosts and
  `overpass-api.de`; without it those two say so in a sentence.
- Not checked: the real Google/Apple short links and the real Overpass API
  (local stand-ins only), the screens in a browser.
- Not built (D161): geocoding, confirmation emails forwarded in, reading
  booking details, room prices, static maps for the PDF, travel times.

## D1 — the document design engine, sheet mode

Full report: [`docs/reports/D1-report.md`](../reports/D1-report.md).

**Built** (Mathias, 2026-11-28, from five real call sheets). One design
system for all paper: blocks on a page, a theme, one renderer, the
company's images (D162). Sheet mode: rows on the 12-column grid, rule R1
(fixed blocks share a row, a growing block stands alone), flow and free
containers three levels deep, widths in columns, mm, percent or fill (D163);
fixed blocks never split, tables repeat their header row (D164); the preview
is the PDF's HTML in a sandboxed frame, the PDF preview the exact view
(D165); themes with seven named text styles, blocks override four colours
(D166); automatic and manual titles (D167); no remote URL in rendered HTML,
an allow-list sanitiser, SVG refused, Gotenberg's Chromium restricted to the
page and `data:` (D168); DM Sans, Lora, JetBrains Mono bundled (D169).
Settings → Branding → Design, now on the company's `design.view`; editing
needs `design.edit`. Migration 0036.

**Parts 1–2 came from an unmerged first attempt** (`e600899`, `27f8fc1`,
built on L1): ported here with migration 0035 → 0036 and SCOPE D155–D162 →
D162–D169, read hunk by hunk, re-tested, and their eleven mutations re-run.

**Numbers.** API 3830 passed, 31 skipped (3658 / 30); `-m realdb` 2211, none skipped (2116); web 1091 / 91 files (1051 / 87). CI floors **3549 → 3715** and **2053 → 2144**.

**Flagged.**
- **The Gotenberg container itself reaches the LAN, the API, Redis,
  PostgreSQL and the internet** (measured). The flags stop what Chromium
  loads (observed with a probe), not where the container connects; a network
  of Gotenberg's own is not built (D168, D171).
- On the server, `up -d` recreates Gotenberg (its command changed); check
  `/health/pdf` afterwards.
- Not checked: Gotenberg's restrictions on the server itself, image upload
  in a browser, the staff view in a browser, a touchpad drag or Safari.
- Not built (D171): letter mode, the call sheet's blocks and revisions (C1),
  weather/map/safety/plugs blocks, font upload, per-block fonts, sharing
  between companies, a table of contents.

## CAT-1 — Catalog and Gear become one

Full report: [`docs/reports/CAT1-report.md`](../reports/CAT1-report.md).

**Built** (Mathias, 2026-11-28). A piece of gear is one equipment item; "I
own this" adds the ownership part — the device row, now 1:1 with its item,
which carries the name, category and rates (D172). Migration **0037** gave
every device its own item (categories mapped onto the catalog's, a link to
another company's item ignored, two devices on one item split into
"<name> (2)"), one system audit line per company; the device's name and
category columns stay unused for a later drop (D173). "I no longer own this"
instead of deleting, refused while future bookings hold it (D174). Catalog
tabs Crew & labour · Equipment · Spaces · Other items · Settings, Settings
with a left column (D175); planners for equipment and crew, spaces later
(D176); People on a crew role (D177); `/gear`, `/gear/{id}` and the old
catalog URLs redirect, no Gear in the sidebar (D178). The device-level
`/devices` routes are deprecated.

**Numbers.** API 3882 passed, 31 skipped (3830 / 31); `-m realdb` 2263, none skipped (2211); web 1125 / 93 files (1091 / 91). CI floors **3715 → 3766** and **2144 → 2196**.

**Flagged.**
- The tab lists hide rates without `budgets.view`, but the item API still
  serves them to staff (D73, D175) — open for Mathias.
- Whether the server had two devices on one item is unknown until the SQL
  check in the report runs.
- Not checked: the server, a real browser.
- Not built (D179): a spaces planner, booking items you do not own beyond
  quantity 0, weight/size/picture for non-owned items, dropping the unused
  device columns, merging split devices.

## C1 — the call sheet

Full report: [`docs/reports/C1-report.md`](../reports/C1-report.md).

**Built** (Mathias, 2026-11-26/28). Project → Call sheets: one sheet per
strip and chosen days, from the standard call sheet or a company layout,
holding its own copy of the layout; everything the system knows is resolved
on every render (D180). Overrides marked Edited with Reset (D181), TBD for a
missing time (D182), hidden details removed at resolve time (D183), booked
crew only unless "include scheduled", tentative marked (D184). Release makes
an immutable revision with the stored PDF, the resolved snapshot and change
sentences; the log of downloads and "marked sent" by hand (D185). Unverified
hospitals marked; emergency numbers AT/DE/CH/EU only, [Likely] (D186); en/de
per sheet (D187); `callsheets.view/edit` = owner, admin, producer (D188).
Migration **0038**; seven new D1 blocks; the D1 editor got a sheet mode.

**Numbers.** API 4131 passed, 31 skipped (3882 / 31); `-m realdb` 2366, none skipped (2263); web 1141 / 95 files (1125 / 93). CI floors **3766 → 4008** and **2196 → 2296**.

**Flagged.**
- Two prompt files carry the number 39 (`39-filmbill-D1-…`,
  `39-filmbill-L1b-…`): a known numbering slip, left as it is.
- Emergency numbers were not checked against an official source [Likely].
- Not checked: the server, a real browser, a QR scan, the PDF in a reader.
- Not built (D189): weather and sunrise (C2), e-mail and confirmation links
  (C3), crew viewing their own sheet, a static map image.

## UI2 — item page, item names, pictures, booking rows

Full report: [`docs/reports/UI2-report.md`](../reports/UI2-report.md).

**Built** (Mathias, 2026-12-01). Catalog tabs above the item header (D190).
English item name required, German optional unless the company setting is
`en+de`; one display rule; units the same; CSV `name_en`/`name_de` (D191,
migration **0039**). One picture per item of any kind on its Details tab,
the device's copied over; `GET /health/storage` (D192, migration **0040**).
Step 0: the upload worked — the control only lived on owned equipment's
Ownership tab. Crew and gear on a strip are one row each with a note, a
green check and a red cross (crew: scheduled → declined, booked → cancelled
after asking; gear: always cancelled, dependents still asked), Restore under
"Not on this strip", no checkboxes or bulk button on the screen (D193, D195).
Search-first pickers, at most 8 rows, sorts and filters (D194, D195).

**Numbers.** API 4199 passed, 31 skipped (4131 / 31); `-m realdb` 2420, none skipped (2366); web 1193 / 98 files (1141 / 95). CI floors **4008 → 4074** and **2296 → 2348**.

**Flagged.**
- Recorded, not built: linking bookings and the budget, B3-link (D196).
- Not built (D197): interface translation, bulk actions on screen, several
  pictures per item.
- Not checked: the server, a real browser, 0039/0040 on the server's data.

## UI3 — budget entries, calendar polish, calm planners

Full report: [`docs/reports/UI3-report.md`](../reports/UI3-report.md).

**Built** (Mathias, 2026-12-02). Budgets archived from the overview, four
refusals in sentences, Restore (D198). A cost typed into a line's Ordered or
Spent cell, "+ details", "n entries" with Void; the old dialog behind "Add
another cost…" (D199). Hover explanations after 1 s instead of ⓘ icons, an
info line (D200). The country change as a centred modal; Step 0: it was a
plain panel rendered below the form (D201). Days → **Calendar**, fitting at
1512 × 900 (Booked days ended at 1191 px, now 874 px); the address holds
tabs, views, chips, searches, the strip and the month on every page (D202).
One Day type dropdown + Apply (D203). Crew planner in the calendar's
colours, no numbers, popup, windowed rows (D204). Gear traffic light, the
overbooking popup with dividers, "Gear: n booked · m scheduled" and Book
gear → (D205). My schedule by each day's type (D206). No migration.

**Numbers.** API 4227 passed, 31 skipped (4199 / 31); `-m realdb` 2448, none skipped (2420); web 1259 / 104 files (1193 / 98). CI floors **4074 → 4101** and **2348 → 2375**.

**Flagged.**
- Recorded, not built: time-of-day bookings (D207), several types on one
  day (D208), global search (D209), calendar sync by ICS feed — needs
  FilmBill reachable from the internet, undecided (D210), bookings and the
  budget (D211, D196).
- Not checked: the server, a real browser on the server, Safari.

## M1 — mail you can see

Full report: [`docs/reports/M1-report.md`](../reports/M1-report.md).

**Built** (Mathias, 2026-12-03). The mail log (`mail_log`, migration 0041):
one row per mail sent or not sent, written only by `record_mail` — queued by
the dispatcher under a task id it chooses, sent/failed by the worker with the
server's reply, retries on one row, "could not be queued" when the broker
refuses, `not_sent` with a reason at the API's decision; no body, code, link
or credential; 90 days (D212). Public reset answers identical; reasons only
in the admin log; new routes 404 for non-admins (D213). Reset wording on
Settings → Profile, the admin user note (D214). In effect right now, Use
server defaults, the explicit test result, Mail status, Recent mail (D215).

**Found and fixed.** The reset request told anyone whether an address had a
verified backup address ("Magic code sent…" vs the neutral sentence). Every
mail dispatch resolved to Celery's unconfigured default app in the dispatch
thread and was rescued only by the retry branch (`celery_app.set_default()`).

**Numbers.** API 4255 passed, 31 skipped (4227 / 31; 6 more need Gotenberg or MinIO, absent locally); `-m realdb` 2472 collected (2448); web 1274 / 105 files (1259 / 104). Migration 0041. CI floors **4101 → 4128** and **2375 → 2398**.

**Flagged.**
- No web status page exists; Mail status sits in Settings → Email & SMTP.
- No public forgot-password screen exists; the sentence is on Profile.
- "Sent" is hand-over to the mail server; delivery is Microsoft 365's
  message trace.
- Not checked: the server, a real browser, a real M365/SES send, a live
  worker answering `inspect`.

## E-fixes — hospitals, map import, restaurant bookings, hotel stays, times

Full report: [`docs/reports/E-fixes-report.md`](../reports/E-fixes-report.md).

**Built** (Mathias, 2026-12-03).
* Hospital search (D217): one sentence per cause (cannot connect / busy /
  unreadable), `OVERPASS_URLS` tried in order with one retry, a WARNING log
  line without coordinates, and "Map services" on Settings → Admin.
* Map links (D216, supersedes C2's no-geocoding in part): street,
  postcode, city and country read from the link, and a Nominatim reverse
  lookup for what is missing (only the coordinates leave the server). A
  dialog that never overwrites silently; the distance between positions.
* Restaurant bookings (D218), migration 0042.
* Hotel stays (D219): edited on the crew row, suggested dates, Route both
  ways or a reason.
* Call and wrap (D220): shown with their source; a time equal to the
  inherited one is no override.
* My schedule (D221): links to the project's calendar.

**Numbers.** API 4342 passed, 31 skipped (M1: 4255 / 31); `-m realdb` 2509 (2472); web 1300 / 106 files
(M1: 1274 / 105). CI floors **4128 → 4212** and **2398 → 2434**.

**Flagged.**
- The cause on the server is not known yet. The health line and the
  runbook command name it.
- Restaurant confirmations are now hidden from staff (the hotel rule).
- Not checked: the server, the real Overpass/Nominatim/Google/Apple
  services, a real browser, Safari, 0042 on the server's data.

## Q1 — the quote from a budget

Full report: [`docs/reports/Q1-report.md`](../reports/Q1-report.md).

**Built** (Mathias, 2026-12-02; built 2026-12-04 to 2026-12-07).
* Documents (D222): one generic `documents` table with groups, lines (no
  cost column), adjustments, append-only versions and dispatches;
  migration 0043. Versions share the number.
* Create from the primary or a locked budget (D223): the price side is
  copied and extras are not. Refresh from budget needs a confirmation.
  View modes Lines / Groups only (D224).
* Tax per line from the tax engine; an override needs a reason (D225).
* Finalize (D226): checklist, gap-free number, stored PDF; Q8 confirmed
  and audited. Download is the stored file. Email waits for prompt 54.
* Accept offers the budget lock (D227); decline; withdraw is a flag.
* Permissions (D228); the PDF layout with DIN 5008 Form B [Likely] and
  two new company fields (D229); document texts [Guessing] (D230).
* Web: Documents → Quotes, the project Quotes tab, Create quote on the
  budget sheet, the quote page, Settings → Document texts.

**Found and fixed.** A second Finalize or New version click on the same
quote crashed on a unique constraint: the lock was taken, but the session
returned its stale copy of the row. The row is now read again under the
lock.

**Numbers.** API 4490 passed, 31 skipped (E-fixes: 4342 / 31; 2 more need MinIO, which answers 403 locally); `-m realdb` 2640 (2509); web 1317 / 108 files (1300 / 106). Migration 0043. CI floors **4212 → 4356** and **2434 → 2561**.

**Flagged.**
- Form B positions need a real print; the default texts need Mathias.
- Not checked: the server, a real browser, Safari, 0043 on the server's
  data.

## Q2 — the quote editor you can actually work in

Full report: [`docs/reports/Q2-report.md`](../reports/Q2-report.md).

**Built** (Mathias tested Q1 on 2026-12-08; built 2026-12-08).
* Part 0 (D231): the "×10" sums are the budget's own factor of 10 on those
  lines; the quote copied faithfully and the editor hid the factor. It now
  shows it. Nothing in the budget changed; a read-only server query and the
  open factor question ("billed as N days" vs a multiplier) are for Mathias.
* Delete on drafts with the two-answer question (D232); one walk for editor,
  preview, PDF and engine (D233); add at the end, one request per move,
  up/down/Move to… and a pointer-event drag (D234).
* Add from catalog copies, never links; a shared picker the budget can
  reuse (D235). Quotes without a budget (D236); a budget from a quote, once,
  cost 0 "not planned yet" (D237).
* iPad: a preview that scales, two-row lines below 1140 px, empty groups
  left out of the PDF, same-name fees with their percentage (D238); one
  shared form grid (D239); payment terms as a choice plus text, migration
  0044 (D240).

**Found and fixed by rendering.** The one-row line needed 1118 px, not the
prompt's 900: at 1000 px it ran off the side. Two rows now go on to 1139 px
and names wrap.

**Numbers.** API 4550 passed, 31 skipped (Q1: 4490 / 31; 2 more need MinIO, not running locally); `-m realdb` 2700 (2640); web 1363 / 110 files (1317 / 108). Migration 0044. CI floors **4356 → 4414** and **2561 → 2619**.

**Flagged.**
- Part 0: the "1000m" rows on the server and the factor semantics are
  Mathias's call (both budget work).
- The payment-terms wordings are [Guessing].
- Not checked: the app in a real browser, Safari, the iPad drag, 0044 on the
  server's data.

## Q3 — email a finalized quote

Full report: [`docs/reports/Q3-report.md`](../reports/Q3-report.md).

**Built** (2026-12-08, overnight, approved by Mathias).
* One message to the customer with the quote's stored PDF attached, hash
  checked, sent by the existing mail worker (D242). Cc, an optional blind
  copy, Reply-To the sender, From name the company (D244).
* The Finalize dialog's *After finalizing*: only finalize, download, or write
  the email; finalize is complete first and nothing is sent until Send
  (D243). The composer starts from company wording per language, edited in
  Settings → Company → Document texts (D245).
* A failed mail is never silent: retries, the mail log, the quote's Emails
  list, a notification; only an accepted mail makes the quote *sent* (D246).
  Guards: Send again, double click, 15 MB, 10 recipients, no line breaks
  (D247). The instance log shows the number, not the wording (D248).
* Migration 0045. CI floors **4414 → 4443** and **2619 → 2645**.

**Assumptions to confirm** (all [Guessing] in SCOPE): finalize and send are
two steps; the sender identity; the German and English wording; who may
send; the limits; that the admin log keeps recipients.

**Not checked:** a real Microsoft 365 or SES send, an inbox, the page in a
browser, migration 0045 on the server's data.


## LANG1 — display language (slice 1: infrastructure and shell)

**Built** (2026-12-10).
* A self-built i18n (no dependency): catalogues `en.json` / `de.json`, `useT()`, plurals through `Intl`. One language per user, in Settings → Appearance; cookie plus profile; the server renders the first paint in it (D275).
* Translated: sidebar, top bar and breadcrumbs, user menu, bell, command palette, company switcher, settings navigation, Appearance, dashboard. Every other screen is still English until its slice. `docs/engineering/translating.md` is the how-to.
* No migration, no API change; every request now carries `Accept-Language`.

**Run and observed:** web suite 1486 passed (new: catalogue parity, resolution, provider, Appearance switch, the shell in German); lint and typecheck clean; in a real Chromium against `next dev` with a stand-in API: first paint in German from the cookie and from `Accept-Language`, the switch (cookie, refresh, PATCH body, German sidebar and page), survival of a reload, and a second browser without a cookie adopting the profile's language. Two mutation checks show real FAIL lines.

**Not checked:** Safari, the real API (the stand-in answered `/auth/me/preferences`; the real endpoint stores any key, so a bad `language` value is ignored by the web, not refused), the Docker image.

Sie by default; each person can switch to du (joke question in Appearance, German only), D275.

**Slice 2 — sign-in and first contact** (2026-12-11). Login (all steps incl. two-factor and forced enrolment), setup wizard, invitation, the account-security gate with the reset-address form, the password meter and its rules, backup codes, code boxes; language links under the sign-in card (signed out the cookie is the whole choice). `passwordSubmitBlock` now takes the translator. **Not yet German:** messages the API sends (they show as the server wrote them until the API-messages slice); the zxcvbn finding under the strength bar.

**Slice 3 — profile, two-factor, notifications** (2026-12-11). Profile page, the two-factor settings and the code-confirm dialog, the avatar cropper, the notifications list and the notification settings. `CodeConfirmDialog` takes its default confirm label from the catalogue. Tests: `components/auth/__tests__/profile-german.test.tsx`.

**Slice 4 — projects: list, page shell, overview** (2026-12-11). Project list (filters, columns, status and day-count words, new-project form), the project page header and tab bar, the Overview tab, Delete project, the read-only/no-access notices and the budget notices (`projects-chrome.tsx`), and the shared `DeleteDialog` buttons. `useProjectLabels()` gives screens the status and day-type words; the English maps stay for code without a screen. **Not yet German:** the tabs themselves (Calendar, Crew, Gear, Locations, Call sheets, Budgets, Deliverables) and the Quotes/Invoices tables shown inside a project.

**Slice 5 — quote and invoice lists** (2026-12-11). Documents → Quotes and Invoices pages (tabs, filters, table heads, status words, empty states), the Create/New quote and New invoice dialogs, and the reason sentences (`useQuoteWords()`, `useInvoiceWords()`; the English constants stay for code without a screen). Counts with plural forms use `_one`/`_other` keys (`quotes.extrasNotice`). **Not yet German:** the quote and invoice editors and dialogs (detail screens, lines, email, billing plan), the Overdue and Repeating tabs, payments.

**Slice 6 — the quote screen** (2026-12-11). `quote-detail.tsx`: header, action buttons and their reasons, details form, payment terms, project field, budget/invoice links, totals, history, preview frame; the shared `LanguageSelect`, `Totals` and `ScaledPreview`. Dates in the history follow the interface language (`useIntlLocale`). Keys `quote.*`. **Not yet German:** the quote's line editor (`quote-lines.tsx`), its dialogs (finalize, revise, withdraw, decision), the email composer and mail panel, the billing-plan panel, and the whole invoice screen.

**Slice 7 — the quote dialogs** (2026-12-11). `quote-dialogs.tsx`: Finalize (checklist, number line, earlier-date confirmation), Accept/Decline, Refresh from the budget (what it throws away, with a plural form), Another invoice, Revise, Withdraw, and the shared `ActionDialog` close button. Keys `qd.*`. **Not yet German:** the invoice screen.

**Slice 7b — billing plan, email window, line editor** (2026-12-11). `billing-plan.tsx` (keys `bp.*`), `quote-email.tsx` (keys `qe.*`; the window is shared with invoices, credit notes, reminders and call sheets, so it translates the noun it is given — quote, invoice, credit note, call sheet — and an unknown noun such as `reminder` passes through until its own screen is done; German sentences are gender-neutral: "Dieses Dokument (Angebot) …"), and `quote-lines.tsx` (keys `ql.*`, shared with the invoice editor). `quote-tree.ts` no longer writes sentences itself: `step`, `refusal`, `destinations` and `dropAt` take a `say` function (`t` from `useT`), so the reasons a move is refused read in the person's language; the tests give it the real catalogues. A new line, group or sub-group is created with its name in the interface language ("Neue Position") — content from then on. **Not yet German:** the catalogue picker inside the line editor, the call-sheet callers' own `toHint`/`description` texts.

**Slice 8 — the invoice screen** (2026-12-11). `invoice-detail.tsx` (keys `inv.*`), `invoice-dialogs.tsx` (`ivd.*`: finalize, payment, cancel payment, credit note), `invoice-additions.tsx` (`iva.*`), `overdue-tab.tsx` (`ov.*`; German word for a reminder is "Mahnung"), `recurring.tsx` (`rec.*`; `everyLabel(months, t)` now takes the translate function). Words shared with quotes reuse `quote.*`/`docs.*`/`ql.*`. Credit notes and invoices are both feminine in German, so the shared sentences take a `{noun}` ("Die {noun} wird geladen …"); where the grammar differs (draft invoice vs draft credit note) there are two keys. The heading of a draft is now "Invoice Draft" (was "Invoice Draft invoice"). `PAYMENT_METHOD_LABELS` stays English for code; `useInvoiceWords().method()` is the translated word. The text inside the invoice PDF is the document language (D243), not this.

**Slice 9 — contacts** (2026-12-11). The list (`contacts/page.tsx`, `contacts-table.tsx`, new contact, quick add, crew tab and import, hierarchy) uses `ct.*`; the contact page (`[id]/page.tsx`) uses `cd.*` — `cd.t.*` for the Tax tab, `cd.a.*`/`cd.cp.*` for addresses and phone/email, `cd.bk.*` banking, `cd.rp.*` the side panel. Shared pieces: person-name fields, role picker, team chip; `calendar-dates.ts` `dayLabel`/`monthLabel` now take a locale. Dates on the contact page follow `useIntlLocale()` (22.1.2027 in German). The English side panel says "contact says:" instead of "party says:" (rule 8b). Still English: `crew-availability.tsx` (waits for the calendar slice, which owns the day-type words) and every message the API itself sends.

**Slice 10 — project calendar, Crew and Gear** (2026-12-11). `days-tab.tsx` (`dt.*`), `calendar/calendar-parts.tsx` (`cal.*`), `month-grid.tsx`, `strip-panel.tsx` (`sp.*`), `strip-locations.tsx` (`sl.*`), `strip-crew.tsx` (`sc.*`), `strip-gear.tsx` (`sg.*`), `crew-tab.tsx` (`pc.*`), `gear-tab.tsx` (`pg.*`), `components/shared/inherited-time.tsx` (`it.*`) and the crew planner `contacts/crew-availability.tsx` (`ca.*`). Words used by several files come from one hook, `useCalendarWords()` in `calendar/shared.ts` (day-type names, strip name, the counts line, dates in the person's language); the pure helpers `crewCountsText`, `gearCountsText`, `daysRangeText`, `availabilityLine`, `dayBreakdown`, `pickerAvailability` and `bookingLine` take the translate function. **"Strip" is "Abschnitt" in German** (a proposal; Mathias has not answered). `weekdayLetter` and `dayLabel` take a locale (German weekday letters M D M D F S S). The text the API sends (clash sentences, `detail` of a change) is still English. Still English: the location picker window itself and the traffic-light words (`LIGHT_WORD`) from the catalogue's gear planner, which belong to the catalogue slice.

**Slice 11 — Locations** (2026-12-11). `projects/[id]/locations-tab.tsx` (`pl.*`), `components/locations/location-form.tsx` (`lf.*`), `location-picker.tsx` (`lp.*`), `link-merge-dialog.tsx` (`lm.*`). `usesText`, `usageText` and the new `placeUseWord` take the translate function. Dates in the tab come from `useCalendarWords()`; nights from `sc.nights`. The text the API sends (the refusal of a map link, hospital search errors) is still English.

**Slice 12 — call sheets** (2026-12-11). `components/callsheet/call-sheets-list.tsx` and `call-sheet-editor.tsx` (`cs.*`), `bound-data.tsx` (`cb.*`); `shortDay(iso, locale)`. The layout designer inside the editor (`components/design/*`) stays English until the settings slice. Warnings, change sentences and error `detail` from the API are still English.

**Slice 13 — deliverables and budget list** (2026-12-11). `components/deliverables/deliverables-tab.tsx` (`dl.*`), `projects/[id]/budgets-tab.tsx` (`bl.*`). The budget sheet (`budgets/[budgetId]/*`) is not yet translated.

**Slice 14 — budget screens** (2026-12-11). All of `projects/[id]/budgets/[budgetId]/*` (`bg`, `bf`, `bi`, `bc`, `gl`, `ik`, `iks`, `bt`, `qc`, `bx`, `gp`, `ap`, `bs`, `cost`). Not yet German: the call-sheet layout designer (`components/design/*`), the catalogue picker, company settings, admin.

**Slice 15 — my schedule and my crew profile** (2026-12-11). `my/schedule/page.tsx` (`mys.*`), `my/crew-profile/page.tsx` (`myc.*`); day types via `useProjectLabels()`, dates via the person's locale (English keeps the browser format).

**Slice 16 — catalog list and shared helpers** (2026-12-11). `catalog-chrome.tsx` (`cat.*`), `items-list.tsx` (`cil.*`), `new-item-panel.tsx` (`cnp.*`), `item-name-fields.tsx` (`cnf.*`, `nameProblem` takes `t`), `gear-chrome.tsx` (`gc.*`), `lib/device-counts.ts` (`dc.*`, `deviceCountsSentence(counts, t)`), `gear-planner.tsx` (`gpl.*`, `lightWord`), `components/shared/catalog-picker.tsx` (`cpk.*`). Still English: the item page (`catalog/[id]`), its gear tabs, the Settings pages.

**Slice 17 — the catalog item page, its gear tabs and the Settings pages** (2026-12-11). `catalog/[id]/page.tsx` (`cit.*`), people (`cpp.*`), picture (`cip.*`), ownership (`og.*`), units (`ut.*`, German "Exemplare"), dependencies (`dp.*`), alternatives (`alt.*`), bookings (`bkg.*`), device picker (`dpk.*`); Settings: categories (`cgp.*`), units (`cun.*`), rental factors (`crf.*`), import / export (`cim.*`, `gim.*`) and the engine page (`calc.*`). New `components/shared/code-text.tsx` renders `` `code` `` spans inside a translated sentence. Rows and notices the API sends (an import row's message, a refused move) stay in the API's language until the API-messages slice. Still English: company settings, admin.

**Slice 18 — company settings** (2026-12-11). General (`cg.*`), bank accounts (`ba.*`), accounting (`ac.*`), number series (`ns.*`), document texts (`dtx.*`), team and crew cell (`mb.*`, `tc.*`; `stopSentence(name, result, t)`), audit log (`al.*`), new company (`nc.*`), tax (`tx.*`, three tabs), the country picker's own words (`csel.*`) and `SaveRow` (`settings.saving`, `settings.saved`, `settings.saveChanges`). Country names themselves stay English (the list is shared with the API). Austrian bookkeeping terms (Einnahmen-Ausgaben-Rechnung, Soll-/Ist-Versteuerung) keep their names in both languages. The no-tax kind labels come from the API in both languages and the screen picks the reader's. Still English: Admin, Branding, Design.

**Slice 19 — admin, branding and design in German** (web only, no migration): Admin (users, two-factor, services, mail settings and log), Branding and the Design screen (themes, layouts, editor, blocks). Shared `SlotText`; API-sent names translated web-side in `components/design/words.ts`. Open: API messages in the request's language, then date/number formats.

**Slice 20 — the API's own sentences in German** (API only, no migration): `Accept-Language` read by `core/i18n.py`; German catalogue `core/messages/de.json` (118 sentences: the quote, invoice, Zahlungsplan, recurring and call-sheet refusals and the quote/invoice errors, written without Sie/du); every HTTP error detail and every `*_refusal` goes through it. Everything not in the catalogue stays English. Open: the rest of the API's messages, date/number formats.

**Slice 21 — number formats** (web only): amounts follow the screen's language (German `1.234,50`), set once by `I18nProvider`; planner weekday letters in German.

**Slice 22 — the rest of the shell, and the API's German catalogue grows** (web + API, no migration): error page, not-found page and notification dismiss in German; the catalogue now holds 252 sentences (sign-in, users and admin, contacts, locations, budgets, deliverables, gear and crew planning). `POST /users/invite` answers 409 (was 400) for an address already registered; the bulk-invite dialog counts by status, no longer by the English sentence.

**Assumptions to confirm** ([Guessing]): the German wording; the role names in the company menu.
| HA1 | Hide amounts: a switch in the top bar (web only) | [`92-filmbill-HA1-hide-amounts.md`](92-filmbill-HA1-hide-amounts.md) | this PR | built |
| V3a | Document vault: Documents tab on a contact, send a stored document through the review window (no migration) | [`91-filmbill-V3a-vault-contacts-and-send.md`](91-filmbill-V3a-vault-contacts-and-send.md) | `2f2891a` | done — see SCOPE D340 |
| V3b | Document vault: documents and photos on notes, delete asks first when notes carry a document (migration 0095) | [`93-filmbill-V3b-vault-notes.md`](93-filmbill-V3b-vault-notes.md) | `5c7133e` | done — see SCOPE D342 |
| V4a | Document vault: reminders 60/30/14/7 (migration 0101), view-only cannot download, mail limit 20 MB with approval above 15, notes without a tight limit, virus scan with ClamAV | [`116-filmbill-V4a-vault-answers-and-virus-scan.md`](116-filmbill-V4a-vault-answers-and-virus-scan.md) | `6dc47c4` | done — see SCOPE D365–D369 |
| MF1 | Money flow chart on the finance page, linked from the project (no migration) | [`98-filmbill-MF1-money-flow.md`](98-filmbill-MF1-money-flow.md) | this PR | built |
| MF2 | A line picked from the catalog keeps its category in Finance (no migration) | [`99-filmbill-MF2-picked-line-category.md`](99-filmbill-MF2-picked-line-category.md) | this PR | built |
| PL1 | Planner page: one calendar over the projects a person switches on, month and list (no migration) | [`101-filmbill-PL1-planner-page.md`](101-filmbill-PL1-planner-page.md) | _this PR_ | pending |
| PL2 | Planner: task list across projects, tasks without a project (migration 0096) | [`102-filmbill-PL2-tasks-without-project.md`](102-filmbill-PL2-tasks-without-project.md) | _this PR_ | pending |
| PL3 | Planner: timeline view with a row per project, person or item | [`103-filmbill-PL3-planner-timeline.md`](103-filmbill-PL3-planner-timeline.md) | _this PR_ | pending |
| PL4 | Planner: company entries with people and equipment, counted in availability (migration 0098) | [`104-filmbill-PL4-company-entries.md`](104-filmbill-PL4-company-entries.md) | _this PR_ | pending |
| PL5 | Planner: drag tasks and company entries to another day; tray of undated tasks | [`105-filmbill-PL5-planner-drag.md`](105-filmbill-PL5-planner-drag.md) | _this PR_ | pending |
| YP1 | Company year plan: money in and out per month with a running balance, taxes switch (migration 0099) | [`106-filmbill-YP1-year-plan.md`](106-filmbill-YP1-year-plan.md) | _this PR_ | pending |
| RC1b | Receipts: who paid is required, paid-back tick for own money, net from the picked VAT rate, tax advisor views (migration 0100) | [`111-filmbill-RC1b-receipts-paid-back-vat.md`](111-filmbill-RC1b-receipts-paid-back-vat.md) | _this PR_ | pending |
| CAL2b | CalDAV connect screen: iCloud, Nextcloud, other (discovery, address guard, new password; migration 0102) | [`121-filmbill-CAL2b-caldav-connect.md`](121-filmbill-CAL2b-caldav-connect.md) | _this PR_ | pending |
| RC1c | Receipts: every new upload is virus-scanned (no migration) | [`112-filmbill-RC1c-receipts-virus-scan.md`](112-filmbill-RC1c-receipts-virus-scan.md) | _this PR_ | pending |
| CAL3 | Busy times from a person's own calendar, shown as a warning when booking them (migration 0103) | [`122-filmbill-CAL3-busy-times.md`](122-filmbill-CAL3-busy-times.md) | _this PR_ | pending |
| CAL4 | Import from calendar: pick an upcoming entry to start a new project from (no migration) | [`123-filmbill-CAL4-import-from-calendar.md`](123-filmbill-CAL4-import-from-calendar.md) | _this PR_ | pending |
| C2 | Weather on call sheets from our own Open-Meteo, sunrise and sunset computed locally (D373, migration 0104) | [`131-filmbill-C2-weather.md`](131-filmbill-C2-weather.md) | _this PR_ | pending |
| OT3 | Austrian film overtime: first 2 hours +50 %, then +100 %, night +100 % (D374, migration 0105) | [`132-filmbill-OT3-surcharge-steps.md`](132-filmbill-OT3-surcharge-steps.md) | _this PR_ | pending |
| L2 | Google Maps link beside a shorter OpenStreetMap link, company chooses what call sheets print (D375, migration 0106) | [`133-filmbill-L2-google-maps-links.md`](133-filmbill-L2-google-maps-links.md) | _this PR_ | pending |
| BK1 | Crew and gear bookings follow their strip when it moves, shrinks or is removed; cleanup script for leftovers (D377, no migration) | [`135-filmbill-strip-bookings.md`](135-filmbill-strip-bookings.md) | _this PR_ | pending |
| CS2 | Project call sheets are fill-in forms; one added section can be placed on the preview; overlaps in the designer fixed (D376, no migration) | [`134-filmbill-CS2-call-sheet-form.md`](134-filmbill-CS2-call-sheet-form.md) | _this PR_ | pending |
| UI-T1 | Day form and time fields: German overflow, faint empty hints, typing a time carries on into the minutes (D378, no migration) | [`136-filmbill-UI-time-fields.md`](136-filmbill-UI-time-fields.md) | _this PR_ | pending |
| DD8 | Design page: call sheet layouts in the same list as the documents', columns left to right, "Use this layout for" as lines with language buttons, new layout from a copy (D379, no migration) | [`137-filmbill-DD8-design-page.md`](137-filmbill-DD8-design-page.md) | _this PR_ | pending |
| OT4 | Night, Saturday, Sunday and holiday surcharges, switched per project (D381, migration 0107) | [`139-filmbill-OT4-night-weekend-surcharges.md`](139-filmbill-OT4-night-weekend-surcharges.md) | _this PR_ | pending |
| DD9 | Call sheet layout editor laid out like the document editor: preview right, or below when narrow; add buttons under the page (D380, web only) | [`138-filmbill-DD9-sheet-editor.md`](138-filmbill-DD9-sheet-editor.md) | _this PR_ | pending |
| L2b | Call sheets print two short map links, Google Maps and OpenStreetMap; no pasted long link (D382, migration 0108) | [`140-filmbill-L2b-call-sheet-map-links.md`](140-filmbill-L2b-call-sheet-map-links.md) | _this PR_ | pending |
| OT5 | Surcharges are decided per project only: the 3-day exception is removed (D383, migration 0109) | [`141-filmbill-OT5-no-short-engagement.md`](141-filmbill-OT5-no-short-engagement.md) | _this PR_ | pending |
| DD10 | Layout editor after the first test: used-for on top and usable with unsaved changes, preview follows it (D384, web only) | [`142-filmbill-DD10-layout-editor-after-test.md`](142-filmbill-DD10-layout-editor-after-test.md) | _this PR_ | pending |
| V4c | Document vault: delete a kind of document; documents stay without a kind (D386, migration 0110) | [`117-filmbill-V4c-delete-kinds.md`](117-filmbill-V4c-delete-kinds.md) | `22c470b` | done — see SCOPE D386 |
| UI-S1 | One frame for every settings page; Document texts under Design; Calendars loads after a reload (D385, web only) | [`143-filmbill-UI-settings-frame.md`](143-filmbill-UI-settings-frame.md) | _this PR_ | pending |
| UI-S2 | The foot of the sidebar is a Settings entry instead of a second user button (D387, web only) | [`144-filmbill-UI-sidebar-settings.md`](144-filmbill-UI-sidebar-settings.md) | _this PR_ | pending |
| FIX | Calendar entries (dashboard widget and Planner) open the project on its Kalender tab instead of "page not found" (no migration) | [`147-filmbill-FIX-calendar-links.md`](147-filmbill-FIX-calendar-links.md) | _this PR_ | pending |
| UI-S3 | Stop picker beside the project name, number at the far right (D388, web only) | [`145-filmbill-UI-stop-picker-beside-title.md`](145-filmbill-UI-stop-picker-beside-title.md) | _this PR_ | pending |
| DD11 | Editor tidy-up: smaller "used for", logo popup with a window on the picture, no gap before the preview (D389) | [`146-filmbill-DD11-editor-tidy.md`](146-filmbill-DD11-editor-tidy.md) | _this PR_ | pending |
