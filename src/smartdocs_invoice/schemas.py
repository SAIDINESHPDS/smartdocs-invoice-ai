"""Pydantic schemas for extracted invoice data and validation reports."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InvoiceLineItem(BaseModel):
    """Untrusted line-item values extracted from an invoice."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    amount: str | None = None

    @field_validator("description", "quantity", "unit_price", "amount", mode="before")
    @classmethod
    def blank_values_are_missing(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class ExtractionUncertainty(BaseModel):
    """A field the extractor could not read confidently from the source."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    field: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class InvoiceData(BaseModel):
    """Structured extraction values before independent business validation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    subtotal: str | None = None
    tax: str | None = None
    total: str | None = None
    uncertainties: list[ExtractionUncertainty] = Field(default_factory=list)

    @field_validator(
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "subtotal",
        "tax",
        "total",
        mode="before",
    )
    @classmethod
    def blank_values_are_missing(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class ValidationIssue(BaseModel):
    """An independently detected reason for clerk attention."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1)
    field: str = Field(min_length=1)
    message: str = Field(min_length=1)


class InvoiceValidationReport(BaseModel):
    """Technical validation outcome; this report cannot authorize payment."""

    model_config = ConfigDict(extra="forbid")

    technical_validation_passed: bool
    requires_human_attention: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    note: str = (
        "A successful technical validation is not clerk approval or "
        "authorization for payment."
    )


class DuplicateMatch(BaseModel):
    """A previously stored invoice matching one or more duplicate signals."""

    model_config = ConfigDict(extra="forbid")

    invoice_id: int
    file_name: str
    vendor_name: str | None
    invoice_number: str | None
    matched_by: list[Literal["identical_file", "vendor_invoice_number"]]
    created_at: datetime


class ReviewRecord(BaseModel):
    """Initial clerk-review queue record, not a payment decision."""

    model_config = ConfigDict(extra="forbid")

    id: int
    invoice_id: int
    status: Literal["pending", "in_review", "reviewed"]
    validation_issue_codes: list[str]
    duplicate_candidate_ids: list[int]
    created_at: datetime
    clerk_decision: Literal["no_corrections", "corrected", "escalated"] | None = None
    clerk_note: str | None = None
    revision_number: int | None = None


class InvoiceRevision(BaseModel):
    """Immutable extraction or clerk-correction snapshot."""

    model_config = ConfigDict(extra="forbid")

    invoice_id: int
    revision_number: int
    source: Literal["gemini", "manual", "clerk"]
    invoice: InvoiceData
    validation: InvoiceValidationReport
    note: str | None = None
    created_at: datetime


class StoredInvoice(BaseModel):
    """Persisted invoice data and its separate technical validation result."""

    model_config = ConfigDict(extra="forbid")

    id: int
    file_sha256: str
    file_name: str
    invoice: InvoiceData
    validation: InvoiceValidationReport
    created_at: datetime


class InvoiceStorageResult(BaseModel):
    """Result of storing an invoice and creating its review queue record."""

    model_config = ConfigDict(extra="forbid")

    invoice: StoredInvoice
    review_record: ReviewRecord
    duplicate_candidates: list[DuplicateMatch]
    requires_human_attention: bool
