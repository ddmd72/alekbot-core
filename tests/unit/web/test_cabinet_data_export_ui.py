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
    assert 'class="c-btn c-sec"' in button and 'onclick="downloadMyData()"' in button and "style=" not in button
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
