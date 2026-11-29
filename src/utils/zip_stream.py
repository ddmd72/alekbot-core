"""A ZIP archive built while it is sent: files in, bytes out, nothing held but the piece being written.

`zip_stream(parts)` takes `(file name, bytes)` pairs (consecutive pairs of one name are one file, written in order) and
yields the archive's bytes as they are produced. The stdlib `zipfile` writes to a sink that has no `seek`/`tell`, so each
entry carries a data descriptor and is declared zip64 up front (its size is unknown when its header is written).

If `parts` raises, the exception propagates and the archive is never closed: it has no central directory, so an
unzip tool refuses it instead of showing a valid-looking partial archive.
"""
import time
import zipfile
from typing import AsyncIterator, Optional, Tuple


class _Sink:
    """What `zipfile` writes to: collects bytes until the caller takes them."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def write(self, data: bytes) -> int:
        self._buffer += data
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        taken = bytes(self._buffer)
        self._buffer.clear()
        return taken


async def zip_stream(parts: AsyncIterator[Tuple[str, bytes]]) -> AsyncIterator[bytes]:
    sink = _Sink()
    archive = zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED)  # type: ignore[call-overload]  # a write-only sink
    entry: Optional[zipfile.ZipExtFile] = None
    current: Optional[str] = None
    async for name, data in parts:
        if name != current:
            if entry is not None:
                entry.close()
            info = zipfile.ZipInfo(name, date_time=time.gmtime()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            entry = archive.open(info, "w", force_zip64=True)  # type: ignore[assignment]
            current = name
        if data and entry is not None:
            entry.write(data)  # type: ignore[attr-defined]
        pending = sink.take()
        if pending:
            yield pending
    if entry is not None:
        entry.close()
    archive.close()
    tail = sink.take()
    if tail:
        yield tail
