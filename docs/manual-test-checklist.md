# FilmBill manual test checklist

For a full click-through on the test server (web `http://192.168.1.100:3100`). Tick each line, write what you saw next to anything that does not match. A new section is added for every feature that is merged.

**Trimmed 2026-12-10.** This list holds only what changed since the evening of 2026-12-08: quote emailing, invoices and credit notes, the service date rules, the new quote and invoice layout and sidebar, invoice emailing, billing in parts and the service-period priority. Older, unchanged areas (login, contacts, editing a quote, finalizing and deciding a quote) were taken out; they are in the git history of this file if you ever want them back. When a feature changes an old area, its lines come back here.

**How to read it.** *Do* is what you click or type. *Expect* is what should happen. Something that does not match is a bug; send me the line number and a screenshot.

**Written from the code, not from a browser.** Claude wrote this from the source and the automated tests; nobody has clicked through it on a real screen yet. Expect some wording to differ slightly.

**Before you start**
- Use a test company, or at least test customers. Do not email a real customer: Settings → Email sends through whatever mail account is set up there. Use your own address as the customer's email.
- Have one customer (a Contact) with an email address, one project with a few production days in the calendar, and one budget with a few lines.
- After a server update, reload the browser page once (Ctrl+Shift+R).

---

## 2. Layout and navigation (changed: sidebar and page layout)
- [x] 2.1 Sidebar order. *Expect* Dashboard, Projects, Quotes, Invoices, Catalog, Contacts, with no section headings.
- [x] 2.2 Open each item. *Expect* every page loads without an error box. ***(Works but some are a bit slower) (On invoices tab, the invoices can still only be opened with the first line item, not with the whole row, like we can for quotes and projects)***
- [x] 2.4 Resize the window narrow (iPad width). *Expect* the quote and invoice pages stay usable, nothing runs off the screen.

## 5. Quotes: new version (changed)
- [x] 5.8 **New version** on a finalized quote. *Expect* a separate **draft** quote, no number yet, subject ending in "V2", all lines copied; the original is unchanged. Finalize the new one: it takes the next number in the series, with no gap. ***( I want to be able to edit a finalized quote afterwards, because soemtimes people might finalize something and then realize a mistake, they just want to quickly fix)***

## 6. Emailing a quote
- [x] 6.1 On a finalized quote click **Send via email…**. *Expect* a window with the customer's email already there as a bubble with a small ×, a subject, a text and the PDF's file name and size.
- [x] 6.2 Type another address, press Enter. *Expect* a second bubble. Type a third followed by a comma. *Expect* a third bubble. Click the × on the first. *Expect* it is removed (the preselected one can be removed too).
- [x] 6.3 Remove all bubbles. *Expect* Send is off and says "Add at least one address in To." (***When Removing one bubble it removes all bubbles not just the one i want to remove. The Send button is deactivated though, so that's good)***
- [x] 6.4 Put your own address in, edit the subject, tick "Send me a copy", click **Send**. *Expect* the window closes and an "Emails" panel on the quote shows "Waiting to send…", then "Accepted by the mail server".
- [x] 6.5 Check your inbox. *Expect* one mail from the company's name, your subject and text, the PDF attached. The PDF is the same as the one **Download PDF** gives on the quote.
- [x] 6.6 Quote status. *Expect* "Sent".
- [x] 6.7 Open **Send via email…** again. *Expect* "Already emailed to … on …" and Send is off until you tick "Send again".
- [x] 6.8 Settings → Company → **Document texts**. Change the English email subject for quotes, save, open the composer again. *Expect* the new subject.
- [x] 6.9 Break the mail on purpose (a wrong address that the server refuses, or switch the mail setting off). *Expect* the Emails panel shows "Not sent" with the reason, and a notification appears in the bell. The quote status does not change. ***(i tried off@oddone.at instead of office@oddone.at and the system still says it was accepted by the server)***
- [x] 6.10 Settings → Admin → Mail log (instance admin). *Expect* the mail is listed with the number, not with your subject or text. ***(The try to make the mail fail ended up witha report that says: Accepted by the mail server)***
- [x] 6.11 Press **Finalize…** on a draft and choose "write the email" after finalizing. *Expect* the quote is finalized first and the composer opens next; closing the composer sends nothing.

## 7. Invoices 
- [x] 7.1 Invoices → **New invoice** (free, with a customer and optionally a project). *Expect* a draft with no number. ***(A invoice with 0€ is allowed by the system as long as it has a singular line item even if that item is also 0€. Invoices sent out look alright)***
- [x] 7.2 On a finalized quote click **Create invoice**. *Expect* a draft invoice with the same lines and the same totals as the quote, and a link back to the quote. Making a second one from the same quote shows a warning about billing twice. ***(The warning needs to be bigger, otherwise it will get lost. maybe there is already a popup when creating a second invoice from a quote where users can either accept and create a new one, cancel the operation or go directly to the previously created invoice)***
- [x] 7.3 Edit lines on the draft invoice. *Expect* the same editor as the quote; the quote is not changed.
- [x] 7.4 The Details layout. *Expect* the same field order on quote and invoice (Customer, Project, Show, Subject, Valid until / Due date, Your reference, Service from, Service until, Contact) and Language at the right end of the button row.

### Service date ( I don't know what a "Free" invoice is in your head)
- [x] 7.5 Invoice from a quote that has its own service period. *Expect* those dates are filled in.
- [x] 7.6 Invoice from a quote without a period, in a project with calendar days. *Expect* the project's first and last active day.
- [ ] 7.7 Free invoice in a project. *Expect* the project's window; one day gives one date.
- [ ] 7.8 Free invoice with no project. *Expect* today's date and a yellow note saying FilmBill used today's date.
- [ ] 7.9 In case 7.8 click **Finalize…**. *Expect* the dialog asks you to tick that you confirm the service date, and Finalize stays off until you do, with the reason shown. Typing a service date yourself removes the note and the tick.

### Finalize and PDF
- [x] 7.10 **Finalize…** the invoice. *Expect* the checklist, the date, the due date (from the customer's payment terms, or typed). Finalizing with a due date before the invoice date is refused with a message.
- [x] 7.11 After finalizing. *Expect* a number AR-2026-0001, the PDF with the payment request sentence ("Bitte überweisen Sie den Betrag bis …"), the due date, "Bezug Angebot" if it came from a quote.
- [x] 7.12 Backdate the invoice date before the last invoice's date. *Expect* a confirmation is required and is logged.
- [x] 7.13 Finalized invoice cannot be edited; the reason is shown.

### Payments
- [x] 7.14 **Record payment** with a part amount, today's date. *Expect* status "Part paid", Paid and Open amounts update.
- [x] 7.15 Record the rest. *Expect* "Paid", Open is 0.00, Record payment turns off with the reason "paid in full".
- [x] 7.16 Try a date in the future. *Expect* it is refused with a message (payments cannot be dated ahead).
- [x] 7.17 Try an amount above what is open. *Expect* it is refused. ***(There needs to be an allow function where people can say there was a reason for a higher amount, like a rounding error beween different currencies e*tc*****.)***
- [ ] 7.18 **Void** a payment with a reason. *Expect* it is struck through, Open goes back up, the status follows. ***(I have no idea how or where I can void a payment!)***
- [ ] 7.19 An invoice with a due date in the past and still open. *Expect* it shows "Overdue" in the list. ***(Cannot be tested right now since i can't create an invoice with a date in the past)***

### Credit notes
- [x] 7.20 On a finalized invoice click **Create credit note**, enter a reason. *Expect* a draft credit note with every line negative, and a link to the invoice.
- [x] 7.21 Only one draft credit note per invoice: try to make a second while the first is a draft. *Expect* a refusal with a message.
- [x] 7.22 Finalize the credit note. *Expect* a number KR-2026-0001 from its own series, a PDF that says "Korrektur zu Rechnung …" with the reason.
- [x] 7.23 Credit the full amount. *Expect* the invoice shows "Cancelled", nothing open. Try to credit more than what is left. *Expect* a refusal. ***(Full amount credit worked, no error message, crediting more is refused)***
- [x] 7.24 Invoices list → tab **Credit notes**. *Expect* it is listed.
- [x] 7.25 **Copy as new draft** on the cancelled invoice. *Expect* a new draft invoice with the same lines, to re-issue. ***(I have no idea how to cancel or void an invoice!)***
- [x] 7.26 Numbers. *Expect* invoice numbers have no gap, credit-note numbers have no gap.
- [ ] 7.27 Service period, quote first. Make a quote in a project with **no calendar days**, type a service period on it, finalize it. Then add production days to the project's calendar. Create the invoice from the quote. *Expect* the invoice has the quote's period. ***(Needs to be tested later due to insoficiant time)***
- [ ] 7.28 Service period, calendar first. In a project that **already has** calendar days, make a quote, type a different service period, finalize, create the invoice. *Expect* the invoice has the project's calendar dates, not the quote's. ***(Needs to be tested later due to insoficiant time)***

## 8. Emailing an invoice or credit note (new, I2)
- [x] 8.1 On a finalized invoice click **Send via email…**. *Expect* the composer with the customer's address as a bubble, the subject "Rechnung AR-… – project" (or English), a text with the payment sentence, and the PDF named AR-….pdf. The title says "Email invoice AR-…".
- [x] 8.2 With a due date set, *Expect* the text names it. With the payment terms blank (no due date) *Expect* the sentence has no date and no "bis ." left over.
- [x] 8.3 Send it to your own address. *Expect* the Emails panel on the invoice goes Waiting → Accepted; the mail has the invoice PDF attached; the invoice status becomes "Sent" (a payment status such as "Part paid" still wins in the list).
- [x] 8.4 Open the composer again. *Expect* "Already emailed …" and Send off until "Send again" is ticked. The message says "invoice".
- [x] 8.5 Same on a finalized **credit note**: title "Email credit note KR-…", subject "Gutschrift KR-…", no due date in the text, PDF named KR-….pdf.
- [x] 8.6 A draft invoice. *Expect* no Send button (a draft has no stored PDF).
- [ ] 8.7 Log in as someone who may only view invoices (accountant). *Expect* Send is off with the reason "Changing invoices needs the invoice editing permission…".
- [x] 8.8 A failed send on an invoice. *Expect* "Not sent" with the reason, a notification whose link opens the invoice, status unchanged. ***(Cannot make a mail fail at the moment)***
- [x] 8.9 Settings → Company → **Document texts**. *Expect* three groups: Quotes, Invoices, Credit notes, each with intro, closing, email subject and email text in German and English. ***(Ideally we have a toggle per group between languages so the page doesn't get too long and another preset for Call Sheets, we might not have anything for it yet, but maybe in the future)***
- [x] 8.10 Change the invoice's German email subject to `Ihre Rechnung {number}, fällig {due_date}`. *Expect* the preview under the box fills the number and a date; the variables list under the invoice email boxes includes `{due_date}` and `{payment_request}`; the quote boxes do not show `{due_date}`. Save, open an invoice's composer, *Expect* the new subject. Empty the box and save: the built-in text returns. ***(Changes work both in the preview as in the final use, but the "{}" selections should be clickable or dragable buttons that enter that specific text to the area where the cursor is in the text, or where ir is being dragged to.)***
- [x] 8.11 Changing the invoice wording does not change the quote wording (open a quote composer).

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
