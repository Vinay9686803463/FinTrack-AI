# Receipt Storage

## Supported files

- PDF (`application/pdf`)
- JPEG (`image/jpeg`)
- PNG (`image/png`)
- WebP (`image/webp`)

Max upload size: 5 MB.

## Validation

- Declared content type is checked.
- File signature/content is validated (PDF header, JPEG/PNG signatures, WebP RIFF/WEBP markers).
- Empty/oversized files rejected.
- Filenames are sanitized; storage keys are generated server-side.

## Storage model

- Receipts are metadata rows in `receipts` table (`storage_key`, original filename, content type, size, processing status).
- Files are stored through a storage abstraction (`ReceiptStorage`).
- Development/default backend: local private filesystem under ignored `.receipts/` (or configured `RECEIPT_STORAGE_DIR`).

## Security

- Upload/list/download/delete endpoints require authenticated verified user.
- Transaction and receipt ownership enforced; cross-user access returns not found.
- No public filesystem path exposure; downloads are streamed through authenticated API.
- Storage keys reject path traversal/unsafe characters.

## Production note

Local filesystem storage is **not durable on serverless production platforms**. Configure an external object storage adapter/credentials before production use. No paid cloud resources were created in Step 4.
