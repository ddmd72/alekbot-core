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
         "data.import_bad_format", "data.import_wrong_owner", "data.import_pin_desc", "data.import_progress",
         *(f"data.import_reason.{r.value}" for r in SkipReason)]


@pytest.mark.parametrize("lang", LANGS)
def test_every_import_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _KEYS if not dicts.get(k, "").strip()] == []


@pytest.mark.parametrize("lang", LANGS)
def test_the_summary_strings_keep_their_placeholders(lang):
    dicts = _dicts()[lang]
    # importSummary fills exactly these placeholders: each string holds every one of them and no other
    for key, placeholders in (("data.restore_sum_line", {"{part}", "{imported}", "{present}", "{skipped}", "{invalid}"}),
                              ("data.restore_sum_why", {"{reasons}"}),
                              ("data.restore_sum_not", {"{part}", "{reason}"}),
                              ("data.restore_sum_memory_docs", {"{people}", "{answers}"}),
                              *((f"data.restore_doc_{state}", set())
                                for state in ("restored", "present", "invalid", "missing"))):
        assert set(re.findall(r"\{[a-z]+\}", dicts[key])) == placeholders, (lang, key)
        filled = _HTML[_HTML.index(f't("{key}")'):]
        filled = filled[:filled.index(";")]                       # the replace chain of that one string
        assert set(re.findall(r'\.replace\("(\{[a-z]+\})"', filled)) == placeholders, (key, filled)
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
    assert 'accept=".zip,application/zip,.age"' in picker and "style=" not in picker
    assert 'class="c-hint" id="data-import-hint"' in _SHELL
    assert '"#data-import-btn": "data.import_btn"' in _HTML and '"#data-import-hint": "data.import_hint"' in _HTML


def test_the_handler_posts_each_batch_as_json_sums_the_answers_and_shows_progress():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert "for await (const request of importRequests(file, showImportProgress, run.parts))" in body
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


# ── The restore from an encrypted archive (cabinet-age.js, cabinet-consents.js) ─────────────────────────────────────
_RESTORE_KEYS = ["data.restore_open_title", "data.restore_passphrase_desc", "data.restore_open_btn",
                 "data.restore_cannot_decrypt",
                 "data.restore_other_owner_parts", "data.restore_embedding_unavailable", "data.import_reason.id_taken",
                 "data.import_reason.other_user", "data.enc_label"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_encrypted_restore_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _RESTORE_KEYS if not dicts.get(k, "").strip()] == []
    assert "{summary}" in dicts["data.restore_embedding_unavailable"]


def test_every_data_restore_key_the_code_uses_is_declared():
    used = set(re.findall(r'"(data\.restore_[a-z_]+)"', _HTML))
    assert used and used <= set(_RESTORE_KEYS) | set(_CHOICE_KEYS)


def test_the_file_input_accepts_age_files():
    picker = re.search(r'<input[^>]*id="data-import-input"[^>]*>', _SHELL).group(0)
    assert ".age" in re.search(r'accept="([^"]*)"', picker).group(1).split(",")
    assert ".zip" in re.search(r'accept="([^"]*)"', picker).group(1).split(",")
    tag = '<script src="/cabinet/assets/{}"></script>'.format
    assert _SHELL.index(tag("cabinet-zip.js")) < _SHELL.index(tag("cabinet-age.js")) < _SHELL.index(tag("cabinet-consents.js"))


def test_an_encrypted_file_asks_for_the_passphrase_and_the_run_reads_it_through_the_archive_view():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert "await ageIsEncrypted(picked)) { askImportPassphrase(picked); return; }" in body
    assert "new AgeBlobView(picked, run.opened, ageFetch)" in body
    opening = _HTML[_HTML.index("async function openEncryptedArchive"):_HTML.index("function cancelImportPin")]
    assert "ageOpen(file, input.value, ageFetch)" in opening and 'input.value = ""' in opening
    assert "_importRun = { file, opened, parts: null, sent: 0, totals: emptyImportTotals() }" in opening
    assert 'e.code === "cannot_decrypt"' in opening


def test_a_busy_memory_service_stops_the_run_with_what_was_restored_and_how_to_continue():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert 'res.status === 503 && answer && answer.error === "embedding_unavailable"' in body
    assert 't("data.restore_embedding_unavailable").replace("{summary}", importSummary(run.totals, run.parts))' in body


def test_another_account_after_the_facts_came_back_says_so_and_the_totals_count_the_facts():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert 'error === "wrong_user" || error === "wrong_account"' in body and "run.totals.facts.imported" in body
    assert 't("data.restore_other_owner_parts")' in body
    assert "facts: part()" in _HTML and 'importSummary(run.totals, run.parts)' in _HTML


def test_the_pin_cancel_drops_the_run_with_its_key():
    assert 'onclick="cancelImportPin()"' in _HTML
    cancel = _HTML[_HTML.index("function cancelImportPin"):]
    assert cancel[:cancel.index("}")].count("_importRun = null") == 1


# ── The choice of what to restore (offerImportChoice, before the first batch) ───────────────────────────────────────
_CHOICE_KEYS = ["data.restore_choice_title", "data.restore_choice_mail", "data.restore_choice_mail_desc",
                "data.restore_choice_transcripts", "data.restore_choice_transcripts_desc", "data.restore_choice_facts",
                "data.restore_choice_facts_desc", *(f"data.restore_choice_facts_cons_{n}" for n in (1, 2, 3, 4)),
                "data.restore_choice_other_account", "data.restore_choice_go", "data.restore_choice_none",
                "data.restore_part_mail", "data.restore_part_transcripts", "data.restore_part_facts",
                "data.restore_sum_line", "data.restore_sum_why", "data.restore_sum_not",
                "data.restore_sum_memory_docs", "data.restore_doc_restored", "data.restore_doc_present",
                "data.restore_doc_invalid", "data.restore_doc_missing"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_restore_choice_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _CHOICE_KEYS if not dicts.get(k, "").strip()] == []
    assert "{date}" in dicts["data.restore_choice_title"]
    assert all("{count}" in dicts[f"data.restore_choice_{p}"] for p in ("mail", "transcripts", "facts"))
    assert all(p in dicts["data.restore_sum_line"] for p in ("{part}", "{imported}", "{present}", "{skipped}", "{invalid}"))


def test_every_choice_key_the_code_uses_is_declared():
    used = set(re.findall(r'"(data\.restore_[a-z_0-9]+)"', _HTML))
    templated = {f"data.restore_choice_{p}" for p in ("mail", "transcripts", "facts")} | {f"data.restore_part_{p}" for p in ("mail", "transcripts", "facts")}
    assert used <= set(_CHOICE_KEYS) | set(_RESTORE_KEYS)
    assert "t(`data.restore_choice_${part}`)" in _HTML and "t(`data.restore_part_${part}`)" in _HTML and templated <= set(_CHOICE_KEYS)


def test_the_facts_checkbox_is_never_checked_by_any_code_path():
    assert 'restoreChoiceRow("facts", counts.facts, false, false,' in _HTML
    assert 'restoreChoiceRow("mail", counts.mail, !other, other)' in _HTML
    assert 'restoreChoiceRow("transcripts", counts.transcripts, !other, other)' in _HTML
    assert _HTML.count("${checked ? \" checked\" : \"\"}") == 1           # the one place a box is made checked
    source = (STATIC / "cabinet-consents.js").read_text(encoding="utf-8")
    assert ".checked = true" not in source and "checked = true" not in source and 'checked>' not in source


def test_the_dialog_comes_before_the_first_batch_and_a_resume_keeps_the_choice():
    body = _HTML[_HTML.index("async function restoreFromArchive"):_HTML.index("function askImportPin")]
    assert body.index("offerImportChoice(run, file)") < body.index("authFetch(`${API}/api/user/import/batch`")
    assert "if (!run.parts)" in body and "importRequests(file, showImportProgress, run.parts)" in body
    start = _HTML[_HTML.index("async function startImportChoice"):_HTML.index("function cancelImportPin")]
    assert "_importRun.parts = parts" in start and "restoreFromArchive(true)" in start
    unlock = _HTML[_HTML.index("async function unlockForImport"):]
    assert "parts" not in unlock[:unlock.index("\n      }\n")]          # the PIN resume never touches the selection


def test_another_account_disables_mail_and_transcripts_and_offers_only_the_facts():
    assert "manifest.user_id !== currentUser.user.user_id || manifest.account_id !== currentUser.account.account_id" in _HTML
    assert "!other, other)" in _HTML and 't("data.restore_choice_other_account")' in _HTML
    pick = _HTML[_HTML.index("function pickedImportParts"):_HTML.index("function restoreChoiceChanged")]
    assert "box.checked && !box.disabled" in pick
    assert 'id="restore-choice-go" disabled' in _HTML and 'pickedImportParts().length === 0' in _HTML
    assert 't("data.restore_choice_none")' in _HTML


# ── Memory: the summary says what became of the confirmed people list and the profile answers ──────────────────────

_MEMORY_DOC_KEYS = ["data.restore_sum_memory_docs", "data.restore_doc_restored", "data.restore_doc_present",
                    "data.restore_doc_invalid", "data.restore_doc_missing"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_memory_document_string_exists_in_every_language_with_its_placeholders(lang):
    dicts = _dicts()[lang]
    assert [k for k in _MEMORY_DOC_KEYS if not dicts.get(k, "").strip()] == []
    assert set(re.findall(r"\{[a-z]+\}", dicts["data.restore_sum_memory_docs"])) == {"{people}", "{answers}"}
    assert set(re.findall(r"\{[a-z]+\}", dicts["data.restore_choice_facts"])) == {"{count}"}


def test_the_memory_line_of_the_summary_fills_both_placeholders_from_the_two_parts():
    summary = _HTML[_HTML.index("function importSummary"):_HTML.index("function importRefusalText")]
    filled = summary[summary.index('t("data.restore_sum_memory_docs")'):]
    filled = filled[:filled.index(";")]
    assert set(re.findall(r'\.replace\("(\{[a-z]+\})"', filled)) == {"{people}", "{answers}"}
    assert "importDocState(totals.confirmed_people)" in filled and "importDocState(totals.profile_answers)" in filled
    state = _HTML[_HTML.index("function importDocState"):_HTML.index("function importSummary")]
    assert set(re.findall(r'"(data\.restore_doc_[a-z]+)"', state)) == {k for k in _MEMORY_DOC_KEYS if "_doc_" in k}
    totals = _HTML[_HTML.index("function emptyImportTotals"):_HTML.index("function addImportSkips")]
    assert "confirmed_people: part()" in totals and "profile_answers: part()" in totals


def test_every_restore_key_the_code_uses_is_declared_and_every_declared_one_is_used():
    declared = {k for k in _dicts()["en"] if k.startswith("data.restore_")}
    known = set(_CHOICE_KEYS) | set(_RESTORE_KEYS) | set(_MEMORY_DOC_KEYS)
    used = set(re.findall(r'"(data\.restore_[a-z_0-9]+)"', _HTML))
    templated = {f"data.restore_choice_{p}" for p in ("mail", "transcripts", "facts")} | {
        f"data.restore_choice_{p}_desc" for p in ("mail", "transcripts", "facts")} | {
        f"data.restore_part_{p}" for p in ("mail", "transcripts", "facts")}
    assert used <= known and used <= declared
    assert declared - used - templated == set()          # no dead string left behind
    for lang in LANGS:
        assert {k for k in _dicts()[lang] if k.startswith("data.restore_")} == declared, lang
