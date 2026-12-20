"""Validated receipt bytes behind a small storage interface.

The local backend is intentionally private and ignored. It is suitable for
development and tests, not durable serverless production storage.
"""

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol
from uuid import UUID, uuid4

MAX_RECEIPT_BYTES = 5 * 1024 * 1024

_SIGNATURES = {
    "application/pdf": (b"%PDF-", "pdf"),
    "image/jpeg": (b"\xff\xd8\xff", "jpg"),
    "image/png": (b"\x89PNG\r\n\x1a\n", "png"),
    "image/webp": (b"WEBP", "webp"),
}


class InvalidReceipt(ValueError):
    """A rejected upload with a message safe to return to the client."""


class ReceiptStorage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...

    def read(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


def validate_receipt(content_type: str | None, data: bytes) -> str:
    """Return the safe extension after checking type, content and size."""
    if not data or len(data) > MAX_RECEIPT_BYTES:
        raise InvalidReceipt("Receipt must be between 1 byte and 5 MB.")
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if declared not in _SIGNATURES:
        raise InvalidReceipt("Use a PDF, JPEG, PNG or WebP receipt.")
    marker, extension = _SIGNATURES[declared]
    if declared == "image/webp":
        if data[:4] != b"RIFF" or data[8:12] != marker:
            raise InvalidReceipt("Receipt content does not match its type.")
    elif not data.startswith(marker):
        raise InvalidReceipt("Receipt content does not match its type.")
    return extension


def safe_filename(name: str) -> str:
    clean = "".join(c for c in Path(name).name if c.isprintable() and c not in "<>\\/")
    return (clean or "receipt")[:255]


def storage_key(user_id: UUID, transaction_id: UUID, extension: str) -> str:
    return f"{user_id.hex}/{transaction_id.hex}/{uuid4().hex}.{extension}"


def _target(root: Path, key: str) -> Path:
    if (
        not key
        or len(key) > 512
        or Path(key).is_absolute()
        or ".." in key
        or "\\" in key
        or any(part in ("", ".") for part in key.split("/"))
        or not all(c.isascii() and (c.isalnum() or c in "/._-") for c in key)
    ):
        raise InvalidReceipt("Invalid receipt storage key.")
    base = root.resolve()
    path = (base / key).resolve()
    if path == base or base not in path.parents:
        raise InvalidReceipt("Invalid receipt storage key.")
    return path


class LocalReceiptStorage:
    """Mode-0700 directories and mode-0600 atomic files under a private root."""

    def __init__(self, root: Path):
        self.root = root

    def save(self, key: str, data: bytes) -> None:
        path = _target(self.root, key)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(data)
            temporary.chmod(0o600)
            temporary.replace(path)
        except Exception:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            raise

    def read(self, key: str) -> bytes:
        return _target(self.root, key).read_bytes()

    def delete(self, key: str) -> None:
        _target(self.root, key).unlink(missing_ok=True)
