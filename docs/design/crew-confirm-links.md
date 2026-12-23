# Crew confirm links and automatic updates — design

**Changed 2026-12-23 (SCOPE D314, overrides the text below):** a yes by link does **not** book. It records "available"; the producer books whom they want, and automatic call sheet emails go to booked people only. Automatic reminders are a later wish (`docs/backlog.md` L3).

**Status: design only, nothing built (2026-12-18).** Written from Mathias's ask: crew accept or decline a booking, or acknowledge a call sheet, from a link with **no login**; **saying yes switches on automatic updates**, above all the call sheets before the shoot, and **a call sheet needs an Approved state before anything goes out by itself**. He chose **email**, plus **Copy link** so the producer can send it through whatever the crew actually reads; **SMS and WhatsApp are parked** in `docs/backlog.md` (L1, L2). Standing rule (2026-12-10): everything FilmBill uses or implements is open source or self-built, no proprietary APIs or SDKs. He also asked for great phone use, so the crew page is designed phone first (§2).

Confidence tags: **[Certain]** read in this repo or a standard; **[Likely]** strong reference, not tested here; **[Guessing]** filling a gap.

## 0. The uncomfortable part first

* **A confirm link is a password that anyone can forward.** Whoever holds it can answer for that crew member. For "I can do 12–14 January: yes or no" that is acceptable, so the page holds **nothing worth stealing**: no rates, no budget, no other bookings. It would not be acceptable for anything with money in it, and this design never puts any behind a link.
* **An automatic mail to a whole crew cannot be recalled.** A wrong call sheet sent to 40 people at once is the worst thing in this design. That is why nothing is sent by itself until a person with the right permission **approves one exact revision**, and why the send waits a short **grace period** with a Stop button (§5).
* **Mail scanners open links.** Microsoft Defender Safe Links, corporate gateways and some phone mail apps fetch every link in a message **[Likely]**. So a `GET` of the link must **never** change anything, and "the link was opened" is **not** a read receipt. Only a button press (a `POST`) counts. The producer sees answers, never "opened".
* **With Copy link, FilmBill cannot know whether a message was delivered.** For email it knows "the mail server accepted it" (D246), which is not "delivered" either (B3). For a pasted link it knows only "link created" and, later, "answered". The screen says so in those words.
* **A "yes" by link is a confirmation, not a contract.** It sets the booking to *booked* like a phone call does today, with a note saying how. Rates and terms are still agreed outside this page.

## 1. What exists today (read from the repo)

* **Crew assignment** (`crew_assignments`: strip, person, role, status `scheduled / booked / declined / cancelled`, `status_note`, `booked_on`, `booked_by`; days in `crew_assignment_days` with optional own call/wrap) **[Certain]**. Allowed moves: `scheduled → booked`, `scheduled → declined`, `booked → cancelled`, `booked → scheduled` (with a note), and Restore from declined or cancelled back to `scheduled` **[Certain]**. `booked_by` is nullable **[Certain]**, so a booking made without a logged-in user fits.
* **Confirmation is by hand today** ("marked by hand, with a note on how", e.g. "by phone") **[Certain]**. The link replaces the phone call; it adds no new booking status.
* **A call sheet has no approved state.** Releasing writes an immutable numbered revision with its stored PDF and change sentences; revisions and the log are append-only by trigger; sending is manual through the review window or "Mark as sent" (D185, D274) **[Certain]**. `callsheets.view/edit` is owner, admin, producer (D188) **[Certain]**. The send window mails **one message per address**, checks the PDF hash, and writes a `marked_sent` event with `automatic` in the payload **[Certain]**; the event's `kind` list is a database CHECK, so a new kind is a migration **[Certain]**.
* **A call sheet carries a crew table**, with phone and email columns that can be hidden **[Certain]**: the PDF can hold other people's contact details.
* **One unauthenticated route already exists, and it is the pattern to copy:** `GET /calendar/feed/{token}.ics` (D294). 32 random bytes, only the SHA-256 stored, the same 404 for wrong, revoked and "person lost access", 30 wrong tokens per IP in ten minutes then 429, access re-checked on every fetch **[Certain]**.
* **Public web routes:** only `/login`, `/setup` and the `/invite/` prefix; a comment in `middleware.ts` explains why a prefix that matches no route is dangerous **[Certain]**. `middleware.test.ts` and `middleware-setup-gate.test.ts` pin the list.
* **The dashboard's to-dos already read booking status** (D288: crew declined within 21 days, crew not confirmed within 14) **[Certain]**, so link answers update them by themselves.
* **Contacts** have emails and phones (`party_contact_points`) and a language (`parties.language`) **[Certain]**. **Celery beat** exists and runs hourly and five-minute jobs **[Certain]**; a one-off delayed task (`eta`) fits the grace period **[Likely]**.
* **The send flow rule** (Mathias, 2026-12-09): send only through the checkout-style review window with download, print and send; the address is prefilled, more can be typed, each address is a removable chip; same flow for every email **[Certain, from project notes]**.

## 2. What the crew member sees (phone first)

Address: `https://<host>/c/<token>`. One page, one column, no login, no cookies, no menus. **Designed at 360 px wide**; buttons at least 48 px tall; text at least 16 px (so iOS does not zoom into a field); follows the phone's light or dark mode; German or English by the person's language, with a small toggle.

```
 [company logo]  YON Studio

 Hi Anna,
 can you work on this?

 ┌──────────────────────────────┐
 │ Spot Sommer                  │
 │ DoP · Graz shoot             │
 │ Tue 12 – Thu 14 Jan 2027     │
 │  12 Jan  07:00 – 19:00       │
 │  13 Jan  07:00 – 19:00       │
 │  14 Jan  08:00 – 16:00       │
 │ Location: Studio 3, Graz  ⌖  │  ← opens a map
 │ Questions: Mathias  ☎ tap    │
 └──────────────────────────────┘

 [   Yes, I'm in   ]   (big, solid)
 If you say yes, we email you the
 call sheets and changes for this
 job. You can stop that any time.

 [   I can't make it  ] (big, outlined)
 [ Add to my calendar ]  (small link)
```

* **Yes** → one confirmation line and what happens next ("Mathias has been told. You will get the call sheet by email once it is approved."). **I can't make it** → an optional one-line reason, then confirmed. The sentence about updates sits **right above the Yes button**, so the consent is read before it is given.
* **After yes, the page becomes "your job":** the latest **approved** call sheet (revision number, date released, **Download PDF**, **Got it**), the same terms, **Add to my calendar**, and a small **Stop emails about this job**. Before any sheet is approved it says "No call sheet yet. We will email you when it is ready."
* **Add to my calendar** downloads a one-event `.ics` (open standard; reuses `services/ics.py`). **Map** is an OpenStreetMap link (already used for locations). **Phone** is a `tel:` link to the production contact.
* **Never on the page:** day rate, role rates, anything from the budget, other crew (except what the PDF itself holds, Q5), other projects, the person's other bookings.
* **States, each a plain page:** *ask*, *thanks, you said yes*, *thanks, you said no*, *details changed, please answer again*, *you have already answered* (with how to change it), *updates stopped*, *no longer needed*, *this link is no longer valid*, and the 404 for anything unknown.
* **Accessibility:** real buttons and labels, visible focus, contrast checked in both modes; screen-reader order = visual order.

## 3. What the producer sees

* **Crew tab of a strip, per person:** a chip next to the status: *Not asked · Asked 18 Dec · Said yes by link · Said no by link · Link expired*; next to it *Gets updates* or *No updates*, and for the latest approved sheet *Got it for rev 2* or *Not yet*. Buttons per person: **Ask to confirm**, **Copy link**, **Copy message**, **Remind**, and a switch **Send updates** (§5). A bulk **Ask everyone who is scheduled** (nobody preselected: "everybody" is a decision, not a default).
* **Ask to confirm** opens the **same review window** as quotes and call sheets: To (the person's email as a removable chip, more allowed), subject and text (editable, German or English by the person's language, else the company's), a preview of the page the person will get, **Send** and **Copy link**. One message per person.
* **Copy link and Copy message** (Mathias's wish): *Copy link* copies the address; *Copy message* copies a ready sentence with the link in the person's language ("Hi Anna, are you free 12–14 Jan for Spot Sommer as DoP? Yes or no here: https://…"), editable first. Pasting it into WhatsApp, Signal, iMessage or a text is the producer's own step, outside FilmBill. FilmBill records "link created by Mathias, copied", and later the answer. The window says: "FilmBill cannot see whether this message arrives."
* **Answers reach the producer three ways:** the booking status changes (so the planner, the dashboard to-dos and the clash warnings already work); an **in-app notification** to the people who may edit the project ("Anna declined Graz shoot: 'family event'"); the audit log and the booking's note ("Confirmed by link, 18 Dec 14:03").
* **Everything stays reversible by the producer:** Restore, reopen, cancel all work as today. A link answer never locks anything.

## 4. How the link works

| Rule | Decision |
|---|---|
| **One link per assignment**, stable across mails | The booking question and every later call sheet revision use the same link, so a crew member keeps one bookmark per job. A new link replaces the old one at once. |
| **Token** | 32 random bytes, URL-safe, like the calendar feed. Stored **hash for lookup plus the token encrypted** with `secrets_service` (Fernet over `jwt_secret`, as SMTP passwords are), so Copy link works any time. **Trade-off:** a database leak would expose live links; the damage is limited to "yes or no and a PDF for one job", and rotating `jwt_secret` kills them all. The calendar feed stores only the hash because its owner sees it once; here the producer needs it again (Q12). |
| **Reads never change state** | `GET /crew-links/{token}` only reads. Answering is `POST /crew-links/{token}/answer`. No cookie, so there is nothing for CSRF to ride on. |
| **The answer binds to what the person saw** | Each request stores a **terms hash** of days, call/wrap, location and role. The page sends the hash it displayed. If the producer changed anything since, the POST is a 409 and the page reloads with the new terms ("Details changed since we asked"). Nobody accepts Tuesday and ends up on Wednesday. |
| **Who may answer, when** | While the booking is `scheduled`: *Yes* → `booked` (note "Confirmed by link", `booked_on` now, `booked_by` empty), *No* → `declined` (note = their reason). **Once it is `booked` or `declined`, the page shows the answer, and "Change my answer" only sends the producer a notification**; it does not flip the status. One sentence: the link can settle an open question, nothing else. **[Guessing]**, Q4. |
| **Cancelled or removed** | "This job is no longer going ahead for you." Nothing else is shown, no PDF, and updates stop. |
| **Expiry** | The link stops working **7 days after the last day of the assignment** [Guessing]; the page then says "This link is no longer valid, ask <producer>". A deleted project or a person who lost the contact answers 404. |
| **Revoke** | *Send a new link* and cancelling the assignment both end the old one. |
| **Wrong token** | Same 404 for unknown and revoked; **30 wrong tokens per IP in ten minutes → 429**, copied from the feed. The answer route has its own limit (10 per token per hour) so a forwarded link cannot flood the notification list. |
| **Headers** | `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex`, `Cache-Control: no-store`, no third-party scripts, fonts or images, so the token never leaves in a referrer or an analytics call. |
| **Call sheet PDF behind the link** | `GET /crew-links/{token}/call-sheet/{n}.pdf`: only **approved** revisions (not merely released) of sheets of this person's strip where the person is on the sheet, only **after they said yes**, hash checked as in the send window. **Caveat:** the PDF may hold the crew table with other people's phones. That is what email does today, but a link is easier to forward than a mail (Q5). |
| **Audit** | Every state change writes an audit event with an `Actor` without a user (the type allows `user_id=None`, **[Certain]**) and the person's contact id in the payload; `ip` and `user_agent` are recorded as for any actor. The link events (§6) are append-only. |
| **Company scoping (rule 6)** | The token row carries `company_id`, and **every query behind a public route filters by it**; there is no way to name another assignment. Tests: a token of company A never returns a field of company B; the authenticated routes (ask, remind, new link, approve) return 404 across companies and each gets a `test_company_isolation` case. |

## 5. Updates, and the approved call sheet

**What "updates" means in this build:** the **approved call sheets** for the job, the first one and every later revision, each by email to the crew member who has updates switched on. Nothing else is sent by itself (changes to a confirmed person's own days, and cancellations, are offered to the producer as a one-click "tell Anna", Q9).

**Who gets updates.**

* **Saying yes by link switches them on**, with the consent sentence above the button (§2) and a **Stop emails about this job** link in every mail and on the page. Stopping tells the producer and writes an event; it does not change the booking.
* **Crew booked by hand** (a phone call) have updates **off**; the producer can switch **Send updates** on per person, because that is the producer's own statement that the person agreed [Guessing], Q2.
* **A person who says yes after a sheet was already approved** gets the latest approved revision once, right then.
* Declined, cancelled, stopped and expired never get anything. Someone with no email address is listed as **"no email: copy link"** in the approval window, so nobody is dropped silently.
* These are job messages to people engaged on the job, not marketing **[Likely]**; this is not legal advice. The visible consent and the stop link are the safe version either way.

**The approved state (new).**

```
 Draft ──release──▶ Released r2 ──approve──▶ Approved r2 ──(grace)──▶ Sent to 11 of 12
                       │                          │
                       └── nobody receives        └── Stop within the grace period → back to Released r2
                           anything by itself
```

* **Approval belongs to one revision**, never to the live draft: the thing that goes out is the immutable PDF with a stored hash. Revision 3 is released and sits there until someone approves it; the crew page and the mails keep showing revision 2, the latest **approved** one.
* **A new permission `callsheets.approve`**, owner, admin and producer by default (same roles as `callsheets.edit` today, so nothing changes until a company narrows it) **[Guessing]**, Q6. Without it the editor shows "Released, waiting for approval by someone who may approve" and says why the button is gone (rule 17c). Whoever releases may approve their own sheet unless the company turns on "a second person must approve" [Guessing, left out of the first build, Q6].
* **Approve and send…** opens the review window, which shows: **who will receive it** (names and addresses; people without an email with Copy link), **what changed since the last approved revision** (the revision's change sentences), the PDF, editable subject and text (built-in wording per sheet language, as D274), and **when**: **Send now** (default) or **Send at** a date and time in the company's time zone (for "the evening before the shoot"), plus a tick **"Approve only, I will send it myself"** which sets the state and mails nothing.
* **Grace period:** after Approve the mails wait **10 minutes** [Guessing] (a delayed Celery task), with a banner on the sheet: "Revision 2 goes out at 14:12 to 11 people. **Stop**." Stop returns the revision to Released and writes an event. After the mails are queued there is no stop. A scheduled send ("Send at") can be stopped any time until its minute.
* **One message per person**, each with the PDF attached **and** that person's own link (booking terms, **Got it**, Stop emails), reply-to the approver; each person-and-revision is sent **once** (a second approval of the same revision, or a retry, never mails twice; an explicit **Send again** exists as today).
* **Failures are told:** accepted by the mail server is "sent", not "delivered" (D246). A refused mail writes an event and a notification to the approver ("2 of 12 call sheet mails failed: Anna, Ben"), as D274 does.
* **The existing manual send window stays**, for extra recipients, a person without updates, a re-send, and for revisions nobody approved; those are logged as today. `marked_sent` events from the automatic run carry `automatic: true` and the approval's id.
* **Not deceptive about "automatic":** the sheet's log says who approved which revision, at what time, to whom it went and who has pressed **Got it**.

## 6. Data model (one migration, next free number after 0064)

* `crew_links` — `id`, `company_id`, `assignment_id`, `token_hash` (unique), `token_enc`, `created_by`, `created_at`, `expires_at`, `revoked_at`, `updates_on` (bool), `last_opened_at` (diagnostic only; **never shown as "read"**).
* `crew_link_events` — **append-only** (trigger like `call_sheet_events`): `id`, `company_id`, `link_id`, `at`, `kind` (`created, sent_email, copied, reminded, answered_yes, answered_no, change_requested, acknowledged, updates_on, updates_off, rotated`), `terms_hash`, `revision_number`, `payload` (reason text, address).
* `call_sheet_approvals` — `id`, `company_id`, `call_sheet_id`, `revision_id`, `approved_by`, `approved_at`, `send_mode` (`now`, `at`, `none`), `send_at`, `stopped_at`, `stopped_by`, `queued_at`. Revisions stay untouched (append-only); the state of a revision is **derived**: released, approved, stopped, queued. One live approval per revision (partial unique index).
* `call_sheet_events.kind` CHECK gets `approved`, `approval_stopped` (a migration, as above); the per-person mails reuse `marked_sent`.
* `NotificationType` gets a `crew` value, as migration 0062 did for `catalog` **[Certain]**; the permission `callsheets.approve` is added in the permission table.
* No change to `crew_assignments`: status and note carry the booking result. "Asked 18 Dec" is derived from the events.
* `KNOWN_PROJECT_TABLES` (see the `delete-drafts-and-projects` notes) and the delete-blocking rules need the new tables added, or deleting a project with crew links breaks. **An approved revision counts as released** for the existing "a released call sheet blocks a project delete".

## 7. Build surface

* **API, public** (`routers/crew_links_public.py`, no auth, tests like the feed): `GET /crew-links/{token}`, `POST /crew-links/{token}/answer`, `POST /crew-links/{token}/updates` (stop or start), `GET /crew-links/{token}/job.ics`, `GET /crew-links/{token}/call-sheet/{n}.pdf`.
* **API, authenticated** (`projects.edit` plus `parties.view`; **no rates**): compose, ask, remind, rotate, list links; for sheets `POST /call-sheets/{id}/revisions/{n}/approve`, `…/approve/stop`, `GET …/approve/preview` (recipients and what changed), permission `callsheets.approve`. Each route needs the three snapshot updates from the Crew & Roles work: `openapi_paths.txt`, the `test_crew_api` surface list, and a `test_company_isolation` CASES entry **[Certain, from project notes]**.
* **Worker:** one Celery task per approval (delayed by the grace period or `send_at`), idempotent per (revision, link); a beat net every five minutes picks up an approval whose task was lost.
* **Web:** public page `app/c/[token]/page.tsx`; `/c/` added to `PUBLIC_PREFIXES` (**the only public prefix added**) with tests in both middleware test files; planner chips, Ask window (reuses the send-window component), Copy buttons, the Approve window and the state chip on the call sheet list and editor. API types by `pnpm gen:api`.
* **Words:** all page text in the German and English dictionaries; user-facing messages follow rule 17f ("Anna", "this job", "your producer"; no "token", no "revision hash").
* **Tests that must be real (rule 17b):** the public page against a real API with a real token; **GET does not change status** (the scanner case); a forwarded token answers the same person's job and nothing else; changed terms give 409; the rate limit fires; **an unapproved revision is never mailed and never offered on the page**; approval then Stop inside the grace period sends nothing; the same revision is never mailed twice; a person who stopped updates gets nothing; a real Celery worker sends the approved mail to a real SMTP sink (Mailpit, already in the dev stack), not a patched sender; a Playwright test at 360 px proving both buttons are visible without scrolling, ≥ 48 px, and Yes works end to end.

## 8. Delivery options compared (honest version)

| Channel | Open source / self-built? | Cost and effort | Reaches crew | Verdict |
|---|---|---|---|---|
| **Email from FilmBill** (existing SMTP, review window) | Yes, already built | Nothing new | Everyone with an address; some read late | **Build now** |
| **Copy link / Copy message**, producer pastes into any app | Yes (plain text; FilmBill talks to no messenger) | A button; same page | Whatever the crew reads, including WhatsApp and Signal | **Build now** (Mathias's request) |
| **Self-hosted SMS** through an Android phone running an open-source gateway | App and server Apache-2.0 **[Likely]**; in its "private" server mode, wake-up pushes still go through the vendor's service **[Likely]**, which needs a decision under the rule | A spare phone with SIM, always on; SMS cost; carriers may throttle bulk text **[Guessing]** | Everyone with a mobile | Parked (backlog L1) |
| **Paid SMS API** (Twilio and similar) | **No**, proprietary | Per message | Everyone | Breaks the rule |
| **WhatsApp Business Platform (Meta)** | **No**, proprietary API, business verification, approved templates, per-conversation fees **[Likely]** | Weeks of setup | Almost everyone | Breaks the rule (backlog L2) |
| **Unofficial WhatsApp libraries** (reverse-engineered, open code) | Code is open, the service is not; they break WhatsApp's terms and numbers get banned **[Likely]** | Fragile | — | Do not |
| **Push or chat inside FilmBill** | Yes | Presence, push, moderation | Only people who install and log in | Not wanted: the point is "no login" |

Note: because **automatic updates ride on email only**, a crew member who never reads email gets nothing by itself. That is the real cost of parking SMS and WhatsApp; **Copy message** is the workaround, and the approval window lists exactly the people it applies to.

## 9. Not in this build

SMS, WhatsApp, Signal; replies to a mail counting as answers; a crew login or crew app; rates, counter-offers or day changes on the page (a decline reason is free text); read receipts; automatic reminders (a manual **Remind** exists); a second-person approval rule; automatic mail for other documents (equipment and rental lists do not exist yet; they would reuse the approval and the subscription); one link spanning several strips.

## 10. Slices (each its own PR, merged on green CI)

1. **API**: migration, services, public router, authenticated routes, isolation tests, the §7 test list. No UI.
2. **Public crew page** `/c/[token]`, phone first, all states, `.ics`, middleware change and tests, 360 px Playwright test.
3. **Producer side**: chips, Ask window (email), Copy link, Copy message, notifications.
4. **Approved call sheets**: the permission, the Approve window, grace period and Stop, the automatic per-person mail with the link, *Got it*, the PDF behind the link, state chip on the list.
5. **Reminder** button, and automatic reminders if Q10 says so.

## 11. Questions for Mathias (the default in bold; I build the defaults if you say "go")

The first four decide how it feels; the rest I would just build as written unless you object.

1. **Yes by link sets the booking to booked straight away**, with the note "Confirmed by link". Or only mark "said yes" and wait for you to press Booked?
2. **Saying yes switches on automatic emails of approved call sheets for that job, with a Stop link in each mail.** For people you booked by phone, updates are **off** until you switch them on per person. OK, or should everyone booked get them?
3. **Approving a call sheet sends it after a 10-minute grace period with a Stop button**, or at a time you choose (for example the evening before). Or send instantly with no grace?
4. **After a yes or a no, a change of mind comes to you as a notification, and you change the status.** Or may crew flip it themselves until, say, 14 days before the first day?
5. **The call sheet PDF is behind the link, only after a yes, only the latest approved revision, and it still contains the crew table.** Keep, or send crew a version without other people's phone numbers (needs a call sheet option)?
6. **Anyone who may release a sheet may also approve it** (new permission `callsheets.approve`, same roles today: owner, admin, producer). Do you want a separate approver, or a rule that a second person must approve?
7. **The link is valid until 7 days after the last day of the job.** Longer, shorter?
8. **The page shows role, strip name, days, call and wrap, location, and your name and phone as contact, and nothing else.** Anything to add (parking, a note per person)? Anything you would not show (the project name)?
9. **If you change a confirmed person's days or call time, or cancel them, FilmBill offers "Tell Anna" as a button and sends nothing by itself.** Or should those go out automatically as well?
10. **No automatic reminders, only the manual Remind button.** Or: remind once after 3 days without an answer?
11. **One link per job (strip).** A person on three stops gets three links. Or one link per person and project listing their stops?
12. **Copy link works at any time, so the link is stored encrypted in the database** (§4). The alternative is to show it once, then only "new link" (safer in a leak, awkward for you). OK with the first?
