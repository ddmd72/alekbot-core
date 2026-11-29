"""The "Restore index from archive" button of Settings, Data & privacy (the archive read in the browser by
cabinet-zip.js, sent in batches to POST /api/user/import/batch): its strings in all four languages, the markup in
#data-actions, and the handler's wiring (the JSON batches, the progress, the PIN on 403 facts_locked and the resume
from the refused batch, the summed counts, every refusal and reason the route answers has its text). The reader itself
runs under node in tests/unit/web/test_cabinet_zip_reader.py."""
import re

import pytest

from src.domain.user_data_import import IMPORT_BATCH_CAP_BYTES, ImportRefusal, SkipReason
from tests.unit.web.cabinet_source import STATIC, cabinet_source
from tests.unit.web.test_cabinet_disclosure_collapsed import LANGS, _dicts

_HTML = cabinet_source()
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_KEYS = ["data.import_btn", "data.import_hint", "data.import_working", "data.import_failed", "data.import_too_large",
         "data.import_bad_format", "data.import_wrong_owner", "data.import_pin_desc", "data.import_done",
         "data.import_mail_skipped", "data.import_transcripts_skipped", "data.import_progress",
         *(f"data.import_reason.{r.value}" for r in SkipReason)]


@pytest.mark.parametrize("lang", LANGS)
def test_every_import_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _KEYS if not dicts.get(k, "").strip()] == []


@pytest.mark.parametrize("lang", LANGS)
def test_the_summary_strings_keep_their_placeholders(lang):
    dicts = _dicts()[lang]
    assert all(p in dicts["data.import_done"] for p in ("{mail}", "{transcripts}", "{present}"))
    assert "{reason}" in dicts["data.import_mail_skipped"] and "{reason}" in dicts["data.import_transcripts_skipped"]
    assert "{percent}" in dicts["data.import_progress"]


def test_every_string_key_the_import_code_uses_is_declared():
    used = set(re.findall(r'"(data\.import_[a-z_]+)"', _HTML))
    assert used and used <= set(_KEYS)
    assert "t(`data.import_reason.${reason}`)" in _HTML


def test_the_button_and_the_file_picker_sit_in_the_data_actions_with_existing_classes_and_no_inline_style():
    actions = _SHELL[_SHELL.index('id="data-actions"'):]
    actions = actions[:actions.index("</div>")]
    button = re.search(r'<button[^>]*id="data-import-btn"[^>]*>', actions).group(0)
    assert 'class="c-btn c-sec"' in button and 'onclick="pickImportArchive()"' in button and "style=" not in button
    picker = re.search(r'<input[^>]*id="data-import-input"[^>]*>', actions).group(0)
    assert 'type="file"' in picker and 'class="hidden"' in picker and 'onchange="restoreFromArchive()"' in picker
    assert 'accept=".zip,application/zip"' in picker and "style=" not in picker
    assert 'class="c-hint" id="data-import-hint"' in _SHELL
    assert '"#data-import-btn": "data.import_btn"' in _HTML and '"#data-import-hint": "data.import_hint"' in _HTML


def test_the_handler_posts_each_batch_as_json_sums_the_answers_and_shows_progress():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert "for await (const request of importRequests(file, showImportProgress))" in body
    assert "authFetch(`${API}/api/user/import/batch`" in body and "body: JSON.stringify(request.body)" in body
    assert '"Content-Type": "application/json"' in body
    assert "addImportAnswer(run.totals, request.part, answer)" in body
    assert 'addImportSkips(into, "too_large", request.oversized)' in body
    assert 'document.getElementById("data-import-hint").textContent = summary' in body
    assert "button.disabled = true" in body and 't("data.import_working")' in body
    assert body.index("finally") < body.index("button.disabled = false") and 't("data.import_btn")' in body
    assert 't("data.import_progress").replace("{percent}"' in _HTML
    zip_reader = (STATIC / "cabinet-zip.js").read_text(encoding="utf-8")
    assert f"const IMPORT_BATCH_BYTES = {IMPORT_BATCH_CAP_BYTES // (2 * 1024 * 1024)} * 1024 * 1024;" in zip_reader
    shell = _SHELL.index('<script src="/cabinet/assets/cabinet-zip.js"></script>')
    assert shell < _SHELL.index('<script src="/cabinet/assets/cabinet-consents.js"></script>')


def test_a_locked_session_asks_for_the_pin_and_resumes_from_the_refused_batch():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert "res.status === 403 && await exportIsLocked(res)) { askImportPin(); return; }" in body
    assert "if (index++ < run.sent) continue;" in body and "run.sent++" in body
    assert body.index("run.sent++;\n          }") > body.index("addImportAnswer(")       # counted only once answered
    unlock = _HTML[_HTML.index("async function unlockForImport"):]
    unlock = unlock[:unlock.index("\n      }\n") + 8]
    assert 'pinRequest("POST", "/unlock"' in unlock and "await restoreFromArchive(true)" in unlock
    assert "onAccountLocked()" in unlock


@pytest.mark.parametrize("refusal", [ImportRefusal.TOO_LARGE, ImportRefusal.BAD_FORMAT, ImportRefusal.WRONG_USER,
                                     ImportRefusal.WRONG_ACCOUNT])
def test_every_refusal_the_route_answers_has_its_own_text(refusal):
    refusals = _HTML[_HTML.index("function importRefusalText"):_HTML.index("async function restoreFromArchive")]
    assert f'"{refusal.value}"' in refusals
