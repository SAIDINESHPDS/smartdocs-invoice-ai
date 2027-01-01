"""Text extraction from digital and scanned invoice documents."""

from __future__ import annotations

import os
from io import BytesIO

import pymupdf
import pytesseract
from PIL import Image


class DocumentProcessingError(Exception):
    """Raised when a document cannot be read or processed."""


class OCRUnavailableError(DocumentProcessingError):
    """Raised when OCR is requested but the Tesseract executable is unavailable."""


def extract_image_text(image_data: bytes, *, language: str = "eng") -> str:
    """Extract text from a PNG or JPEG image using Tesseract OCR."""
    if not image_data:
        raise DocumentProcessingError("The uploaded image is empty.")
    if not language.strip():
        raise ValueError("The OCR language must not be empty.")

    try:
        with Image.open(BytesIO(image_data)) as image:
            if image.format not in {"PNG", "JPEG"}:
                raise DocumentProcessingError("Only PNG and JPEG images are supported.")
            rgb_image = image.convert("RGB")
    except OSError as error:
        raise DocumentProcessingError("The uploaded image is unreadable or invalid.") from error

    try:
        return _run_ocr(rgb_image, language)
    finally:
        rgb_image.close()


def extract_pdf_text(
    pdf_data: bytes,
    *,
    language: str = "eng",
    dpi: int = 200,
) -> str:
    """Extract embedded PDF text and OCR pages that contain no embedded text."""
    if not pdf_data:
        raise DocumentProcessingError("The uploaded PDF is empty.")
    if not language.strip():
        raise ValueError("The OCR language must not be empty.")
    if dpi <= 0:
        raise ValueError("The PDF rendering DPI must be greater than zero.")

    try:
        document = pymupdf.open(stream=pdf_data, filetype="pdf")
    except pymupdf.FileDataError as error:
        raise DocumentProcessingError("The uploaded PDF is unreadable or invalid.") from error

    with document:
        if document.needs_pass:
            raise DocumentProcessingError("Password-protected PDFs are not supported.")

        page_texts: list[str] = []
        for page in document:
            page_content = page.get_text("text")
            text = page_content.strip() if isinstance(page_content, str) else ""
            if not text:
                pixmap = page.get_pixmap(
                    dpi=dpi,
                    colorspace=pymupdf.csRGB,
                    alpha=False,
                )
                rendered_image = Image.frombytes(
                    "RGB",
                    (pixmap.width, pixmap.height),
                    pixmap.samples,
                )
                try:
                    text = _run_ocr(rendered_image, language)
                finally:
                    rendered_image.close()
            page_texts.append(text)

    return "\n".join(page_texts).strip()


def _run_ocr(image: Image.Image, language: str) -> str:
    """Run Tesseract and translate engine failures into actionable errors."""
    configured_command = os.environ.get("TESSERACT_CMD")
    if configured_command:
        pytesseract.pytesseract.tesseract_cmd = configured_command

    try:
        return pytesseract.image_to_string(image, lang=language).strip()
    except pytesseract.TesseractNotFoundError as error:
        raise OCRUnavailableError(
            "Tesseract OCR is unavailable. Install the Tesseract executable "
            "and make it available on PATH or set TESSERACT_CMD."
        ) from error
    except pytesseract.TesseractError as error:
        raise DocumentProcessingError("Tesseract could not process the document.") from error
