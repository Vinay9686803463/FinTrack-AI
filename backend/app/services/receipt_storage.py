"""Validated receipt bytes behind a small storage interface.

Local storage is private and ignored, suitable for development and tests.
Production uses the private S3-compatible adapter configured in Settings.
"""

from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol
from uuid import UUID, uuid4

from PIL import Image
from pypdf import PdfReader

from app.core.config import Settings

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


def validate_storage_key(key: str) -> str:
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
    return key


def _target(root: Path, key: str) -> Path:
    validate_storage_key(key)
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


class S3ReceiptStorage:
    """Private owner-scoped objects in an S3-compatible private bucket.

    The client is created lazily and never logs request URLs or signed params.
    Errors are mapped to generic OSError/FileNotFoundError so SDK diagnostics,
    bucket names and credentials never reach clients or logs.
    """

    def __init__(self, settings: Settings, *, client=None):
        if settings.receipt_storage_backend != "s3":
            raise ValueError("S3 storage is not enabled")
        if not (
            settings.receipt_s3_bucket
            and settings.receipt_s3_access_key_id
            and settings.receipt_s3_secret_access_key
        ):
            raise ValueError("Incomplete receipt storage configuration")
        prefix = settings.receipt_s3_prefix.strip("/")
        validate_storage_key(prefix)
        self.bucket = settings.receipt_s3_bucket
        self.prefix = prefix + "/"
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "s3",
                region_name=settings.receipt_s3_region,
                endpoint_url=(
                    str(settings.receipt_s3_endpoint_url).rstrip("/")
                    if settings.receipt_s3_endpoint_url
                    else None
                ),
                aws_access_key_id=settings.receipt_s3_access_key_id.get_secret_value(),
                aws_secret_access_key=settings.receipt_s3_secret_access_key.get_secret_value(),
                config=Config(
                    signature_version="s3v4",
                    s3={
                        "addressing_style": (
                            "path" if settings.receipt_s3_force_path_style else "virtual"
                        )
                    },
                    retries={"max_attempts": 2, "mode": "standard"},
                    connect_timeout=settings.receipt_s3_connect_timeout,
                    read_timeout=settings.receipt_s3_read_timeout,
                ),
            )
        self.client = client

    def _object_key(self, key: str) -> str:
        return self.prefix + validate_storage_key(key)

    def save(self, key: str, data: bytes) -> None:
        object_key = self._object_key(key)
        try:
            self.client.put_object(Bucket=self.bucket, Key=object_key, Body=data)
        except Exception:
            raise OSError("Receipt storage unavailable") from None

    def read(self, key: str) -> bytes:
        object_key = self._object_key(key)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=object_key)
            return response["Body"].read()
        except Exception as exc:
            response = getattr(exc, "response", None)
            error = response.get("Error") if isinstance(response, dict) else None
            code = str(error.get("Code", "")) if isinstance(error, dict) else ""
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError("Receipt not found") from None
            raise OSError("Receipt storage unavailable") from None

    def delete(self, key: str) -> None:
        object_key = self._object_key(key)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except Exception:
            raise OSError("Receipt storage unavailable") from None


def create_receipt_storage(settings: Settings) -> ReceiptStorage:
    if settings.receipt_storage_backend == "s3":
        return S3ReceiptStorage(settings)
    return LocalReceiptStorage(settings.receipt_storage_dir)
