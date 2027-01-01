from __future__ import annotations

from collections.abc import Callable
import os
import shutil
from io import BytesIO
from unittest.mock import Mock

import pymupdf
import pytest
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from smartdocs_invoice import (
    DocumentProcessingError,
    OCRUnavailableError,
    extract_image_text,
    extract_pdf_text,
)


def _png_bytes() -> bytes:
    image = Image.new("RGB", (20, 20), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    image.close()
    return buffer.getvalue()


def _text_png_bytes() -> bytes:
    image = Image.new("RGB", (900, 160), color="white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (20, 30),
        "INVOICE 12345",
        fill="black",
        font=ImageFont.load_default(size=48),
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    image.close()
    return buffer.getvalue()


def _configure_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    executable = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not executable:
        common_windows_path = "C:\\Program Files\\Tesseract-OCR\\tesseract.exe"
        if os.path.isfile(common_windows_path):
            executable = common_windows_path
    if not executable:
        pytest.skip("Tesseract is not installed; live OCR integration test skipped.")
    monkeypatch.setenv("TESSERACT_CMD", executable)


def _pdf_bytes(text: str | None = None, image_data: bytes | None = None) -> bytes:
    with pymupdf.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        if image_data:
            page.insert_image(pymupdf.Rect(0, 0, 100, 100), stream=image_data)
        return document.tobytes()


def test_extract_pdf_text_reads_embedded_text_without_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ocr = Mock(side_effect=AssertionError("OCR should not run for embedded text."))

    monkeypatch.setattr("smartdocs_invoice.document_processing._run_ocr", ocr)

    assert extract_pdf_text(_pdf_bytes(text="Invoice 123")) == "Invoice 123"
    ocr.assert_not_called()


def test_extract_pdf_text_uses_ocr_for_scanned_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def return_scanned_text(image: Image.Image, language: str) -> str:
        assert image.mode == "RGB"
        assert language == "eng"
        return "Scanned invoice text"

    monkeypatch.setattr(
        "smartdocs_invoice.document_processing._run_ocr",
        return_scanned_text,
    )

    pdf_data = _pdf_bytes(image_data=_png_bytes())

    assert extract_pdf_text(pdf_data) == "Scanned invoice text"


def test_extract_image_text_calls_ocr_for_png(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def return_image_text(image: Image.Image, lang: str) -> str:
        assert image.mode == "RGB"
        assert lang == "eng"
        return "  Image invoice text\n"

    monkeypatch.setattr(pytesseract, "image_to_string", return_image_text)

    assert extract_image_text(_png_bytes()) == "Image invoice text"


def test_extract_image_text_recognizes_png_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_tesseract(monkeypatch)

    extracted_text = extract_image_text(_text_png_bytes())

    assert "INVOICE" in extracted_text.upper()
    assert "12345" in extracted_text


def test_extract_pdf_text_recognizes_scanned_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_tesseract(monkeypatch)
    scanned_pdf = _pdf_bytes(image_data=_text_png_bytes())

    extracted_text = extract_pdf_text(scanned_pdf)

    assert "INVOICE" in extracted_text.upper()
    assert "12345" in extracted_text


def test_extract_image_text_reports_missing_tesseract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        pytesseract.pytesseract,
        "tesseract_cmd",
        "missing-tesseract-executable",
    )

    with pytest.raises(OCRUnavailableError, match="Install the Tesseract executable"):
        extract_image_text(_png_bytes())


@pytest.mark.parametrize(
    ("extractor", "data"),
    [
        (extract_pdf_text, b"not a PDF"),
        (extract_image_text, b"not an image"),
        (extract_pdf_text, b""),
        (extract_image_text, b""),
    ],
)
def test_extractors_reject_empty_or_invalid_documents(
    extractor: Callable[[bytes], str],
    data: bytes,
) -> None:
    with pytest.raises(DocumentProcessingError):
        extractor(data)


def test_extract_pdf_text_rejects_non_positive_dpi() -> None:
    with pytest.raises(ValueError, match="DPI must be greater than zero"):
        extract_pdf_text(_pdf_bytes(text="Invoice 123"), dpi=0)
