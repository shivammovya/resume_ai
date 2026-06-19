"""OCR and text extraction utilities for resumes."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import BinaryIO

# PaddleOCR can hit oneDNN/MKLDNN/PIR runtime errors on some Windows CPU builds.
# These must be forced before importing paddleocr/paddle.
os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["FLAGS_use_onednn"] = "0"
os.environ["FLAGS_enable_pir_api"] = "0"
os.environ["FLAGS_enable_pir_in_executor"] = "0"

import fitz
from docx import Document
from paddleocr import PaddleOCR
from PIL import Image

from utils import clean_text, get_file_suffix


MIN_PDF_TEXT_LENGTH = 80
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".jpg", ".jpeg", ".png"}
_OCR_ENGINE: PaddleOCR | None = None


class OCRExtractionError(RuntimeError):
    """Raised when text extraction fails."""


def _get_ocr_engine() -> PaddleOCR:
    """Create the PaddleOCR engine lazily because initialization is expensive."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        try:
            _OCR_ENGINE = PaddleOCR(
                lang="en",
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=True,
                enable_mkldnn=False,
            )
        except ValueError:
            _OCR_ENGINE = PaddleOCR(use_angle_cls=True, lang="en", enable_mkldnn=False)
    return _OCR_ENGINE


def _collect_ocr_text(result: object) -> list[str]:
    """Collect recognized text from PaddleOCR v2 or v3 result shapes."""
    lines: list[str] = []

    if isinstance(result, dict):
        rec_texts = result.get("rec_texts")
        if isinstance(rec_texts, list):
            lines.extend(str(text) for text in rec_texts if text)
        return lines

    if isinstance(result, list):
        for item in result:
            if isinstance(item, dict):
                lines.extend(_collect_ocr_text(item))
            elif isinstance(item, list):
                if len(item) >= 2 and isinstance(item[1], (list, tuple)) and item[1]:
                    lines.append(str(item[1][0]))
                else:
                    lines.extend(_collect_ocr_text(item))

    return lines


def _save_upload_to_temp(file: BinaryIO, suffix: str) -> Path:
    """Persist an uploaded file to a temporary path for OCR libraries."""
    file.seek(0)
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file.read())
        return Path(tmp.name)


def _extract_text_from_pdf(path: Path) -> str:
    """Extract embedded text from a PDF using PyMuPDF."""
    text_parts: list[str] = []
    with fitz.open(path) as document:
        for page in document:
            text_parts.append(page.get_text("text"))
    return clean_text("\n".join(text_parts))


def _extract_text_from_docx(path: Path) -> str:
    """Extract paragraph and table text from a DOCX file."""
    document = Document(path)
    text_parts: list[str] = []

    for paragraph in document.paragraphs:
        if paragraph.text:
            text_parts.append(paragraph.text)

    for table in document.tables:
        for row in table.rows:
            row_text = " ".join(cell.text for cell in row.cells if cell.text)
            if row_text:
                text_parts.append(row_text)

    return clean_text("\n".join(text_parts))


def _ocr_image_path(path: Path) -> str:
    """Run PaddleOCR on an image file and return concatenated text."""
    ocr = _get_ocr_engine()
    try:
        result = ocr.ocr(str(path), cls=True)
    except TypeError:
        result = ocr.ocr(str(path))
    lines = _collect_ocr_text(result)
    return clean_text("\n".join(lines))


def _ocr_pdf_pages(path: Path) -> str:
    """Render PDF pages to images and OCR each page with PaddleOCR."""
    text_parts: list[str] = []
    with fitz.open(path) as document:
        for page_index, page in enumerate(document):
            pixmap = page.get_pixmap(dpi=220)
            with tempfile.NamedTemporaryFile(delete=False, suffix=f"_page_{page_index}.png") as tmp:
                image_path = Path(tmp.name)
                pixmap.save(str(image_path))
            try:
                text_parts.append(_ocr_image_path(image_path))
            finally:
                image_path.unlink(missing_ok=True)
    return clean_text("\n".join(text_parts))


def _validate_image(path: Path) -> None:
    """Check that an uploaded image can be opened before OCR starts."""
    try:
        with Image.open(path) as image:
            image.verify()
    except Exception as exc:
        raise OCRExtractionError("The uploaded image file is invalid or corrupted.") from exc


def extract_text(file: BinaryIO) -> str:
    """Extract clean resume text from a PDF, DOCX, or image upload.

    PDFs are first processed with PyMuPDF for embedded text. If very little text
    is found, the file is treated as scanned and rendered page-by-page for OCR.
    DOCX files are read directly, and images are processed with PaddleOCR.
    """
    suffix = get_file_suffix(getattr(file, "name", ""))
    if suffix not in SUPPORTED_EXTENSIONS:
        raise OCRExtractionError(
            f"Unsupported file type '{suffix}'. Upload PDF, DOCX, JPG, JPEG, or PNG."
        )

    temp_path = _save_upload_to_temp(file, suffix)
    try:
        if suffix == ".pdf":
            pdf_text = _extract_text_from_pdf(temp_path)
            if len(pdf_text) >= MIN_PDF_TEXT_LENGTH:
                return pdf_text
            return _ocr_pdf_pages(temp_path)

        if suffix == ".docx":
            docx_text = _extract_text_from_docx(temp_path)
            if not docx_text.strip():
                raise OCRExtractionError("No readable text was found in the DOCX resume.")
            return docx_text

        _validate_image(temp_path)
        return _ocr_image_path(temp_path)
    except OCRExtractionError:
        raise
    except Exception as exc:
        raise OCRExtractionError(str(exc)) from exc
    finally:
        temp_path.unlink(missing_ok=True)
