from __future__ import annotations

from pathlib import Path

from smartdocs_invoice import (
    InvoiceData,
    SQLiteInvoiceRepository,
    validate_invoice,
)


def _synthetic_invoice(**updates: object) -> InvoiceData:
    fields: dict[str, object] = {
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
    fields.update(updates)
    return InvoiceData.model_validate(fields)


def test_synthetic_si_01_clean_invoice_passes_technical_checks() -> None:
    report = validate_invoice(_synthetic_invoice())

    assert report.technical_validation_passed
    assert report.issues == []


def test_synthetic_si_02_grouped_currency_values_pass() -> None:
    invoice = _synthetic_invoice(
        line_items=[
            {
                "description": "Replacement pump",
                "quantity": "1",
                "unit_price": "GBP 1,234.50",
                "amount": "£1,234.50",
            }
        ],
        subtotal="1,234.50",
        tax="£0.00",
        total="GBP 1,234.50",
    )

    report = validate_invoice(invoice)

    assert report.technical_validation_passed
    assert report.issues == []


def test_synthetic_si_03_line_extension_mismatch_is_flagged() -> None:
    invoice = _synthetic_invoice(
        line_items=[
            {
                "description": "Emergency callout",
                "quantity": "2",
                "unit_price": "125.00",
                "amount": "260.00",
            }
        ],
        subtotal="260.00",
        tax="52.00",
        total="312.00",
    )

    report = validate_invoice(invoice)

    assert not report.technical_validation_passed
    assert {issue.code for issue in report.issues} == {
        "line_item_amount_mismatch"
    }


def test_synthetic_si_04_missing_and_uncertain_fields_are_flagged() -> None:
    invoice = _synthetic_invoice(
        vendor_name=None,
        invoice_number=None,
        uncertainties=[
            {
                "field": "invoice_number",
                "reason": "The number is blurred on the supplied scan.",
            }
        ],
    )

    report = validate_invoice(invoice)

    assert not report.technical_validation_passed
    assert {
        (issue.code, issue.field)
        for issue in report.issues
    } == {
        ("missing_required_field", "vendor_name"),
        ("missing_required_field", "invoice_number"),
        ("extraction_uncertain", "invoice_number"),
    }


def test_synthetic_si_05_exact_duplicate_is_flagged_for_review(
    tmp_path: Path,
) -> None:
    repository = SQLiteInvoiceRepository(
        Path(tmp_path) / "synthetic-invoices.sqlite3"
    )
    invoice = _synthetic_invoice()
    original = repository.store_processed_invoice(
        b"synthetic-invoice-pdf",
        "original-invoice.pdf",
        invoice,
    )

    duplicate = repository.store_processed_invoice(
        b"synthetic-invoice-pdf",
        "reuploaded-invoice.pdf",
        invoice,
    )

    assert duplicate.requires_human_attention
    assert len(duplicate.duplicate_candidates) == 1
    match = duplicate.duplicate_candidates[0]
    assert match.invoice_id == original.invoice.id
    assert match.matched_by == [
        "identical_file",
        "vendor_invoice_number",
    ]
