from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from smartdocs_invoice import InvoiceData, SQLiteInvoiceRepository
from smartdocs_invoice import streamlit_ui
from smartdocs_invoice.streamlit_ui import (
    _get_gemini_api_key,
    _needs_clerk_attention,
)


def test_gemini_api_key_prefers_environment_over_streamlit_secret(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", " environment-key ")
    monkeypatch.setattr(
        streamlit_ui.st,
        "secrets",
        {"GEMINI_API_KEY": "streamlit-key"},
    )

    assert _get_gemini_api_key() == "environment-key"


def test_gemini_api_key_reads_streamlit_secret_when_environment_is_unset(
    monkeypatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(
        streamlit_ui.st,
        "secrets",
        {"GEMINI_API_KEY": " streamlit-key "},
    )

    assert _get_gemini_api_key() == "streamlit-key"


def test_app_starts_without_gemini_configuration(
    monkeypatch,
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "invoices.sqlite3"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("SMARTDOCS_DB_PATH", str(database_path))

    app_path = Path(__file__).parents[1] / "streamlit_app.py"
    app = AppTest.from_file(str(app_path), default_timeout=10).run()

    assert not app.exception
    assert app.title[0].value == "AI Invoice Intelligence & Verification System"
    assert database_path.exists()


def test_escalated_valid_invoice_remains_in_clerk_attention_queue(
    tmp_path: Path,
) -> None:
    repository = SQLiteInvoiceRepository(tmp_path / "invoices.sqlite3")
    invoice = InvoiceData.model_validate(
        {
            "vendor_name": "Northwind Supplies Ltd",
            "invoice_number": "INV-2048",
            "invoice_date": "2026-12-15",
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
        }
    )
    stored = repository.store_processed_invoice(
        b"escalated-invoice",
        "invoice.pdf",
        invoice,
    )
    review = repository.record_clerk_review(
        stored.invoice.id,
        invoice,
        decision="escalated",
        note="Supplier confirmation is still required.",
    )

    assert review.review_record.status == "reviewed"
    assert not review.invoice.validation.requires_human_attention
    assert _needs_clerk_attention(
        review.invoice,
        review.review_record,
        review.duplicate_candidates,
    )
