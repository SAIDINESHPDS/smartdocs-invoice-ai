# 3–5 Minute Demonstration Script

**Target length:** about 4 minutes 30 seconds  
**Data:** synthetic invoice only  
**AI disclosure:** Gemini is deliberately unconfigured; do not claim a live AI
extraction.

## Prepare a clean demo run

Run these commands from the repository folder in PowerShell. Use a new database
filename for each take; the seed script refuses to overwrite an existing
database.

```powershell
python demo\generate_demo_fixtures.py
$env:SMARTDOCS_DB_PATH = Join-Path $env:TEMP 'smartdocs-demo-take-01.sqlite3'
python demo\seed_demo_database.py $env:SMARTDOCS_DB_PATH
$env:GEMINI_API_KEY = ''
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
streamlit run streamlit_app.py
```

Open the local Streamlit address. Start with the **Upload & process** tab and
leave the app key unset. The database is seeded with one structured synthetic
review record backed by the same scanned PNG used below; it intentionally has
a total of GBP 301.00 while subtotal plus tax equals GBP 300.00. The uploaded
duplicate is saved through the app UI later in the demonstration.

## On-screen sequence and narration

### 0:00–0:25 — Introduction

**On screen:** Show the application title and the Upload & process / Clerk
review tabs.

**Say:** “This is a local invoice review prototype. I am using synthetic data.
It can surface extraction, arithmetic, and duplicate concerns, but it does not
approve or initiate payment.”

### 0:25–1:00 — Read a digital PDF

**On screen:** Upload `demo\fixtures\synthetic_invoice_total_mismatch.pdf`.
Click **Read document text**, expand **Inspect extracted document text**, and
point out the synthetic invoice number and printed total.

**Say:** “This PDF has embedded text, so the app reads that text directly. The
field preview remains manual because I have not configured Gemini. No AI
request is made.”

**Verify visibly:** The page shows `DEMO-INV-2048`, `Total: GBP 301.00`, and the
warning that Gemini is not configured.

### 1:00–1:35 — Read the scanned PNG

**On screen:** Remove the PDF from the uploader, upload
`demo\fixtures\synthetic_invoice_total_mismatch_scan.png`, click **Read
document text**, then expand **Inspect extracted document text**.

**Say:** “This copy is a generated scan. Tesseract OCR reads the image. OCR text
is evidence for the clerk to inspect, not a payment decision.”

**Verify visibly:** The extracted text contains `DEMO-INV-2048` and
`Total: GBP 301.00`. The Gemini extraction button remains disabled without the
key and explicit consent.

### 1:35–2:10 — Explain the review warning

**On screen:** Open the **Clerk review** tab and select the pre-seeded
`DEMO-INV-2048` record if it is not already selected.

**Say:** “The queue compares subtotal plus tax with total. Here 250 plus 50 is
300, but the stated total is 301, so the invoice requires human attention.”

**Verify visibly:** The warning says that subtotal plus tax differs from total
by `1.00`, with a `0.01` tolerance. Confirm that the line item is
`2 × 125.00 = 250.00`.

### 2:10–2:55 — Record a clerk correction

**On screen:** Change **Invoice total** from `301.00` to `300.00`. Set **Clerk
review outcome** to **Corrected extracted fields**. Add the note
`Corrected total to match subtotal plus tax on the synthetic copy.` Click
**Save clerk review**.

**Say:** “The clerk correction creates a new revision. Passing the technical
checks still does not authorize payment.”

**Verify visibly:** The page confirms `Clerk review saved as revision 2. No
payment was authorized.` It also says the invoice still requires the council's
normal payment authorization process.

### 2:55–3:45 — Save the duplicate upload

**On screen:** Return to **Upload & process**. The previously read PNG should
still be pending. Click **Create manual review item**.

**Say:** “I am saving the identical scanned file again. The new upload remains
available for review; a duplicate match is a warning, not an automatic
rejection.”

**Verify visibly:** A potential duplicate warning identifies invoice #1 and
`identical_file`. No payment is authorized.

### 3:45–4:20 — Close on human control

**On screen:** Return to **Clerk review** and show the duplicate candidate for
the new queue item.

**Say:** “The tool records why it needs attention. A clerk compares the
documents, and the council's normal payment authorization remains separate.”

**Verify visibly:** The duplicate candidate references the earlier synthetic
invoice. The page shows its review status and duplicate reason.

## Recording checklist

- Keep the finished video between 3 and 5 minutes; aim for roughly 4:20.
- Record the app window at 1280×720 or higher with readable text and clear
  narration.
- Use only the generated synthetic fixtures; close personal tabs and hide
  notifications.
- Do not show credentials. Keep Gemini unconfigured for this walkthrough and
  say that no live Gemini extraction is being demonstrated.
- Confirm each on-screen result above appears before narrating it as a result.
- End with the no-payment-authorization message visible.
- Watch the exported file from start to finish. Check duration, audio, legible
  UI, and that no recording errors or private information appear.
- Upload the final video to an approved host, verify the share link in a
  signed-out/private browser window, then replace the placeholder in README.

The existing 15.4-second clip is only a short preview; it is not the final
3–5 minute challenge recording.

## Rehearsal results

The planned flow was exercised in the local browser using the generated
fixtures and a temporary SQLite database:

- The searchable PDF displayed `DEMO-INV-2048` and `Total: GBP 301.00`.
- The scanned PNG OCR displayed the same identifier and total.
- With `GEMINI_API_KEY` unset, the UI displayed that Gemini was not configured
  and disabled the extraction action.
- The pre-seeded record displayed `invoice_total_mismatch` for the GBP 1.00
  discrepancy.
- Saving the correction to GBP 300.00 recorded revision 2 and displayed
  `No payment was authorized` plus the normal authorization-process notice.
- Saving the identical PNG through the upload UI stored invoice #2 and showed
  invoice #1 as a possible duplicate matched by `identical_file`; the review
  panel displayed that candidate.

This rehearsal verified the described application actions. It did not create
or host the final 3–5 minute recording, and it did not make a live Gemini
request.
