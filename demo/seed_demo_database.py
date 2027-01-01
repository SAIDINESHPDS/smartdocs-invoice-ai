"""Seed a new local database with one synthetic invoice needing review."""

from __future__ import annotations

import argparse
from pathlib import Path

from smartdocs_invoice import InvoiceData, SQLiteInvoiceRepository

FIXTURE_PATH = (
    Path(__file__).parent
    / "fixtures"
    / "synthetic_invoice_total_mismatch_scan.png"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "database_path",
        type=Path,
        help="Path to a new disposable SQLite database file.",
    )
    arguments = parser.parse_args()

    if arguments.database_path.exists():
        raise FileExistsError(
            f"Database already exists: {arguments.database_path}. "
            "Choose a new disposable path; this script never overwrites it."
        )

    invoice = InvoiceData.model_validate(
        {
            "vendor_name": "Northwind Demonstration Supplies Ltd",
            "invoice_number": "DEMO-INV-2048",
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
            "total": "301.00",
        }
    )
    result = SQLiteInvoiceRepository(arguments.database_path).store_processed_invoice(
        FIXTURE_PATH.read_bytes(),
        FIXTURE_PATH.name,
        invoice,
        source="manual",
    )
    print(f"Seeded synthetic invoice #{result.invoice.id}.")
    print("Expected review issue: invoice_total_mismatch.")
    print("This test record does not approve or initiate payment.")


if __name__ == "__main__":
    main()
