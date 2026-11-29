"""The "Download my data" button of Settings, Data & privacy (GET /api/user/export): its strings in all four languages,
the markup in #data-actions, and the handler's wiring (disabled while preparing, the PIN retry on 403 facts_locked)."""
import re

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source
from tests.unit.web.test_cabinet_disclosure_collapsed import LANGS, _dicts

_HTML = cabinet_source()
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_KEYS = ["data.export_btn", "data.export_hint", "data.export_preparing", "data.export_failed", "data.export_pin_desc"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_export_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _KEYS if not dicts.get(k, "").strip()] == []


def test_every_string_key_the_export_code_uses_is_declared():
    used = set(re.findall(r'"(data\.export_[a-z_]+)"', _HTML))
    assert used and used <= set(_KEYS)


def test_the_hint_line_is_the_one_the_owner_asked_for_in_english():
    assert _dicts()["en"]["data.export_hint"] == (
        "One ZIP of JSON files: memory, conversations, reminders, mail and drive index. Protected by your facts PIN.")


def test_the_button_sits_in_the_data_actions_with_existing_classes_and_no_inline_style():
    actions = _SHELL[_SHELL.index('id="data-actions"'):]
    actions = actions[:actions.index("</div>")]
    button = re.search(r'<button[^>]*id="data-export-btn"[^>]*>', actions).group(0)
    assert 'class="c-btn c-sec"' in button and 'onclick="askExportPassphrase()"' in button and "style=" not in button
    assert 'id="data-export-hint"' in _SHELL and 'class="c-hint" id="data-export-hint"' in _SHELL


def test_the_texts_are_translated_onto_the_button_and_the_hint():
    assert '"#data-export-btn": "data.export_btn"' in _HTML and '"#data-export-hint": "data.export_hint"' in _HTML


def test_the_handler_downloads_the_route_through_a_temporary_link_named_by_the_server():
    assert "authFetch(`${API}/api/user/export`" in _HTML
    assert "createObjectURL" in _HTML and "revokeObjectURL" in _HTML
    assert 'res.headers.get("Content-Disposition")' in _HTML and "link.download = exportFileName(res)" in _HTML


def test_the_button_is_disabled_and_reads_preparing_while_it_downloads_and_is_restored_after():
    body = _HTML[_HTML.index("async function downloadMyData"):_HTML.index("function askExportPin")]
    assert "button.disabled = true" in body and 't("data.export_preparing")' in body
    assert body.index("finally") < body.index("button.disabled = false") and 't("data.export_btn")' in body


def test_a_locked_session_asks_for_the_pin_and_retries_exactly_once():
    assert 'res.status === 403 && !retried && await exportIsLocked(res)' in _HTML
    assert '.error === "facts_locked"' in _HTML
    unlock = _HTML[_HTML.index("async function unlockForExport"):]
    unlock = unlock[:unlock.index("\n      }\n") + 8]
    assert 'pinRequest("POST", "/unlock"' in unlock and "await downloadMyData(true)" in unlock
    assert "onAccountLocked()" in unlock


# ── The encrypted download: the passphrase dialog (cabinet-consents.js, cabinet-age.js) ─────────────────────────────
from src.domain.user_data_export import PASSPHRASE_MIN_LENGTH  # noqa: E402

_ENC_KEYS = ["data.enc_title", "data.enc_desc", "data.enc_label", "data.enc_generate", "data.enc_copy", "data.enc_copied",
             "data.enc_min", "data.enc_warning", "data.enc_download_btn", "data.enc_plain_btn", "data.enc_weak"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_encrypted_download_string_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _ENC_KEYS if not dicts.get(k, "").strip()] == []
    assert "{min}" in dicts["data.enc_min"]


def test_every_data_enc_key_the_code_uses_is_declared():
    used = set(re.findall(r'"(data\.enc_[a-z_]+)"', _HTML))
    assert used and used <= set(_ENC_KEYS)


def test_the_minimum_length_is_the_servers():
    assert f"const EXPORT_PASSPHRASE_MIN = {PASSPHRASE_MIN_LENGTH};" in _HTML


def test_the_generator_draws_from_the_crypto_source_and_never_from_math_random():
    age = (STATIC / "cabinet-age.js").read_text(encoding="utf-8")
    assert "crypto.getRandomValues(new Uint8Array(16))" in age
    assert "Math.random" not in _HTML


def test_the_passphrase_and_the_payload_key_are_never_stored_or_logged():
    for name in ("cabinet-age.js", "cabinet-consents.js"):
        source = (STATIC / name).read_text(encoding="utf-8")
        assert "localStorage" not in source and "sessionStorage" not in source and "console." not in source


def test_the_dialog_downloads_encrypted_through_the_route_and_keeps_the_plain_download_as_the_second_choice():
    body = _HTML[_HTML.index("async function downloadEncrypted"):_HTML.index("function cancelExportPin")]
    assert "authFetch(`${API}/api/user/export/encrypted`" in body and 'method: "POST"' in body
    assert 'credentials: "include"' in body and "JSON.stringify({ passphrase: _exportPassphrase })" in body
    assert "alek-export-" in body and ".zip.age" in body and "createObjectURL" in body
    dialog = _HTML[_HTML.index("function askExportPassphrase"):_HTML.index("function exportPassphraseChanged")]
    assert "closeModal(); downloadMyData()" in dialog and 'id="export-enc-btn" disabled' in dialog
    assert 'type="text"' in dialog                                    # the passphrase is shown, not masked
    assert "askExportPassphrase()" in _SHELL


def test_the_encrypted_download_keeps_the_passphrase_for_the_pin_retry_only_then_drops_it():
    body = _HTML[_HTML.index("async function downloadEncrypted"):_HTML.index("function cancelExportPin")]
    assert "res.status === 403 && !retried && await exportIsLocked(res)) { keep = true; askExportPin(); return; }" in body
    assert body.index("finally") < body.index("if (!keep) _exportPassphrase = null;")
    unlock = _HTML[_HTML.index("async function unlockForExport"):]
    unlock = unlock[:unlock.index("\n      }\n") + 8]
    assert "await downloadEncrypted(true)" in unlock and "_exportPassphrase = null" in unlock
    assert 'onclick="cancelExportPin()"' in _HTML
