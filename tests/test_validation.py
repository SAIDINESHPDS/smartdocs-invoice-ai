from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from smartdocs_invoice import (
    AMOUNT_TOLERANCE,
    InvoiceData,
    InvoiceValidationReport,
    validate_invoice,
)


def _valid_invoice(**updates: object) -> dict[str, object]:
    invoice: dict[str, object] = {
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
    invoice.update(updates)
    return invoice


def _issue_codes(report: InvoiceValidationReport) -> set[str]:
    return {issue.code for issue in report.issues}


def test_invoice_schema_normalizes_blank_fields_and_rejects_unknown_fields() -> None:
    invoice = InvoiceData.model_validate(
        _valid_invoice(vendor_name="   ", due_date=" ")
    )

    assert invoice.vendor_name is None
    assert invoice.due_date is None
    with pytest.raises(ValidationError, match="extra_forbidden"):
        InvoiceData.model_validate(_valid_invoice(unexpected_field="value"))


def test_valid_invoice_passes_independent_checks_without_approving_payment() -> None:
    report = validate_invoice(_valid_invoice())

    assert report.technical_validation_passed
    assert not report.requires_human_attention
    assert report.issues == []
    assert "not clerk approval" in report.note


def test_missing_required_fields_and_line_items_require_human_attention() -> None:
    report = validate_invoice(
        {
            "vendor_name": None,
            "invoice_number": None,
            "invoice_date": None,
            "total": None,
        }
    )

    assert not report.technical_validation_passed
    assert report.requires_human_attention
    assert _issue_codes(report) == {
        "missing_required_field",
        "missing_line_items",
    }


def test_uncertain_extraction_is_explicitly_flagged_for_review() -> None:
    report = validate_invoice(
        _valid_invoice(
            uncertainties=[
                {
                    "field": "invoice_number",
                    "reason": "The last character is blurred.",
                }
            ]
        )
    )

    uncertainty = next(
        issue for issue in report.issues if issue.code == "extraction_uncertain"
    )
    assert uncertainty.field == "invoice_number"
    assert uncertainty.message == "The last character is blurred."
    assert report.requires_human_attention


def test_totals_and_line_amounts_within_one_cent_tolerance_pass() -> None:
    assert AMOUNT_TOLERANCE == Decimal("0.01")
    report = validate_invoice(
        _valid_invoice(
            line_items=[
                {
                    "description": "Service",
                    "quantity": "3",
                    "unit_price": "1.005",
                    "amount": "3.02",
                }
            ],
            subtotal="3.03",
            tax="0.00",
            total="3.03",
        )
    )

    assert report.technical_validation_passed
    assert not report.requires_human_attention


def test_total_and_line_item_mismatches_are_reported() -> None:
    report = validate_invoice(
        _valid_invoice(
            line_items=[
                {
                    "description": "Service",
                    "quantity": "2",
                    "unit_price": "125.01",
                    "amount": "250.00",
                }
            ],
            total="300.02",
        )
    )

    assert _issue_codes(report) == {
        "invoice_total_mismatch",
        "line_item_amount_mismatch",
    }
    assert report.requires_human_attention


def test_line_item_amounts_reconcile_with_invoice_subtotal() -> None:
    report = validate_invoice(
        _valid_invoice(
            subtotal="200.00",
            tax="50.00",
            total="250.00",
        )
    )

    issue = next(
        issue
        for issue in report.issues
        if issue.code == "line_items_subtotal_mismatch"
    )
    assert issue.field == "subtotal"
    assert "Line item amounts differ from subtotal by 50.00" in issue.message


def test_currency_formats_and_grouped_numbers_are_parsed_safely() -> None:
    report = validate_invoice(
        _valid_invoice(
            line_items=[
                {
                    "description": "Equipment",
                    "quantity": "1",
                    "unit_price": "GBP 1,234.50",
                    "amount": "£1,234.50",
                }
            ],
            subtotal="£1,234.50",
            tax="$0.00",
            total="1,234.50",
        )
    )

    assert report.technical_validation_passed


def test_ambiguous_european_number_format_is_not_guessed() -> None:
    report = validate_invoice(_valid_invoice(total="1.234,56"))

    issue = next(
        issue for issue in report.issues if issue.code == "invalid_numeric_value"
    )
    assert issue.field == "total"


def test_misplaced_currency_symbol_is_rejected() -> None:
    report = validate_invoice(_valid_invoice(total="$3$00.00"))

    issue = next(
        issue for issue in report.issues if issue.code == "invalid_numeric_value"
    )
    assert issue.field == "total"


def test_missing_subtotal_or_tax_prevents_total_reconciliation() -> None:
    report = validate_invoice(_valid_invoice(tax=None))

    issue = next(
        issue for issue in report.issues if issue.code == "totals_not_reconcilable"
    )
    assert "tax" in issue.message
