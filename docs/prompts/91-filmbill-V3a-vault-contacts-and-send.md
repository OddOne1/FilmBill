# 91 — V3 part a: documents on contacts, and sending a stored document

Written by Claude from `docs/design/document-vault.md` §5 and §9, and the coordinator's brief of 2026-12-29. No migration. All of CLAUDE.md applies.

1. **Contact → Documents tab**: `GET /vault/search?party_id=` (404 for a contact of another company); the tab lists the contact's documents the caller may open, opens the file sheet, and can add a document into a folder the person may write to (the contact is set on upload).
2. **Send**: `GET /vault/files/{id}/email-draft` and `POST /vault/files/{id}/send-email` through the shared page-mail path (`page_email_service`, kind `vault_file`; the same review window, history in the audit log, worker `send_page_email`). Needs `vault.edit` and edit rights on the folder, else 404. The file goes as stored, with its real file type.
3. **Fix**: `EmailService` built every attachment as `application/<subtype>`, so a picture arrived as `application/png`; it now keeps the main type (and sends anything unusual as plain data).
4. **Web**: Documents tab on the contact page; **Email** in the file sheet through `PageEmail` (now able to fetch any stored file); the file's sends listed in its sheet.

Not built (part b, needs a migration): attaching vault files to notes, "add a photo" from a note, "attached to N notes", delete asks first.
