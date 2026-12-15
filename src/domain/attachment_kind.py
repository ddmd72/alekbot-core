"""What an attachment sent into the owner inbox IS, told by its content alone (`kind_of`), never by its name or a
declared type: a name and a type are the sender's words, the bytes are the thing. A PNG named `statement.txt` is a PNG;
a Word document named `book.xls` is nothing this module knows.

The kinds are the ones a box of the intake may accept (`InboxIntakeSpec.accepted`); anything else is None, which a box
refuses. Each kind is recognised by its signature:

- PDF: `%PDF-` at the start. PNG: the 8-byte PNG signature. JPEG: `FF D8 FF`.
- HEIC: an ISO-BMFF `ftyp` box at offset 4 whose major brand is a HEIF image brand (`heic`, `heix`, `hevc`, `heim`,
  `heis`, `mif1`, `msf1`).
- XLSX: a ZIP (`PK\\x03\\x04`) whose entries include `[Content_Types].xml` and `xl/workbook.xml`. Only the central
  directory is read (`zipfile` over the bytes in memory, nothing decompressed), and only up to `ZIP_MAX_BYTES`; any other
  ZIP (a Word document, an archive) is None.
- XLS: an OLE2 compound file (`D0 CF 11 E0 A1 B1 1A E1`) with a directory entry named `Workbook` (BIFF8) or `Book`
  (BIFF5). Directory entries sit on 128-byte boundaries, each with its UTF-16LE name and the name's length in bytes at
  offset 64, so a name is matched there and nowhere else (a Word document whose text says "Book" stays None).
- TEXT: none of the signatures above, no NUL byte and no C0 control byte other than tab, LF, FF and CR. Such bytes
  decode as UTF-8, or else as Windows-1252, or else as Latin-1 (which takes any byte), so a reader always has a text.
  CSV and Markdown are TEXT; a UTF-16 text (NUL bytes) is not.

Pure, stdlib only.

Public interface:
    AttachmentKind, KIND_EXTENSIONS, KIND_MIME_TYPES, KIND_NAMES, ZIP_MAX_BYTES
    kind_of(data) -> Optional[AttachmentKind]
"""
import io
import struct
import zipfile
from enum import Enum
from typing import Mapping, Optional


class AttachmentKind(str, Enum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    HEIC = "heic"
    XLSX = "xlsx"
    XLS = "xls"
    TEXT = "text"


# The stored object's extension, its content type and the kind's name in a tool description.
KIND_EXTENSIONS: Mapping[AttachmentKind, str] = {
    AttachmentKind.PDF: "pdf", AttachmentKind.PNG: "png", AttachmentKind.JPEG: "jpg", AttachmentKind.HEIC: "heic",
    AttachmentKind.XLSX: "xlsx", AttachmentKind.XLS: "xls", AttachmentKind.TEXT: "txt",
}
KIND_MIME_TYPES: Mapping[AttachmentKind, str] = {
    AttachmentKind.PDF: "application/pdf", AttachmentKind.PNG: "image/png", AttachmentKind.JPEG: "image/jpeg",
    AttachmentKind.HEIC: "image/heic",
    AttachmentKind.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    AttachmentKind.XLS: "application/vnd.ms-excel", AttachmentKind.TEXT: "text/plain",
}
KIND_NAMES: Mapping[AttachmentKind, str] = {
    AttachmentKind.PDF: "PDF", AttachmentKind.PNG: "PNG image", AttachmentKind.JPEG: "JPEG image",
    AttachmentKind.HEIC: "HEIC image", AttachmentKind.XLSX: "Excel workbook (.xlsx)",
    AttachmentKind.XLS: "Excel 97-2003 workbook (.xls)",
    AttachmentKind.TEXT: "plain text (any text file: Markdown and CSV included)",
}

ZIP_MAX_BYTES = 16 * 1024 * 1024    # a bigger ZIP is not listed: no workbook the intake takes is that large

_PDF = b"%PDF-"
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_ZIP = b"PK\x03\x04"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_HEIF_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"})
_XLSX_ENTRIES = frozenset({"[Content_Types].xml", "xl/workbook.xml"})
_WORKBOOK_STREAMS = ("Workbook", "Book")
_OLE_ENTRY = 128                    # one directory entry; its name's byte length is the u16 at offset 64
# C0 controls a text file may hold: tab, LF, FF, CR
_TEXT_CONTROLS = frozenset(range(32)) - {0x09, 0x0A, 0x0C, 0x0D}


def kind_of(data: bytes) -> Optional[AttachmentKind]:
    """The kind of `data` by its content, or None when it is none of the kinds (or empty)."""
    if not data:
        return None
    if data.startswith(_PDF):
        return AttachmentKind.PDF
    if data.startswith(_PNG):
        return AttachmentKind.PNG
    if data.startswith(_JPEG):
        return AttachmentKind.JPEG
    if data[4:8] == b"ftyp":
        return AttachmentKind.HEIC if data[8:12] in _HEIF_BRANDS else None
    if data.startswith(_ZIP):
        return AttachmentKind.XLSX if _is_workbook_zip(data) else None
    if data.startswith(_OLE):
        return AttachmentKind.XLS if _is_workbook_ole(data) else None
    return AttachmentKind.TEXT if _is_text(data) else None


def _is_workbook_zip(data: bytes) -> bool:
    if len(data) > ZIP_MAX_BYTES:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError, EOFError, struct.error, KeyError):
        return False
    return _XLSX_ENTRIES <= names


def _is_workbook_ole(data: bytes) -> bool:
    for stream in _WORKBOOK_STREAMS:
        encoded = stream.encode("utf-16-le") + b"\x00\x00"
        start = data.find(encoded)
        while start != -1:
            length_at = start + 64
            if start % _OLE_ENTRY == 0 and length_at + 2 <= len(data) \
                    and struct.unpack_from("<H", data, length_at)[0] == len(encoded):
                return True
            start = data.find(encoded, start + 1)
    return False


def _is_text(data: bytes) -> bool:
    """No forbidden control byte (NUL is one). The decoding rule (UTF-8, else Windows-1252, else Latin-1) adds nothing
    to this: Latin-1 decodes every byte, so a reader picks the encoding and the kind needs no decode."""
    return not data.translate(None, _NOT_CONTROLS)


_NOT_CONTROLS = bytes(b for b in range(256) if b not in _TEXT_CONTROLS)     # deleted, what is left is forbidden
