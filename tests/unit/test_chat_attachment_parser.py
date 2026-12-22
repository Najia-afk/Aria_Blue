"""Local parser contracts; none of these tests call a model or network."""
import io
from types import SimpleNamespace

import pytest

pdfium = pytest.importorskip("pypdfium2")
Image = pytest.importorskip("PIL.Image")
from chat_attachment_parser import AttachmentError, parse_attachment  # noqa: E402

LIMITS = {
    "max_file_bytes": 100000,
    "max_image_pixels": 10000,
    "max_pdf_pages": 2,
    "max_text_chars": 100,
    "ocr_page_timeout_seconds": 2,
}


def image_bytes(fmt):
    output = io.BytesIO()
    Image.new("RGB", (30, 20), "white").save(output, format=fmt)
    return output.getvalue()


def blank_pdf(pages=1):
    doc = pdfium.PdfDocument.new()
    try:
        for _ in range(pages):
            doc.new_page(30, 30).close()
        out = io.BytesIO()
        doc.save(out)
        return out.getvalue()
    finally:
        doc.close()


def text_pdf(with_image=False):
    stream = b"BT /F1 14 Tf 10 40 Td (Hello local PDF) Tj ET"
    if with_image:
        stream += b" q 10 0 0 10 20 20 cm /Im0 Do Q"
    image_resource = b" /XObject << /Im0 6 0 R >>" if with_image else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >>" + image_resource + b" >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    if with_image:
        objects.append(
            b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 /Length 3 >>\nstream\n\xff\xff\xff\nendstream"
        )
    data = b"%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % index + obj + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return data


@pytest.mark.parametrize(("mime", "fmt"), [
    ("image/png", "PNG"), ("image/jpeg", "JPEG"), ("image/webp", "WEBP"),
])
def test_image_is_decoded_and_signature_must_match(mime, fmt):
    parsed = parse_attachment(image_bytes(fmt), mime, LIMITS)
    assert (parsed.width, parsed.height, parsed.mime) == (30, 20, mime)
    with pytest.raises(AttachmentError):
        parse_attachment(b"\x89PNG\r\n\x1a\nnot-an-image", mime, LIMITS)
    with pytest.raises(AttachmentError):
        parse_attachment(image_bytes(fmt), "application/pdf", LIMITS)
    with pytest.raises(AttachmentError):
        parse_attachment(image_bytes(fmt), mime, {**LIMITS, "max_image_pixels": 599})


def test_text_and_json_reject_binary_and_bound_extraction():
    assert parse_attachment(b"hello", "text/plain", LIMITS).text == "hello"
    result = parse_attachment(b"x" * 101, "text/markdown", LIMITS)
    assert result.outcome == "partial" and len(result.text) == 100
    for data, mime in [(b"\x00abc", "text/plain"), (b"\xff", "text/plain"),
                       (b"not json", "application/json"), (b"abc", "image/gif"),
                       (text_pdf(), "text/plain")]:
        with pytest.raises(AttachmentError):
            parse_attachment(data, mime, LIMITS)
    with pytest.raises(AttachmentError):
        parse_attachment(b"a" * 101, "text/plain", {**LIMITS, "max_file_bytes": 100})


def test_text_pdf_extracts_without_ocr_and_reports_truncation(monkeypatch):
    monkeypatch.setattr("chat_attachment_parser._ocr", lambda *_args: pytest.fail("OCR not needed"))
    parsed = parse_attachment(text_pdf(), "application/pdf", LIMITS)
    assert parsed.pages == 1 and parsed.outcome == "complete" and "Hello local PDF" in parsed.text
    parsed = parse_attachment(text_pdf(), "application/pdf", {**LIMITS, "max_text_chars": 12})
    assert parsed.outcome == "partial" and len(parsed.text) == 12


def test_pdf_with_text_and_image_also_uses_ocr_and_reports_failures(monkeypatch):
    monkeypatch.setattr("chat_attachment_parser._ocr", lambda *_args: "text from image")
    parsed = parse_attachment(text_pdf(with_image=True), "application/pdf", LIMITS)
    assert parsed.outcome == "complete" and "Hello local PDF" in parsed.text and "text from image" in parsed.text

    def failed(*args):
        raise AttachmentError("Local OCR is unavailable or failed.")

    monkeypatch.setattr("chat_attachment_parser._ocr", failed)
    parsed = parse_attachment(text_pdf(with_image=True), "application/pdf", LIMITS)
    assert parsed.outcome == "partial" and "Hello local PDF" in parsed.text and "OCR" in parsed.details[0]


def test_scanned_pdf_uses_local_ocr_and_reports_unavailable(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout=b"Read locally")

    monkeypatch.setattr("chat_attachment_parser.subprocess.run", fake_run)
    parsed = parse_attachment(blank_pdf(), "application/pdf", LIMITS)
    assert parsed.pages == 1 and parsed.outcome == "complete" and "Read locally" in parsed.text
    assert calls[0][0] == ["tesseract", "stdin", "stdout", "-l", "eng"]
    assert calls[0][1]["input"].startswith(b"\x89PNG") and calls[0][1]["timeout"] == 2
    monkeypatch.setattr("chat_attachment_parser.subprocess.run", lambda *_a, **_k: (_ for _ in ()).throw(FileNotFoundError()))
    parsed = parse_attachment(blank_pdf(), "application/pdf", LIMITS)
    assert parsed.outcome == "unavailable" and "OCR" in parsed.details[0]


def test_pdf_page_limit_and_corrupt_file_are_refused():
    with pytest.raises(AttachmentError):
        parse_attachment(blank_pdf(3), "application/pdf", LIMITS)
    with pytest.raises(AttachmentError):
        parse_attachment(b"%PDF-1.7\nbroken", "application/pdf", LIMITS)
