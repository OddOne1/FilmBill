# Document vault — design

**Status: V1 and V2 built 2026-12-29 (migrations 0092 and 0093, SCOPE D337 and D338, prompts 88 and 89); V3 part a (contact Documents tab, Send; no migration, D340, prompt 91) built the same day, part b (documents on notes; migration 0095, D342, prompt 93) built the same day, V4a (Mathias's answers of 2026-12-29: reminders 60/30/14/7, view-only cannot download, mail limit 18 MB with approval above 15, notes without a tight limit, virus scan; migration 0101, D365-D369, prompt 116) is built; V4c (2027-01-01: a kind of the company's own can be deleted, its documents stay without a kind; migration 0110, D382, prompt 117; every kind, the built-in ones too, can be deleted) is built; scan-to-PDF and PDF thumbnails (the rest of V4) are not, they wait for his answer. V3a keeps the contact as one field on the document (`party_id`), not the `vault_links` table of §3: one contact per document, which is what V1 stored.** V2 follows §3 and §6 except: reminders go to the file's owner and, by kind, to admins, only if they can open the folder; there is no dashboard widget or calendar entry yet; and the dates of a file are checked against the project's last shoot day, not against each person's own booking. Written as a design on 2026-12-18. V1 differs from §3 and §10 in six places: no `vault_kinds` table (a fixed list of ten kinds), no `vault_links`, no 30-day trash purge, no company quota, no editing of the folder template, and HEIC photos download only. Everything else in §4 (who may see what) is built as written. From Mathias's brief: a vault per project and one for the whole company. It holds permits, contracts and insurance with expiry warnings, our own quotes, and the quotes of the people and companies we work with. It has folders, and access to a folder can be limited to certain team members. It must work well on a phone, like everything else. Items marked **[Guessing]** are proposals, **[Likely]** has a reason next to it. Questions for Mathias are in §11.

## 1. What a person sees

A **Documents** entry in the sidebar opens the company vault (the **Files** view below, nothing else). Every project gets a **Documents** tab, and since Mathias's 2026-12-18 answer that tab is also the home of the project's paper: it has sub tabs **Files · Quotes · Invoices · Call sheets · Notes**. **Files** is the vault, the project's folder opened in place. The other four are the screens that exist today (and the notes of PR 101), moved here unchanged; they keep their own permissions (`quotes.view`, `invoices.view`, `callsheets.view`, notes), and a sub tab a person may not use is not shown.

```
Company documents/         insurance certificates, registrations, company contracts
Contacts/                  one virtual folder per contact (see §3), nothing is stored here
Projects/
  2026-014 Season One/
    Permits/
    Contracts/
    Insurance/
    Quotes — received/     uploaded by hand
    Stop 3 · Graz/         one folder per stop, same set of subfolders
```

* A folder shows its files as rows: name, kind chip, who it concerns, expiry, size, who added it. Filters: **Expiring**, **Added by me**, kind. Search finds name, tags, notes, kind, contact and project, and only ever finds what the person may open.
* Opening a file shows a preview (PDF and images), its **versions**, its **links** (project, stop, contacts), its expiry, and the buttons **Download**, **Send**, **Replace with new version**, **Move**, **Delete**.
* **Upload** takes many files at once, by drag and drop or the file picker. A project's folder set (Permits, Contracts, Insurance, Quotes received, Images) is created from a company template the first time someone opens the tab, not when the project is made. The stop folders appear with the stops.
* Red and amber badges on folders and in the sidebar say how many files have expired or expire within 30 days (§6).

### The project's tabs, regrouped (Mathias, 2026-12-18)

Today a project has eleven tabs in one row (the screenshot he sent). Two groups merge:

```
Overview · Calendar · People & gear · Time · Locations · Budgets · Documents · Deliverables · Settings
People & gear: Crew · Gear                       (sub tabs)
Documents:     Files · Quotes · Invoices · Call sheets · Notes   (sub tabs)
```

* **People & gear has just Crew and Gear** (Mathias, 2026-12-18); Locations and Time stay their own tabs.
* **Tasks** (notes design, PR 101) are part of the **Overview**, not a document tab. Mathias also wants the Overview to become a real overview of the project's information (budget figures, overdue tasks and so on) with the name and other detail fields moved to **Settings**. That is a change to the Overview and to the notes design, not to the vault, and is passed to the coordinator.
* The regrouping applies to **web and phone alike**.
* Sub tabs sit directly under the tab row and keep the choice in the address (`?tab=documents&sub=quotes`, the same `use-url-state` the Finance page uses). **Old addresses redirect** (`?tab=quotes` opens Documents → Quotes, and likewise invoices, call sheets, crew, gear), as `/parties` did for Contacts (D116), so no bookmark, email link or notification breaks. A test per old address asserts the redirect.
* **Phone**: nine tabs and two sub-tab groups fit far better than eleven; the phone audit found the 11-tab row pushes the whole page 581 px sideways. Sub tabs on a phone are a second scrolling chip row, never a second page-wide row.
* **Not built by the vault.** The phone thread ("Make every screen work on a phone") builds the Documents tab (Call sheets, Quotes, Invoices) and the **People & gear** tab with a reusable sub-tab strip, right after PR 105. The vault only adds **Files** (and later Notes) as sub tabs of Documents, using that strip.

## 2. The words

The screen says **Documents**, the folder of a company's own papers **Company documents**. A file has a **kind** (Permit, Contract, Insurance, Quote received, …), never a "type" (that word is taken by quote and invoice). **[Guessing]** the sidebar word: "Documents" because Mathias said "vault" for the idea, and a crew member reads "Documents". Tell me if you prefer "Vault" on screen.

## 3. Data model

New tables, all company-scoped (rule 6), never hard-deleted except as in §8. Migration number: next free at build time, single head.

* `vault_folders` — `id`, `company_id`, `parent_id`, `name`, `scope` (`company | project | stop | system`), `project_id`, `stop_id` (set for the project and stop roots, null below them), `restricted` (bool), `is_active`. A project root folder is created lazily and **cannot be renamed, moved or deleted by hand** (its name follows the project). User folders below it can.
* `vault_folder_access` — `folder_id`, `subject_kind` (`user | role`), `user_id` or `role`, `level` (`view | edit`). Only read when `restricted` is true (§4).
* `vault_files` — one row per document: `folder_id`, `name`, `kind_id`, `party_id` (who it concerns, optional), `tags`, `notes`, `current_version_id`, `owner_user_id` (the person warned about expiry, default the uploader), `is_active`, `deleted_at`.
* `vault_file_versions` — append-only by trigger, like `document_versions`: `file_id`, `version_no`, S3 key, `sha256`, size, content type, original file name, `valid_from`, `expires_on`, `uploaded_by`, `uploaded_at`, `note`. **Expiry belongs to the version**, not the file: a renewed insurance certificate is a new version with a new date, and the old one stays on record.
* `vault_links` — `file_id` plus one of `project_id | stop_id | party_id` (and `note_id` once notes exist). A file lives in **one folder** and is **linked** to as many projects, stops and contacts as needed. That is how a supplier's quote shows up in the project folder and on the supplier's Contacts → Documents tab without a second copy.
* `vault_kinds` — data, not code (rule 7): name, `has_expiry`, default reminder days, who is notified besides the owner, `is_system`. Seeded: Permit, Contract, Insurance, Location agreement, Release / consent, Risk assessment, Quote (ours), Quote received, Other. Editable in Settings → Documents. **[Guessing]** the seed list.
* `vault_expiry_notices` — which warning was sent for which version, so a nightly job never repeats one.

Files are stored once in S3 under `vault/<company>/<file>/<version>`, through the existing S3 service. The vault is the general file store: the tax archive of SCOPE §9 should later be a **view** onto these same files (sections and years are metadata), not a second storage system **[Likely]**, because two stores would mean two sets of access rules.

## 4. Who may see what

Two layers, and the second can only narrow the first.

1. **Role baseline** (new keys in `services/permissions.py`): `vault.view`, `vault.edit`, `vault.manage`.

| Role | Sees | Uploads / edits | Folders and access lists |
|---|---|---|---|
| Owner, admin | everything | yes | yes |
| Accountant, producer | every folder that is not restricted against them; **Permits (and Contracts, Insurance) only the producer, not the accountant** | yes | create folders; **cannot** change who may see a restricted folder |
| Staff | **only folders shared with them by name** | only if given edit | no |
| Tax advisor | **only folders shared with them by name**, read only (already 2FA) | no | no |

2. **Folder access.** A folder is *open* (follows the role baseline) or *restricted*. A restricted folder lists the people (or roles) who may open it, each with **view** or **edit**. **The nearest restricted ancestor decides**, and a subfolder can only restrict **further**, never widen: if Permits is limited to three people, a subfolder inside it cannot be shared with a fourth. **Decided (Mathias, 2026-12-18).**

Rules that must hold, each with a test:

* **A folder you may not open does not exist for you.** Not listed, not counted, not in search, not in the "expiring" badge, not in the project's file count; a direct address answers 404 (rule 6's spirit, same as budgets for staff in D77). A test asks every list, count and search as a restricted-out user and asserts the file's name appears nowhere in the response.
* **Owner and admin can always open every folder**, so nobody can lock the company out of its own papers. Every opening of a restricted folder by someone who was not on its list is audited. Decided, see §11.
* **The vault never widens anything.** Quotes, invoices and call sheets are not stored in the vault (§5); the sub tabs next to Files show them under their own permissions, and a folder's access list has no say over them. A file attached to a note is shown to a reader only if both the note and the file's folder allow it.
* Access is checked **again when the download link is made**, and the link lives minutes, not the 24 hours of `files.proxy_url_for` (those tokens are scoped to a prefix and would outlive a removed access). One token per file version.
* Removing a person from a list takes effect on their next request. Removing a person from the company removes their entries (cascade) and keeps the files they uploaded.
* Moving a file into a narrower folder asks "Only 3 people will be able to see this"; out of a restricted folder asks "Everybody who can open Contracts will see this".

## 5. Our quotes, and quotes from others

* **Our quotes** are not copied or mirrored into the vault. They are the **Quotes** sub tab right beside **Files** in the project's Documents tab (and the sidebar's Quotes), with the permissions they already have. There is exactly one stored PDF per finalized quote, so a finalized document is never overwritten (rule 3) and there are no two "truths". **[Likely]** a mirror row adds nothing now that both sit in the same tab. **Gap to know about:** access to quotes follows **roles** (producer, accountant, …), not individual people, so "only these three people may see quotes of this project" is not covered by folder access. If that is wanted it is a separate, per-document access feature and is not part of this design.
* **Quotes from people and companies we work with.** Uploaded files of kind **Quote received**, linked to the contact (supplier, rental house, location owner) and to the project or stop. Optional fields on the version: amount, currency, valid until (the last one is the expiry, so an offer that lapses shows amber). The amount is **not** read by the budget or the finance page in this build; a later step can offer "use as a commitment on this budget line". Decided, see §11.
* **Contracts, permits, insurance** are ordinary files with a kind. Insurance usually belongs to the company or a project; a permit to a stop and often to a location.
* The contact page gets a **Documents** tab (files linked to that contact, only the ones the viewer may open).

### Images and notes (Mathias, 2026-12-18)

The vault is **one combined store** for papers and pictures (Mathias: "a combined vault is good"). Recce photos, location photos, storyboards and mood boards are ordinary files with kinds **Photo** and **Reference** (seeded kinds, no expiry). Mathias expects pre-vis to happen outside FilmBill (2026-12-18), so there is no pre-vis kind or folder; images are still welcome and the kinds can be renamed. They get the same folders, versions, links and access rules; there is no second image library.

* **Folders**: the default project set gains **Images** (with a Locations subfolder created on first use). **[Guessing]**
* **Image rows show a thumbnail** instead of the kind icon, and a folder can switch to a **grid** (three across on a phone). Thumbnails come from the server (Pillow for images, so they are in V1, not V4); a thumbnail is served only under the same access check as the file.
* **Notes use vault files** (the notes design, PR 101, leaves files out of notes on purpose): a note can **attach** a vault file, or **add a photo**, which uploads into the project's Images folder and attaches it in one step. A note stores a link, never a copy. The note shows the thumbnail only to people who may open the file's folder; for everyone else the attachment reads "A file you cannot open", never its name. A file attached to a **management-only** note keeps its own folder's access; the note's flag does not change the file's, so a photo meant to stay private belongs in a restricted folder. Tasks can attach the same way later.
* A file can show where it is used ("Attached to 2 notes"); deleting a file attached to a note asks first, and the note then shows "File removed".
* New link kind in `vault_links`: `note_id` (added when notes exist, no change to this design's tables before then).

## 6. Expiry warnings

* A version may have `expires_on`. Kinds with `has_expiry` ask for it on upload ("Valid until"), and never block saving without it (rule 17c: an unknown value does not block).
* A nightly Celery beat job looks at the current version of every active file and writes **in-app notifications only** (Mathias, 2026-12-18; email can follow later) at the kind's reminder days, **[Guessing]** 60, 30, 7 days before, on the day, and once after: "Insurance certificate Hiscox expires in 7 days". Sent to the file's owner and to the roles the kind names (Insurance: admins). One notice per version and offset (`vault_expiry_notices`); a person who cannot open the folder gets nothing, so a warning cannot leak a file name.
* **Against the project's dates, not only today.** On a project or stop, a file that expires **before the last shoot day** is amber from the day it is uploaded: "Location permit expires 3 days before the last shoot day of Graz". **[Likely]** this is the warning that matters on a production; a date-only warning arrives when the permit is already useless.
* Uploading a new version clears the warning. A file marked **No longer needed** drops out of the warnings.
* A dashboard widget **Expiring documents** and the expiry dates on the company calendar are follow-ups, not the first build.

## 7. Phone

The vault is designed phone-first; the desktop table is the wide version of the same list. Requirements, each a test or a checked screenshot at 390 px:

* **Single column.** Folders and files are rows of at least 44 px with the name, one meta line and a chevron; no table, no horizontal scroll, long names ellipsise in the middle ("Permit_Gra…_2027.pdf"). Breadcrumbs collapse to "‹ Permits". The row's actions sit in a **bottom sheet**, not a tiny menu.
* **Upload from the phone.** One button **Add** with *Take photo*, *Choose from Photos* and *Choose file*. A camera photo goes through `<input type=file accept="image/*" capture>`, which works in Safari. **Scan to PDF**: several photos of one permit become one PDF on the server (Pillow, already a dependency). Uploads show progress, can be retried and are never lost silently; an upload that fails says which file and why (rule 17c).
* **Opening a file.** PDFs open in the phone's own viewer in a new tab, not in an iframe (iOS Safari renders PDFs in iframes poorly) **[Likely]**. Images open full screen with pinch zoom. Download names come out right in Safari (the proxy already sets the filename).
* **Send from the phone** uses the review-and-send window of the other emails (§9), which is already a single-column flow.
* Folder access can be viewed and changed on a phone, as a list of people with a switch each.
* **Offline**: pinning a file so it is on the phone without signal (on set, in a cellar) needs a service worker. FilmBill has none today. **[Guessing]** not in the first build; flagged because crews do need the permit on a location with no signal. Decided, see §11.
* Mathias asked for good phone usability **for all functions, new and old**. The app had no phone layout (fixed 192 px sidebar, `h-screen` page height; see the notes design, PR 101, section 1). The phone shell is built in PR 105 (thread "Make every screen work on a phone"), which also owns the sweep of the old screens. **V1 of the vault builds on that shell** and uses its shared mobile components, so it starts after PR 105 is merged.

## 8. Upload, safety, retention, deletion

* **Upload goes through the API**, streamed to S3, not by a presigned URL straight from the browser. The bucket stays unreachable from outside (rule 16, and the reason the file proxy exists), and Safari's mixed-content rule is not in play. Limit **[Guessing]** 100 MB per file, 2 GB per company, both settings; the screen shows usage.
* **Allowed types**: PDF, JPEG, PNG, WebP, HEIC (converted to JPEG for preview), DOCX/XLSX/ODT/ODS/TXT/CSV, EML, ZIP. The server sniffs the real content, not the extension. **HTML, SVG and anything executable are refused or served as a download** (`Content-Disposition: attachment`, `nosniff`), never rendered on our origin, because a file someone uploads must never run script inside a logged-in session **[Certain]**. The exact list of types is **[Guessing]**.
* **Virus scan**: optional ClamAV container (open source) in compose, off by default. A scan result is shown on the file. **[Guessing]**
* **Duplicates**: the same SHA-256 in the same company gives a warning ("This file is already in Permits of Season One"), not a silent merge.
* **Nothing is overwritten.** "Replace" adds a version. Restoring an old version adds a new one that copies it.
* **Delete** moves a file to the trash of its folder for 30 days (visible to owner and admin, then removed from S3). It is **refused** for any file linked to a finalized accounting document, until the retention period of SCOPE §9.4 has passed (AT 7 years). Folders are deleted only when empty; otherwise archived.
* **Deleting a project**: a project with uploaded vault files answers "Move or delete its documents first" and offers **Archive instead**, like a booked cost does (D285). The new tables must be added to `project_service.KNOWN_PROJECT_TABLES` or the purge test fails (the trap that hit three earlier slices).
* **Audit** (`vault.file_added`, `version_added`, `moved`, `deleted`, `restored`, `access_changed`, `folder_created`, and `file_downloaded` for restricted folders). The audit log is read by the tax advisor, so file **names** go in, notes and contents never do (as D181 for typed values).

## 9. Sending a file

**Send** on a file opens the same review-and-send window as quotes, invoices and call sheets: download, print, send, the recipient field prefilled (the file's contact, if it has one), more addresses as chips. The mail log records it; the file's history shows "Sent to … on …". There are **no public share links** in the first build, because an unauthenticated link is the one thing that would bypass the folder rules. Crew who need a permit get it by email or by being given access.

## 10. Build slices

| Slice | What | Notes |
|---|---|---|
| **V0** (owned by the phone thread) | Regroup the project tabs (People & gear, Documents with sub tabs; tasks and figures on the Overview), redirects from old addresses | Web only, no migration; the existing screens move unchanged. V1 adds the Files sub tab to it. |
| **V1** (after the phone shell, PR 105) | Tables, folders, image thumbnails and grid, upload, versions, download, trash, role baseline **and** folder access with the edit screen, audit, company page and project tab, **phone layout**, search by name | Access ships with V1, not after it: every list and count is written against `can_open(folder)` from the first line. |
| **V2** | Kinds and Settings → Documents, expiry fields, nightly warnings, badges, the "before the last shoot day" check | Beat job with its own test that it ran (rule 17b). |
| **V3** | Contact Documents tab, Send through the review window, attach vault files to notes | Note attachments need the notes table (N1). |
| **V4** | Scan to PDF, PDF thumbnails (pypdfium2, Apache/BSD **[Likely]**, check at build), ClamAV switch, offline pinning if wanted | Licence audit line added in `docs/licences.md`. |

Open-source check (standing rule): S3 (Garage/MinIO, already), Pillow, pypdf (already), ClamAV (GPL, separate container), pypdfium2 if used. Nothing proprietary; no external API is called with a file's content.

**Tests the build owes** (rule 17b): a real-S3 test, because CI already runs MinIO and the vault's object paths must be exercised against it, not only a fake store; a download from a user removed from a list after the link was requested; search, counts and badges as a restricted-out user; every router in `test_company_isolation.py` with a cross-company 404; the nightly job proven to have run; a scan of the 390 px page for horizontal overflow; an upload of an HTML file proving it is served as a download.

## 11. Mathias's answers (2026-12-18) and what is still open

**Decided**

1. The screen word is **Documents**.
3. **Nobody can hide a folder from the owner.** Owners and admins always open everything; opening a restricted folder they were not listed on is audited.
4. **Owners and admins** change who may see a folder. Producers or production managers may get that later; it is one line in `services/permissions.py` (`vault.manage`), so nothing is built around it.
5. **Staff and the tax advisor see only what is shared with them by name.** The **Permits** folder (and the kind Permit) is restricted by default to owner, admin and producer, and to production manager or coordinator once those exist; anyone else needs an explicit grant. **[Guessing]** the other seeded folders (Contracts, Insurance) get the same default, since Mathias named only permits; Quotes received and Images follow the plain role baseline.
6. **Quotes from others are stored and linked only.** Budgets are fed by hand by the user. No amount is read by the budget or finance page.
7. **No offline files for now.** Pinning files for use without signal moves to the mobile app he wants to build later (a service worker is not built meanwhile).
8. Images and notes: one combined vault (see §5, "Images and notes").
9. **Quotes, invoices, call sheets and notes become sub tabs of the project's Documents tab**, next to Files, and **Crew and Gear are grouped into one tab (People & gear) with sub tabs** (§1, "The project's tabs, regrouped"). Nothing is mirrored into the vault; the existing screens move as they are.
2. **A subfolder can only be restricted further, never opened wider than its parent.**
8b. **Expiry reminders are in-app only for now** (60, 30, 7 days before, on the day, once after; the uploader, and for Insurance also the admins). Email follows later.
10. **Phone**: every screen except the high-level settings (the document designer and similar) must work on a phone in some shape or form. That is the phone thread's sweep (PR 105 is the shell); the vault is fully phone-ready from V1. The settings screens of the vault itself (kinds, limits) are exempt.

**Also decided (2026-12-18, later):** People & gear is just Crew and Gear; tasks belong to the Overview; pre-vis is outside FilmBill and has no kind or folder.

**Still open**

* **Roles.** "Production manager" and "production coordinator" are not roles today; Mathias says roles need a longer discussion. Until then Permits are open to owner, admin and producer and the key is one line to widen.
* **Quote access per person** (not by role) is not covered by this design, see §5.

## 12. Not in this design

Full-text search inside files (the OCR pipeline of SCOPE §9.2), public share links, e-signature, editing documents in the browser, comments on files (a note can attach a file, §5), a client portal, sync to Dropbox or Nextcloud (SCOPE §9.4 covers the tax archive).
