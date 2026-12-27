# Receipt Storage

## Supported files

- PDF (`application/pdf`)
- JPEG (`image/jpeg`)
- PNG (`image/png`)
- WebP (`image/webp`)

Max file size: 5 MiB (5,242,880 bytes); 30 uploads per verified owner per minute.

## Validation

- Empty files, unsupported types, wrong extensions, traversal and unsafe
  filenames are rejected. Supply a plain `.pdf`, `.jpeg`, `.jpg`, `.png`
  or `.webp` name with matching MIME type and bytes.
- Pillow decodes static JPEG/PNG/WebP images (up to 25 million pixels).
  pypdf reads unencrypted PDFs in strict mode, requires a page and rejects
  catalog open/additional actions and named scripts or embedded files.
  Format validation is not a malware scan.

## Storage model

- Receipts are metadata rows in `receipts` (`user_id`, `transaction_id`,
  `storage_key`, `original_filename`, `content_type`, `size_bytes`,
  `processing_status`, timestamps). `COMPLETED` means stored; no OCR runs.
- Files are stored through a storage abstraction (`ReceiptStorage`).
- `RECEIPT_STORAGE_BACKEND=local` (default for development/tests) keeps private
  files under ignored `backend/.receipts/`; override with
  `RECEIPT_STORAGE_DIR`. Use a private, non-symlink directory (0700); new files
  are 0600 and atomically renamed.
- `RECEIPT_STORAGE_BACKEND=s3` (required in staging/production) stores private
  owner-scoped objects in a configurable S3-compatible bucket through
  `S3ReceiptStorage`, with the same authenticated API downloads and error
  redaction. See [Storage setup](STORAGE_SETUP.md) for bucket provisioning and
  variables.
- Uploads use generated owner/transaction/random UUID keys. A failed save
  or commit rolls back metadata and attempts cleanup. Removal commits metadata
  deletion before file cleanup; failed cleanup can leave orphan bytes and
  logs a redacted error. Back up files separately from the database.

## Security

- Upload/list/download/delete endpoints require authenticated verified user.
- Transaction and receipt ownership enforced; cross-user access returns not found.
- Only non-void transactions accept new files. The UI fetches the protected
  binary attachment with `no-store` for preview and download. Preview uses a
  temporary blob URL, revoked on close/unmount; the API returns no local path.
- Storage keys reject path traversal/unsafe characters.

## Production note

Local filesystem storage is **not durable on serverless production platforms**.
Configure `RECEIPT_STORAGE_BACKEND=s3` with a private bucket and credentials
before production use (see [Storage setup](STORAGE_SETUP.md)). No live bucket
or paid cloud resource was created during local Step 10 preparation.
