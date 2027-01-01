"""SQLite persistence and duplicate candidate detection."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Literal

from smartdocs_invoice.schemas import (
    DuplicateMatch,
    InvoiceData,
    InvoiceRevision,
    InvoiceStorageResult,
    InvoiceValidationReport,
    ReviewRecord,
    StoredInvoice,
)
from smartdocs_invoice.validation import validate_invoice


class SQLiteInvoiceRepository:
    """Store processed invoices, review queue entries, and duplicate matches."""

    def __init__(self, database_path: str | Path) -> None:
        self._database_path = Path(database_path)
        if self._database_path.exists() and self._database_path.is_dir():
            raise ValueError("The SQLite database path must be a file path.")
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_database()

    def store_processed_invoice(
        self,
        file_bytes: bytes,
        file_name: str,
        invoice: InvoiceData,
        *,
        source: Literal["gemini", "manual"] = "manual",
    ) -> InvoiceStorageResult:
        """Store an upload and return prior duplicate candidates without blocking it."""
        if not file_bytes:
            raise ValueError("The uploaded file must not be empty.")
        safe_file_name = Path(file_name).name.strip()
        if not safe_file_name:
            raise ValueError("The uploaded file name must not be empty.")

        validation = validate_invoice(invoice)
        file_sha256 = hashlib.sha256(file_bytes).hexdigest()
        normalized_vendor = _normalize_match_value(invoice.vendor_name)
        normalized_number = _normalize_match_value(invoice.invoice_number)
        created_at = _utc_now()

        with self._connection() as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                candidate_rows = self._find_duplicate_rows(
                    connection,
                    file_sha256=file_sha256,
                    normalized_vendor=normalized_vendor,
                    normalized_number=normalized_number,
                )
                duplicate_candidates = [
                    _duplicate_match_from_row(
                        row,
                        file_sha256=file_sha256,
                        normalized_vendor=normalized_vendor,
                        normalized_number=normalized_number,
                    )
                    for row in candidate_rows
                ]

                cursor = connection.execute(
                    """
                    INSERT INTO invoices (
                        file_sha256,
                        file_name,
                        vendor_name,
                        invoice_number,
                        normalized_vendor_name,
                        normalized_invoice_number,
                        invoice_json,
                        validation_json,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_sha256,
                        safe_file_name,
                        invoice.vendor_name,
                        invoice.invoice_number,
                        normalized_vendor,
                        normalized_number,
                        invoice.model_dump_json(),
                        validation.model_dump_json(),
                        created_at,
                    ),
                )
                invoice_id = cursor.lastrowid
                if invoice_id is None:
                    raise RuntimeError("SQLite did not return the stored invoice ID.")

                connection.execute(
                    """
                    INSERT INTO invoice_revisions (
                        invoice_id,
                        revision_number,
                        source,
                        invoice_json,
                        validation_json,
                        note,
                        created_at
                    ) VALUES (?, 1, ?, ?, ?, NULL, ?)
                    """,
                    (
                        invoice_id,
                        source,
                        invoice.model_dump_json(),
                        validation.model_dump_json(),
                        created_at,
                    ),
                )

                duplicate_ids = [
                    candidate.invoice_id for candidate in duplicate_candidates
                ]
                review_details = json.dumps(
                    {
                        "validation_issue_codes": [
                            issue.code for issue in validation.issues
                        ],
                        "duplicate_candidate_ids": duplicate_ids,
                        "clerk_decision": None,
                        "clerk_note": None,
                        "revision_number": 1,
                    }
                )
                review_cursor = connection.execute(
                    """
                    INSERT INTO review_records (
                        invoice_id,
                        status,
                        details_json,
                        created_at
                    ) VALUES (?, 'pending', ?, ?)
                    """,
                    (invoice_id, review_details, created_at),
                )
                review_id = review_cursor.lastrowid
                if review_id is None:
                    raise RuntimeError("SQLite did not return the review record ID.")

                for candidate in duplicate_candidates:
                    connection.execute(
                        """
                        INSERT INTO duplicate_matches (
                            invoice_id,
                            candidate_invoice_id,
                            matched_by_json,
                            detected_at
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (
                            invoice_id,
                            candidate.invoice_id,
                            json.dumps(candidate.matched_by),
                            created_at,
                        ),
                    )

                stored_invoice_row = connection.execute(
                    "SELECT * FROM invoices WHERE id = ?",
                    (invoice_id,),
                ).fetchone()
                review_row = connection.execute(
                    "SELECT * FROM review_records WHERE id = ?",
                    (review_id,),
                ).fetchone()

        if stored_invoice_row is None or review_row is None:
            raise RuntimeError("The inserted invoice or review record could not be read.")

        return InvoiceStorageResult(
            invoice=_stored_invoice_from_row(stored_invoice_row),
            review_record=_review_record_from_row(review_row),
            duplicate_candidates=duplicate_candidates,
            requires_human_attention=(
                validation.requires_human_attention
                or bool(duplicate_candidates)
            ),
        )

    def record_clerk_review(
        self,
        invoice_id: int,
        corrected_invoice: InvoiceData,
        *,
        decision: Literal["no_corrections", "corrected", "escalated"],
        note: str | None = None,
    ) -> InvoiceStorageResult:
        """Append a clerk review and correction without creating a payment action."""
        if decision not in {"no_corrections", "corrected", "escalated"}:
            raise ValueError("Unsupported clerk review decision.")
        clean_note = note.strip() if note and note.strip() else None
        validation = validate_invoice(corrected_invoice)
        created_at = _utc_now()
        normalized_vendor = _normalize_match_value(corrected_invoice.vendor_name)
        normalized_number = _normalize_match_value(corrected_invoice.invoice_number)

        with self._connection() as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                current_row = connection.execute(
                    "SELECT * FROM invoices WHERE id = ?",
                    (invoice_id,),
                ).fetchone()
                if current_row is None:
                    raise KeyError(f"No invoice exists with ID {invoice_id}.")
                if (
                    decision == "no_corrections"
                    and InvoiceData.model_validate_json(
                        current_row["invoice_json"]
                    )
                    != corrected_invoice
                ):
                    raise ValueError(
                        "A no_corrections review cannot include changed invoice data."
                    )

                revision_row = connection.execute(
                    """
                    SELECT COALESCE(MAX(revision_number), 0) + 1 AS next_revision
                    FROM invoice_revisions
                    WHERE invoice_id = ?
                    """,
                    (invoice_id,),
                ).fetchone()
                if revision_row is None:
                    raise RuntimeError("Could not determine the next invoice revision.")
                revision_number = revision_row["next_revision"]

                candidate_rows = self._find_duplicate_rows(
                    connection,
                    file_sha256=current_row["file_sha256"],
                    normalized_vendor=normalized_vendor,
                    normalized_number=normalized_number,
                    exclude_invoice_id=invoice_id,
                )
                duplicate_candidates = [
                    _duplicate_match_from_row(
                        row,
                        file_sha256=current_row["file_sha256"],
                        normalized_vendor=normalized_vendor,
                        normalized_number=normalized_number,
                    )
                    for row in candidate_rows
                ]

                connection.execute(
                    """
                    INSERT INTO invoice_revisions (
                        invoice_id,
                        revision_number,
                        source,
                        invoice_json,
                        validation_json,
                        note,
                        created_at
                    ) VALUES (?, ?, 'clerk', ?, ?, ?, ?)
                    """,
                    (
                        invoice_id,
                        revision_number,
                        corrected_invoice.model_dump_json(),
                        validation.model_dump_json(),
                        clean_note,
                        created_at,
                    ),
                )
                connection.execute(
                    """
                    UPDATE invoices
                    SET vendor_name = ?,
                        invoice_number = ?,
                        normalized_vendor_name = ?,
                        normalized_invoice_number = ?,
                        invoice_json = ?,
                        validation_json = ?
                    WHERE id = ?
                    """,
                    (
                        corrected_invoice.vendor_name,
                        corrected_invoice.invoice_number,
                        normalized_vendor,
                        normalized_number,
                        corrected_invoice.model_dump_json(),
                        validation.model_dump_json(),
                        invoice_id,
                    ),
                )
                connection.execute(
                    "DELETE FROM duplicate_matches WHERE invoice_id = ?",
                    (invoice_id,),
                )
                for candidate in duplicate_candidates:
                    connection.execute(
                        """
                        INSERT INTO duplicate_matches (
                            invoice_id,
                            candidate_invoice_id,
                            matched_by_json,
                            detected_at
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (
                            invoice_id,
                            candidate.invoice_id,
                            json.dumps(candidate.matched_by),
                            created_at,
                        ),
                    )

                review_details = json.dumps(
                    {
                        "validation_issue_codes": [
                            issue.code for issue in validation.issues
                        ],
                        "duplicate_candidate_ids": [
                            candidate.invoice_id
                            for candidate in duplicate_candidates
                        ],
                        "clerk_decision": decision,
                        "clerk_note": clean_note,
                        "revision_number": revision_number,
                    }
                )
                review_cursor = connection.execute(
                    """
                    INSERT INTO review_records (
                        invoice_id,
                        status,
                        details_json,
                        created_at
                    ) VALUES (?, 'reviewed', ?, ?)
                    """,
                    (invoice_id, review_details, created_at),
                )
                review_id = review_cursor.lastrowid
                if review_id is None:
                    raise RuntimeError("SQLite did not return the review record ID.")

                updated_row = connection.execute(
                    "SELECT * FROM invoices WHERE id = ?",
                    (invoice_id,),
                ).fetchone()
                review_row = connection.execute(
                    "SELECT * FROM review_records WHERE id = ?",
                    (review_id,),
                ).fetchone()

        if updated_row is None or review_row is None:
            raise RuntimeError("The reviewed invoice record could not be read.")

        return InvoiceStorageResult(
            invoice=_stored_invoice_from_row(updated_row),
            review_record=_review_record_from_row(review_row),
            duplicate_candidates=duplicate_candidates,
            requires_human_attention=(
                validation.requires_human_attention
                or bool(duplicate_candidates)
            ),
        )

    def find_duplicate_candidates(
        self,
        file_bytes: bytes,
        invoice: InvoiceData,
        *,
        exclude_invoice_id: int | None = None,
    ) -> list[DuplicateMatch]:
        """Find potential duplicates by file hash or normalized vendor and number."""
        if not file_bytes:
            raise ValueError("The uploaded file must not be empty.")
        file_sha256 = hashlib.sha256(file_bytes).hexdigest()
        normalized_vendor = _normalize_match_value(invoice.vendor_name)
        normalized_number = _normalize_match_value(invoice.invoice_number)

        with self._connection() as connection:
            rows = self._find_duplicate_rows(
                connection,
                file_sha256=file_sha256,
                normalized_vendor=normalized_vendor,
                normalized_number=normalized_number,
                exclude_invoice_id=exclude_invoice_id,
            )

        return [
            _duplicate_match_from_row(
                row,
                file_sha256=file_sha256,
                normalized_vendor=normalized_vendor,
                normalized_number=normalized_number,
            )
            for row in rows
        ]

    def get_duplicate_candidates(self, invoice_id: int) -> list[DuplicateMatch]:
        """Read duplicate matches recorded when an invoice was stored."""
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT
                    candidate.id,
                    candidate.file_name,
                    candidate.vendor_name,
                    candidate.invoice_number,
                    candidate.created_at,
                    matches.matched_by_json
                FROM duplicate_matches AS matches
                JOIN invoices AS candidate
                    ON candidate.id = matches.candidate_invoice_id
                WHERE matches.invoice_id = ?
                ORDER BY candidate.id
                """,
                (invoice_id,),
            ).fetchall()

        return [
            DuplicateMatch(
                invoice_id=row["id"],
                file_name=row["file_name"],
                vendor_name=row["vendor_name"],
                invoice_number=row["invoice_number"],
                matched_by=json.loads(row["matched_by_json"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_invoice(self, invoice_id: int) -> StoredInvoice | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM invoices WHERE id = ?",
                (invoice_id,),
            ).fetchone()
        return _stored_invoice_from_row(row) if row is not None else None

    def list_invoices(self, *, limit: int = 50, offset: int = 0) -> list[StoredInvoice]:
        if not 1 <= limit <= 500:
            raise ValueError("Invoice list limit must be between 1 and 500.")
        if offset < 0:
            raise ValueError("Invoice list offset cannot be negative.")

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM invoices
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [_stored_invoice_from_row(row) for row in rows]

    def get_review_records(self, invoice_id: int) -> list[ReviewRecord]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM review_records
                WHERE invoice_id = ?
                ORDER BY id
                """,
                (invoice_id,),
            ).fetchall()
        return [_review_record_from_row(row) for row in rows]

    def get_invoice_revisions(self, invoice_id: int) -> list[InvoiceRevision]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM invoice_revisions
                WHERE invoice_id = ?
                ORDER BY revision_number
                """,
                (invoice_id,),
            ).fetchall()
        return [_invoice_revision_from_row(row) for row in rows]

    def _initialize_database(self) -> None:
        with self._connection() as connection:
            with connection:
                connection.executescript(
                    """
                CREATE TABLE IF NOT EXISTS invoices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_sha256 TEXT NOT NULL CHECK (length(file_sha256) = 64),
                    file_name TEXT NOT NULL,
                    vendor_name TEXT,
                    invoice_number TEXT,
                    normalized_vendor_name TEXT,
                    normalized_invoice_number TEXT,
                    invoice_json TEXT NOT NULL,
                    validation_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_invoices_file_sha256
                    ON invoices (file_sha256);
                CREATE INDEX IF NOT EXISTS idx_invoices_vendor_number
                    ON invoices (
                        normalized_vendor_name,
                        normalized_invoice_number
                    );

                CREATE TABLE IF NOT EXISTS invoice_revisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_id INTEGER NOT NULL
                        REFERENCES invoices(id) ON DELETE CASCADE,
                    revision_number INTEGER NOT NULL,
                    source TEXT NOT NULL
                        CHECK (source IN ('gemini', 'manual', 'clerk')),
                    invoice_json TEXT NOT NULL,
                    validation_json TEXT NOT NULL,
                    note TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE (invoice_id, revision_number)
                );

                CREATE TABLE IF NOT EXISTS review_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_id INTEGER NOT NULL
                        REFERENCES invoices(id) ON DELETE CASCADE,
                    status TEXT NOT NULL
                        CHECK (status IN ('pending', 'in_review', 'reviewed')),
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_review_records_invoice
                    ON review_records (invoice_id, id);

                CREATE TABLE IF NOT EXISTS duplicate_matches (
                    invoice_id INTEGER NOT NULL
                        REFERENCES invoices(id) ON DELETE CASCADE,
                    candidate_invoice_id INTEGER NOT NULL
                        REFERENCES invoices(id) ON DELETE RESTRICT,
                    matched_by_json TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    PRIMARY KEY (invoice_id, candidate_invoice_id),
                    CHECK (invoice_id <> candidate_invoice_id)
                );
                    """
                )
                connection.execute(
                    """
                INSERT OR IGNORE INTO invoice_revisions (
                    invoice_id,
                    revision_number,
                    source,
                    invoice_json,
                    validation_json,
                    note,
                    created_at
                )
                SELECT
                    id,
                    1,
                    'manual',
                    invoice_json,
                    validation_json,
                    NULL,
                    created_at
                FROM invoices
                    """
                )

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self._database_path, timeout=5.0)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _find_duplicate_rows(
        connection: sqlite3.Connection,
        *,
        file_sha256: str,
        normalized_vendor: str | None,
        normalized_number: str | None,
        exclude_invoice_id: int | None = None,
    ) -> list[sqlite3.Row]:
        query = """
            SELECT * FROM invoices
            WHERE (
                file_sha256 = ?
                OR (
                    ? IS NOT NULL
                    AND ? IS NOT NULL
                    AND normalized_vendor_name = ?
                    AND normalized_invoice_number = ?
                )
            )
        """
        parameters: list[object] = [
            file_sha256,
            normalized_vendor,
            normalized_number,
            normalized_vendor,
            normalized_number,
        ]
        if exclude_invoice_id is not None:
            query += " AND id != ?"
            parameters.append(exclude_invoice_id)
        query += " ORDER BY id"
        return connection.execute(query, parameters).fetchall()


def _normalize_match_value(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(unicodedata.normalize("NFKC", value).split()).casefold()
    return normalized or None


def _duplicate_match_from_row(
    row: sqlite3.Row,
    *,
    file_sha256: str,
    normalized_vendor: str | None,
    normalized_number: str | None,
) -> DuplicateMatch:
    matched_by: list[Literal["identical_file", "vendor_invoice_number"]] = []
    if row["file_sha256"] == file_sha256:
        matched_by.append("identical_file")
    if (
        normalized_vendor is not None
        and normalized_number is not None
        and row["normalized_vendor_name"] == normalized_vendor
        and row["normalized_invoice_number"] == normalized_number
    ):
        matched_by.append("vendor_invoice_number")

    return DuplicateMatch(
        invoice_id=row["id"],
        file_name=row["file_name"],
        vendor_name=row["vendor_name"],
        invoice_number=row["invoice_number"],
        matched_by=matched_by,
        created_at=row["created_at"],
    )


def _stored_invoice_from_row(row: sqlite3.Row) -> StoredInvoice:
    return StoredInvoice(
        id=row["id"],
        file_sha256=row["file_sha256"],
        file_name=row["file_name"],
        invoice=InvoiceData.model_validate_json(row["invoice_json"]),
        validation=InvoiceValidationReport.model_validate_json(
            row["validation_json"]
        ),
        created_at=row["created_at"],
    )


def _review_record_from_row(row: sqlite3.Row) -> ReviewRecord:
    details = json.loads(row["details_json"])
    return ReviewRecord(
        id=row["id"],
        invoice_id=row["invoice_id"],
        status=row["status"],
        validation_issue_codes=details["validation_issue_codes"],
        duplicate_candidate_ids=details["duplicate_candidate_ids"],
        created_at=row["created_at"],
        clerk_decision=details.get("clerk_decision"),
        clerk_note=details.get("clerk_note"),
        revision_number=details.get("revision_number"),
    )


def _invoice_revision_from_row(row: sqlite3.Row) -> InvoiceRevision:
    return InvoiceRevision(
        invoice_id=row["invoice_id"],
        revision_number=row["revision_number"],
        source=row["source"],
        invoice=InvoiceData.model_validate_json(row["invoice_json"]),
        validation=InvoiceValidationReport.model_validate_json(
            row["validation_json"]
        ),
        note=row["note"],
        created_at=row["created_at"],
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
