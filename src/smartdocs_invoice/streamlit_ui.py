"""Streamlit interface for invoice intake and clerk review."""

from __future__ import annotations

import math
import os
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, TypeGuard, TypedDict
from uuid import uuid4

import pandas as pd
import streamlit as st
from pydantic import ValidationError
from streamlit.errors import StreamlitSecretNotFoundError

from smartdocs_invoice.document_processing import (
    DocumentProcessingError,
    extract_image_text,
    extract_pdf_text,
)
from smartdocs_invoice.gemini_extraction import (
    GEMINI_EXTERNAL_PROCESSING_NOTICE,
    GeminiExtractionError,
    extract_invoice_data,
)
from smartdocs_invoice.schemas import (
    DuplicateMatch,
    InvoiceData,
    InvoiceStorageResult,
    ReviewRecord,
    StoredInvoice,
    ValidationIssue,
)
from smartdocs_invoice.storage import SQLiteInvoiceRepository
from smartdocs_invoice.validation import validate_invoice

_LINE_ITEM_FIELDS = ("description", "quantity", "unit_price", "amount")
_REVIEW_DECISIONS = {
    "Select an outcome": None,
    "No corrections needed": "no_corrections",
    "Corrected extracted fields": "corrected",
    "Escalate for further review": "escalated",
}


class _PendingDocument(TypedDict):
    id: str
    file_bytes: bytes
    file_name: str
    text: str
    invoice_data: dict[str, object]
    source: Literal["gemini", "manual"]
    read_error: str | None


def run_app() -> None:
    st.set_page_config(
        page_title="AI Invoice Intelligence & Verification System",
        page_icon="📄",
        layout="wide",
    )
    st.title("AI Invoice Intelligence & Verification System")
    st.caption(
        "Extract invoice details, check for issues and duplicates, and support "
        "clerk review. This application does not approve or initiate payment."
    )

    database_path = os.environ.get(
        "SMARTDOCS_DB_PATH",
        str(Path("data") / "invoices.sqlite3"),
    )
    try:
        repository = SQLiteInvoiceRepository(database_path)
    except (OSError, ValueError, sqlite3.Error) as error:
        st.error(f"Could not open the local invoice database: {error}")
        st.stop()

    upload_tab, review_tab = st.tabs(["Upload & process", "Clerk review"])
    with upload_tab:
        _render_upload_tab(repository)
    with review_tab:
        _render_review_tab(repository)


def _render_upload_tab(repository: SQLiteInvoiceRepository) -> None:
    st.subheader("Upload an invoice")
    st.write("Supported file types: PDF, PNG, JPG, and JPEG.")
    with st.expander("Data handling and AI privacy"):
        st.write(
            "Files and OCR text are held in the active app session and are not "
            "saved as uploaded documents. SQLite stores extracted fields, "
            "validation results, file hashes, and review history."
        )
        st.warning(GEMINI_EXTERNAL_PROCESSING_NOTICE)

    uploaded_file = st.file_uploader(
        "Choose an invoice file",
        type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=False,
        key="invoice_upload",
    )
    if uploaded_file is not None and st.button(
        "Read document text",
        type="primary",
        key="read_document",
    ):
        try:
            file_bytes = uploaded_file.getvalue()
            text = _extract_uploaded_text(uploaded_file.name, file_bytes)
        except DocumentProcessingError as error:
            st.error(f"Could not read the uploaded invoice: {error}")
            st.session_state["pending_document"] = _new_pending_document(
                uploaded_file.name,
                uploaded_file.getvalue(),
                "",
                read_error=str(error),
            )
        except ValueError as error:
            st.error(f"Could not read the uploaded invoice: {error}")
        else:
            st.session_state["pending_document"] = _new_pending_document(
                uploaded_file.name,
                file_bytes,
                text,
            )

    pending_value = st.session_state.get("pending_document")
    if not _is_pending_document(pending_value):
        return
    pending = pending_value

    st.markdown(f"**Document:** `{pending['file_name']}`")
    if pending["read_error"]:
        st.warning(
            "The document could not be read automatically. You may still create "
            "a manual review item and enter the fields in the clerk review tab."
        )
    extracted_text = pending["text"]
    if extracted_text:
        with st.expander("Inspect extracted document text"):
            st.text_area(
                "Text from PDF or OCR",
                value=extracted_text,
                height=220,
                disabled=True,
                key=f"ocr_text_{pending['id']}",
            )
    else:
        st.warning(
            "No readable text was found. AI extraction is unavailable for this "
            "document until readable text is available; manual review is still possible."
        )

    _render_gemini_controls(pending)
    _render_extraction_preview(pending)

    if pending["source"] == "gemini":
        save_label = "Save Gemini extraction to clerk review queue"
    else:
        save_label = "Create manual review item"
    if st.button(save_label, key=f"save_pending_{pending['id']}"):
        try:
            invoice = InvoiceData.model_validate(pending["invoice_data"])
            result = repository.store_processed_invoice(
                pending["file_bytes"],
                pending["file_name"],
                invoice,
                source=pending["source"],
            )
        except (ValidationError, ValueError, OSError, sqlite3.Error) as error:
            st.error(f"Could not save this invoice for review: {error}")
        else:
            _show_storage_result(result)
            st.session_state.pop("pending_document", None)


def _render_gemini_controls(pending: _PendingDocument) -> None:
    st.markdown("#### AI-assisted field extraction")
    st.info(GEMINI_EXTERNAL_PROCESSING_NOTICE)

    api_key = _get_gemini_api_key()
    if api_key is None:
        st.warning(
            "Gemini is not configured. No AI request will be made. Set "
            "`GEMINI_API_KEY` in the environment or add it to Streamlit "
            "Community Cloud app Secrets; you can still create a manual "
            "review item."
        )

    consent_key = f"gemini_consent_{pending['id']}"
    consent = st.checkbox(
        "I confirm that sending this invoice text to Google Gemini is permitted.",
        key=consent_key,
        disabled=api_key is None,
    )
    can_extract = api_key is not None and bool(pending["text"]) and consent
    if st.button(
        "Extract fields with Gemini",
        disabled=not can_extract,
        key=f"extract_gemini_{pending['id']}",
    ):
        try:
            extracted = extract_invoice_data(
                str(pending["text"]),
                api_key=api_key,
                consent_to_external_processing=True,
            )
            invoice = InvoiceData.model_validate(extracted)
        except (GeminiExtractionError, ValidationError, ValueError) as error:
            st.error(f"Gemini extraction did not complete: {error}")
        else:
            pending["invoice_data"] = invoice.model_dump(mode="json")
            pending["source"] = "gemini"
            st.success("Gemini returned structured fields. Review them before saving.")


def _get_gemini_api_key() -> str | None:
    environment_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if environment_key:
        return environment_key

    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
    except StreamlitSecretNotFoundError:
        return None
    if isinstance(secret_key, str) and secret_key.strip():
        return secret_key.strip()
    return None


def _render_extraction_preview(pending: _PendingDocument) -> None:
    try:
        invoice = InvoiceData.model_validate(pending["invoice_data"])
    except ValidationError as error:
        st.error(f"Extracted data could not be displayed: {error}")
        return

    st.markdown("#### Extracted fields")
    st.caption(f"Source: {pending['source']}")
    st.json(invoice.model_dump(mode="json"))
    report = validate_invoice(invoice)
    _render_validation_report(report.technical_validation_passed, report.issues)


def _render_review_tab(repository: SQLiteInvoiceRepository) -> None:
    st.subheader("Clerk review queue")
    all_invoices = repository.list_invoices(limit=100)
    if not all_invoices:
        st.info("No invoices are in the review queue yet.")
        return

    latest_reviews: dict[int, ReviewRecord] = {}
    for invoice in all_invoices:
        review_records = repository.get_review_records(invoice.id)
        if review_records:
            latest_reviews[invoice.id] = review_records[-1]
    all_duplicate_matches = {
        invoice.id: repository.get_duplicate_candidates(invoice.id)
        for invoice in all_invoices
    }
    view_all = st.checkbox("Include reviewed invoices", value=False)
    visible_invoices = [
        invoice
        for invoice in all_invoices
        if view_all
        or _needs_clerk_attention(
            invoice,
            latest_reviews.get(invoice.id),
            all_duplicate_matches[invoice.id],
        )
    ]
    if not visible_invoices:
        st.success("No invoices currently require clerk attention.")
        return

    invoices_by_id = {invoice.id: invoice for invoice in visible_invoices}
    selected_id = st.selectbox(
        "Select an invoice",
        options=list(invoices_by_id),
        format_func=lambda invoice_id: _invoice_label(
            invoices_by_id[invoice_id],
            latest_reviews.get(invoice_id),
        ),
    )
    selected = invoices_by_id[selected_id]
    _render_review_panel(
        repository,
        selected,
        latest_reviews.get(selected_id),
        all_duplicate_matches[selected_id],
    )


def _render_review_panel(
    repository: SQLiteInvoiceRepository,
    stored: StoredInvoice,
    latest_review: ReviewRecord | None,
    duplicate_candidates: Sequence[DuplicateMatch],
) -> None:
    st.markdown(f"### Invoice #{stored.id}: {stored.file_name}")
    st.caption(
        f"SHA-256: `{stored.file_sha256}` · "
        f"Uploaded: {stored.created_at.isoformat()}"
    )
    _render_validation_report(
        stored.validation.technical_validation_passed,
        stored.validation.issues,
    )

    if duplicate_candidates:
        st.warning("Potential duplicate invoice(s) found; compare before proceeding.")
        for duplicate in duplicate_candidates:
            st.write(
                f"Invoice #{duplicate.invoice_id}: "
                f"{duplicate.vendor_name or 'Unknown vendor'} / "
                f"{duplicate.invoice_number or 'Unknown invoice number'} "
                f"(matched by {', '.join(duplicate.matched_by)})."
            )
    else:
        st.info("No duplicate candidate is currently recorded.")

    revisions = repository.get_invoice_revisions(stored.id)
    with st.expander("Extraction and correction history"):
        for revision in revisions:
            note = f" — {revision.note}" if revision.note else ""
            st.write(
                f"Revision {revision.revision_number}: {revision.source}"
                f" ({revision.created_at.isoformat()}){note}"
            )

    latest_status = latest_review.status if latest_review is not None else "pending"
    if latest_review is not None and latest_review.clerk_decision is not None:
        latest_status += f" · outcome: {latest_review.clerk_decision}"
    st.caption(f"Review record status: {latest_status}")
    _render_invoice_editor(repository, stored, len(revisions) + 1)


def _render_invoice_editor(
    repository: SQLiteInvoiceRepository,
    stored: StoredInvoice,
    next_revision: int,
) -> None:
    invoice = stored.invoice
    prefix = f"review_{stored.id}_r{next_revision}"
    with st.form(f"review_form_{prefix}"):
        vendor_name = st.text_input(
            "Vendor name",
            value=invoice.vendor_name or "",
            key=f"{prefix}_vendor",
        )
        invoice_number = st.text_input(
            "Invoice number",
            value=invoice.invoice_number or "",
            key=f"{prefix}_number",
        )
        invoice_date = st.text_input(
            "Invoice date",
            value=invoice.invoice_date or "",
            key=f"{prefix}_date",
        )
        due_date = st.text_input(
            "Due date (optional)",
            value=invoice.due_date or "",
            key=f"{prefix}_due_date",
        )
        currency = st.text_input(
            "Currency",
            value=invoice.currency or "",
            key=f"{prefix}_currency",
        )

        subtotal, tax, total = st.columns(3)
        with subtotal:
            subtotal_value = st.text_input(
                "Subtotal",
                value=invoice.subtotal or "",
                key=f"{prefix}_subtotal",
            )
        with tax:
            tax_value = st.text_input(
                "Tax",
                value=invoice.tax or "",
                key=f"{prefix}_tax",
            )
        with total:
            total_value = st.text_input(
                "Invoice total",
                value=invoice.total or "",
                key=f"{prefix}_total",
            )

        line_items = _line_item_dataframe(invoice)
        edited_line_items = st.data_editor(
            line_items,
            num_rows="dynamic",
            hide_index=True,
            use_container_width=True,
            column_config={
                "description": st.column_config.TextColumn("Description"),
                "quantity": st.column_config.TextColumn("Quantity"),
                "unit_price": st.column_config.TextColumn("Unit price"),
                "amount": st.column_config.TextColumn("Amount"),
            },
            key=f"{prefix}_line_items",
        )
        uncertainty_text = st.text_area(
            "Unresolved uncertainties (one `field: reason` per line)",
            value=_format_uncertainties(invoice),
            key=f"{prefix}_uncertainties",
        )
        decision_label = st.selectbox(
            "Clerk review outcome",
            options=list(_REVIEW_DECISIONS),
            key=f"{prefix}_decision",
        )
        clerk_note = st.text_area(
            "Clerk note (optional)",
            key=f"{prefix}_note",
        )
        st.caption(
            "Saving records a clerk review only. It does not approve or "
            "authorize payment."
        )
        submitted = st.form_submit_button("Save clerk review")

    if not submitted:
        return
    decision = _REVIEW_DECISIONS[decision_label]
    if decision is None:
        st.error("Select a clerk review outcome before saving.")
        return

    try:
        corrected_invoice = InvoiceData.model_validate(
            {
                "vendor_name": vendor_name,
                "invoice_number": invoice_number,
                "invoice_date": invoice_date,
                "due_date": due_date,
                "currency": currency,
                "subtotal": subtotal_value,
                "tax": tax_value,
                "total": total_value,
                "line_items": _line_items_from_editor(edited_line_items),
                "uncertainties": _parse_uncertainties(uncertainty_text),
            }
        )
        result = repository.record_clerk_review(
            stored.id,
            corrected_invoice,
            decision=decision,
            note=clerk_note,
        )
    except (ValidationError, ValueError, KeyError, sqlite3.Error) as error:
        st.error(f"Could not save the clerk review: {error}")
        return

    st.success(
        f"Clerk review saved as revision {result.review_record.revision_number}. "
        "No payment was authorized."
    )
    if result.requires_human_attention:
        st.warning("The invoice still has validation issues or duplicate candidates.")
    else:
        st.info("No technical issues were detected; the invoice still requires "
                "the council's normal payment authorization process.")


def _extract_uploaded_text(file_name: str, file_bytes: bytes) -> str:
    extension = Path(file_name).suffix.casefold()
    if extension == ".pdf":
        return extract_pdf_text(file_bytes)
    if extension in {".png", ".jpg", ".jpeg"}:
        return extract_image_text(file_bytes)
    raise ValueError("Only PDF, PNG, JPG, and JPEG files are supported.")


def _new_pending_document(
    file_name: str,
    file_bytes: bytes,
    text: str,
    *,
    read_error: str | None = None,
) -> _PendingDocument:
    return {
        "id": uuid4().hex,
        "file_bytes": file_bytes,
        "file_name": file_name,
        "text": text,
        "invoice_data": InvoiceData().model_dump(mode="json"),
        "source": "manual",
        "read_error": read_error,
    }


def _is_pending_document(value: object) -> TypeGuard[_PendingDocument]:
    return (
        isinstance(value, dict)
        and isinstance(value.get("id"), str)
        and isinstance(value.get("file_bytes"), bytes)
        and isinstance(value.get("file_name"), str)
        and isinstance(value.get("text"), str)
        and isinstance(value.get("invoice_data"), dict)
        and value.get("source") in {"gemini", "manual"}
        and (
            value.get("read_error") is None
            or isinstance(value.get("read_error"), str)
        )
    )


def _line_item_dataframe(invoice: InvoiceData) -> pd.DataFrame:
    rows = [item.model_dump() for item in invoice.line_items]
    return pd.DataFrame(rows, columns=_LINE_ITEM_FIELDS)


def _line_items_from_editor(data: pd.DataFrame) -> list[dict[str, str | None]]:
    line_items: list[dict[str, str | None]] = []
    for row in data.to_dict(orient="records"):
        values = {field: _optional_text(row.get(field)) for field in _LINE_ITEM_FIELDS}
        if any(value is not None for value in values.values()):
            line_items.append(values)
    return line_items


def _optional_text(value: object) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    normalized = str(value).strip()
    return normalized or None


def _format_uncertainties(invoice: InvoiceData) -> str:
    return "\n".join(
        f"{uncertainty.field}: {uncertainty.reason}"
        for uncertainty in invoice.uncertainties
    )


def _parse_uncertainties(text: str) -> list[dict[str, str]]:
    uncertainties: list[dict[str, str]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        field, separator, reason = line.partition(":")
        if not separator or not field.strip() or not reason.strip():
            raise ValueError(
                f"Uncertainty line {line_number} must use 'field: reason' format."
            )
        uncertainties.append(
            {"field": field.strip(), "reason": reason.strip()}
        )
    return uncertainties


def _render_validation_report(
    passed: bool,
    issues: Sequence[ValidationIssue],
) -> None:
    if passed:
        st.success(
            "Technical checks found no issues. This is not payment approval."
        )
        return
    st.warning("Human attention is required:")
    for issue in issues:
        st.write(f"- **{issue.field}** — {issue.message}")


def _needs_clerk_attention(
    invoice: StoredInvoice,
    review: ReviewRecord | None,
    duplicate_candidates: Sequence[DuplicateMatch],
) -> bool:
    return (
        (review.status if review is not None else "pending") != "reviewed"
        or (review is not None and review.clerk_decision == "escalated")
        or invoice.validation.requires_human_attention
        or bool(duplicate_candidates)
    )


def _invoice_label(invoice: StoredInvoice, review: ReviewRecord | None) -> str:
    vendor = invoice.invoice.vendor_name or "Unknown vendor"
    number = invoice.invoice.invoice_number or "Unknown invoice number"
    status = review.status if review is not None else "pending"
    if review is not None and review.clerk_decision is not None:
        status += f" · {review.clerk_decision}"
    return f"#{invoice.id} · {vendor} · {number} · {status}"


def _show_storage_result(result: InvoiceStorageResult) -> None:
    st.success(
        f"Invoice #{result.invoice.id} is saved in the clerk review queue. "
        "No payment was authorized."
    )
    if result.duplicate_candidates:
        st.warning("Potential duplicate(s) were found:")
        for candidate in result.duplicate_candidates:
            st.write(
                f"- Invoice #{candidate.invoice_id}, matched by "
                f"{', '.join(candidate.matched_by)}."
            )
    elif result.invoice.validation.requires_human_attention:
        st.warning("Validation issues require human attention before proceeding.")
