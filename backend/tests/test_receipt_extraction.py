import sys
import types
from decimal import Decimal

import pytest

from app.core.config import Settings
from app.services.receipt_extraction import (
    GeminiReceiptExtractionProvider,
    ReceiptExtractionUnavailable,
)


class _FakePart:
    @staticmethod
    def from_bytes(data, mime_type):
        return {"data": data, "mime_type": mime_type}


class _FakeModels:
    def __init__(self, response_text):
        self.response_text = response_text
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return types.SimpleNamespace(text=self.response_text)


class _FakeClient:
    def __init__(self, api_key, http_options):
        self.api_key = api_key
        self.models = _FakeModels(
            '{"merchant_name":"Cafe","receipt_number":"R1","transaction_date":"2026-01-02",'
            '"currency":"inr","subtotal":"10.00","tax":"1.00","discount":"0.00",'
            '"total_amount":"11.00","line_items":[{"description":"Tea","quantity":"1",'
            '"unit_price":"10.00","amount":"10.00"}],"suggested_category_name":"Food",'
            '"confidence":"high","warnings":[]}'
        )


def test_gemini_provider_builds_request_and_parses_response(monkeypatch):
    fake_google = types.ModuleType("google")
    fake_genai = types.ModuleType("google.genai")
    fake_genai_types = types.ModuleType("google.genai.types")
    fake_genai.Client = _FakeClient
    fake_genai_types.Part = _FakePart
    fake_genai_types.GenerateContentConfig = lambda **kwargs: kwargs
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_genai_types)

    settings = Settings(_env_file=None, gemini_api_key="test-key", gemini_model="gemini-test")
    provider = GeminiReceiptExtractionProvider(settings)
    result = provider.extract(content_type="image/png", data=b"fakepng", filename="r.png")

    assert result.merchant_name == "Cafe"
    assert result.currency == "INR"
    assert result.total_amount == Decimal("11.00")
    assert result.line_items[0].description == "Tea"

    captured = {}

    class CapturingClient(_FakeClient):
        def __init__(self, api_key, http_options):
            super().__init__(api_key, http_options)
            captured["timeout"] = http_options["timeout"]
            captured["api_key"] = api_key
            captured["models"] = self.models

    fake_genai.Client = CapturingClient
    provider2 = GeminiReceiptExtractionProvider(settings)
    provider2.extract(content_type="application/pdf", data=b"%PDF-1.4", filename="r.pdf")
    assert captured["timeout"] == settings.gemini_timeout_seconds * 1000
    assert captured["api_key"] == "test-key"
    assert captured["models"].calls[0]["model"] == "gemini-test"
    contents = captured["models"].calls[0]["contents"]
    assert contents[1]["mime_type"] == "application/pdf"


def test_gemini_provider_rejects_invalid_json(monkeypatch):
    fake_google = types.ModuleType("google")
    fake_genai = types.ModuleType("google.genai")
    fake_genai_types = types.ModuleType("google.genai.types")

    class BadClient(_FakeClient):
        def __init__(self, api_key, http_options):
            self.api_key = api_key
            self.models = _FakeModels("not json")

    fake_genai.Client = BadClient
    fake_genai_types.Part = _FakePart
    fake_genai_types.GenerateContentConfig = lambda **kwargs: kwargs
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_genai_types)

    settings = Settings(_env_file=None, gemini_api_key="test-key")
    provider = GeminiReceiptExtractionProvider(settings)
    with pytest.raises(ReceiptExtractionUnavailable):
        provider.extract(content_type="image/png", data=b"x", filename="r.png")
