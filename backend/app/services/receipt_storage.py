"""Validated receipt bytes behind a small storage interface.

The local backend is intentionally private and ignored. It is suitable for
development and tests, not durable serverless production storage.
"""

from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol
from uuid import UUID, uuid4

from PIL import Image
from pypdf import PdfReader

MAX_RECEIPT_BYTES = 5 * 1024 * 1024

_FORMATS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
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
    if declared not in _FORMATS:
        raise InvalidReceipt("Use a PDF, JPEG, PNG or WebP receipt.")
    try:
        if declared == "application/pdf":
            if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
                raise ValueError
            pdf = PdfReader(BytesIO(data), strict=True)
            if pdf.is_encrypted or not pdf.pages:
                raise ValueError
            root = pdf.root_object
            if any(key in root for key in ("/OpenAction", "/AA")) or any(
                key in root.get("/Names", {}) for key in ("/JavaScript", "/EmbeddedFiles")
            ):
                raise ValueError
        else:
            with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
                if Image.MIME[image.format] != declared or image.width * image.height > 25000000:
                    raise ValueError
                if getattr(image, "is_animated", False):
                    raise ValueError
                image.load()
    except Exception as exc:
        # Never expose decoder diagnostics, which may contain parts of the file.
        raise InvalidReceipt("Receipt content is invalid or does not match its type.") from exc
    return _FORMATS[declared]


def safe_filename(name: str, extension: str) -> str:
    suffixes = {".jpg", ".jpeg"} if extension == "jpg" else {f".{extension}"}
    if (
        not name.isprintable()
        or len(name) > 255
        or any(c in name for c in '<>\\/:"')
        or ".." in name
        or Path(name).suffix.lower() not in suffixes
    ):
        raise InvalidReceipt("Use a plain filename with the correct file extension.")
    return name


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
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink() or self.root.stat().st_mode & 0o077:
            raise OSError("Receipt root must be private")
        for parent in reversed(path.relative_to(self.root.resolve()).parents):
            (self.root / parent).mkdir(mode=0o700, exist_ok=True)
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
