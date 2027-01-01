# Verification Log

**Run date:** 2027-01-01
**Environment:** Windows, Python 3.11 project virtual environment
**Data classification:** Synthetic only; no customer invoices were used.

## Synthetic invoice scenarios

These five tests pass structured synthetic invoice values through Pydantic,
independent validation, or SQLite duplicate detection. They verify application
logic, not a complete upload-to-live-AI path. The exact test command was:

```powershell
python -m pytest tests/test_synthetic_invoice_scenarios.py -q
```

**Actual command result:** `5 passed`.

| Test case | Synthetic invoice characteristics | Expected result | Actual result | Errors / flags | How verified |
|---|---|---|---|---|---|
| SI-01 | Complete Northwind Supplies invoice; one line (`2 × GBP 125.00`), subtotal 250.00, tax 50.00, total 300.00. | Technical checks pass with no issues. | Passed; no issues returned. | None. | `test_synthetic_si_01_clean_invoice_passes_technical_checks` asserts a passing report and empty issue list. |
| SI-02 | Replacement pump; grouped thousands and currency notation (`GBP 1,234.50`, `£1,234.50`), zero tax. | Supported number formats parse and reconcile. | Passed; no issues returned. | None. | `test_synthetic_si_02_grouped_currency_values_pass` validates the structured values independently. |
| SI-03 | Emergency callout; quantity 2 at 125.00, but the supplied line amount is 260.00; subtotal and tax reconcile to total. | Require human attention for line extension mismatch. | Failed technical validation as expected. | `line_item_amount_mismatch`. | `test_synthetic_si_03_line_extension_mismatch_is_flagged` asserts that this is the only issue code. |
| SI-04 | Otherwise balanced invoice with vendor and invoice number absent; invoice number marked blurred. | Require human attention for missing and uncertain values. | Failed technical validation as expected. | `missing_required_field` for vendor and invoice number; `extraction_uncertain` for invoice number. | `test_synthetic_si_04_missing_and_uncertain_fields_are_flagged` asserts the exact code/field pairs. |
| SI-05 | Same synthetic byte payload and same vendor/invoice number submitted twice under different filenames. | Store the second upload but flag it as a potential duplicate of the first; do not authorize payment. | Second upload stored and flagged for human attention. | `identical_file` and `vendor_invoice_number` duplicate signals. | `test_synthetic_si_05_exact_duplicate_is_flagged_for_review` checks the candidate ID, both match reasons, and attention flag. |

## Additional verification

| Check | Actual result | Scope and limitation |
|---|---|---|
| Full suite: `python -m pytest -q` | **54 passed**. | Includes the five scenarios above, SQLite, validation, Gemini contract mocks, Gemini key-source tests, document processing, and Streamlit startup tests. |
| OCR tests: `python -m pytest tests/test_document_processing.py -q` | **11 passed**. | Includes Tesseract OCR on generated synthetic PNG and scanned-PDF text, plus invalid-input and missing-engine behavior. These are document-processing tests, not full invoice extraction cases. |
| Gemini key configuration | 2 passed as part of the full suite. | Verifies environment-key precedence and Streamlit Cloud `st.secrets` fallback; these tests make no network request. |
| Gemini integration tests | Passed as part of the full suite using a mocked provider. | These tests verify the provider contract without making a network request. Provider quotas and general reliability remain unverified. |
| One live Gemini extraction | The hosted app processed OCR text from the synthetic scanned `DEMO-INV-2048` invoice after explicit consent. Gemini returned the vendor, invoice number, dates, currency, line item, subtotal, tax, total, and a total-field uncertainty. | Used the configured default model. Local validation flagged the GBP 1.00 subtotal-plus-tax mismatch. The extraction was not saved to the review queue; no real invoice was used. This is one example only, not a reliability evaluation. |
| Streamlit startup | AppTest starts without Gemini credentials and initializes a temporary SQLite database. | No live Gemini call is made; interactive end-to-end clerk workflow is not fully covered by this smoke test. |
| Live browser clerk-review demo | A synthetic invoice began with a 1.00 subtotal-plus-tax mismatch; the clerk corrected the total and saved revision 2. | The UI displayed the mismatch, confirmed the clerk correction, and stated that no payment was authorized. The 15.4-second local recording is a preview only, not the required 3–5-minute final demonstration; no hosted final demonstration link is available yet. |
| `python -m pip check` | No broken requirements found. | Checks installed dependency consistency only. |
| Pylance workspace diagnostics | No diagnostics reported. | Static diagnostics are not a substitute for runtime tests. |

## Limits of this evidence

- The five named invoice scenarios use structured synthetic records; they do
  not claim that Gemini extracted those fields from scanned source documents.
- One synthetic scanned image was uploaded, OCR'd, and sent to Gemini after
  explicit consent. This single run is not broad end-to-end coverage.
- No real council invoice or stakeholder answer was available. The public,
  unauthenticated Streamlit deployment is a synthetic-demo environment:
  https://smartdocs-invoice-ai-m6f5godzz5rzfpdsudardm.streamlit.app/
- The 15.4-second local browser-demo preview is not the required 3–5-minute
  final recording; no hosted final video link is available yet.
- A technically valid invoice is still subject to the council's human review
  and payment authorization process.
