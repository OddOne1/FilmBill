# 117 — V4c: delete a kind of document

Written by Claude from the coordinator's brief of 2027-01-01 (Mathias: "delete document types easily if there are no documents associated with the type; if there are, a warning first, they could stay untagged for users to tag again"). No migration, SCOPE D382. All of CLAUDE.md applies.

1. **API.** `DELETE /vault/kinds/{kind_id}` (204, `vault.manage`, 404 for an unknown or foreign kind). Standard kinds: 422 with a sentence. A kind that non-trashed documents use: 409 until `?confirm_in_use=true`. Then every file of that key (trashed ones too) gets the key `untagged`, the kind row goes, audit `vault.kind_deleted` with the counts.
2. **No migration.** `vault_files.kind` is a plain string with no foreign key, so `untagged` (`vault_kind_service.UNTAGGED`) needs no schema change. It is not an active key, so PATCH refuses it (422).
3. **Reminders.** The expiry job already falls back to the standard days for a key without a kind. `KindOut.in_use_dated` (documents with a valid-until date) and `KindList.default_reminder_days` let the warning say what changes.
4. **Screen.** Settings → Documents: *Delete this kind* on a kind of the company's own (not on standard ones), a confirm dialog with the count, the reminder consequence and the admin consequence only when they apply. Documents: kind filter has *No kind*; a document without a kind is named "No kind", never "untagged".

**Tests that matter.** Eight API tests on the real database: unused kind, used kind asks first, no document lost, re-tagging, trashed documents, standard kind refused, rights and company isolation, and the reminder of a dated document before and after (1 notice to the owner only after, 0 to owner and admin). Two mutations each gave a real FAIL line (the guard removed: 1 FAIL; the untag step removed: 3 FAILs). Web: the dialog text with counts, the flag sent only after confirming, nothing sent by just reading the warning, the server's refusal shown, the *No kind* filter.

Not built: bulk re-tagging of the documents without a kind (they are tagged one by one in the file sheet); deleting standard kinds; scan-to-PDF and PDF thumbnails (still waiting for Mathias).
