"""Bounded local parsing of operator-supplied chat attachments.

This module does not store files or call a model. OCR uses the local Tesseract
executable with pipes, so no derivatives are written outside aria_memories.
"""
from __future__ import annotations

import io
import json
import math
import subprocess
import warnings
from dataclasses import dataclass

import pypdfium2 as pdfium
from PIL import Image, UnidentifiedImageError


class AttachmentError(ValueError):
    """An attachment cannot safely be parsed."""


@dataclass(frozen=True)
class ParsedAttachment:
    mime: str
    text: str = ""
    pages: int | None = None
    outcome: str = "complete"
    details: tuple[str, ...] = ()
    width: int | None = None
    height: int | None = None


_IMAGE_TYPES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
_TEXT_TYPES = {"text/plain", "text/markdown", "text/csv", "application/json"}


def _text(data: bytes, mime: str, max_chars: int) -> ParsedAttachment:
    if data.startswith((b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff",
                        b"GIF87a", b"GIF89a", b"PK\x03\x04", b"RIFF")):
        raise AttachmentError("Binary data is not accepted as text.")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AttachmentError("Text files must be valid UTF-8.") from exc
    if any(ord(c) < 32 and c not in "\t\n\r\f" for c in content):
        raise AttachmentError("Binary data is not accepted as text.")
    if mime == "application/json":
        try:
            json.loads(content)
        except (ValueError, RecursionError) as exc:
            raise AttachmentError("The JSON file is invalid.") from exc
    truncated = len(content) > max_chars
    return ParsedAttachment(mime, content[:max_chars], outcome="partial" if truncated else "complete",
                            details=("Text truncated.",) if truncated else ())


def _image(data: bytes, mime: str, max_pixels: int) -> ParsedAttachment:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format != _IMAGE_TYPES[mime]:
                    raise AttachmentError("Image signature does not match its declared type.")
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > max_pixels:
                    raise AttachmentError("Image exceeds the pixel limit.")
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
    except AttachmentError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise AttachmentError("Image is corrupt or unsupported.") from exc
    return ParsedAttachment(mime, width=width, height=height)


def _ocr(page, max_pixels: int, timeout: int) -> str:
    width, height = page.get_size()
    if width <= 0 or height <= 0 or not math.isfinite(width * height):
        raise AttachmentError("PDF page has invalid dimensions.")
    scale = min(2.0, math.sqrt(max_pixels / (width * height)) * 0.99)
    if scale <= 0:
        raise AttachmentError("PDF page cannot be rendered.")
    bitmap = page.render(scale=scale)
    try:
        image = bitmap.to_pil()
        if image.width * image.height > max_pixels:
            raise AttachmentError("Rendered PDF page exceeds the pixel limit.")
        buf = io.BytesIO()
        image.save(buf, format="PNG")
    finally:
        bitmap.close()
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "eng"],
            input=buf.getvalue(), capture_output=True,
            timeout=timeout, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AttachmentError("Local OCR is unavailable or failed.") from exc
    return result.stdout.decode("utf-8", errors="replace").strip()


def _pdf(data: bytes, limits: dict) -> ParsedAttachment:
    if not data.startswith(b"%PDF-"):
        raise AttachmentError("PDF signature is invalid.")
    try:
        document = pdfium.PdfDocument(data)
    except (pdfium.PdfiumError, ValueError, OSError) as exc:
        raise AttachmentError("PDF is encrypted, corrupt or unreadable.") from exc
    try:
        count = len(document)
        if not count or count > limits["max_pdf_pages"]:
            raise AttachmentError("PDF page count is empty or exceeds the limit.")
        fragments = []
        details = []
        remaining = limits["max_text_chars"]
        for index in range(count):
            try:
                page = document[index]
            except (pdfium.PdfiumError, IndexError, ValueError):
                details.append(f"Page {index + 1}: could not be opened.")
                continue
            try:
                try:
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range(0, min(textpage.count_chars(), remaining + 1)).strip()
                    finally:
                        textpage.close()
                except (pdfium.PdfiumError, ValueError, OSError):
                    details.append(f"Page {index + 1}: text extraction failed; local OCR attempted.")
                    text = ""
                try:
                    has_image = next(iter(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])), None) is not None
                except (pdfium.PdfiumError, ValueError, OSError):
                    details.append(f"Page {index + 1}: images could not be inspected; local OCR attempted.")
                    has_image = True
                if not text or has_image:
                    try:
                        ocr_text = _ocr(page, limits["max_image_pixels"], limits["ocr_page_timeout_seconds"])
                        if ocr_text:
                            text = f"{text}\n[Local OCR]\n{ocr_text}" if text else ocr_text
                        else:
                            details.append(f"Page {index + 1}: no text found by local OCR.")
                    except AttachmentError as exc:
                        details.append(f"Page {index + 1}: {exc}")
                if text:
                    fragment = f"[Page {index + 1}]\n{text}\n"
                    fragments.append(fragment[:remaining])
                    remaining -= min(len(fragment), remaining)
                    if len(fragment) > len(fragments[-1]):
                        details.append("Extracted text truncated.")
                        break
            finally:
                page.close()
        extracted = "".join(fragments)
        outcome = "unavailable" if not extracted else "partial" if details else "complete"
        return ParsedAttachment("application/pdf", extracted, count, outcome, tuple(details))
    except AttachmentError:
        raise
    except (pdfium.PdfiumError, ValueError, OSError) as exc:
        raise AttachmentError("PDF is corrupt or unreadable.") from exc
    finally:
        document.close()


def parse_attachment(data: bytes, mime: str, limits: dict) -> ParsedAttachment:
    """Validate declared type and extract bounded text; no network or disk writes."""
    if not data or len(data) > limits["max_file_bytes"]:
        raise AttachmentError("File is empty or exceeds the per-file size limit.")
    if mime in _TEXT_TYPES:
        return _text(data, mime, limits["max_text_chars"])
    if mime in _IMAGE_TYPES:
        return _image(data, mime, limits["max_image_pixels"])
    if mime == "application/pdf":
        return _pdf(data, limits)
    raise AttachmentError("Unsupported attachment type.")
