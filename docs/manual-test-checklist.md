# FilmBill manual test checklist

For a full click-through on the test server (web `http://192.168.1.100:3100`). Tick each line, write what you saw next to anything that does not match. A new section is added for every feature that is merged.

**How to read it.** *Do* is what you click or type. *Expect* is what should happen. Something that does not match is a bug; send me the line number and a screenshot.

**Written from the code, not from a browser.** Claude wrote this from the source and the automated tests; nobody has clicked through it on a real screen yet. Expect some wording to differ slightly.

**Before you start**
- Use a test company, or at least test customers. Do not email a real customer: Settings → Email sends through whatever mail account is set up there. Use your own address as the customer's email.
- Have one customer (a Contact) with an email address, one project with a few production days in the calendar, and one budget with a few lines.
- After a server update, reload the browser page once (Ctrl+Shift+R).

---

## 1. Login and account
- [ ] 1.1 Open the web address. *Expect* the login page, no error.
- [ ] 1.2 Log in with a wrong password. *Expect* a clear message, no login.
- [ ] 1.3 Log in correctly. *Expect* the dashboard.
- [ ] 1.4 (If 2FA is on for you) log out and in again. *Expect* a code prompt; a wrong code is refused with a message.
- [ ] 1.5 Open the profile menu → Settings → Profile. *Expect* your name and email; saving a change works.
- [ ] 1.6 "Forgot password" with your own address. *Expect* a message that a mail was sent. (Over the Cloudflare address the mail may not arrive; see the server notes.)
- [ ] 1.7 Switch company in the company switcher (if you have more than one). *Expect* the lists change to that company's data; nothing from the other company stays visible.

## 2. Layout and navigation
- [ ] 2.1 Sidebar order. *Expect* Dashboard, Projects, Quotes, Invoices, Catalog, Contacts, with no section headings.
- [ ] 2.2 Open each item. *Expect* every page loads without an error box.
- [ ] 2.3 Open an old address `/parties`. *Expect* it redirects to `/contacts`.
- [ ] 2.4 Resize the window narrow (iPad width). *Expect* the quote and invoice pages stay usable, nothing runs off the screen.
- [ ] 2.5 Click the bell (notifications). *Expect* a popup list.

## 3. Contacts
- [ ] 3.1 Contacts → add an organisation with an email address and a VAT ID. *Expect* it appears in the list.
- [ ] 3.2 Open it, add a second email address with a label. *Expect* both are shown.
- [ ] 3.3 Add a person inside the organisation. *Expect* the person is listed under it.

## 4. Quotes: make and edit
- [ ] 4.1 Quotes → **New quote** → choose the customer, no project. *Expect* a draft quote with no number, "Draft" status.
- [ ] 4.2 Add a line (name, quantity, unit, price). *Expect* totals (net, VAT, gross) appear and are right.
- [ ] 4.3 Add a line from the catalog (pick option). *Expect* name and price come from the catalog item.
- [ ] 4.4 Add a group, move a line into it, move it up and down. *Expect* the order holds after reload.
- [ ] 4.5 Add a discount (percent) as an adjustment. *Expect* totals change; remove it, totals return.
- [ ] 4.6 Remove a line. *Expect* it disappears and totals update.
- [ ] 4.7 Change the language to the other one. *Expect* the preview on the right changes language.
- [ ] 4.8 Click **Draft PDF**. *Expect* a PDF with the DRAFT mark and no number.
- [ ] 4.9 Quote made from a project's budget (Project → Budget → create quote). *Expect* the lines match the budget and no internal cost is visible on the quote or the PDF.
- [ ] 4.10 Reload the page. *Expect* every change you made is still there.

## 5. Quotes: finalize, send, decide
- [ ] 5.1 **Finalize…** → check the checklist in the dialog. *Expect* blocking items (if any) named in plain words; finalize is off until they are fixed, with the reason shown.
- [ ] 5.2 Finalize. *Expect* a number like AN-2026-0001, status "Finalized", the lines can no longer be edited, and the reason is shown.
- [ ] 5.3 **Download PDF**. *Expect* the PDF with the number. Open it a second time; the file is identical to the first.
- [ ] 5.4 **Mark as sent** with a note. *Expect* status "Sent" and a line in the history.
- [ ] 5.5 **Send via email…** (see section 6).
- [ ] 5.6 **Mark as accepted**. *Expect* status "Accepted". If the quote belongs to a budget, you are asked whether to lock the budget.
- [ ] 5.7 On another finalized quote: **Mark as declined**, and **Withdraw** with a reason. *Expect* each state is shown, and a withdrawn quote cannot be emailed (button off with a reason).
- [ ] 5.8 **New version** on a finalized quote. *Expect* a separate **draft** quote, no number yet, subject ending in "V2", all lines copied; the original is unchanged. Finalize the new one: it takes the next number in the series, with no gap.
- [ ] 5.9 Numbers. Finalize three quotes in a row. *Expect* three consecutive numbers.

## 6. Emailing a quote
- [ ] 6.1 On a finalized quote click **Send via email…**. *Expect* a window with the customer's email already there as a bubble with a small ×, a subject, a text and the PDF's file name and size.
- [ ] 6.2 Type another address, press Enter. *Expect* a second bubble. Type a third followed by a comma. *Expect* a third bubble. Click the × on the first. *Expect* it is removed (the preselected one can be removed too).
- [ ] 6.3 Remove all bubbles. *Expect* Send is off and says "Add at least one address in To."
- [ ] 6.4 Put your own address in, edit the subject, tick "Send me a copy", click **Send**. *Expect* the window closes and an "Emails" panel on the quote shows "Waiting to send…", then "Accepted by the mail server".
- [ ] 6.5 Check your inbox. *Expect* one mail from the company's name, your subject and text, the PDF attached. The PDF is the same as the one you downloaded in 5.3.
- [ ] 6.6 Quote status. *Expect* "Sent".
- [ ] 6.7 Open **Send via email…** again. *Expect* "Already emailed to … on …" and Send is off until you tick "Send again".
- [ ] 6.8 Settings → Company → **Document texts**. Change the English email subject for quotes, save, open the composer again. *Expect* the new subject.
- [ ] 6.9 Break the mail on purpose (a wrong address that the server refuses, or switch the mail setting off). *Expect* the Emails panel shows "Not sent" with the reason, and a notification appears in the bell. The quote status does not change.
- [ ] 6.10 Settings → Admin → Mail log (instance admin). *Expect* the mail is listed with the number, not with your subject or text.
- [ ] 6.11 Press **Finalize…** on a draft and choose "write the email" after finalizing. *Expect* the quote is finalized first and the composer opens next; closing the composer sends nothing.

## 7. Invoices
- [ ] 7.1 Invoices → **New invoice** (free, with a customer and optionally a project). *Expect* a draft with no number.
- [ ] 7.2 On a finalized quote click **Create invoice**. *Expect* a draft invoice with the same lines and the same totals as the quote, and a link back to the quote. Making a second one from the same quote shows a warning about billing twice.
- [ ] 7.3 Edit lines on the draft invoice. *Expect* the same editor as the quote; the quote is not changed.
- [ ] 7.4 The Details layout. *Expect* the same field order on quote and invoice (Customer, Project, Show, Subject, Valid until / Due date, Your reference, Service from, Service until, Contact) and Language at the right end of the button row.

### Service date
- [ ] 7.5 Invoice from a quote that has its own service period. *Expect* those dates are filled in.
- [ ] 7.6 Invoice from a quote without a period, in a project with calendar days. *Expect* the project's first and last active day.
- [ ] 7.7 Free invoice in a project. *Expect* the project's window; one day gives one date.
- [ ] 7.8 Free invoice with no project. *Expect* today's date and a yellow note saying FilmBill used today's date.
- [ ] 7.9 In case 7.8 click **Finalize…**. *Expect* the dialog asks you to tick that you confirm the service date, and Finalize stays off until you do, with the reason shown. Typing a service date yourself removes the note and the tick.

### Finalize and PDF
- [ ] 7.10 **Finalize…** the invoice. *Expect* the checklist, the date, the due date (from the customer's payment terms, or typed). Finalizing with a due date before the invoice date is refused with a message.
- [ ] 7.11 After finalizing. *Expect* a number AR-2026-0001, the PDF with the payment request sentence ("Bitte überweisen Sie den Betrag bis …"), the due date, "Bezug Angebot" if it came from a quote.
- [ ] 7.12 Backdate the invoice date before the last invoice's date. *Expect* a confirmation is required and is logged.
- [ ] 7.13 Finalized invoice cannot be edited; the reason is shown.

### Payments
- [ ] 7.14 **Record payment** with a part amount, today's date. *Expect* status "Part paid", Paid and Open amounts update.
- [ ] 7.15 Record the rest. *Expect* "Paid", Open is 0.00, Record payment turns off with the reason "paid in full".
- [ ] 7.16 Try a date in the future. *Expect* it is refused with a message (payments cannot be dated ahead).
- [ ] 7.17 Try an amount above what is open. *Expect* it is refused.
- [ ] 7.18 **Void** a payment with a reason. *Expect* it is struck through, Open goes back up, the status follows.
- [ ] 7.19 An invoice with a due date in the past and still open. *Expect* it shows "Overdue" in the list.

### Credit notes
- [ ] 7.20 On a finalized invoice click **Create credit note**, enter a reason. *Expect* a draft credit note with every line negative, and a link to the invoice.
- [ ] 7.21 Only one draft credit note per invoice: try to make a second while the first is a draft. *Expect* a refusal with a message.
- [ ] 7.22 Finalize the credit note. *Expect* a number KR-2026-0001 from its own series, a PDF that says "Korrektur zu Rechnung …" with the reason.
- [ ] 7.23 Credit the full amount. *Expect* the invoice shows "Cancelled", nothing open. Try to credit more than what is left. *Expect* a refusal.
- [ ] 7.24 Invoices list → tab **Credit notes**. *Expect* it is listed.
- [ ] 7.25 **Copy as new draft** on the cancelled invoice. *Expect* a new draft invoice with the same lines, to re-issue.
- [ ] 7.26 Numbers. *Expect* invoice numbers have no gap, credit-note numbers have no gap.
- [ ] 7.27 Service period, quote first. Make a quote in a project with **no calendar days**, type a service period on it, finalize it. Then add production days to the project's calendar. Create the invoice from the quote. *Expect* the invoice has the quote's period.
- [ ] 7.28 Service period, calendar first. In a project that **already has** calendar days, make a quote, type a different service period, finalize, create the invoice. *Expect* the invoice has the project's calendar dates, not the quote's.

## 8. Emailing an invoice or credit note (new, I2)
- [ ] 8.1 On a finalized invoice click **Send via email…**. *Expect* the composer with the customer's address as a bubble, the subject "Rechnung AR-… – project" (or English), a text with the payment sentence, and the PDF named AR-….pdf. The title says "Email invoice AR-…".
- [ ] 8.2 With a due date set, *Expect* the text names it. With the payment terms blank (no due date) *Expect* the sentence has no date and no "bis ." left over.
- [ ] 8.3 Send it to your own address. *Expect* the Emails panel on the invoice goes Waiting → Accepted; the mail has the invoice PDF attached; the invoice status becomes "Sent" (a payment status such as "Part paid" still wins in the list).
- [ ] 8.4 Open the composer again. *Expect* "Already emailed …" and Send off until "Send again" is ticked. The message says "invoice".
- [ ] 8.5 Same on a finalized **credit note**: title "Email credit note KR-…", subject "Gutschrift KR-…", no due date in the text, PDF named KR-….pdf.
- [ ] 8.6 A draft invoice. *Expect* no Send button (a draft has no stored PDF).
- [ ] 8.7 Log in as someone who may only view invoices (accountant). *Expect* Send is off with the reason "Changing invoices needs the invoice editing permission…".
- [ ] 8.8 A failed send on an invoice. *Expect* "Not sent" with the reason, a notification whose link opens the invoice, status unchanged.
- [ ] 8.9 Settings → Company → **Document texts**. *Expect* three groups: Quotes, Invoices, Credit notes, each with intro, closing, email subject and email text in German and English.
- [ ] 8.10 Change the invoice's German email subject to `Ihre Rechnung {number}, fällig {due_date}`. *Expect* the preview under the box fills the number and a date; the variables list under the invoice email boxes includes `{due_date}` and `{payment_request}`; the quote boxes do not show `{due_date}`. Save, open an invoice's composer, *Expect* the new subject. Empty the box and save: the built-in text returns.
- [ ] 8.11 Changing the invoice wording does not change the quote wording (open a quote composer).

## 9. Permissions and company separation
- [ ] 9.1 Log in as a user with the accountant role. *Expect* they can read invoices and record payments but cannot edit lines or send mail.
- [ ] 9.2 Log in as a user from another company, paste an invoice address from the first company. *Expect* a "not found" page, not the invoice.

## Updating the test server before you start
Run on the TrueNAS server, one command per line (build and up are always two separate commands):
```
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src
git pull
sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 build --no-cache
sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 up -d
```
The database migration, if the release has one, runs by itself when the api starts.

## 10. Quick checks after any server update
- [ ] 10.1 Reload with Ctrl+Shift+R, log in, open one quote and one invoice. *Expect* both load with their preview.
- [ ] 10.2 Open Settings → Company → Audit log. *Expect* entries for what you just did (email queued, finalized, payment recorded).

## 11. Billing in parts (new, P3)
Use a finalized quote with a total of a few thousand euros, ideally with lines at two different VAT rates.
- [ ] 11.1 Open the finalized quote. *Expect* a box **Bill in parts** with a button **Set up…**. On a draft quote *Expect* no box.
- [ ] 11.2 Click **Set up…**. *Expect* two rows: "Anzahlung 50 %" (50 %) and "Schlussrechnung" (the rest, no percentage field).
- [ ] 11.3 Change 50 to 30 and click **Save plan**. *Expect* the plan is listed with the amounts the server worked out, and "Create invoice" on the first step only (the second says "Make … first").
- [ ] 11.4 Click **Add an invoice**, then type shares that add up to 100 or more. Save. *Expect* a refusal in plain words that says what to change. Type a text instead of a number. *Expect* "… is not a number".
- [ ] 11.5 Remove the extra row, save again. Click **Change plan** and **Remove plan**. *Expect* both work while no invoice exists.
- [ ] 11.6 Click **Create invoice** on the first step. *Expect* you land on a draft invoice with a banner "Invoice of a billing plan: …, from quote …", all quote lines, a "Whole service" block and "This invoice bills 30 % of the service". The lines cannot be edited and say why.
- [ ] 11.7 Draft PDF. *Expect* the title "Anzahlungsrechnung", every quote line at 100 %, the share, the totals of this invoice.
- [ ] 11.8 On the quote, step two. *Expect* "Create invoice" is off and says to make (or finalize) the first one first.
- [ ] 11.9 Click **Discard this draft** on the invoice. *Expect* you are back on the quote, step one is free again. Create it again. Finalize it (set the service date). *Expect* a number AR-… and no discard button.
- [ ] 11.10 Create the second invoice. *Expect* the whole service, then "Less AR-… (Anzahlung)" with the amount, then "This invoice bills what is left". Net, VAT and gross of both invoices add up to the quote's net, VAT and gross (add them with a calculator, per VAT rate).
- [ ] 11.11 Final invoice PDF. *Expect* the title "Schlussrechnung" and a block of earlier invoices with number, date, net and VAT.
- [ ] 11.12 Try **Create credit note** on the first (finalized) invoice while the final invoice exists. *Expect* it is off, with the reason naming the final invoice.
- [ ] 11.13 Credit the final invoice, finalize the credit note. *Expect* its totals are exactly the minus of the invoice and its lines cannot be edited. Now credit the first invoice. *Expect* it works.
- [ ] 11.14 On the quote, **Create invoice** (single invoice) while a plan exists. *Expect* a refusal that says to use the plan or remove it first.
- [ ] 11.15 Log in as a reader without invoice editing. *Expect* "Set up…" and "Create invoice" are off with the permission message.
- [ ] 11.16 Log in as a user of another company and open the plan address of the first company's quote. *Expect* "not found".

---

*Sections for later builds are added below as they are merged.*
