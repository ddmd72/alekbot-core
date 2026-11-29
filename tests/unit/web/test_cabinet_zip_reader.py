"""The Cabinet's archive reader (src/web/static/cabinet-zip.js) run under node on archives Python writes: an export
from `utils/zip_stream.py` (deflate, data descriptors, zip64 local headers), the same with zip64 end records and zip64
central-directory extras (zipfile's ZIP64_LIMIT lowered while it writes), and stored entries. The requests the reader
makes are compared with the reference the service tests send (`batches` of tests/support/user_data_import_world.py),
and the batch limits are checked on their own. Without node these tests skip; the source-text tests of the restore
are tests/unit/web/test_cabinet_data_import_ui.py."""
import io
import json
import shutil
import subprocess
import zipfile

import pytest

from src.domain.user_data_import import IMPORT_BATCH_MAX_LINES, READ_FILES
from src.utils.zip_stream import zip_stream
from tests.support.user_data_import_world import ImportWorld, batches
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
