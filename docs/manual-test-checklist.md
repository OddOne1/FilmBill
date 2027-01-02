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
- [ ] 2.1 Sidebar order. *Expect* Dashboard, Projects, Finance, Catalog, Contacts, with no section headings.
- [ ] 2.2 Open each item. *Expect* every page loads without an error box.
- [ ] 2.4 Resize the window narrow (iPad width). *Expect* the quote and invoice pages stay usable, nothing runs off the screen.

## 5. Quotes: new version (changed)
- [ ] 5.7 **Revise…** on a finalized, not-yet-invoiced quote. *Expect* a dialog asking for a reason (Start revision is off until you type one). Start it. *Expect* a draft with the **same number**, "version 2" in the title and a note that version 1 is still the quote the customer has. Change a line, finalize. *Expect* the same number, a new PDF that says "Version 2", and the quote's history lists version 1 and 2, both downloadable; version 1 shows as superseded.
- [ ] 5.7b On a quote that has an invoice, a billing plan or was accepted. *Expect* Revise is off and says why and to use New version.
- [ ] 5.8 **New version** on a finalized quote. *Expect* a separate **draft** quote, no number yet, subject ending in "V2", all lines copied; the original is unchanged. Finalize the new one: it takes the next number in the series, with no gap.

## 6. Emailing a quote
- [ ] 6.1 On a finalized quote click **Review and send…**. *Expect* a window with the customer's email already there as a bubble with a small ×, a subject, a **tall message box (about ten lines, you can drag it taller)** and the PDF's file name and size. The Note and Reason boxes of the other dialogs (mark as sent, withdraw, credit note) are also several lines tall.
- [ ] 6.2 Type another address, press Enter (or leave a finished address alone for five seconds; a half-typed one stays as it is). *Expect* a second bubble. Type a third followed by a comma. *Expect* a third bubble. Click the × on the first. *Expect* it is removed (the preselected one can be removed too).
- [ ] 6.3 Remove all bubbles. *Expect* Send is off and says "Add at least one address in To."
- [ ] 6.4 Put your own address in, edit the subject, tick "Send me a copy", click **Send**. *Expect* the window closes and an "Emails" panel on the quote shows "Waiting to send…", then "Accepted by the mail server".
- [ ] 6.5 Check your inbox. *Expect* one mail from the company's name, your subject and text, the PDF attached. The PDF is the same as the one **Download PDF** gives on the quote.
- [ ] 6.6 Quote status. *Expect* "Sent".
- [ ] 6.7 Open **Review and send…** again. *Expect* "Already emailed to … on …" and Send is off until you tick "Send again".
- [ ] 6.8 Settings → Company → **Document texts**. Change the English email subject for quotes, save, open the composer again. *Expect* the new subject.
- [ ] 6.9 Break the mail on purpose: **a wrong address is not enough** (Microsoft 365 accepts it and bounces it later, so "Accepted" is correct). Use a wrong password in Settings → Email, or switch the mail setting off. *Expect* the Emails panel shows "Not sent" with the reason, and a notification appears in the bell. The quote status does not change.
- [ ] 6.10 Settings → Admin → Mail log (instance admin). *Expect* the mail is listed with the number, not with your subject or text.
- [ ] 6.11 Press **Finalize…** on a draft and choose "write the email" after finalizing. *Expect* the quote is finalized first and the composer opens next; closing the composer sends nothing.

## 7. Invoices
- [ ] 7.1 Invoices → **New invoice** (free, with a customer and optionally a project). *Expect* a draft with no number.
- [ ] 7.2 On a finalized quote click **Create invoice**. *Expect* a draft invoice with the same lines and the same totals as the quote, and a link back to the quote. Making a second one from the same quote first opens a window ("This quote already has an invoice") with a link to each existing invoice, **Cancel, do not create one** and **Create another invoice**; the second invoice also carries a warning about billing twice (see 12.2).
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
- [ ] 7.11 After finalizing (the review window opens first, see section 15; close it). *Expect* a number AR-2026-0001, the PDF with the payment request sentence ("Bitte überweisen Sie den Betrag bis …"), the due date, "Bezug Angebot" if it came from a quote.
- [ ] 7.12 Backdate the invoice date before the last invoice's date. *Expect* a confirmation is required and is logged.
- [ ] 7.13 Finalized invoice cannot be edited; the reason is shown.

### Payments
- [ ] 7.14 **Record payment** with a part amount, today's date. *Expect* status "Part paid", Paid and Open amounts update.
- [ ] 7.15 Record the rest. *Expect* "Paid", Open is 0.00, Record payment turns off with the reason "paid in full".
- [ ] 7.16 Try a date in the future. *Expect* it is refused with a message (payments cannot be dated ahead).
- [ ] 7.17 Try an amount above what is open. *Expect* a field **Reason for paying more** appears and Record payment stays off, saying why, until you fill it in (see 12.3).
- [ ] 7.18 Click **Cancel payment** on a payment row, with a reason. *Expect* it is struck through, Open goes back up, the status follows.
- [ ] 7.19 An invoice with a due date in the past and still open (finalize it with the **Invoice date** three weeks back and tick the confirmation for the earlier date; use 14-day terms). *Expect* it shows "Overdue" in the list.

### Credit notes
- [ ] 7.20 On a finalized invoice click **Create credit note**, enter a reason. *Expect* a draft credit note with every line negative, and a link to the invoice.
- [ ] 7.21 Only one draft credit note per invoice: try to make a second while the first is a draft. *Expect* a refusal with a message.
- [ ] 7.22 Finalize the credit note. *Expect* a number KR-2026-0001 from its own series, a PDF that says "Korrektur zu Rechnung …" with the reason.
- [ ] 7.23 Credit the full amount. *Expect* the invoice shows "Cancelled", nothing open. Try to credit more than what is left. *Expect* a refusal.
- [ ] 7.24 Invoices list → tab **Credit notes**. *Expect* it is listed.
- [ ] 7.25 **Copy as new draft** on the cancelled invoice (to cancel one: **Create credit note** for the full amount). *Expect* a new draft invoice with the same lines, to re-issue.
- [ ] 7.26 Numbers. *Expect* invoice numbers have no gap, credit-note numbers have no gap.
- [ ] 7.27 Service period, quote first. Make a quote in a project with **no calendar days**, type a service period on it, finalize it. Then add production days to the project's calendar. Create the invoice from the quote. *Expect* the invoice has the quote's period.
- [ ] 7.28 Service period, calendar first. In a project that **already has** calendar days, make a quote, type a different service period, finalize, create the invoice. *Expect* the invoice has the project's calendar dates, not the quote's.

## 8. Emailing an invoice or credit note (new, I2)
- [ ] 8.1 On a finalized invoice click **Review and send…**. *Expect* the composer with the customer's address as a bubble, the subject "Rechnung AR-… – project" (or English), a text with the payment sentence, and the PDF named AR-….pdf. The title says "Email invoice AR-…".
- [ ] 8.2 With a due date set, *Expect* the text names it. With the payment terms blank (no due date) *Expect* the sentence has no date and no "bis ." left over.
- [ ] 8.3 Send it to your own address. *Expect* the Emails panel on the invoice goes Waiting → Accepted; the mail has the invoice PDF attached; the invoice status becomes "Sent" (a payment status such as "Part paid" still wins in the list).
- [ ] 8.4 Open the composer again. *Expect* "Already emailed …" and Send off until "Send again" is ticked. The message says "invoice".
- [ ] 8.5 Same on a finalized **credit note**: title "Email credit note KR-…", subject "Gutschrift KR-…", no due date in the text, PDF named KR-….pdf.
- [ ] 8.6 A draft invoice. *Expect* no Send button (a draft has no stored PDF).
- [ ] 8.7 Log in as someone who may only view invoices (accountant). *Expect* Send is off with the reason "Changing invoices needs the invoice editing permission…".
- [ ] 8.8 A failed send on an invoice (break the mail setting as in 6.9). *Expect* "Not sent" with the reason, a notification whose link opens the invoice, status unchanged.
- [ ] 8.9 Settings → Company → **Document texts**. *Expect* three **tabs**: Quotes, Invoices, Credit notes, each with intro, closing, email subject and email text in German and English. Type something in the Invoices tab without saving, click the Quotes tab and back: the text is still there.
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
- [ ] 11.6 Click **Create invoice** on the first step. *Expect* you land on a draft invoice with a banner "Invoice of a billing plan: …, from quote …", all quote lines, a "Whole service" block and "This invoice bills 30 % of the service". The lines of the first invoice can still be edited (see section 13); later invoices' lines cannot and say why.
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

## 12. Settings layout (changed: sidebar groups, widths, Admin tabs)
- [ ] 12.1 Settings sidebar. *Expect* one entry **Company** (with tabs General and Bank accounts inside) and one entry **Accounting & tax** (tabs Accounting and Tax). No separate Bank accounts, Tax or Security entries.
- [ ] 12.2 Click each tab. *Expect* the entry in the sidebar stays highlighted and the address still works if you bookmark it (e.g. `/settings/company/tax`).
- [ ] 12.3 Open Accounting & tax → Tax and Settings → Company → Audit log, then make the browser window wider and narrower. *Expect* the tables grow and shrink with the window. Open Company → General or Number series. *Expect* the form keeps a readable width.
- [ ] 12.4 Settings → Team. *Expect* it also uses the full window width.
- [ ] 12.5 Settings → **Admin**. *Expect* tabs **Users, Security, Email, System** instead of one long list; each tab shows only its own part. Reload on the Email tab. *Expect* you land on Email again.
- [ ] 12.6 Admin → **Security**. *Expect* the instance-wide "require 2FA" switch and, below it, the company's roles that must use 2FA (this used to be Settings → Company → Security). Tick a role. *Expect* the same warning with the names of the people affected before you save.
- [ ] 12.7 Open the old address `/settings/company/security`. *Expect* you are taken to Admin → Security.
- [ ] 12.8 Settings → Profile. *Expect* your own two-factor setup and password change are still there.
- [ ] 12.9 Log in as a company owner who is not an installation administrator. *Expect* Admin is in the sidebar and shows only the Security tab (the company's 2FA roles). As a tax advisor *Expect* no Admin entry, and Accounting & tax opens on Tax.

## 13. Billing in parts, second slice (new, P3b)
Update first: this build has **migration 0049**. Use a finalized quote with a total of a few thousand euros.
- [ ] 13.1 **Set up…** a plan. On the first row change **Share in %** to **Fixed amount, net**, type 1.500,00 and save. *Expect* the plan lists the amount "1,500.00 € net" and the gross the server worked out. Type an amount larger than the quote's net. *Expect* a refusal that says the invoices before the final one must add up to less than the service.
- [ ] 13.2 Create and finalize that first invoice. *Expect* the screen says "This invoice bills … net of the service", and the PDF says "Diese Rechnung (€ 1.500,00 netto)". The final invoice deducts it with number and date.
- [ ] 13.3 On a quote with lines at two VAT rates, do the same. Add the net and VAT of both invoices per rate. *Expect* they equal the quote's, to the cent.
- [ ] 13.4 **First invoice:** make a new plan on another quote and create the first invoice. *Expect* a banner "you can still change its lines". Delete a line and add one. *Expect* the banner adds that the service now differs from the quote (with the quote's net). Finalize. *Expect* a warning that the later invoices are made from these lines. Make the second invoice. *Expect* it has the changed lines, not the quote's, and the plan screen's amounts match.
- [ ] 13.5 After finalizing the first invoice, open it. *Expect* its lines cannot be changed and say why.
- [ ] 13.6 **Changes and additions:** open the final invoice as a draft. *Expect* the quote lines locked, with the reason, and a box **Changes and additions**. Click **Add a line**, name it "Overtime day 3", amount 2, price 150. *Expect* the whole-service total grows by the line plus whatever percentage discounts or surcharges the quote has on the whole document, and "Less AR-…" still deducts the advance.
- [ ] 13.7 Add a second line with a **minus** amount (−1) as a correction. *Expect* it lowers the total. Add a line from the catalog. Give a line a discount %.
- [ ] 13.8 Finalize and open the PDF. *Expect* a group "Änderungen und Ergänzungen" with these lines, the whole service, the deductions and the balance. Advance + final = quote + additions.
- [ ] 13.9 Open **Changes and additions** and delete every line, then finalize another final invoice without adding anything. *Expect* no empty group on the PDF.
- [ ] 13.10 On an advance or partial invoice of a plan. *Expect* no Changes and additions box.
- [ ] 13.11 Credit the final invoice with additions. *Expect* the credit note is exactly the minus of the invoice, and its lines are locked.

---

*Sections for later builds are added below as they are merged.*

## 14. Small changes after your first click-through (new, 2026-12-10)
- [ ] 14.1 Invoices list: click anywhere on a row, not only the number. *Expect* the invoice opens. The customer link in the row still opens the customer.
- [ ] 14.2 On a quote that already has an invoice click **Create invoice**. *Expect* a roomy window listing each existing invoice as an **Open …** link. **Cancel, do not create one** closes it and makes nothing. **Create another invoice** makes the second one.
- [ ] 14.3 On a finalized invoice record a payment that is more than **Open** (for example 0.05 more). *Expect* a field **Reason for paying more**; without text the button is off and says why. With a reason it is recorded, the payment row's note reads "Overpaid by …: your reason", Open shows as **Overpaid** with the amount, the status is Paid, and the audit log has the reason. Paying exactly what is open never asks.
- [ ] 14.4 Settings → Company → Document texts. *Expect* under each variable list clickable chips (`{number}` …). Click into a text, then a chip: it appears at the cursor. Select some words, click a chip: it replaces them. Drag a chip into the text: it lands where you drop it.
- [ ] 14.5 Same page, within Quotes / Invoices / Credit notes. *Expect* a **Deutsch / English** switch; one language is on screen at a time, German first. Typing in German, switching to English and back keeps what you typed.
- [ ] 14.6 Make an invoice whose lines add up to 0 (set every unit price to 0) and click **Finalize…**. *Expect* a yellow note "This invoice totals 0 …" and the invoice can still be finalized.

## 15. Review-and-send window (new, 2026-12-10)
- [ ] 15.1 Finalize a draft quote. *Expect* the Finalize window has no "After finalizing" choice any more. After you press Finalize a large window opens: the PDF on the left, the email on the right, and **Download**, **Print** and **Send** at the bottom. Nothing is sent yet.
- [ ] 15.2 In that window, To already holds the contact's address as a bubble. Type a second address and click outside the box (or press Enter, type `,` or `;`, or wait five seconds): it becomes a bubble. Click the × of one bubble: only that one goes. The message box is tall.
- [ ] 15.3 Click **Download**. *Expect* the PDF file named like the number is saved. Open the quote's History: one "downloaded" entry. Opening the window alone must not add one.
- [ ] 15.4 Click **Print**. *Expect* the print dialog for the PDF, or (if your browser will not print the frame, probably Safari) the PDF opens in a new tab to print from there. Write down which of the two you got.
- [ ] 15.5 Close the window with the × (or Escape). *Expect* the quote is finalized, nothing was sent, the Emails list is empty. Click **Review and send…**: the same window opens again.
- [ ] 15.6 Press **Send**. *Expect* the window closes and the Emails list shows the mail as waiting, then "Accepted by the mail server".
- [ ] 15.7 Do the same for an invoice (Finalize…) and for a credit note. *Expect* the same window, titled "Review and send invoice …" / "Review and send credit note …", sending through the invoice's own route.

## 16. Payment QR code on invoices (new, 2026-12-10)
- [ ] 16.1 Finalize a euro invoice for a company with a bank account (Settings → Company → Bank accounts) and download the PDF. *Expect* under the payment sentence a square QR code and the text "Mit der Banking-App den QR-Code scannen …".
- [ ] 16.2 **Scan it with your own banking app** (George, Raiffeisen, N26 …: "scan QR / GiroCode"). *Expect* payee = your company, your IBAN, the invoice's gross amount and the reference "Rechnung AR-…" are filled in. Do not send the transfer. Write down which app you used and if anything was wrong.
- [ ] 16.3 An invoice in another currency, an invoice of a company with no bank account, and a credit note. *Expect* no QR code on any of them.
- [ ] 16.4 An invoice of a billing plan (an advance invoice). *Expect* the QR amount is that invoice's gross, the same as "Gesamtbetrag brutto" on it.

## 17. Emailing a call sheet (new, 2026-12-10)
- [ ] 17.1 Release a call sheet revision. *Expect* the review-and-send window opens right after, titled "Review and send call sheet revision N", with the PDF on the left. To is empty. There is no Cc field.
- [ ] 17.2 Under To you see your booked crew with an email address as suggestions. Click **Add all**, then remove one bubble with its ×. Press **Send**. *Expect* the window closes; the Events list shows one "Marked as sent … via Email to <address>" line per address once the mail server accepted it. Mailpit shows one message per address, each with only that address in To, and the PDF attached.
- [ ] 17.3 Click **Review and send…** on the same revision and add an address that already got it. *Expect* a message asking you to tick "Send again". Close the window: nothing is sent.
- [ ] 17.4 Click **Download PDF** on a revision, then **Review and send…**. *Expect* the Events list shows a "PDF downloaded" entry for the Download only, not for opening the window.

## 18. Invoices tab in a project (new, 2026-12-10)
- [ ] 18.1 Open a project that has invoices. *Expect* a tab **Invoices** after Quotes, listing only this project's invoices, then its credit notes, with no Project column. Click a row: the invoice opens.
- [ ] 18.2 Click **New invoice** on that tab. *Expect* the window has this project already chosen.
- [ ] 18.3 With a role that may not see invoices (staff). *Expect* the tab is not there.

## 19. Payment reminders (new, 2026-12-10)
- [ ] 19.1 Open Invoices → **Overdue**. *Expect* every invoice past its due date with an open amount, longest first, with days late, what is open and "No reminder yet". An invoice paid in full or credited in full is not there. A "Reminder N is due" tag shows when the time has come (default 7, 21, 35 days after the due date).
- [ ] 19.2 Click **Send reminder 1…** (or the number it offers) on one. *Expect* the review window: the invoice's PDF on the left, the reminder wording on the right, To holding the customer's address. Press **Send**. *Expect* the window closes and, after a few seconds, the list shows "Reminder 1 sent · date". Mailpit shows one message with the invoice PDF attached.
- [ ] 19.3 Click the button again for the same level. *Expect* the window warns "already emailed" and Send needs the **Send again** tick.
- [ ] 19.4 Open **Reminder times and interest**, type a yearly interest (for example 9,2), save. Open reminder 2 for a late invoice. *Expect* the text names the interest on what is open; reminder 1 never does. With the interest field empty, no reminder names interest. **Please check the German wording and whether you want the 7-day deadline in it.**
- [ ] 19.5 As a producer: the times are visible but cannot be changed, and the button says why. As staff: no Overdue list.

## 20. Recurring invoices (new, 2026-12-11)
- [ ] 20.1 Open a finalized invoice. *Expect* a line under the buttons with **Repeat…**. Click it, choose "Every month", a first date of today and no end date, Save. *Expect* the line now reads "Every month, next draft on …".
- [ ] 20.2 Open Invoices → **Repeating**. *Expect* the schedule with the invoice number, customer, "Every month", the next date and "Drafts made 0". **Pause** it: the date shows "Paused". **Resume** it.
- [ ] 20.3 Wait for the next full hour (the task runs hourly), or ask me to run it. *Expect* a new **draft** invoice (no number, not sent) with the same lines and the service period moved on by one month; a notification "Draft invoice made from …"; the schedule's next date one month later. Nothing was emailed.
- [ ] 20.4 Finalize that draft the usual way. *Expect* it gets the next number like any invoice.
- [ ] 20.5 An invoice of a billing plan and a draft invoice have no Repeat… button.

## 22. Deliverables and review rounds (new, 2026-12-11)
- [ ] 22.1 Open a project → **Deliverables**. Click **Add deliverable…**, type a name, a format and a due date, Save. *Expect* a card with "Planned", the format and "Due …". With the name empty, Save is dead and the window says why.
- [ ] 22.2 Click **Send for review…**, keep today, set "Feedback wanted by" to a day in the past, Save. *Expect* status "Waiting for feedback", a line "Round 1 · sent …" with "Feedback is overdue.". **Send for review…** and **Mark as delivered…** are now dead and the card says "A round is waiting for the customer's answer. Close it first."
- [ ] 22.3 Click **Write down the answer…**, choose "Changes wanted", type a comment, Save. *Expect* "Changes in progress" and the comment under round 1. Send round 2, then answer "Approved". *Expect* "Approved" and two rounds listed.
- [ ] 22.4 Click **Mark as delivered…**, Save. *Expect* "Delivered" and the date; nothing can be sent for review any more, and the card says it is final.
- [ ] 22.5 Give a deliverable a due date in the past. *Expect* a red "Late" tag; after delivery the tag is gone.
- [ ] 22.6 **Edit…** → untick Active → Save. *Expect* the card disappears; **Show archived** brings it back. With a staff login: the tab is there, the list is readable, every change control is dead and says why.




## 23. Deleting drafts and projects (new, D285)
- [ ] 23.1 Open a **draft** quote. *Expect* a red **Delete draft…** at the right of the buttons. Click it. *Expect* a window asking "Delete this draft quote?" and nothing is deleted yet. Press Cancel. *Expect* the quote is still there. Click it again and press **Delete**. *Expect* you land on the project's Quotes tab (or Quotes) and the draft is gone from every list.
- [ ] 23.2 Finalize a quote, then create the next quote and finalize it. *Expect* the numbers follow each other with no gap, even though you deleted a draft in between.
- [ ] 23.3 Open a **finalized** quote. *Expect* no Delete button; **Withdraw** is there. Same for a finalized invoice: no Delete, **Create credit note** is there.
- [ ] 23.4 Open a **draft invoice** and delete it. *Expect* the same window and you land on the project's Invoices tab. Create an invoice from the same quote again. *Expect* no "already has an invoice" warning.
- [ ] 23.5 Start a credit note on a finalized invoice and delete the draft credit note. *Expect* you land on the invoice and can start a new credit note.
- [ ] 23.6 **Revise…** a finalized quote, then **Delete draft…** on the revision. *Expect* the window says "Delete revision 2?", and afterwards the finalized quote is the current one and **Revise…** works again and makes version 2.
- [ ] 23.7 Open a call sheet that was **never released**. *Expect* **Delete call sheet…** next to Release. Delete it. *Expect* you land on the project's Call sheets tab and it is gone.
- [ ] 23.8 Open a **released** call sheet. *Expect* no Delete, but **Archive**. Click it. *Expect* it is marked archived and Restore appears; Restore brings it back.
- [ ] 23.9 Make a throw-away project with a day, a budget and a draft quote. Overview → **Delete project…**. *Expect* a window listing what goes with it. Delete it. *Expect* you land on Projects and it is gone, together with its draft quote. The customer is still in Contacts.
- [ ] 23.10 On a project with a **finalized** quote or invoice: **Delete project…**. *Expect* a window that names the finalized document, has no Delete button, and offers **Archive instead**. Press it. *Expect* the project is archived.
- [ ] 23.11 Settings → Audit log. *Expect* entries for what you deleted (`quote.discarded`, `invoice.discarded`, `call_sheet.discarded`, `project.deleted`).

## 24. E-invoice and PDF/A (new, P5)
Needs the test server updated (migration, new images). Use a customer and company that have a country and a VAT ID.
- [ ] 24.1 Finalize an invoice. *Expect* a button **E-invoice XML** next to Download PDF. Click it: a file `AR-…-factur-x.xml` downloads and opens as readable XML with your invoice number and totals.
- [ ] 24.2 Download the invoice PDF and open it in Adobe Reader or Preview. *Expect* it looks like before. In Adobe Reader the paperclip panel lists `factur-x.xml`.
- [ ] 24.3 Upload the PDF to an online Factur-X checker (any; optional). *Expect* valid, profile EN 16931.
- [ ] 24.4 Finalize a credit note. *Expect* the same button; the XML is a credit note with positive amounts and your invoice's number as the reference.
- [ ] 24.5 Remove your company's VAT ID and tax number in Settings → Company, then finalize an invoice. *Expect* a note in the finalize window (not a block) that the structured data cannot be made, the invoice is finalized, and the page says why instead of showing the XML button. Put the VAT ID back.
- [ ] 24.6 Public sector: there is no screen for the Leitweg-ID yet; skip unless you want to set `einvoice_routing` on a contact through the API.


## 25. Multi-stop projects (new, 2026-12-11)
- [ ] 25.1 Open a project → **Overview**. *Expect* a **Stops** block with "No stops yet" and an **Add Stop** button. Click it, name it "Stop 1 – Hamburg". If the project already has strips or budgets, tick **Move into Stop 1** for strips and budgets and leave quotes and invoices unticked. *Expect* the stop in the list, and a **Stop** picker at the top of the project.
- [ ] 25.2 Add "Stop 2 – Köln". In the picker choose Stop 1. *Expect* Calendar, Budgets, Quotes, Invoices and Call sheets show only Stop 1's rows. **Project level** shows what belongs to no stop; **All** shows everything with a Stop column.
- [ ] 25.3 In Quotes, click **Move…** on a finalized quote, choose Stop 2. *Expect* a window that first lists what would move and what stays (invoices made from the quote stay), and only moves after you confirm. The quote keeps its number and PDF. Move it back to **Project level** the same way.
- [ ] 25.4 Move a finalized invoice that has a credit note. *Expect* the window says the credit note moves with it.
- [ ] 25.5 Try **Retire** on a stop that has an unpaid invoice or a draft. *Expect* a sentence naming the document. Retire a paid stop: it leaves the list and the picker, and **Show retired** brings it back with **Restore**.
- [ ] 25.6 Project settings: choose the word **Drehblock** (or type your own). *Expect* buttons, headings and the picker use it, in German and English.
- [ ] 25.7 Overview → **Figures per Stop**. *Expect* one row per stop plus Project level and Whole project: Budget, Extras accepted, Spent, Still to spend, Quoted, Invoiced, Paid, Open. A stop with no budget says **No budget**, not 0. Under the table: the overall quote, the quotes of the stops and the difference. Record a payment on an invoice in a stop and reload: only that stop's Paid and Open change.
- [ ] 25.8 As a producer without access to invoices (or as staff): the columns you may not see are missing.
- [ ] 25.9 On a stop that has strips and a budget, click **Duplicate…**, name the copy, choose a start date. *Expect* a message "Strips copied: 2, budgets copied: 1" and "Crew, gear, hotel stays and call sheets were not copied". The new stop has the strips shifted so the first starts on your date, with the same distance between them, and its own copy of the newest budget (same numbers, not locked, no extras). The old stop is unchanged. Without a date the button stays grey and says why.
- [ ] 25.10 Open a finalized quote of a project that has stops → **Bill in parts**. *Expect* each invoice of the plan has a choice "Where the quote is" or one of the stops (not retired ones). Choose Stop 1 for the advance and Stop 2 for the final invoice, save. *Expect* the list says "in Stop 1 …". Create the advance invoice: *Expect* it appears under Stop 1 in the project's Invoices tab, while the quote stays where it was.
- [ ] 25.11 Create a quote while a stop is chosen and leave the subject empty. *Expect* the title is "Project – Stop". Type your own subject: it stays as typed. Move a finalized quote into a stop and open **Send**: *Expect* the email subject ends with "– Project – Stop". On a day plan whose strip sits in a stop, open the call sheet preview: *Expect* the title reads "Project – Stop · Call sheet". Strips outside any stop keep the plain project name.
- [ ] 25.12 Calendar → click a strip. *Expect* the panel no longer has "Move to start on" or "Duplicate to start on" (dragging on the calendar does both), and **Remove strip** is the very last thing in the panel, below Crew and Gear. In a project with stops, a strip created under **All stops** shows "Project level" with a bordered **Move…** button: choose a stop, check the preview, confirm. A strip already in a stop has the same button and can go to another stop or back to project level.
- [ ] 25.13 Project → Quotes → **Create quote** on a project with stops. *Expect* a choice with the stop word ("Stop") listing the active stops and "Where the budget is" (the default). With a stop chosen in the project's stop filter, that stop is preselected. Pick Stop 2, make the quote: *Expect* it is listed under Stop 2, and its title is "Project – Stop 2". On the Budget page the button has no stop choice: the quote follows the budget.

## 26. Time tracker (new, 2026-12-11)
- [ ] 26.1 Open a project → **Settings**. *Expect* a choice **All-in / 8 / 10 / 12 hours / Other**, a standard break and an overtime price factor. Choose 10, Save; reload: it stays.
- [ ] 26.2 Open **Time**. Pick a day on which somebody is booked on the Crew tab. *Expect* one row per booked person, with the call and wrap planned for them shown small. Type start 08:00, end 20:30 for one person and click out of the box. *Expect* a check mark, **Hours 12:30** and **Overtime +2:30**.
- [ ] 26.3 Type 22:00 to 02:00 for another person. *Expect* 4:00 hours (after midnight). Type start only: *Expect* a sentence that both are needed, nothing saved.
- [ ] 26.4 Change the project's hours to 12 in Settings, back to Time. *Expect* the 12:30 day now shows +0:30; choose **All-in**: *Expect* no overtime anywhere and the Time tab says the contracts are all-in.
- [ ] 26.5 On a project with stops, book people on strips of two stops and record overtime for both. *Expect* **Overtime to charge** shows one card per stop with the customer, hours per person and a price per hour (from the role's hourly price, or day price ÷ hours × factor, or empty).
- [ ] 26.6 Tick people, confirm the prices, **Create overtime quote**. *Expect* a link to a **draft** quote listed under that stop, one line per person (hours as quantity, per hour). The overtime disappears from the list; the summary's "Not yet quoted" drops. Discard that draft quote: the overtime is back.
- [ ] 26.7 As a user without quote rights: *Expect* no overtime section. As staff: *Expect* no Time tab at all.
- [ ] 25.14 Make an overall quote for a project with two or more stops, with one group per stop named exactly like the stop (for example "Stop 1", "Stop 2"). Finalize it → **Bill in parts** → **Set up** (the usual 50 / 50). In the editor click **Split the rest by Stop**. *Expect* a preview listing each stop with "Group “Stop 1”: <net>" and its percentage of what is left, and nothing changes in the plan yet. Click **Use this split**: the editor now has the advance, one invoice per stop (each with its stop chosen) and the last stop's invoice as the final one; you can still change anything, then Save. With no matching groups the preview uses "Its own quotes (n)" of each stop; a stop with neither is named in a note and left out. With fewer than two usable stops the screen says why.

## 27. Calendar sync, first step (new, 2026-12-13)
- [ ] 27.1 Settings → **Calendars** (under Notifications). *Expect* tick boxes **Project phases**, **Days with call and wrap**, **Due dates** as owner, admin or producer; as staff linked to a crew contact only **My bookings**; as staff without a crew contact the sentence that there is nothing to choose yet and why.
- [ ] 27.2 Untick **Days with call and wrap**. *Expect* "Saved" and the line **In your calendar now** drops by the number of days. Reload: it stays unticked.
- [ ] 27.3 Click **Create my address**. *Expect* a long address, **shown only this once** with a Copy button. Copy it, reload the page: the address is gone, the page says when it was created and that no calendar app has read it yet.
- [ ] 27.4 Subscribe with the address **from the tunnel** (it starts `https://filmbill.yon.studio/api/calendar/feed/`): Apple Calendar → File → New Calendar Subscription; Google Calendar → Other calendars (+) → From URL; Outlook → Add calendar → Subscribe from web. *Expect* your project phases as all-day entries, days as timed entries from call to wrap **in your own time zone**, open invoices on their due date and open quotes on their expiry date. Google and Outlook may need hours before anything shows. Afterwards the settings page says when a calendar app last read it.
- [ ] 27.5 Open a project → **Settings** → **Calendar**. Choose **Only these**, tick **Due dates**, Save. *Expect* "Saved" and, after the calendar refreshes, no phases or days of this project in your calendar while other projects are unchanged. The same project now appears under **Projects with their own choice** in Settings → Calendars; **Use my choice again** brings the entries back.
- [ ] 27.6 **Only these** with nothing ticked: *Expect* Save is dead and the sentence next to it says to choose one or choose "Nothing from this project".
- [ ] 27.7 **Replace address**, confirm. *Expect* a new address shown once; opening the old one in a browser gives "not found" and the calendar stops updating. **Remove address**, confirm: the new one stops too.
- [ ] 27.8 As a crew member whose login is linked to a contact: *Expect* **My bookings** only. Days you are pencilled in show as tentative, booked days as confirmed, with call and wrap; nobody else's bookings and no prices appear. A declined or cancelled booking is gone.

## 28. Calendar sync, push to Google (new, 2026-12-13)
Before you start: the Google client must be in the server settings (design doc, section "Setting up Google"); without it the Google button is off and says so.
- [ ] 28.1 Settings → **Calendars** → **Connected calendars**. *Expect* the button **Connect Google Calendar**. If the server has no Google client the button is off and the sentence beside it says so and shows the redirect address.
- [ ] 28.2 Click **Connect Google Calendar**, choose your Google account, allow. *Expect* you land back on the Calendars page with "Google Calendar is connected. The first update is running." and one calendar listed with your address and **Connected**.
- [ ] 28.3 Wait up to a minute, open Google Calendar on the web. *Expect* your FilmBill project phases (all-day bars) in your main calendar, with the project and label in the title.
- [ ] 28.4 In FilmBill change the end date of a strip. *Expect* the bar in Google Calendar changes within about 10 seconds (reload Google Calendar), and no second bar appears.
- [ ] 28.5 Remove that strip (or give the project "Nothing from this project" under Project → Settings → Calendar). *Expect* its bar disappears from Google Calendar within about 10 seconds.
- [ ] 28.6 Add your own appointment in Google Calendar. *Expect* FilmBill never touches or deletes it.
- [ ] 28.7 Click **Update now**. *Expect* "Update started" and, after a few seconds, a new "Last updated" time.
- [ ] 28.8 In your Google account (myaccount.google.com → Security → Third-party access) remove FilmBill, then click **Update now**. *Expect* within a few minutes the calendar shows **Needs to be connected again** with a sentence saying so, and **Connect again** instead of Update now. Connect again: it works and there is still only one calendar in the list.
- [ ] 28.9 **Disconnect** with the box ticked. *Expect* FilmBill's bars leave Google Calendar within a minute, your own appointments stay. Connect again, then **Disconnect** with the box unticked: the bars stay in Google Calendar.
- [ ] 28.10 Google shows an "unverified app" warning on first connect: that is expected for your own client; continue. If the connection stops after 7 days, the Google project is still in "Testing": set its publishing status to "In production" (design doc).

## 29. Company calendars on the dashboard (new, 2026-12-15)
- [ ] 29.1 Dashboard → **Customize** → on a Calendar widget open the **Calendar** drop-down. *Expect* Company, Projects & info, People, Equipment, Mine as owner, admin or producer; without the crew list (staff) no People; the heading follows the choice ("Equipment calendar").
- [ ] 29.2 **Add widget** → Calendar a second and third time, set one to **People**, one to **Equipment**. Done. *Expect* three calendars side by side. People shows crew bookings with the person, the role and "Booked" or "Not yet confirmed"; Equipment shows the item, how many and the project.
- [ ] 29.3 On the People calendar switch **Crew shown as** to **Working titles**. *Expect* the names go and only roles remain. The option is not there on the Equipment calendar.
- [ ] 29.4 **Company** shows project days, crew, equipment and due dates together; the legend under the grid names each dot colour, and only those that are on the page.
- [ ] 29.5 As staff: *Expect* no colleague's name anywhere, Equipment works, Mine shows only your own days.
- [ ] 29.6 Decline a crew booking and cancel a gear booking. *Expect* both leave the calendars.

## 30. The dashboard calendars in your own calendar app (new, 2026-12-15)
- [ ] 30.1 Settings → **Calendars**. As owner, admin or producer *Expect* two new tick boxes, **Everybody's crew bookings** and **Equipment bookings**, both **unticked**; a section **Addresses for the dashboard calendars** with Company, Projects & info, People and Equipment (and **Mine** if you are linked to a crew contact). As staff: no People, no crew box.
- [ ] 30.2 Next to **People** click **Create address**. *Expect* an address shown once with Copy. Subscribe to it in your calendar app as its own calendar (Apple: File → New Calendar Subscription; Google: Other calendars → From URL). *Expect* one entry per person and day: "Name · Role · Project", timed from call to wrap, tentative until booked.
- [ ] 30.3 Do the same for **Equipment**. *Expect* one all-day entry per item and run of days, "Alexa 35 ×2 · Project". Cancel that booking in FilmBill: the entry goes at the next refresh.
- [ ] 30.4 **Replace address** on People and confirm. *Expect* a new address; the old one answers "not found"; the Equipment address keeps working.
- [ ] 30.5 Tick **Everybody's crew bookings** and **Equipment bookings** above, with a Google calendar connected. *Expect* within a minute the crew and equipment entries appear in your Google calendar too; untick them and they go.
- [ ] 30.6 As staff with a crew contact: **Mine** gives only your own days, no colleague's name anywhere.


## 31. The app on an iPhone (new, 2026-12-18; PH1 — the phone shell only)
Test in **Safari on the iPhone itself**, not a narrowed desktop window. After the server update, reload once (hard reload on a Mac is Cmd+Option+R; on the iPhone close the tab and open it again).
- [ ] 31.1 Open any page. *Expect* the page uses the full width of the phone (no grey strip on the left), and the top bar shows a menu button (three lines), the page's name, the company, a search button, the bell and your picture. No sidebar.
- [ ] 31.2 Tap the **menu button**. *Expect* the menu slides in from the left with every entry (Dashboard … Contacts) in words, even if you collapsed the sidebar on your Mac, and your name at the bottom. Tap the dark area beside it: it closes. Open it again and tap **Projects**: the page changes and the menu closes by itself.
- [ ] 31.3 Tap into a text field (for example the search box on Projects). *Expect* the page does **not** zoom in. Tap a drop-down: same.
- [ ] 31.4 Tap the **bell**. *Expect* the list opens as wide as the phone (not a narrow strip), and closes when you tap elsewhere.
- [ ] 31.5 Scroll a long page up and down. *Expect* the top bar stays; the bottom of the page is not hidden behind Safari's address bar.
- [ ] 31.6 Turn the phone sideways. *Expect* it is still usable; from about the size of an iPad mini the sidebar is back instead of the menu button.
- [ ] 31.7 *Known, not fixed yet:* Settings pages still have their own narrow menu, tables are cut off at the edge, and the project page's tabs scroll the whole page sideways. These are the next slices (`docs/design/phone-usability.md`); no need to report them.

## 32. The project's tabs, regrouped (new, 2026-12-18)
- [ ] 32.1 Open a project on the Mac. *Expect* nine tabs: Overview, Calendar, **People & gear**, Time, Locations, Budgets, **Documents**, Deliverables, Settings.
- [ ] 32.2 Click **Documents**. *Expect* a second row of round buttons under the tabs: Call sheets, Quotes, Invoices (only those you may see). Click each: the same lists as before, with their New buttons. The address shows `?tab=documents&sub=quotes`.
- [ ] 32.3 Click **People & gear**. *Expect* Crew and Gear underneath, the same screens as the old Crew and Gear tabs. In the calendar open a strip and use **Book gear →**: it lands on People & gear → Gear with that strip marked.
- [ ] 32.4 Quote page → click the project's name, and delete a draft quote. *Expect* both land on Documents → Quotes. Same for an invoice and a call sheet.
- [ ] 32.5 An old bookmark such as `/projects/<id>?tab=quotes`. *Expect* it opens Documents → Quotes.
- [ ] 32.6 On the iPhone: the tab row scrolls sideways with a finger, the open tab is in view, a soft fade shows where there is more, and the page itself no longer scrolls sideways.
- [ ] 32.7 As staff (no quotes, invoices or call sheet rights): *Expect* no Documents tab at all.

## 33. Project Overview is a summary; details are in Settings (new, 2026-12-18)
- [ ] 33.1 Open a project. *Expect* Overview shows cards, not a form: **Project** (client, status, dates, description, notes), **Coming up** (the next production days), **Documents** (for example "3 quotes, 2 waiting for the customer", "4 invoices, 3 open · 2 overdue"), **Deliverables** ("1 of 2 delivered · 1 late"), and the stops below. Each card's link opens its tab.
- [ ] 33.2 A card you have no right to is not drawn at all (as staff: no Documents card).
- [ ] 33.3 **Settings** tab. *Expect* the project's name, status, client, dates, description, notes, the word for a stop and Delete project at the top; change the name, Save, the heading above updates.
- [ ] 33.4 On the iPhone the cards are one column under each other.

## 34. Settings and Catalog settings on the iPhone (new, 2026-12-18)
- [ ] 34.1 Settings. *Expect* a bar at the top reading "Settings" over the name of the section you are in, with an arrow. Tap it: the list of sections opens (44 px rows). Tap one: the page changes and the list closes.
- [ ] 34.2 Company, Accounting & tax, Admin. *Expect* the form uses the full width; the little tab rows under the heading (General / Bank accounts, Users / Security / …) scroll sideways with a finger and are not cut off.
- [ ] 34.3 Catalog → Settings. *Expect* Categories, Units, Rental factors, Import / Export and Try the engine as a row of round buttons above the page that scrolls sideways.
- [ ] 34.4 Any table wider than the screen (Units, Projects, Contacts …) scrolls sideways inside its own box instead of being cut off.
- [ ] 34.5 On the Mac nothing changed: Settings still has its column on the left.

## 35. Lists as cards on the iPhone (new, 2026-12-18)
- [ ] 35.1 Projects, Quotes, Invoices (and a project's Documents → Quotes / Invoices). *Expect* each row is a card: the name or number big on top (tap opens it), the customer under it, then small captions (Client, Status, Dates, Net …) in two columns. No table header, nothing cut off.
- [ ] 35.2 On the Mac the same lists are tables, unchanged.
- [ ] 35.3 Page padding. On the iPhone open Contacts, Projects, a quote, an invoice, My schedule. *Expect* text and cards start about 16 px from the screen edge (not 32 px). On the Mac nothing changed.

## 36. Dialogs, buttons and fields on the iPhone (new, 2026-12-20)
- [ ] 36.1 Quotes → New quote. *Expect* the dialog slides up as a sheet from the bottom edge, full width, with its own scrolling; the buttons at the bottom wrap onto two lines if needed and the cross at the top right is easy to hit. Try one more dialog (delete a draft, add a widget on the dashboard).
- [ ] 36.2 Tap into any dropdown or text box (a quote's Language, Payment terms, intro text). *Expect* Safari does **not** zoom the page in. (Until now it did for dropdowns and text areas.)
- [ ] 36.3 Open a draft quote. *Expect* each line's fields (Amount, Days, Unit, Price, Discount, VAT) and the small arrow and bin buttons are big enough to hit without a mis-tap.
- [ ] 36.4 On the Mac nothing looks different.
- [ ] 36.5 Lists as cards (second batch). On the iPhone open Contacts, Catalog (each tab), a project's Documents → Call sheets, and Invoices → Overdue. *Expect* each row is a card (name big on top, roles / categories under it, then labelled details such as Email, Phone, Unit, Rate). The Columns button is gone on the phone (it only changes the Mac table). Finance and the other detail tables scroll sideways inside their box for now.

## 37. Money on the Overview and per stop (new, 2026-12-20; BVA1)
- [ ] 37.1 Open a project with a finalized quote and a budget. *Expect* the first card on the **Overview** is **Money** with three blocks, **Sold**, **Billed**, **Cost**, a **Margin** line (amount and percent) and, when it applies, a word like **Over budget** or **Watch** with one sentence saying why. Click **Billed**: the Invoices tab opens; **Cost**: the Budgets tab.
- [ ] 37.2 A project with no quote and no budget. *Expect* the card still there, saying **No quote yet** and **No budget yet** (never 0.00), margin says **Needs a quote**.
- [ ] 37.3 Lock a budget nobody made a quote from. *Expect* Sold shows its price with **From the budget**; make a quote from it: Sold shows the quote's price once, not both.
- [ ] 37.4 Accept an extra on the budget. *Expect* **Extras agreed** next to Sold and **Still to bill** is the quote plus the extra, less what you invoiced.
- [ ] 37.5 Invoice more than was sold. *Expect* **Billed above the quote**, not a negative number.
- [ ] 37.6 A project with stops, on the Mac. *Expect* a table with the groups **Sold / Billed / Cost / Margin**, one row per stop with a status word, a ▸ button per row that opens the details (paid, budget price, still to spend, owed).
- [ ] 37.7 The same on the iPhone. *Expect* one card per stop: margin first, the amounts under it, a bar with the share of the cost estimate spent, one sentence when something is wrong, **Show details** (a button that says it is open or closed). No sideways scrolling.
- [ ] 37.8 Mark a stop **done**. *Expect* on the iPhone it is folded under **Show 1 finished Stops**; the button opens and closes it.
- [ ] 37.9 Switch the screen language to German. *Expect* Geld, Verkauft, Verrechnet, Kosten, Marge, Noch zu verrechnen, Prognose.

## 38. Budget sheet on the iPhone (new, 2026-12-21)
- [ ] 38.1 Open a budget → Sheet. *Expect* the Name column stays on the left while you swipe the figures (Amount, Days, Unit, Price, Discount, Sum, Cost, Margin) sideways, and you can read which line you are on at all times. Names are readable (they were squeezed to a few pixels before).
- [ ] 38.2 Tap "+ Line", "From catalog", "+ Sub-section". *Expect* each is an easy tap, not a hairline.
- [ ] 38.3 Costs, Extras, Top sheet tabs read fine; Top sheet scrolls sideways for its last columns.

## 39. Project calendar on the iPhone (new, 2026-12-21)
- [ ] 39.1 A project → Calendar. *Expect* under the month grid a list "Strips this month": one row per strip with its name, dates and place. Tap a row. *Expect* the strip's panel opens and the page scrolls to it. Tapping a bar in the grid does the same.
- [ ] 39.2 Catalog → Equipment: the List | Planner switch is easy to tap. On the Mac the agenda list is not there.

## 40. Notes and @mentions (new, 2026-12-20)
- [ ] 40.1 Open a project → **Documents** → **Notes** (the last sub tab). *Expect* an empty list with a sentence, a row of round buttons (All, Project, each stop) and a box at the bottom.
- [ ] 40.2 Write "Permit for the square is in" and press **Send**. *Expect* the note appears with your name and the time. Press Send with an empty box. *Expect* "This note is empty." and nothing is sent.
- [ ] 40.3 Type `@` and the first letters of a colleague. *Expect* a short list of colleagues; tap one. *Expect* their name stays in the text; after Send it is shown as a coloured name.
- [ ] 40.4 Log in as that colleague (or use a second browser). *Expect* the bell shows "<you> mentioned you on <project>", opening it lands on this note, and an email with the text and a button arrives (check Settings → Admin → mail log: kind *notification*). The writer gets neither.
- [ ] 40.5 Colleague: **Reply** to the note. *Expect* the reply sits under it, and you get "replied to your note".
- [ ] 40.6 Edit your note and add a second colleague. *Expect* only the new person is told. Edit and remove nobody: nobody is told again.
- [ ] 40.7 Tick **Management only** and try to mention a staff member. *Expect* a sentence naming them and saying they cannot read it. As staff, the note is not in the list at all.
- [ ] 40.8 Settings → Notifications → **Mentions and replies**: choose *In the app only*, have yourself mentioned. *Expect* a bell entry and no email. Choose *Off*: neither.
- [ ] 40.9 Choose a stop in the box's "Add to" list and send. *Expect* the note carries a "Stop: …" tag and the stop's chip shows it.
- [ ] 40.10 **Remove** one of your notes. *Expect* "This note was removed." stays in the thread and its text is gone. Staff cannot remove somebody else's note; an owner can.
- [ ] 40.11 On the iPhone: the box sits above the home bar and the keyboard, typing does not zoom the page, the @ button opens the list, buttons are easy to hit with a thumb, and the round buttons scroll sideways.
- [ ] 40.12 *Known, not built:* a Notes button on a stop's page and on a day in the calendar, mention groups, photos and files in notes.

## 41. Designer and Branding on the iPhone, budget view switch (new, 2026-12-21)
- [ ] 41.1 Settings → Design (and Admin → Branding if you are the installation admin) on the iPhone. *Expect* a line at the top saying the screen is made for a larger display and that you can read it here. It opens and scrolls; editing is not promised. On the Mac the line is not there.
- [ ] 41.2 A budget → Under / over budget (or Forecast final cost). *Expect* the row of views (Planned, Ordered, Spent …) scrolls sideways inside its own box; the page itself does not move.

## 42. Budget line sheet on the iPhone (new, 2026-12-21)
- [ ] 42.1 Open a budget → Sheet on the iPhone. Next to each line's name there is a **Details** button (not on the Mac). Tap it. *Expect* a sheet from the bottom with Name, Amount, Days, Unit, Price, Discount, Unit cost as fields, and Sum, Cost, Margin % under them.
- [ ] 42.2 Change the price there and leave the field. *Expect* Sum and Margin % change a moment later and the line in the table behind shows the same.
- [ ] 42.3 Type `=` and a global's key in Amount (as in the table). *Expect* it follows the global. **Duplicate** and **Remove** work from the sheet. On a locked budget the sheet shows the figures and no fields.

## 43. The nightly 390 px check (new, 2026-12-21)
- [ ] 43.1 GitHub → Actions → **Phone guard** → Run workflow. *Expect* after about 15–25 minutes a green run, or a red one that names the screen and the problem ("the content is 62px wider than the screen"), with a screenshot of every screen in the run's artifact. It also runs by itself every night.

## 44. Tasks and the daily reminder (new, 2026-12-20)
- [ ] 44.1 Open a project → **Overview**. *Expect* a **Tasks** card with a box "Add a task…", and the sentence "No tasks yet" with a link **Add the starter tasks**.
- [ ] 44.2 Press **Add the starter tasks**. *Expect* three tasks (filming permit, insurance certificate, location contract) with dates 21, 14 and 10 days before the project's first day, owned by you. Press the link again. *Expect* "The starter tasks are already on the list." and no duplicates.
- [ ] 44.3 Type "Call the town hall" and press **Add**. *Expect* it appears, owner you, "No due date". Press Add with an empty box. *Expect* a sentence and nothing added.
- [ ] 44.4 Tap the task, set the owner to a colleague and press **Tomorrow**, **Save**. *Expect* the row shows the colleague and tomorrow's date. The colleague's bell shows "<you> gave you a task: …" (no email).
- [ ] 44.5 Give a task yesterday's date. *Expect* the date is red, "Overdue since …", and the card header shows "1 overdue". Press **No due date**, Save. *Expect* it is no longer overdue.
- [ ] 44.6 As that colleague (staff works too), tick a task that **you did not make**. *Expect* it moves to **Done (1)** and says "ticked off by <colleague>"; the task's creator gets "<colleague> ticked off your task". Untick it: it comes back and the creator is told it was reopened.
- [ ] 44.7 As staff, open a task somebody else made. *Expect* a sentence saying who made it and that only they or a producer can change it, no Save button, but the tick box works. As a producer, change and remove it.
- [ ] 44.8 Dashboard → add the **My tasks** widget. *Expect* your open tasks over all projects, overdue first, project name under each; tick one right there.
- [ ] 44.9 Settings → **Company** → *Daily task reminder*. Set 07:30 and 2 days ahead, Save. *Expect* "Applies now: 07:30 (<your zone>), looking 2 days ahead." As a producer the section is not there.
- [ ] 44.10 On the project's Tasks card press **Reminders**. Type another time zone (for example America/Los_Angeles), leave the rest empty, Save. *Expect* "Applies now" shows your company's time with the new zone. Type nonsense as the zone. *Expect* "This time zone is not known…".
- [ ] 44.11 Wait for the reminder time (or set it a few minutes ahead). *Expect* one bell entry "Your tasks: 1 overdue, 1 due today, …" listing overdue, due today, coming up **and tasks without a due date**, and an email with the same list (Settings → Admin → mail log: kind *notification*). No second one the same day. A day with nothing open sends nothing.
- [ ] 44.12 Settings → Notifications → **Tasks**: *In the app only* — the reminder comes without email; *Off* — neither, and nobody's tick or assignment reaches you.
- [ ] 44.13 On the iPhone: the card's tick boxes and buttons are easy to hit with a thumb, typing does not zoom the page, the date field opens the date picker, the Overview scrolls normally.
- [ ] 44.14 *Known, not built:* turning a note into a task, mention groups, push messages, files on a task.

## 45. Project in numbers on the Overview (new, 2026-12-21)
- [ ] 45.1 Open a project that has days, a few people and some gear → **Overview**. *Expect* under the money card a card **Project in numbers** with Shoot days, Travel days, Stops, People in the team, Gear and so on. Compare Shoot days with the calendar by counting by hand.
- [ ] 45.2 *Expect* a tile that would read 0 (no travel days, no hotel) is not shown at all. Shoot days always is.
- [ ] 45.3 Decline one booked person's day, or cancel a gear booking. *Expect* the people / gear numbers go down after a reload; a declined person is not counted.
- [ ] 45.4 Open a project with no days. *Expect* one sentence saying there are no days yet, no wall of zeros.
- [ ] 45.5 Log in as a person who is linked to a crew contact and booked on this project. *Expect* a line "You are booked on N days, from … to …". A login with no booking sees no such line.
- [ ] 45.6 Log in as staff. *Expect* no hotel nights tile. Log in as the tax advisor: the project (if visible at all) shows only days and stops.
- [ ] 45.7 On the iPhone: the tiles sit two to a row, text is readable, nothing runs off the screen.
- [ ] 45.8 *Guessed:* "personal information" is read as your own days. Tell me if you meant something else, and which further numbers you want (tasks, notes, documents).

## 46. Finance holds quotes and invoices (new, 2026-12-23)
- [ ] 46.1 Side menu → **Finance**. *Expect* three tabs at the top: Overview, Quotes, Invoices. Each opens its list; the header reads Finance › Quotes and Finance › Invoices.
- [ ] 46.2 Open an old bookmark of the quotes or invoices list. *Expect* the same page, now with the tabs.
- [ ] 46.3 On the iPhone: menu → Finance, then tap through the three tabs. *Expect* nothing scrolls sideways.
- [ ] 46.4 Look at the side menu on any page. *Expect* the page you are on has a shaded background; the others do not. Check light and dark mode.

## 47. Tinted boxes and borders (new, 2026-12-23)
- [ ] 47.1 Open a draft quote with no lines and click **Finalize…**. *Expect* the blocking note in a red-tinted box and the other notes in amber-tinted boxes, light and dark.
- [ ] 47.2 Look through your usual screens. *Expect* nothing has become hard to read.

## 48. Equipment list and delivery note (new, 2026-12-28; DD6a)
- [ ] 48.1 Open a project with booked gear → **People & gear** → Gear. *Expect* a box "Equipment list and delivery note" above the strips. **Equipment list (PDF)** downloads a list with quantities and days, no prices.
- [ ] 48.2 Choose one strip, then a date range, and download again. *Expect* only that gear.
- [ ] 48.3 **New delivery note**. *Expect* the project's customer, the gear list and two texts. Change a quantity, add a line, then **Preview** (watermarked, no number).
- [ ] 48.4 **Make delivery note**. *Expect* a question first, then a number LS-2026-… and two signature lines on the PDF. It cannot be edited; **Cancel note** asks for a reason and keeps it in the list.
- [ ] 48.5 Settings → Design → Documents: *expect* "Delivery notes" and "Equipment lists" as document types. Settings → Company → Document texts has a tab for each.

## 49. Order confirmation (new, 2026-12-28; DD6b)
- [ ] 49.1 Open a finalized quote and **Mark accepted**. *Expect* a box "Order confirmation" with **New order confirmation**.
- [ ] 49.2 Click it, change the intro text, **Preview**. *Expect* the quote's lines and totals, watermarked, no number.
- [ ] 49.3 **Make order confirmation**. *Expect* a question first, then a number AB-2026-…; the PDF names the quote it answers. **Cancel confirmation** asks for a reason, keeps the number in the list and allows a new one.
- [ ] 49.4 Settings → Design → Documents and Settings → Company → Document texts: *expect* "Order confirmations".

## 50. Reminder letter (new, 2026-12-28; DD6c)
- [ ] 50.1 Invoices → **Overdue** → **Send reminder**. *Expect* a part "Also attach a reminder letter (PDF)", ticked, with "Pay by" a week ahead and two texts.
- [ ] 50.2 **Look at the letter (PDF)**. *Expect* the invoice, what is paid, what is open and the pay-by day. No fee, no interest, no new number.
- [ ] 50.3 Send it to your own address. *Expect* two attachments: the letter and the invoice. The Overdue list then shows **Letter** beside the reminder; it opens what was sent.
- [ ] 50.4 Untick the letter and send again. *Expect* only the invoice attached.

## 51. Overtime sheet as PDF (new, 2026-12-28; DD6d)
- [ ] 51.1 Project → **Time** → open an approved overtime sheet → **Overtime sheet (PDF)**. *Expect* the days per person, then hours × price = amount, the same figures as on screen.
- [ ] 51.2 Add the sheet to a draft invoice, finalize it, **Review and send**. *Expect* a ticked line "Also attach the overtime sheet". Send to yourself: the invoice and the sheet arrive.

## 52. Documents (new, 2026-12-29; V1)
Do this on the iPhone and on the computer. You need two other people in the company: one producer and one staff member (or ask a colleague).
- [ ] 52.1 Open a project → **Documents → Files**. *Expect* a button **Set up documents** the first time; press it. *Expect* folders Permits, Contracts, Insurance, Quotes received, Images, and the lock icon on the first three.
- [ ] 52.2 Open **Images**, press **Take photo** (iPhone) or **Add photo**, choose one. *Expect* the picture in a grid with its thumbnail. Tap it: *Expect* the picture, **Upload new version**, **Delete**.
- [ ] 52.3 Open **Permits**, add a PDF. *Expect* its sheet opens by itself. Set **Valid until** to a date next week and save. *Expect* a yellow note "Valid until …" on the file and "1 expires soon" on the folder.
- [ ] 52.4 In **Permits** press **Access**. *Expect* "Restricted" selected and the producer role listed. Add the staff member as **Can view**, save. Log in as that staff member: *Expect* only Permits is visible, with no **Add file** button but a line telling why.
- [ ] 52.5 As owner, open **Documents** in the sidebar. *Expect* "Company documents" (press **Set up documents** once) and every project's folder. Search for a word from a file name. *Expect* the file with its folder name.
- [ ] 52.6 Delete a file. *Expect* a question first. Press **Show trash** below the list, then **Restore**. *Expect* the file is back.
- [ ] 52.7 Try to delete the project while it holds a stored file. *Expect* the message that it has stored documents and to archive instead.

## 53. Document kinds and expiry reminders (new, 2026-12-29; V2)
- [ ] 53.1 **Settings → Documents** (owner or admin). *Expect* ten kinds. Open **Insurance**: *Expect* "Tell every owner and admin as well" ticked. Change **Permit** to remind at `14, 3, 0` and leave the field. Reload. *Expect* it stayed.
- [ ] 53.2 Make a kind called "Crew visa". *Expect* it in the list, then in the kind menu of a document. Put it away. *Expect* no new document can take it; an old one still shows its name.
- [ ] 53.3 In a project's **Permits** add a PDF and set **Valid until** to three days from today. Then ask the server to run the job once (or wait up to an hour). *Expect* a notice in the bell, "… expires in 3 days"; tapping it opens that document. *Expect* the person who uploaded it gets it, and no second notice for the same step.
- [ ] 53.4 Set the date back a year, save. *Expect* nothing more. Tick **No longer needed** on another document with a near date. *Expect* no notice and no amber chip.
- [ ] 53.5 In a project with shoot days, add a permit that runs out before the last shoot day. *Expect* an amber "Runs out before the last shoot day" line on the file, straight away.
- [ ] 53.6 Open a document with two versions and change **Valid until**. *Expect* the date of the newest version changes (the versions list shows Version 2 first).

## 54. Receipts (new, 2026-12-29; RC1)
Do the upload on the iPhone, the booking on the computer. You need a second person with the staff role (or ask a colleague).
- [ ] 54.1 Staff, iPhone: **Finance → Receipts → Add receipt → Take a photo**. Pick a project, type the total with a comma, choose **Own money**, **Save receipt**. *Expect* "Receipt saved", and it is in the list.
- [ ] 54.2 Press **Save receipt** with nothing filled in. *Expect* a sentence saying what is missing.
- [ ] 54.3 Staff: *Expect* only your own receipts. Owner: *Expect* everybody's.
- [ ] 54.4 Owner: open the receipt, choose a budget line, type the net amount, **Book the cost**. *Expect* status **Booked** and the amount in the budget under Spent.
- [ ] 54.5 Add one with **No project**, then **Mark as done without booking**. *Expect* it under **Booked and done**.
- [ ] 54.6 Project → **Documents → Receipts**. *Expect* only that project's receipts.

## 55. Documents on contacts, and sending a document (new, 2026-12-29; V3 part a)
- [ ] 55.1 Open a document in a project's **Quotes received**, link it to a contact (field **Contact** in its sheet), then open that contact → **Documents**. *Expect* the document there, with its folder. A person who cannot open that folder (e.g. staff, for a restricted one) sees nothing of it.
- [ ] 55.2 On the contact's **Documents** tab press **Add a document**. *Expect* folders named by where they are ("Project › Permits"); choose a file, **Save document**. *Expect* it in the list, and in that folder under **Documents**, linked to the contact.
- [ ] 55.3 Open any document and press **Email**. *Expect* the review window with the contact's address, the file name as subject, and a short message in German or English by the contact's language. Send it to your own address. *Expect* a mail with the document as attachment (open it: it is the same file; a picture opens as a picture), and under the buttons "Sent to … on …".
- [ ] 55.4 Press **Email** again for the same document. *Expect* a note that it was already sent, and a tick **Send again**.
- [ ] 55.5 Sign in as someone who may only look at the folder (tax advisor). *Expect* **Download** but no **Email**, and the line that the document can be looked at but not changed.
- [ ] 55.6 On the iPhone: send a photo from **Images** to yourself. *Expect* the window to fit the screen, and the photo to arrive as a photo.

## 56. Hide amounts (new, 2026-12-29; HA1)
- [ ] 56.1 Open a project with a budget, then press the **eye** button at the top (left of Search). *Expect* every amount and margin as `••••`, price and cost fields blurred, days and quantities readable, and the button highlighted.
- [ ] 56.2 Click into a blurred price. *Expect* that one field readable while you are in it.
- [ ] 56.3 Reload the page and go to **Finance**, **Quotes** and the dashboard. *Expect* amounts still hidden. Press the eye again. *Expect* everything back.
- [ ] 56.4 On the iPhone: switch it on and off once. *Expect* the top bar still to fit.
## 57. Documents and photos on notes (new, 2026-12-29; V3 part b)
- [ ] 57.1 In a project's **Documents → Notes**, write a note and press **Document**; type part of a document's name, tap it. *Expect* it as a chip with a cross, then **Send**. *Expect* the note with the document under the text; tapping it opens it in **Files**.
- [ ] 57.2 On the iPhone press **Photo**. *Expect* the camera or the photo library; after choosing, the photo is a chip. Send with no text. *Expect* a note with only the photo, and the photo in the project's **Images** folder.
- [ ] 57.3 Attach a **Permits** document, then sign in as staff (no access to Permits). *Expect* "A file you cannot open" under that note, no name anywhere.
- [ ] 57.4 Open a document that a note carries. *Expect* "Used in notes: 1". Press **Delete**. *Expect* the question to mention it; after yes, the note shows "File removed". Restore it from the trash. *Expect* the note shows it again.
- [ ] 57.5 As a person with no write access to **Images**, press **Photo**. *Expect* a sentence saying why, and nothing uploaded.
- [ ] 57.6 Edit a note that carries a document and save. *Expect* the document is still there; take it off with its cross and save, *expect* it gone from the note but still in Files.

## 62. Where the money goes (new, 2026-12-29; MF1)
- [ ] 62.1 **Finance → Overview**, choose a period with paid invoices and costs. *Expect* the chart under the three totals: categories on the left, costs and **Profit** on the right, and the figures adding up to the totals above.
- [ ] 62.2 Choose one project. *Expect* the chart to follow. From a project's **Overview**, **See where it goes** opens the same view.
- [ ] 62.3 Press the eye (hide amounts). *Expect* a sentence instead of the chart.
- [ ] 62.4 On the iPhone: *Expect* two lists with bars instead of the chart, nothing sideways.

## 63. Category of picked lines (new, 2026-12-29; MF2)
- [ ] 63.1 On a new quote, **Add from catalog**, pick an item that has a category, finalize, invoice it and mark the invoice paid. *Expect* **Finance → Overview**, tab **Categories**, to count it under that category, not under "No category". Older quotes and invoices do not change.

## 65. Planner (new, 2026-12-29; PL1)
- [ ] 65.1 Click **Planner** in the left menu. *Expect* this month as a grid with one coloured bar per project and day, and on the left the layers and all projects.
- [ ] 65.2 Untick one project. *Expect* its bars gone at once. Reload the page. *Expect* it is still unticked. Press **All on**.
- [ ] 65.3 Press **only** beside a project. *Expect* just that project. Press **All on**.
- [ ] 65.4 Click a day with bookings. *Expect* every person, piece of equipment, task and due date written out underneath, each a link.
- [ ] 65.5 On the iPhone open **Planner**. *Expect* the list, nothing sticking out sideways, and **Projects and layers** folding the switches out.

## 66. Tasks in the Planner (new, 2026-12-29; PL2)
- [ ] 66.1 **Planner → Tasks**. *Expect* your own open tasks grouped by when they are due. Press **Everybody**. *Expect* your colleagues' too.
- [ ] 66.2 Type a task, leave **Without a project**, **Add**. *Expect* it under **No due date**. Open it, give it a date, **Save**. *Expect* it in the matching group and in the Planner calendar on that day.
- [ ] 66.3 Tick it. *Expect* it under the ticked-off ones. Untick it there.
- [ ] 66.4 On the dashboard, **My tasks** shows your task without a project; tapping it opens the Planner's list.

## 67. Planner timeline (new, 2026-12-29; PL3)
- [ ] 67.1 **Planner → Timeline**. *Expect* one row per project and the days of the month across, coloured where something is on.
- [ ] 67.2 Press **People**. *Expect* one row per booked person. Where one person is on two projects the same day, *expect* two colours side by side.
- [ ] 67.3 Click that cell. *Expect* both bookings written out underneath, each a link.
- [ ] 67.4 Press **Equipment**, then untick the **Equipment** layer. *Expect* the rows to go back to projects.
- [ ] 67.5 On the iPhone, swipe the days sideways. *Expect* the names to stay put and the page itself not to move sideways.

## 68. Company entries (new, 2026-12-29; PL4)
- [ ] 68.1 **Planner → Add entry**. Title *Office closed*, two days, **Save**. *Expect* it on both days, grey, and **Company entries** as a layer on the left.
- [ ] 68.2 Add an entry with a person who is booked on a project those days. *Expect* the entry saved, with a sentence naming the project.
- [ ] 68.3 Open that project's strip. *Expect* the usual clash warning on the person, naming the entry.
- [ ] 68.4 Add an entry with all pieces of one camera. Book that camera on a strip those days. *Expect* the overbooking warning naming the entry. The booking still saves.
- [ ] 68.5 Open the entry from the calendar, **Remove entry**. *Expect* both warnings gone.
- [ ] 68.6 **Settings → Calendars**: tick **Company entries**. *Expect* the entry in your subscribed calendar (title only), after the calendar app refreshes.
- [ ] 68.7 On the iPhone, add an entry. *Expect* the form as a sheet from the bottom, nothing cut off.

## 69. Dragging in the Planner (new, 2026-12-29; PL5)
- [ ] 69.1 **Planner → Month** with a task that has no due date. *Expect* it under **Tasks without a date** above the month. Drag it onto a day. *Expect* it there, and on the **Tasks** tab with that date.
- [ ] 69.2 Drag that task to another day. *Expect* it moved.
- [ ] 69.3 Drag a two-day company entry one week later. *Expect* both its days moved, and a sentence if somebody on it is booked then.
- [ ] 69.4 Try to drag a project's bar. *Expect* nothing moves.
- [ ] 69.5 On the iPhone, **Month**: hold a task for a moment, then drag it. *Expect* it moves; a quick swipe still scrolls the page.

## 70. Year plan (new, 2026-12-29; YP1)
- [ ] 70.1 **Finance → Year plan**. *Expect* a table with the twelve months, **Money in**, **Money out** and **Balance at month end**.
- [ ] 70.2 **Change balance or tax rate**: type your bank balance on 1 January. *Expect* the balance row to start from it.
- [ ] 70.3 **Add cost**: your rent, monthly, with its tax. **Add cost**: salaries, *14 salaries a year*. *Expect* the rent in every month and the salaries twice in June and November.
- [ ] 70.4 Look at **Invoices** and **Accepted quotes, not billed**. Open a figure. *Expect* the documents behind it, in the month you would expect the money.
- [ ] 70.5 Type over one figure and **Save**. *Expect* a dot beside it. Open it again, **Back to automatic**. *Expect* the old figure.
- [ ] 70.6 Tick **With taxes**. *Expect* higher figures and a note about the tax office.
- [ ] 70.7 On the iPhone, swipe the table sideways. *Expect* the row names stay on the left.

## 75. Receipts: who paid, paid back, VAT rate (new, 2026-12-29; RC1b)
- [ ] 75.1 Add a receipt without choosing **Who paid**. *Expect* a sentence asking for it.
- [ ] 75.2 Add one paid with **Own money**. Owner: open it and tick **Paid back to the person**. *Expect* the chip **Paid back**, today's date, and no **Delete receipt** button.
- [ ] 75.3 Owner: on an open receipt, pick **20 %** under **VAT rate**. *Expect* the net amount filled in (24,90 gives 20,75). Type over it. *Expect* your number stays.
- [ ] 75.4 **Receipts → Still to pay back**. *Expect* only own-money receipts without the tick, open and booked alike.
- [ ] 75.5 Tax advisor login: **Finance → Receipts**. *Expect* every receipt, no **Add receipt** button, and nothing to change on a receipt.

## 76. Receipts are virus-scanned (new, 2026-12-30; RC1c)
- [ ] 76.1 **Finance → Receipts → Add receipt** with a normal photo. *Expect* it saves as before.
- [ ] 76.2 Stop the scanner (`docker stop filmbill-v2-clamav`) and add another. *Expect* "was not saved because the virus scanner is not answering". Start it again (`docker start filmbill-v2-clamav`).

## 80. Vault: reminders, view-only, big mails, virus scan (new, 2026-12-29; V4a)
- [ ] 80.1 **Settings → Documents**, open the **Permit** kind. *Expect* the reminder days **60, 30, 14, 7** (unless you changed them before) and the line about the virus scan at the top saying it is on and which scanner version answers.
- [ ] 80.2 Sign in as someone who may only **look** at a folder (view access). Open a PDF. *Expect* **Open**, no **Download**, no **Email**, and a sentence saying you can look but not change, download or email. Open a Word or Excel file the same way. *Expect* no way to open it and a sentence saying why.
- [ ] 80.3 On a document with two versions, as that person. *Expect* an eye on a PDF version and "Cannot be shown here" on a version that is not a PDF or picture; no download arrows.
- [ ] 80.4 As an admin, store a file of about **16 MB** and press **Email**. *Expect* a yellow box and Send switched off with the reason; tick **I want to send this large file**, *expect* Send on. A file of **19 MB** *expect* a refusal that says 18 MB.
- [ ] 80.5 On a note, add **more than ten** documents. *Expect* all are accepted and shown in the order you picked them.
- [ ] 80.6 **Virus test.** On your own computer make a text file containing the standard EICAR test line (search "EICAR test file"; it is harmless) and upload it to **Documents**. *Expect* a red sentence "… was not saved: the virus scanner found … in it. Nothing was stored." and the file nowhere in the list. A normal PDF still uploads.
- [ ] 80.7 Stop the scanner (`docker stop filmbill-v2-clamav`) and try to upload a normal PDF. *Expect* "was not saved because the virus scanner is not answering", and Settings → Documents saying it is not answering. Start it again (`docker start filmbill-v2-clamav`); the first start after a fresh install needs a few minutes to download the signatures.

## 81. Delete a kind of document (new, 2027-01-01; V4c)
- [ ] 81.1 **Settings → Documents**. *Expect* **Delete this kind** on every kind, the built-in ones (Permit, Contract …) too.
- [ ] 81.2 Make a new kind "Test kind", no document uses it, press **Delete this kind**. *Expect* a question saying no document uses it; **Delete kind** removes it at once.
- [ ] 81.3 Make another kind, give it to two documents (open a document, change its kind), give one a valid-until date. Press **Delete this kind**. *Expect* a warning that **2 documents** use it, that none is deleted, that they stay without a kind, and that the one with a date is still reminded but on the standard days (60, 30, 14, 7 and once after). Press **Cancel**: *expect* nothing changed.
- [ ] 81.4 Press **Delete kind** in that warning. *Expect* the kind gone from the list. Go to **Documents**, kind filter **No kind**. *Expect* both documents, named "No kind", still openable.
- [ ] 81.5 Delete the built-in kind **Photo**. *Expect* the warning to say it is a built-in kind and that pictures from the Photo button are filed without a kind from now on. Confirm, then in a project's **Images** folder add a picture. *Expect* it is saved (not refused) and shows "No kind".
- [ ] 81.6 Reload the page and restart nothing. *Expect* Photo is still gone. Delete **every** kind, reload. *Expect* the list stays empty (nothing comes back) and uploads still work.
- [ ] 81.7 Open Settings → Documents. *Expect* the virus scanner card at once ("Checking …"), the list right away, and an answer within about 2 seconds even if the scanner is stopped.
- [ ] 81.8 Open one of them and choose a kind. *Expect* it leaves the **No kind** list.

## 85. Connect an iCloud or Nextcloud calendar (new, 2026-12-29)
Before you start for iCloud: make an **app-specific password**: https://appleid.apple.com → Sign-In and Security → App-Specific Passwords → the plus button → name it FilmBill → copy the code (looks like abcd-efgh-ijkl-mnop). Your normal Apple ID password does not work.
- [ ] 85.1 Settings → **Calendars** → **Connected calendars** → **Add an iCloud or Nextcloud calendar**. *Expect* a form with the kinds iCloud, Nextcloud, Other, and a help text for the chosen kind.
- [ ] 85.2 Choose **iCloud**. *Expect* no server address field. **Find my calendars** is dead and the sentence beside it says what is missing.
- [ ] 85.3 Enter your Apple ID address and a **wrong** password, **Find my calendars**. *Expect* a sentence that the server did not accept the user name and password and that iCloud needs an app-specific password.
- [ ] 85.4 Enter the real app password, **Find my calendars**. *Expect* your iCloud calendars (not Reminders, not subscribed ones).
- [ ] 85.5 Pick one, **Connect this calendar**. *Expect* it appears under Connected calendars with its name and **Connected**; within a minute your project phases appear in Calendar on the iPhone or Mac.
- [ ] 85.6 Change a strip's end date in FilmBill. *Expect* the entry in iCloud changes within about 10 seconds. Add your own appointment in iCloud: FilmBill never touches it.
- [ ] 85.7 In appleid.apple.com delete the app password, **Update now**. *Expect* **Needs to be connected again** with a **New password** field; make a new app password, enter it, **Save new password**. *Expect* the same calendar is active again, no second one in the list.
- [ ] 85.8 Nextcloud (later): kind Nextcloud, address like https://cloud.example.com, user name, app password (Settings → Security → Devices & sessions). A Nextcloud inside the LAN needs `CALDAV_ALLOW_PRIVATE_HOSTS=true` in `.env.server-test`; without it the screen says the address is inside a private network.

## 86. Busy days from my own calendar (new, 2026-12-30)
Before you start: a calendar connected as in section 85, a crew contact of yours that is linked to your login (Contacts, your own contact, "linked to a login"), and a strip in a project.
- [ ] 86.1 Settings → Calendars → Connected calendars. *Expect* under each calendar a box "Show in FilmBill when I am busy in this calendar" (ticked for a calendar you connected just now), the sentence that FilmBill reads only the days, and two more ticks (all-day, tentative), both ticked.
- [ ] 86.2 Put an appointment into that calendar on a day the strip covers (in the Calendar app on the phone). Click **Update now**, wait a minute, reload. *Expect* "Busy days read … 1 stretch of busy days".
- [ ] 86.3 Open the strip's crew list and book your own contact. *Expect* the booking goes through and a warning reads "<you> has another entry in their calendar on <date>. Check with them before booking, or untick those days." The title of your appointment is nowhere.
- [ ] 86.4 Untick "Tentative entries count as busy", make the appointment tentative in the calendar app. *Expect* after the next read no warning. Same for an all-day entry and "All-day entries".
- [ ] 86.5 Look at your calendar: FilmBill's own entries (project phases) are **not** counted as busy (booking a day inside a project phase gives no calendar warning by itself).
- [ ] 86.6 Untick "Show in FilmBill when I am busy". *Expect* the warning is gone at once and the two other ticks are dead with a sentence saying why.
- [ ] 86.7 Delete the app password at appleid.apple.com, **Update now**. *Expect* the calendar shows it needs a new password, and the busy part says it could not read (the last days stay until you reconnect).

## 87. Import from calendar (new, 2026-12-30)
Before you start: a calendar connected (section 85) with an upcoming appointment, in the Calendar app, a few weeks ahead.
- [ ] 87.1 Projects → **New project**. *Expect* a button **Import from calendar** at the top of the form.
- [ ] 87.2 Click it. *Expect* your upcoming entries, nearest first, each with title, days (and times for a timed entry), place and the calendar's name. FilmBill's own project phases are **not** in the list.
- [ ] 87.3 Click **Use this** on one. *Expect* the panel closes, the name and the dates are filled in, nothing is created yet. Change the name if you like and press **Create project**: the project exists with those dates.
- [ ] 87.4 A one-day entry: *Expect* the end date stays empty. A three-day all-day entry: *Expect* start and end are its first and last day (not the day after).
- [ ] 87.5 Without any connected calendar: *Expect* "No calendar is connected yet." with a link to Settings, Calendars.
- [ ] 87.6 Make one connected calendar fail (delete its app password, then open Import). *Expect* a sentence naming that calendar, and the entries of the others are still listed.

## 90. Weather on call sheets (new, 2026-12-30; C2)
Before you start: the server update done, a project with a strip in the next two weeks and a shooting location that has coordinates (a pasted map link gives them).
- [ ] 90.1 Make a **new** call sheet (from the standard layout) for one of those days and open it. *Expect* a **Weather** block under the key times. Within a minute it shows sky, temperatures, rain chance, gusts, sunrise, sunset and rows every 3 hours from call to wrap, with "Forecast as of" and the credit to Open-Meteo.
- [ ] 90.2 On the call sheet list, open **Weather for this project's call sheets**, choose every hour and 3 days after. Go back to the sheet. *Expect* hourly rows and the three following days.
- [ ] 90.3 On the sheet open **Weather**, untick **Same as the project**, hide wind. *Expect* only this sheet changes.
- [ ] 90.4 **Release** the sheet and open the PDF. *Expect* the weather as on screen, readable and not cut off.
- [ ] 90.5 A call sheet made before this update: press **Add weather** under its sections. *Expect* the same block.
- [ ] 90.6 A day more than 16 days ahead. *Expect* "No forecast yet". A day without a location with coordinates. *Expect* a sentence saying so.

## 91. Overtime steps and night (new, 2027-01-01; OT3)
Before you start: the server update done, company country Austria, a project with 10 daily hours and an agreed factor of 1.
- [ ] 91.1 Project → Time, book 08:00 to 21:00 with no break for one person, create the overtime sheet. *Expect* two lines for that day: 2:00 at +50 % and 1:00 at +100 %, the worked hours 13:00 written once.
- [ ] 91.2 Book 13:00 to 00:30 on another day and create a sheet. *Expect* 10 h normal, then 23:00 to 00:30 all at +100 % (night).
- [ ] 91.3 A draft sheet made before this update: **Discard** it and create it again. *Expect* the new steps. An approved sheet keeps its old figures.

## 92. Google Maps links (new, 2027-01-01; L2)
Before you start: the server update done, a project with a shooting location that has coordinates, and a hotel stay.
- [ ] 92.1 Open the project's **Locations** tab. *Expect* **OpenStreetMap** and **Google Maps** next to the location. Open both on your phone. *Expect* a pin on the same spot.
- [ ] 92.2 Open a hotel route. *Expect* Google Maps directions from the hotel to the shoot.
- [ ] 92.3 Open a call sheet PDF. *Expect* two short links per location, **Google Maps** and **OpenStreetMap**, both clickable, no long pasted link, and one QR code. Scan the code with your iPhone camera. *Expect* Google Maps.
- [ ] 92.4 On the same PDF, a hotel's **Route** line. *Expect* the words "Google Maps · OpenStreetMap", each opening directions.
- [ ] 92.5 **Settings → Company → General → Maps on call sheets**. *Expect* **Both** chosen. Choose OpenStreetMap, save, open the sheet again. *Expect* only the `osm.org/go/…` link and its QR code. Released sheets keep their old links.

## 93. Call sheets as fill-in forms (new, 2027-01-01; CS2)
Before you start: the server update done, a project with a strip and an existing call sheet.
- [ ] 93.1 Open the existing call sheet. *Expect* a list of sections beside the preview, no block palette, no dragging of blocks, no page settings. The preview looks as it did before.
- [ ] 93.2 Open a section, change a time or a note, press **Save**. *Expect* "Everything is saved" and the change in the preview. Change something and click to another page without saving. *Expect* a question before it is lost.
- [ ] 93.3 **Add a table**, give it a heading and a row. In the preview, drag **Move** to another place, then use the arrows. Save and reload. *Expect* it stays where you put it; the other sections did not move.
- [ ] 93.4 In Safari on the Mac do 93.3 again. *Expect* the handle sits on the added section.
- [ ] 93.5 Tick one more day at the top and press **Use these days**. *Expect* a new blank section for that day.
- [ ] 93.6 Open the PDF preview. *Expect* the same order as on screen.
- [ ] 93.7 Settings → Design → Documents: pick a call sheet layout with a free container. *Expect* nothing sticks out of its frame.

## 94. Bookings follow the shoot (new, 2027-01-01; D377)
Before you start: the server update done, and the leftover cleanup run (see the update steps).
- [ ] 94.1 Book yourself on a shoot, then **Remove** the strip. Make a new shoot on the same date and book yourself again. *Expect* no clash warning and one booking in your calendar.
- [ ] 94.2 Book yourself, mark it **booked**, then drag the shoot to another week. *Expect* your day moved with it and the status is **scheduled** again.
- [ ] 94.3 On a shoot of three days with you booked, shorten it by one day. *Expect* that day is gone from your calendar and from the equipment calendar.

## 95. Day form and time fields (new, 2027-01-01; UI time fields)
Before you start: the server update done, a project with a strip, German screen language, light look, Safari on the Mac.
- [ ] 95.1 Project → Calendar → click the strip → click a day. Set a start time. *Expect* "eigene · Zurücksetzen" fully readable, nothing cut off or on top of the next field.
- [ ] 95.2 Leave one time empty. *Expect* a faint "--:--" in it, clearly weaker than an entered time.
- [ ] 95.3 Click an empty time field and type 1435 without stopping. *Expect* 14:35. Type the hours, wait a few seconds, type the minutes: the field is still active.
- [ ] 95.4 Click a filled time field and type 0915. *Expect* the old time is replaced. Press Tab: the time is saved (reload to check).
- [ ] 95.5 Type only 093 and leave the field. *Expect* a red sentence saying the time is not complete, and nothing saved.
- [ ] 95.6 The same typing in: the strip's default times, a crew member's days, Drehorte → restaurant booking time, and the daily reminder time.
- [ ] 95.7 On the iPhone a time field still opens the wheel.
- [ ] 95.8 Call sheet: type 0730 into a call time. *Expect* 07:30, saved when you leave the field; emptying it gives TBD. Approve → Senden am: pick the day, type the time; the button stays off until both are there.

## 96. Design page: one place for all layouts (new, 2027-01-01; DD8)
Before you start: the server update done, signed in as owner or admin.
- [ ] 96.1 Settings → Design → Documents. Open the **Layout** list. *Expect* your document layouts under "Documents" and your call sheet layouts under "Call sheets", and no separate tab for call sheet layouts.
- [ ] 96.2 At the top of a document layout: *Expect* the document types it is used for, each on its own line with the right languages on.
- [ ] 96.3 Switch one language off, then try to switch the other off too. *Expect* the first to work and the second to be refused with a sentence.
- [ ] 96.4 Press **Another document type** and choose one that another layout has. *Expect* a sentence naming that layout, and nothing changed until you press **Use this layout**.
- [ ] 96.5 **Line columns**: move one with the arrows and untick one. *Expect* the preview to follow, left to right.
- [ ] 96.6 **New layout** → start from a copy of one of yours. *Expect* the copy to open, used for nothing yet.

## 97. Call sheet layout editor like the document one (new, 2027-01-01; DD9)
Before you start: the server update done, signed in as owner or admin, on the Mac.
- [ ] 97.1 Settings → Design → Documents, pick a call sheet layout, browser window wide. *Expect* the preview on the right, as for a document layout.
- [ ] 97.2 Make the window narrow. *Expect* the preview to move underneath and nothing to scroll sideways.
- [ ] 97.3 Press one of the add buttons under the page. *Expect* the block at the end of the page and in the preview. Drag another button onto the page. *Expect* it where you dropped it.
- [ ] 97.4 Click a block on the page. *Expect* its settings beside the page, or under it in a smaller window.

## 98. Night, Saturday, Sunday and holiday surcharges (new, 2027-01-01; OT4)
Before you start: the server update done, company country Austria, a project with 10 daily hours, a crew role with a day rate.
- [ ] 98.1 Project → Settings. Choose **All-in contract**. *Expect* all three boxes under "What the overtime sheet charges" to switch off. Switch **Night surcharges** back on and save.
- [ ] 98.2 Choose 10 hours again and save. Book a Saturday 09:00 to 18:00 and a Sunday 09:00 to 18:00, create the overtime sheet. *Expect* a Saturday surcharge line (from the 5th hour) and one Sunday line for 1 day at +100 %.
- [ ] 98.3 On the sheet, type another price per day for the Sunday line, *Expect* the Sunday amount to follow. *Expect* no per-person tick for short engagements.
- [ ] 98.4 Approve, download the PDF and add the sheet to a draft invoice. *Expect* every surcharge named, the Sunday one counted in days.
- [ ] 98.5 In Project → Settings untick only **Saturday, Sunday and holiday surcharges** and save. Make a new sheet for a long Sunday (discard a draft first). *Expect* overtime at +50 % and +100 % and no Sunday line.

## 99. Layout editor after your test (new, 2027-01-01; DD10)
Before you start: the server update done, signed in as owner or admin, in Safari.
- [ ] 99.1 Settings → Design → Documents. Change the name of a layout and do not save. At the top, pick a document type under "Use this layout for". *Expect* it to work, and your changed name to stay.
- [ ] 99.2 *Expect* no "Preview as". The preview shows the document the layout is used for.
- [ ] 99.3 With two document types on the layout, press the eye on the second line. *Expect* the preview to change to that document.
- [ ] 99.4 Switch English off on that line. *Expect* the language choice above the preview to disappear and the preview to be German.
- [ ] 99.5 Switch English on again. *Expect* the language choice back above the preview, next to the letterhead choice.
- [ ] 99.6 *Expect* name, theme and the buttons in one straight line.

## 100. Settings pages look the same (new, 2027-01-01; UI-S1)
Before you start: the server update done, signed in as owner or admin, on the Mac in Safari.
- [ ] 100.1 Open Settings and click through every entry and every tab in Admin. *Expect* the headline in the same place and size on each page, with no icon beside it.
- [ ] 100.2 Look at the menu. *Expect* **Document texts** directly under **Design**, in the same group.
- [ ] 100.3 Settings → Calendars, then reload the page (Cmd+R). *Expect* your calendar settings, not an error sentence.

## 101. Settings at the bottom left (new, 2027-01-02; UI-S2)
Before you start: the server update done, on the Mac in Safari.
- [ ] 101.1 Look at the bottom left. *Expect* a gear with **Settings** (German: **Einstellungen**), no name or email.
- [ ] 101.2 Click it. *Expect* your Profile page, the entry highlighted, and **Log out** further down the page.
- [ ] 101.3 Click **Collapse**. *Expect* only the gear, and "Settings" when you point at it.

## 102. Stop picker beside the project name (new, 2027-01-02; UI-S3)
Before you start: the server update done, on the Mac in Safari, in a project with stops.
- [ ] 102.1 Open the project. *Expect* the stop picker right beside the name, in the same text size, with no word in front of it; then the status; the project number at the far right.
- [ ] 102.2 Pick a stop. *Expect* the tabs to show only that stop, as before.
- [ ] 102.3 Open a project without stops. *Expect* the status right after the name.
- [ ] 102.4 On the iPhone, open the project with stops. *Expect* nothing to scroll sideways.

## 103. Logo popup and the editor's spacing (new, 2027-01-02; DD11)
Before you start: the server update done, signed in as owner or admin, on the Mac in Safari.
- [ ] 103.1 Settings → Design → Documents. *Expect* the preview to start right beside the layout on a wide window, and underneath it on a narrow one.
- [ ] 103.2 Press **Change logo**. *Expect* your logo with a window on it. Drag a corner inwards, drag the window to another spot, move **Zoom**. *Expect* "In the logo box" to follow.
- [ ] 103.3 Press **Apply**, then **Save layout**, then **Render PDF preview**. *Expect* the PDF to show the same part of the logo.
- [ ] 103.4 Press **Change logo** again. *Expect* the window where you left it. **Show the whole picture**, then **Cancel**: nothing changes.

## 104. Calendar entries open the project (new, 2027-01-02)
Before you start: the server update done, a project with a shoot day and a booked crew member.
- [ ] 104.1 Dashboard → the calendar widget. Click a day, then the project's entry under the month. *Expect* the project's Kalender tab on that month with that block open, not "page not found".
- [ ] 104.2 Planner → click a shoot, crew or equipment entry. *Expect* the same.
