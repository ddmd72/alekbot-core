"""The Cabinet's archive reader (src/web/static/cabinet-zip.js) run under node on archives Python writes: an export
from `utils/zip_stream.py` (deflate, data descriptors, zip64 local headers), the same with zip64 end records and zip64
central-directory extras (zipfile's ZIP64_LIMIT lowered while it writes), and stored entries. The requests the reader
makes are compared with the reference the service tests send (`batches` of tests/support/user_data_import_world.py),
and the batch limits are checked on their own. Without node these tests skip; the source-text tests of the restore
are tests/unit/web/test_cabinet_data_import_ui.py."""
import io
import json
import re
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone

import pytest

from src.domain.confirmed_people import parse_confirmed_people
from src.domain.profile_answers import PlaceAnswer, place_point_key
from src.domain.user_data_import import IMPORT_BATCH_MAX_LINES, READ_FILES
from src.utils.zip_stream import zip_stream
from tests.support.fact_kit import make_fact
from tests.support.user_data_import_world import ALEX, ALEX_ACC, ImportWorld, batches, memory_batches
from tests.unit.web.cabinet_source import STATIC

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

READER = (STATIC / "cabinet-zip.js").read_text(encoding="utf-8")


def run_node(archive_path, body: str):
    script = READER + f"""
(async () => {{
  const blob = new Blob([require("fs").readFileSync({json.dumps(str(archive_path))})]);
  const out = await (async () => {{ {body} }})();
  process.stdout.write(JSON.stringify(out));
}})().catch((e) => {{ process.stdout.write(JSON.stringify({{ error: String(e && e.stack || e) }})); }});
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert not (isinstance(result, dict) and "error" in result), result.get("error") if isinstance(result, dict) else ""
    return result


async def streamed(files):
    async def parts():
        for name, data in files:
            yield name, data
    return b"".join([piece async for piece in zip_stream(parts())])


REQUESTS = """
const out = [];
for await (const r of importRequests(blob)) out.push(r);
return out;
"""

ENTRY_LINES = """
const entries = await zipEntries(blob);
const out = {};
for (const [name, entry] of entries) {
  const lines = [];
  for await (const line of zipEntryLines(blob, entry)) lines.push(line);
  out[name] = { lines, size: entry.size, method: entry.method };
}
return out;
"""


def test_the_reader_opens_the_same_five_files_the_server_names():
    files = json.loads(READER[READER.index("const IMPORT_FILES = ") + len("const IMPORT_FILES = "):
                              READER.index("];", READER.index("const IMPORT_FILES")) + 1])
    assert sorted(files) == sorted(READ_FILES)
    assert f"const IMPORT_BATCH_LINES = {IMPORT_BATCH_MAX_LINES};" in READER


async def test_an_export_reads_into_the_very_requests_the_service_tests_send(tmp_path):
    world = ImportWorld()
    await world.seed()
    archive = await world.archive()
    path = tmp_path / "alek-export.zip"
    path.write_bytes(archive)

    requests = run_node(path, REQUESTS)

    assert [r["oversized"] for r in requests] == [0, 0, 0]
    assert [r["body"] for r in requests] == batches(archive)


async def test_zip64_end_records_and_central_directory_extras_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 64)        # every size and offset past 64 bytes goes zip64
    mail = "".join(json.dumps({"id": f"usr-1_e{n}", "data": {"subject": f"Report {n} – Coimbra ✓ Звіт"}}) + "\n"
                   for n in range(3000))
    big = json.dumps({"id": "usr-1:k", "data": {"segments": [{"text": "word " * 40_000}]}}) + "\n"
    archive = await streamed([("manifest.json", b'{"format": "alek-export"}'),
                              ("mail/indexed_emails.jsonl", mail.encode()[:70_000]),
                              ("mail/indexed_emails.jsonl", mail.encode()[70_000:]),
                              ("drive/transcripts.jsonl", big.encode()),
                              ("memory/facts.jsonl", b'{"id": "f1", "data": {}}\n')])
    assert b"PK\x06\x06" in archive and b"PK\x06\x07" in archive          # the zip64 end record and its locator
    path = tmp_path / "zip64.zip"
    path.write_bytes(archive)

    found = run_node(path, ENTRY_LINES)

    reference = zipfile.ZipFile(io.BytesIO(archive))
    assert sorted(found) == sorted(reference.namelist())
    for name in reference.namelist():
        assert found[name]["size"] == reference.getinfo(name).file_size and found[name]["method"] == 8
        assert found[name]["lines"] == [line for line in reference.read(name).decode().split("\n") if line.strip()]
    assert len(found["mail/indexed_emails.jsonl"]["lines"]) == 3000


def test_stored_entries_are_read_as_they_are(tmp_path):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("manifest.json", '{"format": "alek-export"}')
        archive.writestr("mail/indexing_state.jsonl", '{"id": "usr-1_gmail", "data": {"provider": "gmail"}}\n\n')
    path = tmp_path / "stored.zip"
    path.write_bytes(out.getvalue())

    found = run_node(path, ENTRY_LINES)

    assert found["mail/indexing_state.jsonl"] == {
        "lines": ['{"id": "usr-1_gmail", "data": {"provider": "gmail"}}'], "size": 54, "method": 0}


def test_batches_keep_both_limits_and_count_a_record_too_large_for_any_request(tmp_path):
    path = tmp_path / "unused.zip"
    path.write_bytes(b"")
    body = """
async function* lines() { for (const l of ["a", "bb", "x".repeat(50), "c", "d", "e"]) yield l; }
const out = [];
for await (const b of importBatches(lines(), 12, 2, 20)) out.push(b);
const bytes = [];
for await (const b of importBatches(lines(), 9, 10, 20)) bytes.push(b.lines);
out.push(bytes);
return out;
"""
    *by_lines, by_bytes = run_node(path, body)
    assert by_bytes == [["a", "bb"], ["c", "d"], ["e"]]      # each line costs its JSON text plus one byte
    assert by_lines == [
        {"lines": ["a", "bb"], "oversized": 1},         # two lines (the line limit); the 50-byte record read before
        {"lines": ["c", "d"], "oversized": 0},          # the batch closed is left out and counted with it
        {"lines": ["e"], "oversized": 0},
    ]


def test_a_file_that_is_no_zip_is_refused(tmp_path):
    path = tmp_path / "plain.zip"
    path.write_bytes(b"plain text, not an archive")
    script = READER + f"""
(async () => {{
  try {{ await zipEntries(new Blob([require("fs").readFileSync({json.dumps(str(path))})])); console.log("opened"); }}
  catch (e) {{ console.log("refused: " + e.message); }}
}})();
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert done.stdout.strip() == "refused: not a ZIP archive"


# ── Encrypted archives: importRequests over an AgeBlobView (src/web/static/cabinet-age.js) ──────────────────────────
# The server's decrypt routes are faked: the "encrypted" file is a junk header plus the plaintext ZIP cut into chunks,
# each followed by 16 filler bytes; the fake fetch decrypts nothing, it serves the plaintext chunk of each index and
# answers cannot_decrypt the way the real route does when `final` does not match the end of the real stream.

AGE = (STATIC / "cabinet-age.js").read_text(encoding="utf-8")
CHUNK, SEALED, OFFSET = 1024, 1024 + 16, 50
KEY = "KEY-0123456789-NEVER-IN-AN-ERROR"
MAGIC = b"age-encryption.org/v1\n"

FAKE_SERVER = """
const fs = require("fs");
const cfg = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
const plain = fs.readFileSync(cfg.plain);
const C = cfg.chunk, S = cfg.sealed;
const log = [];
async function fakeFetch(path, init) {
  const form = init.body, sealed = form.get("sealed");
  const count = Math.ceil(sealed.size / S), first = Number(form.get("first_index")), final = form.get("final") === "1";
  log.push({ path, key: form.get("key"), first, final, count });
  const refuse = () => new Response(JSON.stringify({ error: "cannot_decrypt" }), { status: 400 });
  if (count === 0 || final !== (first + count === cfg.trueChunks)) return refuse();
  return new Response(plain.subarray(first * C, Math.min(plain.length, (first + count) * C)), { status: 200 });
}
const file = new Blob([fs.readFileSync(cfg.file)]);
const opened = { key: cfg.key, payloadOffset: cfg.offset, chunkSize: C, sealedChunkSize: S };
"""


def sealed_file(plain: bytes, cut_last: bool = False, empty: bool = False) -> bytes:
    pieces = [plain[i:i + CHUNK] + b"\0" * 16 for i in range(0, len(plain), CHUNK)]
    if cut_last:
        pieces = pieces[:-1]
    return MAGIC + b"\0" * (OFFSET - len(MAGIC)) + (b"" if empty else b"".join(pieces))


def big_archive(facts: int = 450) -> bytes:
    manifest = json.dumps({"format": "alek-export", "version": 1})
    mail = "".join(json.dumps({"id": f"usr-1_e{n}", "data": {"subject": f"Report {n}", "body": f"{n:06d}" * 40}}) + "\n"
                   for n in range(600))
    fact_lines = "".join(json.dumps({"id": f"fact-{n}", "data": {
        "text": "User has a daughter, Ana", "vector": [0.1, 0.2], "tags_vector": [0.3], "metadata_vector": [0.4],
        "label_vector": [0.5], "type": "state"}}) + "\n" for n in range(facts))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("manifest.json", manifest)
        z.writestr("mail/indexed_emails.jsonl", mail)
        z.writestr("memory/facts.jsonl", fact_lines)
        z.writestr("settings.json", json.dumps({"padding": "x" * 100_000}))      # keeps the ZIP tail read off the two big files
    return out.getvalue()


def run_age(tmp_path, body: str, plain: bytes, **sealed_options):
    (tmp_path / "plain.zip").write_bytes(plain)
    (tmp_path / "file.age").write_bytes(sealed_file(plain, **sealed_options))
    (tmp_path / "cfg.json").write_text(json.dumps({
        "plain": str(tmp_path / "plain.zip"), "file": str(tmp_path / "file.age"), "chunk": CHUNK, "sealed": SEALED,
        "offset": OFFSET, "key": KEY, "trueChunks": -(-len(plain) // CHUNK)}))
    script = READER + AGE + FAKE_SERVER + f"""
(async () => {{
  const out = await (async () => {{ {body} }})();
  process.stdout.write(JSON.stringify(out));
}})();
"""
    done = subprocess.run(["node", "-e", script, str(tmp_path / "cfg.json")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


COLLECT = """
const view = new AgeBlobView(file, opened, fakeFetch);
const parts = [];
let error = null;
try { for await (const r of importRequests(view, null, ["facts", "mail", "transcripts"])) parts.push(r); }
catch (e) { error = { message: e.message, code: e.code, name: e.name }; }
return { parts, error, log };
"""


def test_an_encrypted_archive_reads_last_chunk_first_in_runs_and_gives_the_plain_requests(tmp_path):
    plain = big_archive()
    assert len(plain) > 250 * CHUNK
    found = run_age(tmp_path, COLLECT, plain)
    assert found["error"] is None
    log = found["log"]
    last = -(-len(plain) // CHUNK) - 1
    assert log[0] == {"path": "/api/user/import/decrypt/chunks", "key": KEY, "first": last, "final": True, "count": 1}
    assert all(not r["final"] for r in log[1:]) and all(1 <= r["count"] <= 100 for r in log)
    assert any(r["count"] == 100 for r in log[1:])

    parts = [p["part"] for p in found["parts"]]
    assert parts[0] == "facts" and set(parts) == {"facts", "mail"} and parts.index("mail") > parts.index("facts")
    facts = [p["body"] for p in found["parts"] if p["part"] == "facts"]
    assert [len(b["lines"]) for b in facts] == [200, 200, 50]


def test_an_encrypted_archive_yields_exactly_what_the_plain_one_does(tmp_path):
    same = run_age(tmp_path, COLLECT.replace("return { parts, error, log };", """
const plainParts = [];
for await (const r of importRequests(new Blob([fs.readFileSync(cfg.plain)]), null, ["facts", "mail", "transcripts"])) plainParts.push(r);
return { same: JSON.stringify(parts) === JSON.stringify(plainParts), n: parts.length };"""), big_archive())
    assert same["same"] and same["n"] > 3


def test_a_plain_archive_yields_the_facts_first_without_vectors_in_batches_of_at_most_200_lines(tmp_path):
    path = tmp_path / "facts.zip"
    path.write_bytes(big_archive())
    requests = run_node(path, REQUESTS.replace("importRequests(blob)", 'importRequests(blob, null, ["facts", "mail", "transcripts"])'))
    assert [r["part"] for r in requests][:3] == ["facts", "facts", "facts"]
    for request in requests:
        if request["part"] != "facts":
            continue
        assert len(request["body"]["lines"]) <= 200 and "lines" in request["body"] and "states" not in request["body"]
        for line in request["body"]["lines"]:
            record = json.loads(line)
            assert record["data"]["text"] == "User has a daughter, Ana" and record["data"]["type"] == "state"
            assert not {"vector", "tags_vector", "metadata_vector", "label_vector"} & set(record["data"])


def test_a_file_cut_at_a_chunk_border_is_refused_whole_before_any_batch(tmp_path):
    found = run_age(tmp_path, COLLECT, big_archive(), cut_last=True)
    assert found["parts"] == [] and found["error"]["code"] == "cannot_decrypt"
    assert len(found["log"]) == 1 and found["log"][0]["final"] is True
    assert KEY not in found["error"]["message"]


def test_a_file_with_no_payload_sends_one_empty_request_and_is_refused(tmp_path):
    found = run_age(tmp_path, COLLECT, big_archive(), empty=True)
    assert found["parts"] == [] and found["error"]["code"] == "cannot_decrypt"
    assert found["log"] == [{"path": "/api/user/import/decrypt/chunks", "key": KEY, "first": 0, "final": True, "count": 0}]
    assert KEY not in found["error"]["message"]


def test_the_size_is_unknown_until_the_final_chunk_is_read_and_then_exact(tmp_path):
    plain = big_archive()
    found = run_age(tmp_path, """
const view = new AgeBlobView(file, opened, fakeFetch);
let before = null;
try { view.size; } catch (e) { before = e.message; }
await view.ready();
const middle = new Uint8Array(await view.slice(1000, 3000).arrayBuffer());
const again = new Uint8Array(await view.slice(1010, 1020).arrayBuffer());
const plain = fs.readFileSync(cfg.plain);
return { before, size: view.size, plainSize: plain.length, middle: Buffer.compare(Buffer.from(middle), plain.subarray(1000, 3000)),
         again: Buffer.compare(Buffer.from(again), plain.subarray(1010, 1020)), requests: log.length };
""", plain)
    assert found["before"] and found["size"] == found["plainSize"] == len(plain)
    assert found["middle"] == 0 and found["again"] == 0
    assert found["requests"] == 2          # the final chunk, one run for 1000..3000; the adjacent small read hits the cache


def test_the_open_and_chunk_errors_carry_the_server_code_and_never_the_key_or_passphrase(tmp_path):
    found = run_age(tmp_path, """
const refuse = async () => new Response(JSON.stringify({ error: "cannot_decrypt" }), { status: 400 });
const out = {};
try { await ageOpen(file, "test-passphrase-0000", refuse); } catch (e) { out.open = { code: e.code, message: e.message }; }
const odd = async () => new Response("<html>", { status: 502 });
try { await ageOpen(file, "test-passphrase-0000", odd); } catch (e) { out.odd = e.code; }
return out;
""", big_archive())
    assert found["open"]["code"] == "cannot_decrypt" and "test-passphrase-0000" not in found["open"]["message"]
    assert found["odd"] == "failed"


def test_the_generated_passphrase_is_26_base32_characters_in_groups_of_four_and_the_magic_is_recognised(tmp_path):
    found = run_age(tmp_path, """
const seen = new Set();
for (let i = 0; i < 50; i++) seen.add(agePassphrase());
return { phrases: [...seen], magic: await ageIsEncrypted(file), plain: await ageIsEncrypted(new Blob([fs.readFileSync(cfg.plain)])) };
""", big_archive())
    assert len(found["phrases"]) == 50
    assert all(re.fullmatch(r"([a-z2-7]{4}-){6}[a-z2-7]{2}", p) for p in found["phrases"])
    assert found["magic"] is True and found["plain"] is False


# ── The selection of parts: importRequests(blob, onProgress, parts) ────────────────────────────────────────────────

def test_the_selection_yields_only_the_chosen_parts_and_no_third_argument_never_yields_facts(tmp_path):
    plain = big_archive()
    found = run_age(tmp_path, """
const names = async (parts) => {
  const out = [];
  const iterator = parts === undefined ? importRequests(new Blob([fs.readFileSync(cfg.plain)]))
                                       : importRequests(new Blob([fs.readFileSync(cfg.plain)]), null, parts);
  for await (const r of iterator) out.push(r);
  return out;
};
const key = (rs) => JSON.stringify(rs);
const sets = (rs) => [...new Set(rs.map((r) => r.part))];
const none = await names(undefined), facts = await names(["facts"]), both = await names(["mail", "transcripts"]);
const all = await names(new Set(["facts", "mail", "transcripts"]));
return { none: sets(none), facts: sets(facts), both: sets(both), all: sets(all),
         same: key(none) === key(both), allStart: all.slice(0, facts.length).map((r) => r.part).every((p) => p === "facts") };
""", plain)
    assert found["facts"] == ["facts"] and found["none"] == ["mail"] and found["same"]
    assert found["all"] == ["facts", "mail"] and found["allStart"]


def test_a_selection_without_the_big_files_never_requests_their_chunks(tmp_path):
    plain = big_archive()
    (tmp_path / "x").mkdir()
    # the archive is laid out manifest, mail, facts: find the byte ranges of the files to know their chunks
    names = zipfile.ZipFile(io.BytesIO(plain))
    ranges = {i.filename: (i.header_offset, i.header_offset + 30 + len(i.filename) + i.file_size) for i in names.infolist()}
    found = run_age(tmp_path, """
const view = new AgeBlobView(file, opened, fakeFetch);
const out = [];
for await (const r of importRequests(view, null, ["facts"])) out.push(r.part);
return { log: log.map((l) => [l.first, l.count, l.final]), parts: [...new Set(out)] };
""", plain)
    mail_chunks = {c for c in range(ranges["mail/indexed_emails.jsonl"][0] // CHUNK + 1, ranges["mail/indexed_emails.jsonl"][1] // CHUNK)}
    seen = {first + k for first, count, _ in found["log"] for k in range(count)}
    assert found["parts"] == ["facts"] and len(mail_chunks) > 100 and not (seen & mail_chunks)

    found = run_age(tmp_path, """
const view = new AgeBlobView(file, opened, fakeFetch);
for await (const r of importRequests(view, null, ["mail"])) {}
return { log: log.map((l) => [l.first, l.count, l.final]) };
""", plain)
    facts_chunks = set(range(ranges["memory/facts.jsonl"][0] // CHUNK + 1, ranges["memory/facts.jsonl"][1] // CHUNK))
    seen = {first + k for first, count, _ in found["log"][1:] for k in range(count)}
    assert len(facts_chunks) > 20 and not (seen & facts_chunks)


def test_the_overview_reads_the_manifest_and_the_record_counts_only(tmp_path):
    out = io.BytesIO()
    manifest = {"format": "alek-export", "version": 1, "exported_at": "2026-01-01T00:00:00Z", "user_id": "usr-1",
                "account_id": "acc-1", "files": [{"name": "memory/facts.jsonl", "format": "jsonl", "records": 2},
                                                 {"name": "mail/indexed_emails.jsonl", "format": "jsonl", "records": 1},
                                                 {"name": "manifest.json", "format": "json"}]}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("manifest.json", json.dumps(manifest))
    path = tmp_path / "o.zip"
    path.write_bytes(out.getvalue())
    found = run_node(path, "const o = await archiveOverview(blob); return { counts: o.counts, user: o.manifest.user_id };")
    assert found == {"counts": {"facts": 2, "mail": 1, "transcripts": 0}, "user": "usr-1"}


# ── Memory: the confirmed people list and the profile answers before the facts ─────────────────────────────────────

async def memory_archive():
    """Alex's export with a confirmed people list, profile answers and a fact (the import world's stores)."""
    world = ImportWorld()
    await world.seed()
    await world.people.replace(ALEX_ACC, parse_confirmed_people({
        "user": {"name": "Alex Doe"}, "people": [{"name": "Maria Doe", "relation": "mother"},
                                                 {"name": "Hanna Doe", "relation": "sister"}]}), "owner_script")
    await world.answers.record(ALEX_ACC, PlaceAnswer(
        key=place_point_key("Rome", ""), city="Rome", country="", resolution="atlas", geonameid="2000",
        question_id="pq1", answered_at=datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)))
    await world.facts.add_fact(make_fact("mother is Maria", id="fact-2", account=ALEX_ACC, created_by_user_id=ALEX))
    return await world.archive()


def without_file(archive: bytes, name: str) -> bytes:
    source, out = zipfile.ZipFile(io.BytesIO(archive)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as copy:
        for info in source.infolist():
            if info.filename != name:
                copy.writestr(info.filename, source.read(info.filename))
    return out.getvalue()


def parsed(bodies):
    return [{**body, "lines": [json.loads(line) for line in body["lines"]]} for body in bodies]


async def test_memory_sends_the_people_list_and_the_profile_answers_before_the_facts(tmp_path):
    archive = await memory_archive()
    path = tmp_path / "memory.zip"
    path.write_bytes(archive)

    requests = run_node(path, REQUESTS.replace("importRequests(blob)", 'importRequests(blob, null, ["facts"])'))

    assert [r["part"] for r in requests] == ["confirmed_people", "profile_answers", "facts"]
    assert parsed([r["body"] for r in requests]) == parsed(memory_batches(archive))
    assert [len(r["body"]["lines"]) for r in requests[:2]] == [1, 1]


async def test_without_memory_chosen_neither_document_is_sent(tmp_path):
    path = tmp_path / "memory.zip"
    path.write_bytes(await memory_archive())

    requests = run_node(path, REQUESTS.replace("importRequests(blob)", 'importRequests(blob, null, ["mail", "transcripts"])'))
    default = run_node(path, REQUESTS)

    for sent in (requests, default):
        assert not {"confirmed_people", "profile_answers", "facts"} & {r["part"] for r in sent}


@pytest.mark.parametrize("missing, sent", [
    ("memory/confirmed_people.jsonl", ["profile_answers", "facts"]),
    ("memory/profile_answers.jsonl", ["confirmed_people", "facts"]),
])
async def test_an_archive_without_one_of_the_documents_sends_no_batch_for_it(tmp_path, missing, sent):
    path = tmp_path / "partial.zip"
    path.write_bytes(without_file(await memory_archive(), missing))

    requests = run_node(path, REQUESTS.replace("importRequests(blob)", 'importRequests(blob, null, ["facts"])'))

    assert [r["part"] for r in requests] == sent
