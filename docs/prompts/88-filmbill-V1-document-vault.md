# 88 — V1: the document vault

Written by Claude from `docs/design/document-vault.md` (2026-12-18) and Mathias's answers in its §11. Migration 0092. All of CLAUDE.md applies.

1. **Tables** `vault_folders`, `vault_folder_access`, `vault_files`, `vault_file_versions`, all company-scoped; a file's current version is its highest `version_no`.
2. **Access** is one class, `Access`, loaded once per request: owner and admin manage everything; an open folder gives owner, admin, accountant and producer edit; a restricted folder only its list; the lowest level along the path wins; no right on any restricted folder on the path means the folder is not found (404) and is absent from every list, count, search and duplicate warning. A tax advisor is clamped to view.
3. **Upload** through the API, the type read from the bytes, never from the name; unsafe types refused; size limit `vault_max_file_mb`; stored name derived from the sniffed type (the `/files/object` proxy takes its content type from the key). Thumbnails with Pillow.
4. **Links** five minutes, scoped to one version's prefix, made after the access check. Views and downloads in restricted folders are audited.
5. **Screens**: `/documents` (company) and Project → Documents → Files, one component, phone first (44 px rows, camera and library buttons). Every disabled control says why.
6. **Project delete** is blocked by stored documents; trashed ones go with the project, bytes deleted after the commit.

Not built: kinds table and expiry reminders (V2), contact documents and send (V3), trash purge, quota, template editing, HEIC preview.
