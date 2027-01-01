"""Independent checks for extracted invoice values."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation

from smartdocs_invoice.schemas import (
    InvoiceData,
    InvoiceValidationReport,
    ValidationIssue,
)

# Assumes two-decimal currency precision when the invoice does not specify it.
AMOUNT_TOLERANCE = Decimal("0.01")
_NUMBER_PATTERN = re.compile(
    r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?"
)
_CURRENCY_CODE_PREFIX = re.compile(r"^[A-Za-z]{3}\s+")
_CURRENCY_CODE_SUFFIX = re.compile(r"\s+[A-Za-z]{3}$")


def validate_invoice(
    invoice: InvoiceData | Mapping[str, object],
) -> InvoiceValidationReport:
    """Validate required fields and arithmetic without approving payment."""
    data = (
        invoice
        if isinstance(invoice, InvoiceData)
        else InvoiceData.model_validate(invoice)
    )
    issues: list[ValidationIssue] = []

    for field in ("vendor_name", "invoice_number", "invoice_date", "total"):
        if not getattr(data, field):
            issues.append(
                ValidationIssue(
                    code="missing_required_field",
                    field=field,
                    message=f"Required invoice field '{field}' is missing.",
                )
            )

    for uncertainty in data.uncertainties:
        issues.append(
            ValidationIssue(
                code="extraction_uncertain",
                field=uncertainty.field,
                message=uncertainty.reason,
            )
        )

    subtotal = _validate_totals(data, issues)
    _validate_line_items(data, issues, subtotal=subtotal)

    return InvoiceValidationReport(
        technical_validation_passed=not issues,
        requires_human_attention=bool(issues),
        issues=issues,
    )


def _validate_totals(
    data: InvoiceData,
    issues: list[ValidationIssue],
) -> Decimal | None:
    subtotal = _parse_field(
        data.subtotal,
        field="subtotal",
        issues=issues,
        allow_currency=True,
    )
    tax = _parse_field(
        data.tax,
        field="tax",
        issues=issues,
        allow_currency=True,
    )
    total = _parse_field(
        data.total,
        field="total",
        issues=issues,
        allow_currency=True,
    )

    if data.total is None:
        return subtotal

    if data.subtotal is None or data.tax is None:
        missing_fields = [
            field
            for field, value in (("subtotal", data.subtotal), ("tax", data.tax))
            if value is None
        ]
        issues.append(
            ValidationIssue(
                code="totals_not_reconcilable",
                field="total",
                message=(
                    "Cannot independently compare subtotal plus tax with total; "
                    f"missing {', '.join(missing_fields)}."
                ),
            )
        )
    elif subtotal is not None and tax is not None and total is not None:
        difference = abs(subtotal + tax - total)
        if difference > AMOUNT_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="invoice_total_mismatch",
                    field="total",
                    message=(
                        f"Subtotal plus tax differs from total by {difference}; "
                        f"allowed tolerance is {AMOUNT_TOLERANCE}."
                    ),
                )
            )
    return subtotal


def _validate_line_items(
    data: InvoiceData,
    issues: list[ValidationIssue],
    *,
    subtotal: Decimal | None,
) -> None:
    if not data.line_items:
        issues.append(
            ValidationIssue(
                code="missing_line_items",
                field="line_items",
                message="No invoice line items were extracted.",
            )
        )
        return

    amounts: list[Decimal] = []
    all_amounts_valid = True
    for index, item in enumerate(data.line_items, start=1):
        prefix = f"line_items[{index}]"
        if not item.description:
            _add_missing_line_item_issue(
                issues,
                field=f"{prefix}.description",
                label="description",
                index=index,
            )

        quantity = _parse_field(
            item.quantity,
            field=f"{prefix}.quantity",
            issues=issues,
            allow_currency=False,
        )
        unit_price = _parse_field(
            item.unit_price,
            field=f"{prefix}.unit_price",
            issues=issues,
            allow_currency=True,
        )
        amount = _parse_field(
            item.amount,
            field=f"{prefix}.amount",
            issues=issues,
            allow_currency=True,
        )
        if amount is None:
            all_amounts_valid = False
        else:
            amounts.append(amount)

        for field, value in (
            ("quantity", item.quantity),
            ("unit_price", item.unit_price),
            ("amount", item.amount),
        ):
            if value is None:
                _add_missing_line_item_issue(
                    issues,
                    field=f"{prefix}.{field}",
                    label=field,
                    index=index,
                )

        if (
            quantity is not None
            and unit_price is not None
            and amount is not None
            and abs(quantity * unit_price - amount) > AMOUNT_TOLERANCE
        ):
            difference = abs(quantity * unit_price - amount)
            issues.append(
                ValidationIssue(
                    code="line_item_amount_mismatch",
                    field=f"{prefix}.amount",
                    message=(
                        f"Line item {index}: quantity multiplied by unit price "
                        f"differs from amount by {difference}; allowed "
                        f"tolerance is {AMOUNT_TOLERANCE}."
                    ),
                )
            )

    if subtotal is not None and all_amounts_valid:
        difference = abs(sum(amounts, Decimal("0")) - subtotal)
        if difference > AMOUNT_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="line_items_subtotal_mismatch",
                    field="subtotal",
                    message=(
                        f"Line item amounts differ from subtotal by {difference}; "
                        f"allowed tolerance is {AMOUNT_TOLERANCE}."
                    ),
                )
            )


def _parse_field(
    value: str | None,
    *,
    field: str,
    issues: list[ValidationIssue],
    allow_currency: bool,
) -> Decimal | None:
    if value is None:
        return None
    try:
        return _parse_decimal(value, allow_currency=allow_currency)
    except ValueError:
        issues.append(
            ValidationIssue(
                code="invalid_numeric_value",
                field=field,
                message=(
                    f"Value '{value}' in '{field}' is not in the supported "
                    "number format (dot decimal and optional comma thousands "
                    "separators)."
                ),
            )
        )
        return None


def _parse_decimal(value: str, *, allow_currency: bool) -> Decimal:
    normalized = value.strip()
    parenthesized_negative = normalized.startswith("(") or normalized.endswith(")")
    if parenthesized_negative:
        if not (normalized.startswith("(") and normalized.endswith(")")):
            raise ValueError("Unmatched accounting parentheses.")
        normalized = normalized[1:-1].strip()
        if normalized.startswith(("-", "+")):
            raise ValueError("Signed values cannot also use accounting parentheses.")

    if allow_currency:
        if normalized and unicodedata.category(normalized[0]) == "Sc":
            normalized = normalized[1:].strip()
        if normalized and unicodedata.category(normalized[-1]) == "Sc":
            normalized = normalized[:-1].strip()
        if any(unicodedata.category(character) == "Sc" for character in normalized):
            raise ValueError("Currency symbols must surround the numeric value.")
        normalized = _CURRENCY_CODE_PREFIX.sub("", normalized)
        normalized = _CURRENCY_CODE_SUFFIX.sub("", normalized)

    if not _NUMBER_PATTERN.fullmatch(normalized):
        raise ValueError("Unsupported numeric format.")

    try:
        amount = Decimal(normalized.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError("Invalid decimal value.") from error
    if not amount.is_finite():
        raise ValueError("Non-finite decimal value.")
    if parenthesized_negative:
        amount = -amount
    return amount


def _add_missing_line_item_issue(
    issues: list[ValidationIssue],
    *,
    field: str,
    label: str,
    index: int,
) -> None:
    issues.append(
        ValidationIssue(
            code="missing_line_item_value",
            field=field,
            message=f"Line item {index} is missing {label}.",
        )
    )
