# Questions and Assumptions

## Answers actually received

No answers were received from a city council or accounts-department
stakeholder. This take-home project had no customer interview or access to
customer policies. The questions below are unanswered; they are not presented
as decisions made by the council.

## Questions to ask the council

### Invoice rules and review

1. Which invoice fields are mandatory for each supplier and invoice type?
2. Are line-item amounts before tax, and how should discounts, credits,
   withholding, multiple tax rates, and rounding be reconciled?
3. What currencies and decimal precision must be supported?
4. Which date formats and invoice types (including credit notes) are in scope?
5. What should happen when an invoice is missing a field, has a validation
   discrepancy, or is a possible duplicate?
6. Who reviews exceptions, and what notes or evidence must be recorded?
7. Which system is the authoritative source for supplier identity and invoice
   history?

### Data protection and operations

8. May invoice text ever be sent to an external AI provider? Which provider,
   data classes, contractual terms, and consent process are permitted?
9. How long may uploaded files, extracted fields, hashes, and review records be
   retained, and who may access them?
10. Which languages, scan quality levels, file sizes, and weekly volumes must
    the system support?
11. What authentication, audit, backup, hosting, and accessibility controls
    are required?
12. How should the tool integrate with the council's payment workflow while
    keeping authorization under the council's existing controls?

## Assumptions made for this prototype

| Area | Prototype assumption | Consequence / confirmation needed |
|---|---|---|
| Upload formats | PDF, PNG, and JPEG are the required formats. | Other formats are rejected; confirm whether TIFF or other scan formats are needed. |
| OCR | Tesseract uses English by default. PDF pages with no embedded text are rasterized and OCR'd. | Confirm required languages. A page with partial embedded text is not additionally OCR'd, so mixed-content pages may need more work. |
| AI privacy | Gemini is optional and receives document text only after explicit clerk consent and only when `GEMINI_API_KEY` is configured. | Council policy and current provider terms must permit external processing. |
| Extraction | Missing values remain missing; extracted dates and amounts are retained as text for review. | Confirm accepted date conventions and field requirements. |
| Line items | Line-item amounts are assumed to be pre-tax and to reconcile to subtotal. | Confirm treatment of discounts, credits, tax-inclusive lines, and other adjustments. |
| Amount tolerance | Decimal comparisons allow a difference of up to 0.01. | This is a prototype-wide tolerance, not currency-specific. Confirm rounding rules and currencies. |
| Number formats | Dot decimal and optional comma thousands separators are supported; ambiguous formats are not guessed. | Confirm local and supplier-specific formats. |
| Duplicate detection | Exact file SHA-256 and normalized vendor/invoice-number matches identify candidates. | A match is a warning for human comparison, not proof of fraud or a reason to block an upload. Confirm canonical supplier identity and matching policy. |
| Persistence | SQLite stores structured fields, hashes, validation outcomes, duplicate candidates, and review revisions. Uploaded bytes are not persisted. | Confirm retention, access, backup, and whether source documents need controlled archival. |
| Users and payment | The prototype has no authentication, role model, or payment-system integration; no outcome authorizes payment. | Production access control and payment authorization remain with the council's established process. |
| Test data | All invoice scenarios used for this submission are synthetic. | No customer invoice data or customer answers were available. |
| Deployment | Only local execution has been verified. | Hosting and deployment security have not been assessed or completed. |
