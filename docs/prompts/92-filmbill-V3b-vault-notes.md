# 92 — V3 part b: documents on notes

Written by Claude from `docs/design/document-vault.md` §5 ("Images and notes") and the coordinator's brief of 2026-12-29. Migration 0095 (on the receipts migration 0094). All of CLAUDE.md applies.

1. **`note_attachments`** (note, document; unique): a link, never a copy. Added to `KNOWN_PROJECT_TABLES`.
2. **API**: `attachment_ids` on note create and update; every note answers `attachments` (`ok` with name and thumbnail, `hidden` and `removed` with neither name nor id). A writer can attach only a document they can open (422, same sentence whether it exists or not). An update that leaves the field out keeps the documents; one that gives it sets them among what the writer sees. A note may be only a photo.
3. **Vault**: `FileDetail.attached_notes` (only notes the viewer can read); `DELETE /vault/files/{id}` answers 409 for a document notes carry until `?confirm_attached=true`.
4. **Web**: Document (search stored documents) and Photo (stored in the project's Images folder, attached at once; says why if the person may not write there) in the note box, the chips under a note, "Used in notes: N" and the question on delete in the file sheet.

Not built: attaching to tasks, an "Attached to" list of the notes themselves, mail for notes carrying documents.
