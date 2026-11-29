"""zip_stream: a ZIP built while it is sent. Consecutive parts of one name are one file; bytes leave before the input
ends; a failed input leaves an archive no tool opens."""
import io
import os
import zipfile

import pytest

from src.utils.zip_stream import zip_stream


async def test_parts_of_one_name_make_one_file_and_an_empty_name_an_empty_file():
    async def parts():
        yield "a/x.jsonl", b"1\n"
        yield "a/x.jsonl", b"2\n"
        yield "empty.jsonl", b""
        yield "b.json", b"{}"

    archive = zipfile.ZipFile(io.BytesIO(b"".join([c async for c in zip_stream(parts())])))

    assert archive.namelist() == ["a/x.jsonl", "empty.jsonl", "b.json"]
    assert (archive.read("a/x.jsonl"), archive.read("empty.jsonl"), archive.read("b.json")) == (b"1\n2\n", b"", b"{}")
    assert archive.testzip() is None


async def test_bytes_leave_before_the_input_is_exhausted():
    consumed = []

    async def parts():
        for n in range(50):
            consumed.append(n)
            yield "big.bin", os.urandom(64 * 1024)      # incompressible: the deflate stream must flush as it goes

    out = zip_stream(parts())
    first = await out.__anext__()

    assert first and len(consumed) < 50
    await out.aclose()


async def test_a_failed_input_leaves_no_central_directory():
    async def parts():
        yield "a.json", b"{}"
        raise RuntimeError("store down")

    received = bytearray()
    with pytest.raises(RuntimeError):
        async for piece in zip_stream(parts()):
            received += piece

    with pytest.raises(zipfile.BadZipFile):
        zipfile.ZipFile(io.BytesIO(bytes(received)))
