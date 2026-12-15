"""`kind_of` tells an attachment's kind by its content alone: each kind by its signature, and a disguised file (a PNG
sent as text, a Word document inside an OLE2 or a ZIP container, text with a NUL) as what it is, or as nothing.

Every file here is synthetic: a signature and a few bytes, never a real document. The text is the invented hardware
shop's invoice `FA-0137` (Ferretería El Tornillo Feliz, 249,00 EUR, 15/09/2026).
"""
import io
import struct
import zipfile

import pytest

from src.domain.attachment_kind import AttachmentKind, kind_of

INVOICE_TEXT = "Ferretería El Tornillo Feliz, factura FA-0137, 15/09/2026, 249,00 EUR"


def _zip(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "<x/>")
    return buffer.getvalue()


def _ole(*entries: str, extra: bytes = b"") -> bytes:
    """An OLE2 header sector, then directory entries on 128-byte boundaries (name in UTF-16LE, its byte length with the
    terminator at offset 64), then `extra`."""
    data = bytearray(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504))
    for name in entries:
        encoded = name.encode("utf-16-le") + b"\x00\x00"
        entry = bytearray(128)
        entry[:len(encoded)] = encoded
        struct.pack_into("<H", entry, 64, len(encoded))
        data += entry
    return bytes(data + extra)


XLSX = _zip("[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/worksheets/sheet1.xml")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + bytes(17)


@pytest.mark.parametrize("data,kind", [
    (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj", AttachmentKind.PDF),
    (PNG, AttachmentKind.PNG),
    (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00", AttachmentKind.JPEG),
    (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic", AttachmentKind.HEIC),
    (b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00mif1heic", AttachmentKind.HEIC),
    (XLSX, AttachmentKind.XLSX),
    (_ole("Root Entry", "Workbook"), AttachmentKind.XLS),
    (_ole("Root Entry", "Book"), AttachmentKind.XLS),
    (INVOICE_TEXT.encode("utf-8"), AttachmentKind.TEXT),
    (INVOICE_TEXT.encode("cp1252"), AttachmentKind.TEXT),
    (b"date;shop;amount\r\n2026-09-15;Ferreteria El Tornillo Feliz;249,00\r\n", AttachmentKind.TEXT),     # CSV
    (b"# FA-0137\n\n| item | EUR |\n|---|---|\n| lock cylinder\t| 249,00 |\n\x0c", AttachmentKind.TEXT),  # Markdown
])
def test_each_kind_is_told_by_its_signature(data, kind):
    assert kind_of(data) is kind


@pytest.mark.parametrize("data", [
    b"",
    _zip("[Content_Types].xml", "word/document.xml"),               # a .docx: a ZIP that is not a workbook
    _zip("notes.txt"),                                                # a plain archive
    b"PK\x03\x04 not really a zip",
    _ole("Root Entry", "WordDocument", "1Table"),                     # a Word .doc
    _ole("Root Entry", "WordDocument", extra=b"x" + "Book".encode("utf-16-le") + b"\x00\x00"),  # its text says Book
    b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp41",            # an MP4, not an image
    INVOICE_TEXT.encode("utf-16-le"),                                 # NUL bytes: not a text this box reads
    b"FA-0137\x00249,00 EUR",                                         # text with a NUL
    b"FA-0137\x1b[31m249,00 EUR",                                     # an escape control
    b"GIF89a\x01\x00\x01\x00\x00\x00\x00",                            # a kind no box takes
])
def test_anything_else_is_none(data):
    assert kind_of(data) is None


def test_the_name_never_decides_a_png_sent_as_text_is_a_png():
    # `kind_of` takes no name at all; the bytes of a "statement.txt" that is a PNG are a PNG
    assert kind_of(PNG) is AttachmentKind.PNG



def test_a_workbook_is_told_by_the_entry_names_a_zip_stores_uncompressed_even_when_its_content_is_compressed():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>" * 50)
        archive.writestr("xl/workbook.xml", "<workbook/>" * 50)
    assert kind_of(buffer.getvalue()) is AttachmentKind.XLSX
    assert kind_of(b"PK\x03\x04" + b"[Content_Types].xml" + bytes(8)) is None       # one name is not enough
