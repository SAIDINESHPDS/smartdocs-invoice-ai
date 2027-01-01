"""Generate fictitious invoice files for the local recording walkthrough."""

from __future__ import annotations

from pathlib import Path

import pymupdf

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures"


def main() -> None:
    FIXTURE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    invoice = pymupdf.open()
    page = invoice.new_page(width=595, height=842)
    page.insert_text(
        (60, 70),
        "SYNTHETIC TEST INVOICE - NOT FOR PAYMENT",
        fontname="hebo",
        fontsize=16,
    )
    page.insert_text(
        (60, 115),
        "Northwind Demonstration Supplies Ltd",
        fontname="hebo",
        fontsize=14,
    )

    invoice_lines = (
        "Invoice number: DEMO-INV-2048",
        "Invoice date: 2026-12-15",
        "Due date: 2027-01-14",
        "Currency: GBP",
        "",
        "Description                 Quantity  Unit price  Amount",
        "Recycling collection       2         125.00      250.00",
        "",
        "Subtotal: GBP 250.00",
        "Tax: GBP 50.00",
        "Total: GBP 301.00",
        "",
        "The printed total intentionally differs from subtotal plus tax.",
    )
    y_position = 160
    for line in invoice_lines:
        page.insert_text(
            (60, y_position),
            line,
            fontname="helv",
            fontsize=12,
        )
        y_position += 28

    pdf_bytes = invoice.tobytes()
    pdf_path = FIXTURE_DIRECTORY / "synthetic_invoice_total_mismatch.pdf"
    pdf_path.write_bytes(pdf_bytes)

    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(2, 2),
        colorspace=pymupdf.csRGB,
        alpha=False,
    )
    scan_path = FIXTURE_DIRECTORY / "synthetic_invoice_total_mismatch_scan.png"
    pixmap.save(scan_path)
    (
        FIXTURE_DIRECTORY / "synthetic_invoice_duplicate_scan.png"
    ).write_bytes(scan_path.read_bytes())
    invoice.close()


if __name__ == "__main__":
    main()
