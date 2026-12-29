# 116 — V4a: Mathias's answers on the vault, and the virus scan

Written by Claude from the coordinator's brief of 2026-12-29 (Mathias's answers 11 to 15). Migration 0101 (data only), SCOPE D365–D369. All of CLAUDE.md applies.

1. **Reminders (D365).** `DEFAULT_REMINDER_DAYS` = 60, 30, 14, 7 and once after; migration 0101 moves the kinds still holding exactly the old default (60, 30, 7, 0) and leaves the rest alone.
2. **View-only (D366).** `GET /vault/files/{id}/link` refuses `download=true` and a type the app cannot show unless the person has edit rights on the folder (403, a sentence). `FileOut.can_download`, `FileVersionOut.previewable`. The file sheet shows no Download, no per-version download (an Open for the ones that can be shown), and says why.
3. **Mail limit (D367).** Stored documents: 18 MB hard, `confirm_large` needed above 15 MB (`EmailDraft.needs_approval`, a box in the review window). Other pages keep 15 MB.
4. **Notes (D368).** `ATTACHMENTS_MAX` 10 → 50; attachments keep the order they were chosen in.
5. **Virus scan (D369).** `services/virus_scan_service.py` (clamd INSTREAM client), scan before storing a new file and a new version, fail closed, `vault.upload_blocked` audit event, `GET /vault/scanner`, a status card in Settings → Documents. `clamav` service in the three compose files (always on in server-test, behind `--profile scan` elsewhere), a CI step that installs `clamd`.

**Tests that matter.** The scan is tested against a real `clamd` started by the test with a small local signature set (an EICAR hash and a body pattern buried in a 20 MB file); without the binary it skips on a laptop and fails in CI. A real 16 MB attachment goes through a real SMTP server and arrives byte for byte.

Not built: scan-to-PDF, PDF thumbnails (waiting for Mathias), scanning files stored before the scan was on, scanning receipts (the receipts thread owns that upload).
