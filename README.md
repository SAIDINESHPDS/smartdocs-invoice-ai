# The Invoice That Almost Got Paid — Sai Dinesh

## The problem, in my words

Accounts staff should not have to retype every supplier invoice or trust an
automated extraction without checking it. A missed digit, an arithmetic error,
or a duplicate could lead to a bad payment decision.

This prototype accepts an invoice, extracts or lets a clerk enter its fields,
checks the data independently, and makes uncertain, inconsistent, or duplicate
records visible for human review. A successful technical check is not approval
for payment. The application does not authorize or initiate payments.

## Questions I asked (and the answers), and questions I'd still ask

I did not receive answers from a city council stakeholder. No customer answers
are assumed or invented. The outstanding questions and the assumptions made in
their absence are documented in
[QUESTIONS_AND_ASSUMPTIONS.md](./QUESTIONS_AND_ASSUMPTIONS.md).

## Assumptions I made

- Uploaded files are limited to PDF, PNG, and JPEG; OCR uses English by default.
- Invoice fields and OCR/model output are untrusted until independently checked.
- Invoice line amounts are normally pre-tax and should add up to the subtotal.
- A one-penny difference is an acceptable rounding tolerance; ambiguous
  number formats are not guessed.
- A duplicate is a candidate for human comparison, never an automatic rejection.
- The prototype has one local SQLite store and no user authentication or payment
  system integration.
- Source files are not retained in SQLite, but are held in the active app
  session; extracted fields, hashes, checks, and review history are persisted.

More detail is in [QUESTIONS_AND_ASSUMPTIONS.md](./QUESTIONS_AND_ASSUMPTIONS.md).

## What I built and how to run it

The application is called **AI Invoice Intelligence & Verification System**.
It uses Python 3.11+, Streamlit, PyMuPDF, Tesseract OCR, Gemini through Google's
GenAI SDK (optional), Pydantic, and SQLite.

### Windows setup

From the repository folder in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Install the native Tesseract OCR executable separately. Add it to `PATH`, or
set `TESSERACT_CMD` to its full executable path if it is not found automatically:

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
```

Start the app:

```powershell
streamlit run streamlit_app.py
```

The default SQLite database is `data\invoices.sqlite3`. To use another
database, set `SMARTDOCS_DB_PATH`.

Gemini extraction is optional. For local runs, configure `GEMINI_API_KEY` in
the process environment. On Streamlit Community Cloud, add
`GEMINI_API_KEY = "your-key"` to the app's **Settings → Secrets** TOML; the
secret is read by the app and must not be committed to GitHub. `GEMINI_MODEL`
can override the default model through the process environment. The clerk
must also explicitly consent before invoice text is sent to Google. The app
displays a data-processing notice because provider terms and free-tier
availability can change. Do not send council or supplier data unless the
organization permits that processing. Without credentials, manual review
remains available and the app does not claim that AI extraction occurred.

### Processing and review

1. Upload a PDF, PNG, or JPG/JPEG. Text PDFs are read directly; image uploads
   and scanned PDF pages use Tesseract OCR.
2. Optionally request Gemini extraction after configuring the key and providing
   consent, or keep the default manual values.
3. Inspect the fields and independent validation warnings.
4. Save the invoice to the clerk review queue. Potential duplicates are shown,
   not blocked.
5. Edit fields and line items, then record a clerk outcome and note. This is
   review history only, not payment authorization.

SQLite stores structured invoice data, SHA-256 file hashes, validation results,
duplicate candidates, and revision/review history. It does not store uploaded
file bytes.

## How I checked it works

The current verification run on 2027-01-01 used synthetic invoice data:

- `python -m pytest -q`: **54 passed**.
- Five named synthetic invoice scenarios: **5 passed**.
- Document processing and OCR tests: **11 passed**, including generated PNG
  and scanned-PDF OCR with Tesseract.
- `python -m pip check`: no broken requirements.
- Pylance workspace diagnostics: no reported diagnostics.

The five synthetic invoice cases exercise validation and storage with
structured inputs, not the full upload-to-live-Gemini path. Separately, one
live request processed OCR text from the synthetic scanned invoice
`DEMO-INV-2048` after explicit consent. Gemini returned structured fields and
an uncertainty for the mismatched total; local validation independently
flagged the GBP 1.00 discrepancy. The result was not saved to the review queue.
This single live example does not establish extraction reliability. See
[VERIFICATION_LOG.md](./VERIFICATION_LOG.md) for scope and limits.

## How I used AI tools

I used GitHub Copilot as a coding assistant to help implement and review the
application and its tests. I checked changes with local tests and type
diagnostics rather than treating generated code as verified.

Gemini is a separate, optional runtime extraction provider. Its output is
treated as untrusted input, parsed into the invoice schema, and checked by
local validation. The app requires explicit consent before sending invoice
text to Google. No real customer invoice was provided; the only live request
used synthetic test text.

## What I'd do next with more time

- Ask council staff about retention, access control, invoice rules, and the
  existing payment workflow before using real data.
- Add authentication, role-based access, secure deployment, and an agreed
  retention policy before handling operational invoices.
- Expand live Gemini checks across synthetic document layouts and verify
  current provider privacy and model terms.
- Expand OCR coverage for mixed text-and-image PDF pages and additional
  languages after confirming business needs.
- Add end-to-end tests for upload, clerk correction, and review history, then
  record and host a full-length demonstration.

## Demo: [link to a 3–5 minute video]

**Live application:** [AI Invoice Intelligence & Verification System](https://smartdocs-invoice-ai-m6f5godzz5rzfpdsudardm.streamlit.app/).
This public, unauthenticated demo is for synthetic invoices only; do not
upload real or sensitive documents.

The existing 15.4-second clerk-review recording is a local preview only; it
does not meet the required 3–5-minute final demonstration length. No hosted
final demonstration link is available yet. The step-by-step 4:20 recording plan
and synthetic fixture instructions are in
[DEMO_SCRIPT.md](./DEMO_SCRIPT.md). Replace the placeholder heading above with
the hosted final video URL before submission.
