# SmartDocs Invoice Challenge - Copilot Instructions

## Project purpose

Build the **AI Invoice Intelligence & Verification System** for extracting invoice data, supporting clerk verification, and identifying records that need human review. The application must never authorize, approve, or initiate payment.

## Development principles

- Target Python 3.11 and follow the existing project structure and conventions.
- Keep extraction, independent validation, duplicate detection, persistence, and clerk decisions as distinct responsibilities.
- Treat all extracted or AI-generated values as untrusted input. Validate them independently and make missing, uncertain, or inconsistent data visible.
- Do not claim that AI extraction occurred when the configured API is unavailable. Keep credentials in environment variables; never commit secrets.
- Handle invalid uploads and processing errors explicitly. Do not silently substitute plausible invoice data or report success after a failure.
- Make focused changes, preserve unrelated work, and update directly relevant documentation and tests.
- Use type hints and clear names. Add comments only where the reasoning is not self-evident.
- Prefer free and locally testable tools. Do not assume paid API access or deployment availability.

## Required behavior

- Accept PDF, PNG, and JPG invoice files.
- Extract supplier, invoice identifier and dates, line items, subtotal, tax, and total where available.
- Report missing or uncertain fields, arithmetic inconsistencies, duplicate candidates, and reasons for human review.
- Allow clerks to inspect and correct extracted fields, while keeping technical validation separate from any clerk decision.
- Detect duplicates using vendor and invoice number and exact-file hashes.
- Never represent a technically valid invoice as approved for payment.

## Validation expectations

- Add or update focused tests for behavior changed.
- Run the smallest relevant test or validation command, and report actual results without inventing evidence.
- Use monetary rounding tolerances deliberately and test edge cases.
- Keep synthetic examples clearly identified as synthetic.
