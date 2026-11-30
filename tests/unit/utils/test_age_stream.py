"""age v1 passphrase cipher: round trips, tamper and truncation refusals, and a file made by the real `age -p` tool."""
import base64
import hashlib
import os
from typing import AsyncIterator, List

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import src.utils.age_stream as age_module
from src.utils.age_stream import (
    CHUNK_SIZE,
    SEALED_CHUNK_SIZE,
    WORK_FACTOR,
    AgeDecryptError,
    age_decrypt_chunks,
    age_encrypt,
    age_open,
)

PASSPHRASE = "test-passphrase-0000"
FAST = 10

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


def _decrypt_whole(data: bytes, passphrase: str, *, run: int = 0) -> bytes:
    """What a client does: open on the head, the LAST chunk first with final=True, then runs of earlier chunks.

    A file with zero payload bytes after the nonce is ONE (missing) final chunk, never zero chunks: the client MUST still
    call for the last chunk (`n = max(1, ...)`), and `age_decrypt_chunks` refuses the empty run."""
    opened = age_open(data[:4096], passphrase)
    body = data[opened.payload_offset:]
    n = max(1, -(-len(body) // SEALED_CHUNK_SIZE))
    last = age_decrypt_chunks(opened.payload_key, n - 1, body[(n - 1) * SEALED_CHUNK_SIZE:], final=True)
    step = run or n
    parts: List[bytes] = []
    i = 0
    while i < n - 1:
        j = min(i + step, n - 1)
        parts.append(age_decrypt_chunks(opened.payload_key, i, body[i * SEALED_CHUNK_SIZE:j * SEALED_CHUNK_SIZE], final=False))
        i = j
    return b"".join(parts) + last


def _flip(data: bytes, at: int) -> bytes:
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]


@pytest.fixture(scope="module")
async def three_chunks() -> bytes:
    return await _encrypt(_plain(3 * CHUNK_SIZE + 7))


@pytest.mark.parametrize("run", [1, 2, 0])
@pytest.mark.parametrize("n", [0, 1, 65535, 65536, 65537, 3 * 65536 + 7])
async def test_round_trip_with_irregular_parts(n, run):
    plain = _plain(n)
    encrypted = await _encrypt(plain)
    assert _decrypt_whole(encrypted, PASSPHRASE, run=run) == plain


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
        _decrypt_whole(encrypted, "other-passphrase-0000")


async def test_flipped_bytes_are_refused(three_chunks):
    header_end = three_chunks.index(b"\n---") + 1
    stanza_body = three_chunks.index(b"\n", three_chunks.index(b"\n") + 1) + 5
    mac_byte = header_end + 6
    stride = CHUNK_SIZE + 16
    payload_start = three_chunks.index(b"\n", header_end) + 1 + 16
    for at in (stanza_body, mac_byte, payload_start + stride + 100, len(three_chunks) - 3):
        with pytest.raises(AgeDecryptError):
            _decrypt_whole(_flip(three_chunks, at), PASSPHRASE)


async def test_truncation_and_trailing_bytes_are_refused(three_chunks):
    stride = CHUNK_SIZE + 16
    payload_start = three_chunks.index(b"\n", three_chunks.index(b"\n---") + 1) + 1 + 16
    assert len(three_chunks) - payload_start == 3 * stride + 7 + 16
    cuts = [payload_start + 3 * stride, len(three_chunks) - 5, payload_start + stride + 10, 30, 3]
    for cut in cuts:
        with pytest.raises(AgeDecryptError):
            _decrypt_whole(three_chunks[:cut], PASSPHRASE)
    with pytest.raises(AgeDecryptError):
        _decrypt_whole(three_chunks + b"\x00", PASSPHRASE)


def _split(encrypted: bytes):
    """(header bytes, payload nonce, file key) of a file this module made: the key schedule re-derived from the format."""
    header_end = encrypted.index(b"\n---") + 1
    header_end = encrypted.index(b"\n", header_end) + 1
    lines = encrypted[:header_end].split(b"\n")
    salt = base64.b64decode(lines[1].split(b" ")[2] + b"==")
    wrap_key = hashlib.scrypt(PASSPHRASE.encode(), salt=b"age-encryption.org/v1/scrypt" + salt, n=2 ** FAST, r=8, p=1, dklen=32)
    file_key = ChaCha20Poly1305(wrap_key).decrypt(bytes(12), base64.b64decode(lines[2] + b"=="), None)
    return encrypted[:header_end], encrypted[header_end:header_end + 16], file_key


def _reseal(encrypted: bytes, chunks: List[tuple]) -> bytes:
    """The same header and nonce with a payload of hand-sealed (plaintext, final-flag) chunks."""
    header, nonce, file_key = _split(encrypted)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=nonce, info=b"payload").derive(file_key)
    aead = ChaCha20Poly1305(key)
    sealed = b"".join(
        aead.encrypt(i.to_bytes(11, "big") + (b"\x01" if final else b"\x00"), plain, None)
        for i, (plain, final) in enumerate(chunks)
    )
    return header + nonce + sealed


async def test_empty_final_chunk_after_a_full_chunk_is_refused():
    base = await _encrypt(b"x")
    full = _plain(CHUNK_SIZE)
    assert _decrypt_whole(_reseal(base, [(full, True)]), PASSPHRASE) == full  # sanity: the helper seals validly
    assert _decrypt_whole(_reseal(base, [(b"", True)]), PASSPHRASE) == b""  # counter 0: the empty file
    with pytest.raises(AgeDecryptError, match="damaged or truncated"):
        _decrypt_whole(_reseal(base, [(full, False), (b"", True)]), PASSPHRASE)


async def test_cut_at_the_header_nonce_and_first_tag_is_refused():
    encrypted = await _encrypt(b"")
    header, _, _ = _split(encrypted)
    for cut in (len(header), len(header) + 5, len(header) + 16, len(header) + 16 + 15):
        with pytest.raises(AgeDecryptError):
            _decrypt_whole(encrypted[:cut], PASSPHRASE)
    assert _decrypt_whole(encrypted, PASSPHRASE) == b""


async def test_mac_that_is_valid_base64_but_wrong_is_refused_by_the_mac_check():
    encrypted = await _encrypt(b"abc")
    header, _, _ = _split(encrypted)
    mac_line = header.split(b"\n")[3]
    forged_mac = base64.b64encode(os.urandom(32)).rstrip(b"=")
    forged = encrypted.replace(mac_line, b"--- " + forged_mac, 1)
    assert forged != encrypted
    with pytest.raises(AgeDecryptError, match="header check failed"):
        _decrypt_whole(forged, PASSPHRASE)


async def test_open_reports_the_real_offset_and_ignores_bytes_after_the_nonce():
    encrypted = await _encrypt(_plain(3 * CHUNK_SIZE + 7))
    header, _, _ = _split(encrypted)
    opened = age_open(encrypted[:len(header) + 16], PASSPHRASE)
    assert opened.payload_offset == len(header) + 16
    assert len(opened.payload_key) == 32
    assert age_open(encrypted, PASSPHRASE) == opened


async def test_open_refuses_a_head_that_ends_before_the_nonce_is_complete():
    encrypted = await _encrypt(b"abc")
    header, _, _ = _split(encrypted)
    for cut in (len(header), len(header) + 15):
        with pytest.raises(AgeDecryptError, match="truncated"):
            age_open(encrypted[:cut], PASSPHRASE)


async def test_runs_with_wrong_flags_sizes_or_indexes_are_refused():
    encrypted = await _encrypt(_plain(3 * CHUNK_SIZE + 7))
    opened = age_open(encrypted, PASSPHRASE)
    body = encrypted[opened.payload_offset:]
    key, size = opened.payload_key, SEALED_CHUNK_SIZE
    first_two, last = body[:2 * size], body[3 * size:]
    assert len(age_decrypt_chunks(key, 0, first_two, final=False)) == 2 * CHUNK_SIZE  # sanity
    assert len(age_decrypt_chunks(key, 3, last, final=True)) == 7
    with pytest.raises(AgeDecryptError):  # a run ending on a non-final chunk sent as final
        age_decrypt_chunks(key, 0, first_two, final=True)
    with pytest.raises(AgeDecryptError):  # the real last chunk sent as non-final (and short)
        age_decrypt_chunks(key, 3, last, final=False)
    with pytest.raises(AgeDecryptError):  # a short chunk inside a final=False run
        age_decrypt_chunks(key, 2, body[2 * size:], final=False)
    with pytest.raises(AgeDecryptError):  # wrong first index
        age_decrypt_chunks(key, 1, first_two, final=False)
    with pytest.raises(AgeDecryptError):  # the last chunk under another counter
        age_decrypt_chunks(key, 2, last, final=True)


async def test_chunk_calls_refuse_bad_arguments():
    encrypted = await _encrypt(b"abc")
    opened = age_open(encrypted, PASSPHRASE)
    sealed = encrypted[opened.payload_offset:]
    assert age_decrypt_chunks(opened.payload_key, 0, sealed, final=True) == b"abc"
    for key in (opened.payload_key[:31], opened.payload_key + b"\x00", b""):
        with pytest.raises(AgeDecryptError):
            age_decrypt_chunks(key, 0, sealed, final=True)
    for index in (-1, 2 ** 88, "0", 1.0):
        with pytest.raises(AgeDecryptError):
            age_decrypt_chunks(opened.payload_key, index, sealed, final=True)
    with pytest.raises(AgeDecryptError):
        age_decrypt_chunks(opened.payload_key, 0, b"", final=True)
    with pytest.raises(AgeDecryptError):
        age_decrypt_chunks(opened.payload_key, 0, b"", final=False)


async def test_work_factor_refusal_happens_before_scrypt_runs(monkeypatch):
    big_wf = (await _encrypt(b"x")).replace(b" %d\n" % FAST, b" %d\n" % (WORK_FACTOR + 1), 1)

    def boom(*args, **kwargs):
        raise AssertionError("scrypt must not run")

    monkeypatch.setattr(age_module.hashlib, "scrypt", boom)
    with pytest.raises(AgeDecryptError, match="work factor"):
        age_open(big_wf, PASSPHRASE)


_SALT = base64.b64encode(bytes(16)).rstrip(b"=")
_BODY = base64.b64encode(bytes(32)).rstrip(b"=")
_TRAILER = b"--- " + base64.b64encode(bytes(32)).rstrip(b"=")


def _stanza(factor: bytes) -> bytes:
    return b"-> scrypt " + _SALT + b" " + factor


@pytest.mark.parametrize("lines", [
    pytest.param([_stanza(b"018"), _BODY, _TRAILER], id="leading-zero"),
    pytest.param([_stanza(b"0"), _BODY, _TRAILER], id="zero"),
    pytest.param([_stanza(b"-1"), _BODY, _TRAILER], id="negative"),
    pytest.param([_stanza(b"+18"), _BODY, _TRAILER], id="plus"),
    pytest.param([_stanza(b"1_8"), _BODY, _TRAILER], id="underscore"),
    pytest.param([_stanza("\u0661\u0668".encode()), _BODY, _TRAILER], id="arabic-indic-digits"),
    pytest.param([_stanza(b"10") + b" ", _BODY, _TRAILER], id="trailing-space"),
    pytest.param([_stanza(b"10"), b"A" * 64, _TRAILER], id="body-line-64-chars"),
    pytest.param([_stanza(b"10"), _BODY, b"-- " + _TRAILER[4:]], id="wrong-trailer-prefix"),
    pytest.param([_stanza(b"10"), _BODY, _stanza(b"10"), _BODY, _TRAILER], id="two-stanzas"),
    pytest.param([b"-> X25519 " + _SALT, _BODY, _TRAILER], id="non-scrypt-stanza"),
])
def test_malformed_headers_are_refused_as_headers(lines):
    forged = b"age-encryption.org/v1\n" + b"\n".join(lines) + b"\n" + bytes(16) + bytes(40)
    with pytest.raises(AgeDecryptError, match="malformed|passphrase \\(scrypt\\)|truncated"):
        age_open(forged, PASSPHRASE)


async def test_lone_surrogate_passphrase_is_refused_without_leaking_it():
    secret = "\ud800-secret-0000"
    encrypted = await _encrypt(b"abc")
    with pytest.raises(AgeDecryptError) as dec:
        age_open(encrypted, secret)
    assert "secret-0000" not in str(dec.value) and "secret-0000" not in repr(dec.value.args)
    assert dec.value.__cause__ is None and dec.value.__context__ is None
    emitted: List[bytes] = []
    with pytest.raises(ValueError) as enc:
        async for piece in age_encrypt(_source(b"abc", [1]), secret, work_factor=FAST):
            emitted.append(piece)
    assert not emitted
    assert "secret-0000" not in str(enc.value) and "secret-0000" not in repr(enc.value.args)
    assert enc.value.__cause__ is None and enc.value.__context__ is None


@pytest.mark.parametrize("bad", [True, 10.0, 0, WORK_FACTOR + 1])
async def test_work_factor_must_be_a_real_in_range_int(bad):
    with pytest.raises(ValueError):
        async for _ in age_encrypt(_source(b"abc", [1]), PASSPHRASE, work_factor=bad):
            pass


async def test_non_ascii_passphrase_round_trip():
    secret = "p\u00e4ssw\u00f6rd-\u043a\u043b\u044e\u0447-\u00e9"
    encrypted = b"".join([c async for c in age_encrypt(_source(b"abc", [2]), secret, work_factor=FAST)])
    assert _decrypt_whole(encrypted, secret) == b"abc"


async def test_work_factor_above_maximum_is_refused_by_name():
    encrypted = await _encrypt(b"x")
    forged = encrypted.replace(b" %d\n" % FAST, b" %d\n" % (WORK_FACTOR + 1), 1)
    with pytest.raises(AgeDecryptError, match="work factor"):
        _decrypt_whole(forged, PASSPHRASE)


async def test_failing_source_propagates_and_leaves_an_unreadable_file():
    emitted: List[bytes] = []
    with pytest.raises(RuntimeError):
        async for piece in age_encrypt(_source(_plain(200_000), [50_000], fail_after=3), PASSPHRASE, work_factor=FAST):
            emitted.append(piece)
    assert emitted
    with pytest.raises(AgeDecryptError):
        _decrypt_whole(b"".join(emitted), PASSPHRASE)


@pytest.mark.slow
def test_file_made_by_the_real_age_tool_decrypts():
    assert _decrypt_whole(_REAL_AGE_FILE, PASSPHRASE) == bytes(range(256)) * 3


@pytest.mark.slow
async def test_default_work_factor_round_trip():
    plain = _plain(70_000)
    encrypted = await _encrypt(plain, work_factor=WORK_FACTOR)
    assert encrypted.split(b"\n")[1].endswith(b" %d" % WORK_FACTOR)
    assert _decrypt_whole(encrypted, PASSPHRASE) == plain


async def test_opened_key_is_kept_out_of_repr_and_str():
    opened = age_open(await _encrypt(b"abc"), PASSPHRASE)
    for text in (repr(opened), str(opened)):
        assert opened.payload_key.hex() not in text and repr(opened.payload_key) not in text
        assert "payload_offset" in text


async def test_chunk_calls_refuse_non_bytes_arguments():
    encrypted = await _encrypt(b"abc")
    opened = age_open(encrypted, PASSPHRASE)
    sealed = encrypted[opened.payload_offset:]
    for as_type in (bytearray, memoryview):  # bytes-like runs are fine
        assert age_decrypt_chunks(opened.payload_key, 0, as_type(sealed), final=True) == b"abc"
    for bad in ("text", 5, None, [1, 2]):
        with pytest.raises(AgeDecryptError):
            age_decrypt_chunks(opened.payload_key, 0, bad, final=True)
    for bad_key in (opened.payload_key.hex(), bytearray(opened.payload_key), None, 32):
        with pytest.raises(AgeDecryptError):
            age_decrypt_chunks(bad_key, 0, sealed, final=True)


async def test_a_bool_index_is_refused_though_the_tag_would_verify():
    encrypted = await _encrypt(_plain(CHUNK_SIZE + 5))  # two chunks: counters 0 and 1
    opened = age_open(encrypted, PASSPHRASE)
    last = encrypted[opened.payload_offset + SEALED_CHUNK_SIZE:]
    assert age_decrypt_chunks(opened.payload_key, 1, last, final=True) == _plain(CHUNK_SIZE + 5)[CHUNK_SIZE:]
    with pytest.raises(AgeDecryptError, match="index"):
        age_decrypt_chunks(opened.payload_key, True, last, final=True)
