from __future__ import annotations

from pathlib import Path

import pytest

from smartdocs_invoice import (
    InvoiceData,
    SQLiteInvoiceRepository,
)


def _invoice(
    *,
    vendor: str = "Northwind Supplies Ltd",
    number: str | None = "INV-2048",
) -> InvoiceData:
    return InvoiceData.model_validate(
        {
            "vendor_name": vendor,
            "invoice_number": number,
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


def _repository(tmp_path: Path) -> SQLiteInvoiceRepository:
    return SQLiteInvoiceRepository(tmp_path / "store" / "invoices.sqlite3")


def test_stores_invoice_validation_and_pending_review_durably(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice()

    result = repository.store_processed_invoice(
        b"synthetic-invoice-pdf",
        "invoice-2048.pdf",
        invoice,
    )

    reopened = _repository(tmp_path)
    stored = reopened.get_invoice(result.invoice.id)
    review_records = reopened.get_review_records(result.invoice.id)

    assert stored is not None
    assert stored.invoice == invoice
    assert stored.validation.technical_validation_passed
    assert stored.file_sha256 == result.invoice.file_sha256
    assert len(review_records) == 1
    assert review_records[0].status == "pending"
    assert review_records[0].validation_issue_codes == []
    assert review_records[0].duplicate_candidate_ids == []
    assert result.requires_human_attention is False


def test_missing_validation_fields_are_recorded_for_clerk_review(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice(number=None)

    result = repository.store_processed_invoice(
        b"invoice-with-missing-number",
        "incomplete.pdf",
        invoice,
    )

    assert not result.invoice.validation.technical_validation_passed
    assert result.requires_human_attention
    assert "missing_required_field" in result.review_record.validation_issue_codes
    assert result.review_record.status == "pending"


def test_clerk_correction_is_versioned_and_never_approves_payment(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    original = _invoice()
    stored = repository.store_processed_invoice(
        b"correction-test-file",
        "invoice.pdf",
        original,
    )
    corrected = InvoiceData.model_validate(
        {
            **original.model_dump(),
            "invoice_number": "INV-2049",
        }
    )

    result = repository.record_clerk_review(
        stored.invoice.id,
        corrected,
        decision="corrected",
        note="Corrected the last digit against the supplier copy.",
    )

    current = repository.get_invoice(stored.invoice.id)
    revisions = repository.get_invoice_revisions(stored.invoice.id)
    reviews = repository.get_review_records(stored.invoice.id)
    assert current is not None
    assert current.invoice.invoice_number == "INV-2049"
    assert result.review_record.status == "reviewed"
    assert result.review_record.clerk_decision == "corrected"
    assert result.review_record.clerk_note == (
        "Corrected the last digit against the supplier copy."
    )
    assert result.review_record.revision_number == 2
    assert [revision.source for revision in revisions] == ["manual", "clerk"]
    assert revisions[0].invoice.invoice_number == "INV-2048"
    assert revisions[1].invoice.invoice_number == "INV-2049"
    assert [review.status for review in reviews] == ["pending", "reviewed"]
    assert "payment" in result.invoice.validation.note


def test_no_corrections_decision_rejects_changed_invoice_data(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    original = _invoice()
    stored = repository.store_processed_invoice(
        b"no-change-file",
        "invoice.pdf",
        original,
    )
    changed = InvoiceData.model_validate(
        {
            **original.model_dump(),
            "invoice_number": "INV-9999",
        }
    )

    with pytest.raises(ValueError, match="cannot include changed"):
        repository.record_clerk_review(
            stored.invoice.id,
            changed,
            decision="no_corrections",
        )


def test_clerk_review_does_not_accept_payment_approval_decisions(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice()
    stored = repository.store_processed_invoice(
        b"approval-not-supported-file",
        "invoice.pdf",
        invoice,
    )

    with pytest.raises(ValueError, match="Unsupported clerk review decision"):
        repository.record_clerk_review(
            stored.invoice.id,
            invoice,
            decision="payment_approved",  # type: ignore[arg-type]
        )


def test_clerk_correction_refreshes_duplicate_candidates(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice_a = _invoice(number="INV-3000")
    invoice_b = _invoice(number="INV-3001")
    stored_a = repository.store_processed_invoice(
        b"invoice-a",
        "a.pdf",
        invoice_a,
    )
    stored_b = repository.store_processed_invoice(
        b"invoice-b",
        "b.pdf",
        invoice_b,
    )
    corrected_a = InvoiceData.model_validate(
        {
            **invoice_a.model_dump(),
            "invoice_number": "INV-3001",
        }
    )

    result = repository.record_clerk_review(
        stored_a.invoice.id,
        corrected_a,
        decision="corrected",
    )

    assert [match.invoice_id for match in result.duplicate_candidates] == [
        stored_b.invoice.id
    ]
    assert result.duplicate_candidates[0].matched_by == [
        "vendor_invoice_number"
    ]


def test_identical_file_is_flagged_but_upload_is_still_stored(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice()

    first = repository.store_processed_invoice(
        b"same-upload-bytes",
        "first.pdf",
        invoice,
    )
    second = repository.store_processed_invoice(
        b"same-upload-bytes",
        "second.pdf",
        invoice,
    )

    assert len(repository.list_invoices()) == 2
    assert len(second.duplicate_candidates) == 1
    assert second.duplicate_candidates[0].invoice_id == first.invoice.id
    assert second.duplicate_candidates[0].matched_by == [
        "identical_file",
        "vendor_invoice_number",
    ]
    assert second.requires_human_attention
    assert second.review_record.status == "pending"
    assert second.review_record.duplicate_candidate_ids == [first.invoice.id]
    assert repository.get_duplicate_candidates(second.invoice.id) == (
        second.duplicate_candidates
    )


def test_vendor_and_invoice_number_match_after_case_and_space_normalization(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    first_invoice = _invoice()
    first = repository.store_processed_invoice(
        b"first-file",
        "first.pdf",
        first_invoice,
    )

    second_invoice = _invoice(
        vendor="  NORTHWIND   SUPPLIES LTD ",
        number=" inv-2048 ",
    )
    matches = repository.find_duplicate_candidates(
        b"different-file",
        second_invoice,
    )

    assert len(matches) == 1
    assert matches[0].invoice_id == first.invoice.id
    assert matches[0].matched_by == ["vendor_invoice_number"]


def test_different_invoice_number_is_not_a_vendor_invoice_duplicate(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice()
    repository.store_processed_invoice(
        b"existing-file",
        "existing.pdf",
        invoice,
    )

    different_invoice = _invoice(number="INV-2049")

    assert (
        repository.find_duplicate_candidates(b"different-file", different_invoice)
        == []
    )


def test_missing_invoice_number_does_not_create_identity_match(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    invoice = _invoice(number=None)
    repository.store_processed_invoice(
        b"first-file",
        "first.pdf",
        invoice,
    )

    second_invoice = _invoice(number=None)

    assert (
        repository.find_duplicate_candidates(b"second-file", second_invoice) == []
    )


@pytest.mark.parametrize(
    ("file_bytes", "file_name"),
    [
        (b"", "invoice.pdf"),
        (b"invoice", ""),
    ],
)
def test_rejects_empty_upload_or_filename(
    tmp_path: Path,
    file_bytes: bytes,
    file_name: str,
) -> None:
    repository = _repository(tmp_path)

    with pytest.raises(ValueError):
        repository.store_processed_invoice(
            file_bytes,
            file_name,
            _invoice(),
        )


def test_invoice_list_pagination_is_bounded(tmp_path: Path) -> None:
    repository = _repository(tmp_path)

    with pytest.raises(ValueError, match="between 1 and 500"):
        repository.list_invoices(limit=0)
    with pytest.raises(ValueError, match="cannot be negative"):
        repository.list_invoices(offset=-1)
