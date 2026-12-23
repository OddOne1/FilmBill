# Backlog from Mathias's test notes

From the first click-through of `docs/manual-test-checklist.md` (2026-12-10). One line per item: what was said, what we think it is, state. His own annotated copy is on the branch `mathias-test-notes` (never merged).

## Bugs and mismatches
| # | Said | Reading | State |
|---|---|---|---|
| B1 | Invoices list: only the first cell opens an invoice, quotes and projects open from the whole row. | Inconsistent list rows. | done, to test (12.1) |
| B2 | Removing one address bubble removes all of them (6.3). Repeated 2026-12-10: two bubbles, the second added with Enter, a click on its × removed both. | **Not reproduced** in Chromium with a real browser harness (Enter, then ×, then blur: only the clicked one goes). Safari is not available here. Bubbles now also form on blur, on , or ; and after 5 s idle. **Not reproduced:** the chips pass real pointer-event tests (remove one of three, with and without typed text). Needs exact steps and browser. | open, needs repro |
| B3 | A mail to a wrong address still says "Accepted by the mail server" (6.9, 6.10, 8.8). | Expected: Microsoft 365 accepts the message and bounces it later (D246). "Accepted" is not "delivered". A real failure is made by a wrong SMTP password or the mail setting off. Bounce handling is a separate feature. Checklist wording fixed. | explained |
| B4 | Pages feel slow (2.2). | Not measured. | open, needs which pages |

## Wanted changes
| # | Said | State |
|---|---|---|
| W1 | A second invoice from the same quote: the warning is too small. A popup with: create another, cancel, go to the existing invoice. | done, to test (12.2) |
| W2 | A payment above what is open should be allowed with a reason (rounding, currencies). | done, to test (12.3), D267 |
| W3 | Edit a finalized quote afterwards (a mistake found right after). | **Built as Revise** (D266): same number, version 2, version 1 kept. Refused after an invoice, a plan or an acceptance. | done, to test |
| W4 | Variables like `{number}` in Document texts as clickable buttons that insert at the cursor. | done, to test (12.4); chips are also draggable |
| W5 | Document texts: a German/English toggle per document type; later a Call sheet preset. | toggle done, to test (12.5); the Call sheet preset waits for call-sheet texts |
| W6 | A 0 € invoice with one 0 € line is allowed. | Warning at finalize, never a block. | done, to test (12.6), D267 |
| W7 | Settings: pages as wide as the window; Company + Bank accounts and Accounting + Tax as tabbed groups; Security into Admin; Admin in tabs. | open |
| W8 | Preview-and-send window with Download, Print, Send after finalizing. | quotes, invoices and credit notes **done, to test** (13.x, D268); call sheets **done, to test** (17.x, D274); equipment and rental lists do not exist as documents yet |

## Not bugs (the checklist said it badly)
* "Void a payment" is the button **Cancel payment** on the payment's row. "Cancel an invoice" is **Create credit note** for the full amount. An invoice dated in the past is made with the **Invoice date** in the Finalize dialog (an earlier date than the last invoice asks for a confirmation). The checklist now says so.
* 7.27 and 7.28 (service period) and the permission and billing-plan lines are still to be tested.

## Later: other ways to reach crew (parked 2026-12-18)
Parked by Mathias when the crew confirm links were designed (`docs/design/crew-confirm-links.md`): email and **Copy link / Copy message** come first; the producer can paste the link into any messenger by hand.

| # | Idea | Why it waits | State |
|---|---|---|---|
| L1 | **SMS** to crew with their confirm link and approved call sheets. | A paid SMS API (Twilio and similar) is proprietary and breaks the open-source rule. The open-source route is a spare Android phone with a SIM running a self-hosted SMS gateway app (Apache-2.0 [Likely]); in its private server mode wake-ups still go through the vendor's push service [Likely], which needs a decision under the rule, and carriers may throttle bulk text [Guessing]. | parked |
| L2 | **WhatsApp** messages to crew. | The only official route is Meta's WhatsApp Business Platform: proprietary API, business verification, approved templates, per-conversation fees [Likely], so it breaks the rule. Open-source reverse-engineered libraries break WhatsApp's terms and get numbers banned [Likely]. Copy message covers the manual use. | parked |
| L3 | **Automatic reminders** to crew who were asked and have not answered. | Wanted by Mathias for the future, not now (2026-12-23). Today the producer presses **Remind** on the crew tab. To decide when it is built: after how long, how often, and until when. | later |

## Later: purchasing and supplier costs (design 2026-12-20)
Designed in `docs/design/purchasing-and-actuals.md` after a review of Saturation.io's features (Mathias, 2026-12-20). In scope, in this order: purchase orders that set money aside (PO1), a receipts inbox with a phone capture page (RC1), opt-in approvals (AP1), optional bank statement upload (BK1), receipt reading (RC2), opt-in coding rules (CR1). Parked or dropped:

| # | Idea | Why |
|---|---|---|
| P1 | **SEPA credit-transfer file** for paying approved supplier bills. | Dropped by Mathias: without a bank connection there is no need. |
| P2 | **Live bank connection.** | Not against it in principle, but keeping it and its legal rules current is a burden, and the providers' interfaces are proprietary. Statement file upload replaces it. |
| P3 | **Drawn approval-flow canvas and three-way matching** (order, receiving report, invoice). | Heavy; the rule table comes first. |
| P4 | **MCP server** (point an AI at the workspace). | Opt in only and self-hosted, since the data is financial; later. |
