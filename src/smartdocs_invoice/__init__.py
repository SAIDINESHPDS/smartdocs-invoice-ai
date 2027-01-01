"""Invoice document processing and extraction utilities."""

from smartdocs_invoice.document_processing import (
    DocumentProcessingError,
    OCRUnavailableError,
    extract_image_text,
    extract_pdf_text,
)
from smartdocs_invoice.gemini_extraction import (
    GEMINI_EXTERNAL_PROCESSING_NOTICE,
    GeminiConfigurationError,
    GeminiExtractionError,
    GeminiProviderError,
    GeminiResponseError,
    extract_invoice_data,
)
from smartdocs_invoice.schemas import (
    DuplicateMatch,
    ExtractionUncertainty,
    InvoiceData,
    InvoiceLineItem,
    InvoiceRevision,
    InvoiceStorageResult,
    InvoiceValidationReport,
    ReviewRecord,
    StoredInvoice,
    ValidationIssue,
)
from smartdocs_invoice.storage import SQLiteInvoiceRepository
from smartdocs_invoice.validation import AMOUNT_TOLERANCE, validate_invoice

__all__ = [
    "AMOUNT_TOLERANCE",
    "DocumentProcessingError",
    "DuplicateMatch",
    "ExtractionUncertainty",
    "GEMINI_EXTERNAL_PROCESSING_NOTICE",
    "GeminiConfigurationError",
    "GeminiExtractionError",
    "GeminiProviderError",
    "GeminiResponseError",
    "InvoiceData",
    "InvoiceLineItem",
    "InvoiceRevision",
    "InvoiceStorageResult",
    "InvoiceValidationReport",
    "OCRUnavailableError",
    "ReviewRecord",
    "SQLiteInvoiceRepository",
    "StoredInvoice",
    "ValidationIssue",
    "extract_image_text",
    "extract_invoice_data",
    "extract_pdf_text",
    "validate_invoice",
]
