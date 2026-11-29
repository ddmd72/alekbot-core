"""age v1 passphrase cipher: round trips, tamper and truncation refusals, and a file made by the real `age -p` tool."""
import base64
from typing import AsyncIterator, List

import pytest

from src.utils.age_stream import CHUNK_SIZE, WORK_FACTOR, AgeDecryptError, age_decrypt, age_encrypt

PASSPHRASE = "test-passphrase-0000"
FAST = 10
BIG = 1 << 30

# Made once by `age -p` (age 1.1.1), work factor 18, passphrase PASSPHRASE; the plaintext is bytes(range(256)) * 3.
_REAL_AGE_FILE = base64.b64decode(
    "YWdlLWVuY3J5cHRpb24ub3JnL3YxCi0+IHNjcnlwdCB5aTJFTFZPaURYT3JBa0dTNVdKdGNnIDE4"
    "CnQ4L1daREVYWUdnM1VmUTB0c2xmd0tLc2oxMllmNHl1VEx6YzRrZ1g3ZUEKLS0tIFNHTmoxZUZz"
    "WS85TWFldmxER3B4bHlOZk54SkQ3ZUd0dmRtTi9yZVRPdTQKisJhwOZA0WJorVoic3/7r3+iVlbo"
    "/5OglNsWEj9xMhG/7nt8FIgnPcSiwVPkwmKY9WOqrYhGxdqn0INhxYnrx1o939u7YWydFL19M/zc"
    "H7vSQb4gz3CoozXn1V+k8E9r8sQaPP6Z+kePGkeHTor689BPy0Gkg1xgds7l3+H6vqcLTtk7bT5Q"
    "eASatcujUwgaRSccMcYWlJuUgthCRjoecO9s/Ph4t9Zv1AxKSLUajsmLO62TrOIoRRvaEqn/rZRs"
    "NTKceoMWRHx1AadbiAv1q0SszFWDyuCSPz6ImWoZaPX0qIIgt38kywj8ekq/O4agh/MvzeFpW4AU"
    "e4YsIoG5WcEwndPBR1k9/nLtU0KD6Q+rlFdOC3TSLHxIT2sQtNVKmIyTCSuaYpr/UbKsUSXXWd2K"
    "4DV/uF7WnLTdGnyNJsS6Cy1WQDspMOgrAXm2AEAkhj5cjONSk3LVloGp3JNwD/Tc+gWNxFkyUA8q"
    "DH48OtzOYxYhFirdSE3bJE2ZxsjiHLsmZmgMWhiFhCRtW7YxglY197XISIzqju+03bdyt8NdrUBd"
    "nPfY43qRZVan1Ga2DeensaFJ25RlzzIZ30EW3s8Ij5RwbcAuQVH4mzYHXPhR8oFkSgV5LIFX9iDF"
    "/PgwLUWP3e8HOqNn5qIuvRxbKXH6eQqnIPo9lXzgYrbcGTV8pNB7V46h2hpO3FYVM1Ln616R3Xf0"
    "ix6gHBIqZdo6IBOgdey5J1kfVGtYXAqNarFlkZY+ujJxdwTdDn6gaghPnSa0adMvC3c4RhbfbI0e"
    "SDo1DpYl/Gkrzr6S4T1vWd0dke3nYYJve8aNytl1pNDyRwdUtQP3dDj2HOi1IIb+bNXxO12417Lo"
    "fP0NCMCvEl/1jK1wrjg06Ju0ELVvhEuwK6nrfl4S8iiewerWVZrEj3ZwvYCHTD2S7EdaL7pFwgyM"
    "kkhJj0Oe9MVzJ1kimPE3OpDmHRs9l6ZoRmlXiYSzVhk32+RPocFiXEE3w7mN9QilOWfJ7laMhFID"
    "dKT9E0Ea8EpWLEgeF/j8J4T4TeGhoKy0t8RSH/2UhPbTcVgPYrk="
)


async def _source(data: bytes, sizes: List[int], fail_after: int = -1) -> AsyncIterator[bytes]:
    pos, i, emitted = 0, 0, 0
    while pos < len(data):
        size = sizes[i % len(sizes)]
        i += 1
        yield data[pos:pos + size]
        pos += size
        emitted += 1
        if emitted == fail_after:
            raise RuntimeError("source broke")
    if fail_after == 0:
        raise RuntimeError("source broke")


async def _encrypt(data: bytes, sizes: List[int] = (7001, 0, 65536, 3), work_factor: int = FAST) -> bytes:
    return b"".join([c async for c in age_encrypt(_source(data, list(sizes)), PASSPHRASE, work_factor=work_factor)])


def _plain(n: int) -> bytes:
    return (bytes(range(256)) * (n // 256 + 1))[:n]


def _flip(data: bytes, at: int) -> bytes:
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]


@pytest.fixture(scope="module")
async def three_chunks() -> bytes:
    return await _encrypt(_plain(3 * CHUNK_SIZE + 7))


@pytest.mark.parametrize("n", [0, 1, 65535, 65536, 65537, 3 * 65536 + 7])
async def test_round_trip_with_irregular_parts(n):
    plain = _plain(n)
    encrypted = await _encrypt(plain)
    assert age_decrypt(encrypted, PASSPHRASE, max_plaintext=BIG) == plain


async def test_header_shape_and_fresh_randomness():
    plain = _plain(100)
    first, second = await _encrypt(plain), await _encrypt(plain)
    lines = first.split(b"\n")
    assert lines[0] == b"age-encryption.org/v1"
    kind, name, salt, factor = lines[1].split(b" ")
    assert (kind, name, factor) == (b"->", b"scrypt", str(FAST).encode())
    assert len(base64.b64decode(salt + b"==")) == 16 and b"=" not in salt
    assert len(lines[2]) == 43 and b"=" not in lines[2]
    dashes, mac = lines[3].split(b" ")
    assert dashes == b"---" and b"=" not in mac
    assert first != second


async def test_wrong_passphrase_is_refused():
    encrypted = await _encrypt(_plain(10))
    with pytest.raises(AgeDecryptError):
        age_decrypt(encrypted, "other-passphrase-0000", max_plaintext=BIG)


async def test_flipped_bytes_are_refused(three_chunks):
    header_end = three_chunks.index(b"\n---") + 1
    stanza_body = three_chunks.index(b"\n", three_chunks.index(b"\n") + 1) + 5
    mac_byte = header_end + 6
    stride = CHUNK_SIZE + 16
    payload_start = three_chunks.index(b"\n", header_end) + 1 + 16
    for at in (stanza_body, mac_byte, payload_start + stride + 100, len(three_chunks) - 3):
        with pytest.raises(AgeDecryptError):
            age_decrypt(_flip(three_chunks, at), PASSPHRASE, max_plaintext=BIG)


async def test_truncation_and_trailing_bytes_are_refused(three_chunks):
    stride = CHUNK_SIZE + 16
    payload_start = three_chunks.index(b"\n", three_chunks.index(b"\n---") + 1) + 1 + 16
    assert len(three_chunks) - payload_start == 3 * stride + 7 + 16
    cuts = [payload_start + 3 * stride, len(three_chunks) - 5, payload_start + stride + 10, 30, 3]
    for cut in cuts:
        with pytest.raises(AgeDecryptError):
            age_decrypt(three_chunks[:cut], PASSPHRASE, max_plaintext=BIG)
    with pytest.raises(AgeDecryptError):
        age_decrypt(three_chunks + b"\x00", PASSPHRASE, max_plaintext=BIG)


async def test_full_final_chunk_with_appended_empty_chunk_is_refused():
    exact = await _encrypt(_plain(CHUNK_SIZE))
    with pytest.raises(AgeDecryptError):
        age_decrypt(exact + b"\x00" * 16, PASSPHRASE, max_plaintext=BIG)


async def test_work_factor_above_maximum_is_refused_by_name():
    encrypted = await _encrypt(b"x")
    forged = encrypted.replace(b" %d\n" % FAST, b" %d\n" % (WORK_FACTOR + 1), 1)
    with pytest.raises(AgeDecryptError, match="work factor"):
        age_decrypt(forged, PASSPHRASE, max_plaintext=BIG)


async def test_plaintext_over_the_limit_is_refused():
    encrypted = await _encrypt(_plain(5000))
    assert age_decrypt(encrypted, PASSPHRASE, max_plaintext=5000) == _plain(5000)
    with pytest.raises(AgeDecryptError, match="larger"):
        age_decrypt(encrypted, PASSPHRASE, max_plaintext=4999)


async def test_failing_source_propagates_and_leaves_an_unreadable_file():
    emitted: List[bytes] = []
    with pytest.raises(RuntimeError):
        async for piece in age_encrypt(_source(_plain(200_000), [50_000], fail_after=3), PASSPHRASE, work_factor=FAST):
            emitted.append(piece)
    assert emitted
    with pytest.raises(AgeDecryptError):
        age_decrypt(b"".join(emitted), PASSPHRASE, max_plaintext=BIG)


@pytest.mark.slow
def test_file_made_by_the_real_age_tool_decrypts():
    assert age_decrypt(_REAL_AGE_FILE, PASSPHRASE, max_plaintext=BIG) == bytes(range(256)) * 3


@pytest.mark.slow
async def test_default_work_factor_round_trip():
    plain = _plain(70_000)
    encrypted = await _encrypt(plain, work_factor=WORK_FACTOR)
    assert encrypted.split(b"\n")[1].endswith(b" %d" % WORK_FACTOR)
    assert age_decrypt(encrypted, PASSPHRASE, max_plaintext=BIG) == plain
