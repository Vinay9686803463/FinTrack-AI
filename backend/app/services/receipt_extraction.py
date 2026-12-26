"""Receipt extraction providers. No live provider calls in automated tests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.logging import logger
from app.schemas.receipts import ReceiptExtraction, ReceiptLineItem


class ReceiptExtractionUnavailable(RuntimeError):
    """Safe, user-displayable extraction failure."""


class ExtractionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_name: str | None = None
    receipt_number: str | None = None
    transaction_date: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    discount: Decimal | None = None
    total_amount: Decimal | None = None
    line_items: list[ReceiptLineItem] = Field(default_factory=list)
    suggested_category_name: str | None = None
    confidence: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ReceiptExtractionProvider(Protocol):
    name: str

    def extract(self, *, content_type: str, data: bytes, filename: str) -> ReceiptExtraction: ...


@dataclass
class MockReceiptExtractionProvider:
    name: str = "mock"
    payload: ReceiptExtraction | None = None
    fail: Exception | None = None

    def extract(self, *, content_type: str, data: bytes, filename: str) -> ReceiptExtraction:
        if self.fail:
            raise self.fail
        if self.payload is not None:
            return self.payload
        # deterministic mock based on filename/content
        return ReceiptExtraction(
            merchant_name="Mock Mart",
            receipt_number="MOCK-001",
            currency="INR",
            total_amount=Decimal("120.00"),
            subtotal=Decimal("120.00"),
            tax=Decimal("0.00"),
            discount=Decimal("0.00"),
            line_items=[
                ReceiptLineItem(
                    description="Sample item",
                    quantity=Decimal("1"),
                    unit_price=Decimal("120.00"),
                    amount=Decimal("120.00"),
                )
            ],
            suggested_category_name="Groceries",
            confidence="medium",
            warnings=["Mock extraction result. Review before confirming."],
        )


def _parse_date(value: str | None):
    if not value:
        return None
    from datetime import date

    try:
        return date.fromisoformat(value[:10])
    except Exception:
        return None


def _normalize_extraction(payload: ExtractionPayload) -> ReceiptExtraction:
    warnings = list(payload.warnings or [])
    total = payload.total_amount
    subtotal = payload.subtotal
    tax = payload.tax
    discount = payload.discount
    # inconsistent total detection (only when values present)
    if subtotal is not None and total is not None:
        computed = subtotal + (tax or Decimal("0")) - (discount or Decimal("0"))
        if computed != total:
            warnings.append("Subtotal/tax/discount does not match total. Please review.")
    if total is None:
        warnings.append("Total amount was not confidently detected. Please review.")
    if payload.merchant_name is None:
        warnings.append("Merchant name was not detected.")
    if payload.transaction_date is None:
        warnings.append("Transaction date was not detected.")
    # line item consistency
    if payload.line_items:
        line_sum = sum((item.amount or Decimal("0")) for item in payload.line_items)
        if total is not None and line_sum and line_sum != total and subtotal is None:
            warnings.append("Line item totals do not match receipt total. Please review.")
    currency = (payload.currency or "").upper() or None
    if currency and len(currency) != 3:
        currency = None
        warnings.append("Currency was unclear. Please review.")
    return ReceiptExtraction(
        merchant_name=payload.merchant_name,
        receipt_number=payload.receipt_number,
        transaction_date=_parse_date(payload.transaction_date),
        currency=currency,
        subtotal=subtotal,
        tax=tax,
        discount=discount,
        total_amount=total,
        line_items=payload.line_items,
        suggested_category_name=payload.suggested_category_name,
        confidence=payload.confidence,
        warnings=warnings,
    )


class GeminiReceiptExtractionProvider:
    name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.gemini_model
        self.timeout_seconds = 30

    def extract(self, *, content_type: str, data: bytes, filename: str) -> ReceiptExtraction:
        if not self.settings.gemini_api_key:
            raise ReceiptExtractionUnavailable("AI receipt extraction is not configured.")
        if content_type not in {"application/pdf", "image/jpeg", "image/png", "image/webp"}:
            raise ReceiptExtractionUnavailable("Unsupported receipt format for extraction.")
        try:
            from google import genai
            from google.genai import types
        except Exception as exc:  # pragma: no cover
            raise ReceiptExtractionUnavailable("AI receipt extraction is unavailable.") from exc
        try:
            client = genai.Client(
                api_key=self.settings.gemini_api_key.get_secret_value(),
                http_options={"timeout": self.settings.gemini_timeout_seconds * 1000},
            )
        except Exception:
            raise ReceiptExtractionUnavailable("AI provider is unavailable.") from None
        prompt = (
            "Extract receipt data. Return JSON only with keys: merchant_name, receipt_number, "
            "transaction_date (YYYY-MM-DD or null), currency (3-letter or null), subtotal, tax, "
            "discount, total_amount, line_items "
            "(list of {description,quantity,unit_price,amount}), "
            "suggested_category_name, confidence (low|medium|high), warnings (list of strings). "
            "Do not invent missing values; use null/empty list. Use decimal numbers for money."
        )
        config = types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=1200,
            response_mime_type="application/json",
        )
        try:
            response = client.models.generate_content(
                model=self.model,
                contents=[prompt, types.Part.from_bytes(data=data, mime_type=content_type)],
                config=config,
            )
            text = (response.text or "").strip()
            if not text:
                raise ReceiptExtractionUnavailable("Receipt extraction returned an empty response.")
            parsed = ExtractionPayload.model_validate_json(text)
        except ReceiptExtractionUnavailable:
            raise
        except (ValidationError, json.JSONDecodeError) as exc:
            logger.warning(
                "receipt.extraction_invalid",
                extra={"provider": self.name, "exception_type": type(exc).__name__},
            )
            raise ReceiptExtractionUnavailable("Receipt extraction result was invalid.") from exc
        except Exception as exc:
            logger.warning(
                "receipt.extraction_failed",
                extra={"provider": self.name, "exception_type": type(exc).__name__},
            )
            raise ReceiptExtractionUnavailable(
                "Receipt extraction is temporarily unavailable."
            ) from exc
        return _normalize_extraction(parsed)
