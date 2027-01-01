from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from google.genai import errors

from smartdocs_invoice import (
    GeminiConfigurationError,
    GeminiProviderError,
    GeminiResponseError,
    extract_invoice_data,
)


def _valid_response() -> str:
    return json.dumps(
        {
            "vendor_name": "Northwind Supplies Ltd",
            "invoice_number": "INV-2048",
            "invoice_date": "2026-12-15",
            "due_date": "2027-01-14",
            "currency": "GBP",
            "line_items": [
                {
                    "description": "Recycling collection",
                    "quantity": "2",
                    "unit_price": "125.00",
                    "amount": "250.00",
                }
            ],
            "subtotal": "250.00",
            "tax": "50.00",
            "total": "300.00",
            "uncertainties": [],
        }
    )


def _mock_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    output_text: str | None = None,
) -> Mock:
    client = MagicMock()
    client.__enter__.return_value = client
    client.interactions.create.return_value = SimpleNamespace(
        output_text=output_text if output_text is not None else _valid_response()
    )
    monkeypatch.setattr("smartdocs_invoice.gemini_extraction.genai.Client", Mock(return_value=client))
    return client


def test_extract_invoice_data_calls_gemini_with_structured_private_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _mock_client(monkeypatch)

    result = extract_invoice_data(
        "Northwind Supplies Ltd\nInvoice INV-2048\nTotal GBP 300.00",
        api_key="test-key",
        model="test-model",
        consent_to_external_processing=True,
    )

    request = client.interactions.create.call_args.kwargs
    assert request["model"] == "test-model"
    assert request["store"] is False
    assert request["response_format"]["mime_type"] == "application/json"
    assert "Northwind Supplies Ltd" in request["input"]
    assert result["invoice_number"] == "INV-2048"
    assert result["line_items"] == [
        {
            "description": "Recycling collection",
            "quantity": "2",
            "unit_price": "125.00",
            "amount": "250.00",
        }
    ]


def test_extract_invoice_data_makes_absent_fields_explicitly_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _mock_client(
        monkeypatch,
        output_text=json.dumps({"line_items": [], "uncertainties": []}),
    )

    result = extract_invoice_data(
        "Unreadable invoice text",
        api_key="test-key",
        consent_to_external_processing=True,
    )

    assert result["vendor_name"] is None
    assert result["total"] is None
    assert result["line_items"] == []
    assert client.interactions.create.called


def test_extract_invoice_data_requires_explicit_external_processing_consent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client_factory = Mock()
    monkeypatch.setattr(
        "smartdocs_invoice.gemini_extraction.genai.Client",
        client_factory,
    )

    with pytest.raises(GeminiConfigurationError, match="was not authorized"):
        extract_invoice_data("Invoice INV-1", api_key="test-key")

    client_factory.assert_not_called()


def test_extract_invoice_data_requires_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(GeminiConfigurationError, match="Set GEMINI_API_KEY"):
        extract_invoice_data(
            "Invoice INV-1",
            consent_to_external_processing=True,
        )


def test_extract_invoice_data_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        extract_invoice_data(
            "  ",
            api_key="test-key",
            consent_to_external_processing=True,
        )


@pytest.mark.parametrize(
    ("output_text", "message"),
    [
        ("not JSON", "invalid JSON"),
        ("[]", "JSON object"),
        ('{"line_items": [], "uncertainties": "none"}', "uncertainties array"),
        (
            '{"line_items": [{"quantity": 2}], "uncertainties": []}',
            "line item quantity",
        ),
    ],
)
def test_extract_invoice_data_rejects_malformed_provider_responses(
    monkeypatch: pytest.MonkeyPatch,
    output_text: str,
    message: str,
) -> None:
    _mock_client(monkeypatch, output_text=output_text)

    with pytest.raises(GeminiResponseError, match=message):
        extract_invoice_data(
            "Invoice INV-1",
            api_key="test-key",
            consent_to_external_processing=True,
        )


def test_extract_invoice_data_reports_provider_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _mock_client(monkeypatch)
    client.interactions.create.side_effect = errors.APIError(
        code=429,
        response_json=None,
        response=None,
    )

    with pytest.raises(GeminiProviderError, match="status 429"):
        extract_invoice_data(
            "Invoice INV-1",
            api_key="test-key",
            consent_to_external_processing=True,
        )
