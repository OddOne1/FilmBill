# 112 — RC1c: virus scan of new receipts

Mathias, 2026-12-29: "new receipts should be scanned yes unless scanned by the future app we will build". No migration. All of CLAUDE.md applies.

1. `POST /receipts` scans with `virus_scan_service` (D369) before anything is stored or a preview is made. Infected: 422. Scanner on but silent: 503. Both say the file was not saved.
2. A blocked file writes `receipt.upload_blocked` to the audit log.
3. The scanner line under Settings → Documents names Receipts too.

Not built: rescanning stored receipts. **Open for the mobile app:** whether its uploads may skip the server scan.
