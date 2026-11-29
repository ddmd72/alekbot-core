"""POST /api/user/import/decrypt/open and /chunks: the server-side, stateless decryption of an age file the Cabinet's
encrypted export made, behind the Cabinet gate and the facts PIN. A small work factor makes the fast tests' files (the
cipher takes one; the routes read it from the file); the real-scrypt tests are `slow`. Also pins that no secret reaches
a log line and that at most two scrypt runs go at once."""
import asyncio
import base64
import io
import json
import logging
import time
import zipfile
from typing import Any, List, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart
from werkzeug.datastructures import FileStorage

from src.composition.connector_registry import ConnectorRegistry
from src.utils.age_stream import CHUNK_SIZE, SEALED_CHUNK_SIZE, age_decrypt_chunks, age_encrypt, age_open
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.user_data_export_world import ALEX, ALEX_ACC, ExportWorld

OPEN = "/api/user/import/decrypt/open"
CHUNKS = "/api/user/import/decrypt/chunks"
EXPORT = "/api/user/export/encrypted"
PASSPHRASE = "test-passphrase-0000"
FAST_WORK_FACTOR = 8


class Pin:
    def __init__(self, open_: bool) -> None:
        self.open_ = open_

    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return self.open_


async def client_for(facts_pin: Optional[Any] = None, service: Any = None):
    verifier, headers = cabinet_session_for(ALEX, ALEX_ACC)
    app = Quart("test_cabinet_import_decrypt")
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
        embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, user_data_export=service))
    return app.test_client(), headers


async def age_file(plain: bytes, passphrase: str = PASSPHRASE) -> bytes:
    async def parts():
        yield plain
    return b"".join([c async for c in age_encrypt(parts(), passphrase, work_factor=FAST_WORK_FACTOR)])


def plaintext(size: int) -> bytes:
    return bytes((i * 7 + 3) % 251 for i in range(size))


def open_form(head: bytes, passphrase: str = PASSPHRASE) -> dict:
    return {"form": {"passphrase": passphrase}, "files": {"head": FileStorage(io.BytesIO(head), "head")}}


def chunks_form(key: bytes, first_index: Any, final: Any, sealed: bytes) -> dict:
    return {"form": {"key": base64.b64encode(key).decode(), "first_index": str(first_index), "final": str(final)},
            "files": {"sealed": FileStorage(io.BytesIO(sealed), "sealed")}}


async def opened(client, headers, file: bytes) -> dict:
    response = await client.post(OPEN, headers=headers, **open_form(file[:4096]))
    assert response.status_code == 200
    return await response.get_json()


async def test_open_gives_the_key_and_offset_that_decrypt_the_file():
    plain = plaintext(CHUNK_SIZE + 100)
    file = await age_file(plain)
    client, headers = await client_for(Pin(True))

    response = await client.post(OPEN, headers=headers, **open_form(file[:4096]))

    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    body = await response.get_json()
    assert body["chunk_size"] == CHUNK_SIZE and body["sealed_chunk_size"] == SEALED_CHUNK_SIZE
    key, offset = base64.b64decode(body["payload_key"], validate=True), body["payload_offset"]
    assert len(key) == 32
    assert age_decrypt_chunks(key, 0, file[offset:offset + SEALED_CHUNK_SIZE], final=False) == plain[:CHUNK_SIZE]
    assert age_decrypt_chunks(key, 1, file[offset + SEALED_CHUNK_SIZE:], final=True) == plain[CHUNK_SIZE:]


async def test_a_wrong_passphrase_is_400_cannot_decrypt_with_no_reason():
    file = await age_file(b"data")
    client, headers = await client_for(Pin(True))

    response = await client.post(OPEN, headers=headers, **open_form(file[:4096], "another-passphrase-1"))

    assert response.status_code == 400 and (await response.get_json()) == {"error": "cannot_decrypt"}


async def test_a_head_that_is_no_age_file_is_the_same_cannot_decrypt():
    client, headers = await client_for(Pin(True))
    response = await client.post(OPEN, headers=headers, **open_form(b"PK\x03\x04 not an age file"))
    assert response.status_code == 400 and (await response.get_json()) == {"error": "cannot_decrypt"}


@pytest.mark.parametrize("missing", ["passphrase", "head"])
async def test_open_without_a_field_is_400_bad_request(missing):
    file = await age_file(b"data")
    client, headers = await client_for(Pin(True))
    kwargs = open_form(file[:4096])
    kwargs["form" if missing == "passphrase" else "files"] = {}

    response = await client.post(OPEN, headers=headers, **kwargs)

    assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_request"}


async def test_open_over_16_kib_is_413():
    client, headers = await client_for(Pin(True))
    response = await client.post(OPEN, headers=headers, **open_form(b"x" * (17 * 1024)))
    assert response.status_code == 413 and (await response.get_json())["error"] == "too_large"


@pytest.mark.parametrize("path", [OPEN, CHUNKS])
async def test_a_session_is_required(path):
    client, _ = await client_for(Pin(True))
    assert (await client.post(path, **open_form(b"x"))).status_code == 401


@pytest.mark.parametrize("path", [OPEN, CHUNKS])
async def test_a_locked_facts_pin_session_gets_403_facts_locked(path):
    client, headers = await client_for(Pin(False))
    response = await client.post(path, headers=headers, **open_form(b"x"))
    assert response.status_code == 403 and (await response.get_json()) == {"error": "facts_locked"}


async def test_slices_round_trip_to_the_plaintext():
    plain = plaintext(5 * CHUNK_SIZE + 123)
    file = await age_file(plain)
    client, headers = await client_for(Pin(True))
    info = await opened(client, headers, file)
    key, offset = base64.b64decode(info["payload_key"]), info["payload_offset"]
    sealed = file[offset:]
    cut = 2 * SEALED_CHUNK_SIZE
    last = 5 * SEALED_CHUNK_SIZE        # the final, short chunk starts here

    pieces: List[bytes] = []
    for first, run, final in ((0, sealed[:cut], 0), (2, sealed[cut:last], 0), (5, sealed[last:], 1)):
        response = await client.post(CHUNKS, headers=headers, **chunks_form(key, first, final, run))
        assert response.status_code == 200 and response.mimetype == "application/octet-stream"
        assert response.headers["Cache-Control"] == "no-store"
        pieces.append(await response.get_data())

    assert b"".join(pieces) == plain


async def test_the_final_chunk_sent_as_not_final_is_cannot_decrypt():
    file = await age_file(plaintext(100))
    client, headers = await client_for(Pin(True))
    info = await opened(client, headers, file)
    key, offset = base64.b64decode(info["payload_key"]), info["payload_offset"]

    response = await client.post(CHUNKS, headers=headers, **chunks_form(key, 0, 0, file[offset:]))

    assert response.status_code == 400 and (await response.get_json()) == {"error": "cannot_decrypt"}


@pytest.mark.parametrize("key,index,final", [
    (bytes(31), 0, 0),        # key of 31 bytes
    (bytes(32), "abc", 0),    # index not decimal
    (bytes(32), "-1", 0),
    (bytes(32), "1" * 28, 0),  # 28 digits
    (bytes(32), 0, 2),        # final neither 0 nor 1
    (bytes(32), 0, ""),
])
async def test_a_malformed_chunks_request_is_400_bad_request(key, index, final):
    client, headers = await client_for(Pin(True))
    response = await client.post(CHUNKS, headers=headers, **chunks_form(key, index, final, b"x" * 100))
    assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_request"}


async def test_a_key_that_is_not_base64_and_a_missing_slice_are_400_bad_request():
    client, headers = await client_for(Pin(True))
    bad_key = chunks_form(bytes(32), 0, 0, b"x")
    bad_key["form"]["key"] = "***not base64***"
    no_slice = chunks_form(bytes(32), 0, 0, b"x")
    no_slice["files"] = {}
    for kwargs in (bad_key, no_slice):
        response = await client.post(CHUNKS, headers=headers, **kwargs)
        assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_request"}


async def test_chunks_over_the_cap_is_413(monkeypatch):
    import src.web.user_cabinet_app as cabinet
    monkeypatch.setattr(cabinet, "IMPORT_BATCH_CAP_BYTES", 1_024)
    client, headers = await client_for(Pin(True))

    response = await client.post(CHUNKS, headers=headers, **chunks_form(bytes(32), 0, 0, b"x" * 4_096))

    assert response.status_code == 413
    assert (await response.get_json()) == {"error": "too_large", "limit_bytes": 1_024}


async def test_at_most_two_age_opens_run_at_once(monkeypatch):
    import src.web.user_cabinet_app as cabinet
    running, peak = 0, 0

    def fake_open(head: bytes, passphrase: str):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        time.sleep(0.05)
        running -= 1
        return age_open_result

    age_open_result = type("Opened", (), {"payload_key": bytes(32), "payload_offset": 7})()
    monkeypatch.setattr(cabinet, "age_open", fake_open)
    monkeypatch.setattr(cabinet, "_SCRYPT_SLOTS", asyncio.Semaphore(2))
    client, headers = await client_for(Pin(True))

    answers = await asyncio.gather(*(client.post(OPEN, headers=headers, **open_form(b"head")) for _ in range(3)))

    assert [a.status_code for a in answers] == [200, 200, 200]
    assert peak == 2


async def export_world_client(pin: Optional[Any] = None):
    world = ExportWorld()
    await world.seed_alex()
    return await client_for(pin, world.service)


def no_secret_in(caplog, secrets: List[str]) -> None:
    for record in caplog.records:
        text = record.getMessage() + " " + " ".join(str(a) for a in (record.args if isinstance(record.args, tuple) else ()))
        for secret in secrets:
            assert secret not in text, f"a secret is in a log record: {record.name}"


@pytest.mark.slow
async def test_no_passphrase_or_key_reaches_a_log_line(caplog):
    caplog.set_level(logging.DEBUG)
    client, headers = await export_world_client(Pin(True))
    exported = await client.post(EXPORT, headers=headers, json={"passphrase": PASSPHRASE})
    assert exported.status_code == 200
    file = await exported.get_data()
    head_response = await client.post(OPEN, headers=headers, **open_form(file[:4096]))
    assert head_response.status_code == 200
    info = await head_response.get_json()
    key = base64.b64decode(info["payload_key"])
    wrong = await client.post(OPEN, headers=headers, **open_form(file[:4096], "wrong-passphrase-99"))
    assert wrong.status_code == 400
    last = (len(file) - info["payload_offset"] - 1) // SEALED_CHUNK_SIZE
    sealed = file[info["payload_offset"] + last * SEALED_CHUNK_SIZE:]
    assert (await client.post(CHUNKS, headers=headers, **chunks_form(key, last, 1, sealed))).status_code == 200
    assert (await client.post(CHUNKS, headers=headers, **chunks_form(key, last, 0, sealed))).status_code == 400

    no_secret_in(caplog, [PASSPHRASE, "wrong-passphrase-99", info["payload_key"], key.hex(),
                          base64.b64encode(key).decode().rstrip("="), base64.urlsafe_b64encode(key).decode()])


@pytest.mark.slow
async def test_an_encrypted_export_opens_with_its_passphrase_and_matches_the_plain_archive():
    world = ExportWorld()
    await world.seed_alex()
    client, headers = await client_for(Pin(True), world.service)

    encrypted = await client.post(EXPORT, headers=headers, json={"passphrase": PASSPHRASE})
    plain = await client.get("/api/user/export", headers=headers)
    file, plain_zip = await encrypted.get_data(), await plain.get_data()

    opened_ = age_open(file[:4096], PASSPHRASE)
    sealed = file[opened_.payload_offset:]
    total = (len(sealed) + SEALED_CHUNK_SIZE - 1) // SEALED_CHUNK_SIZE
    last_start = (total - 1) * SEALED_CHUNK_SIZE
    tail = age_decrypt_chunks(opened_.payload_key, total - 1, sealed[last_start:], final=True)
    head_part = age_decrypt_chunks(opened_.payload_key, 0, sealed[:last_start], final=False) if total > 1 else b""
    archive = zipfile.ZipFile(io.BytesIO(head_part + tail))
    reference = zipfile.ZipFile(io.BytesIO(plain_zip))
    assert archive.testzip() is None
    assert sorted(archive.namelist()) == sorted(reference.namelist())
    assert archive.read("manifest.json")  # the same manifest format: it names the same keys
    assert set(json.loads(archive.read("manifest.json"))) == set(json.loads(reference.read("manifest.json")))
