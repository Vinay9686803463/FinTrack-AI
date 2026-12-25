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


class GeminiReceiptExtractionProvider:
    name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.gemini_model

    def extract(self, *, content_type: str, data: bytes, filename: str) -> ReceiptExtraction:
        if not self.settings.gemini_api_key:
            raise ReceiptExtractionUnavailable("AI receipt extraction is not configured.")
        try:
            from google import genai
            from google.genai import types
        except Exception as exc:  # pragma: no cover
            raise ReceiptExtractionUnavailable("AI receipt extraction is unavailable.") from exc
        client = genai.Client(api_key=self.settings.gemini_api_key.get_secret_value())
        prompt = (
            "Extract receipt data. Return JSON only with keys: merchant_name, receipt_number, "
            "transaction_date (YYYY-MM-DD or null), currency (3-letter or null), subtotal, tax, "
            "discount, total_amount, line_items "
            "(list of {description,quantity,unit_price,amount}), "
            "suggested_category_name, confidence (low|medium|high), warnings (list of strings). "
            "Do not invent missing values; use null/empty list."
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
        except (ValidationError, json.JSONDecodeError, Exception) as exc:
            logger.warning(
                "receipt.extraction_failed",
                extra={"provider": self.name, "exception_type": type(exc).__name__},
            )
            raise ReceiptExtractionUnavailable("Receipt extraction result was invalid.") from exc
        return ReceiptExtraction(
            merchant_name=parsed.merchant_name,
            receipt_number=parsed.receipt_number,
            transaction_date=None,
            currency=parsed.currency,
            subtotal=parsed.subtotal,
            tax=parsed.tax,
            discount=parsed.discount,
            total_amount=parsed.total_amount,
            line_items=parsed.line_items,
            suggested_category_name=parsed.suggested_category_name,
            confidence=parsed.confidence,
            warnings=parsed.warnings,
        )
