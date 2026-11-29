"""The Cabinet's consent screens (decisions/consent_records_and_legal_pages.md): their strings in all four languages,
the Settings row and its body, the asset registration, and the sheets' wiring into the connect clicks."""
import re

import pytest

from src.web.user_cabinet_app import CABINET_ASSETS
from tests.unit.web.cabinet_source import STATIC, cabinet_source
from tests.unit.web.test_cabinet_disclosure_collapsed import LANGS, _dicts

_HTML = cabinet_source()
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_DYNAMIC = {"consent.kind_"}      # the prefix the Settings body completes with each kind the server lists
_USED = sorted(set(re.findall(r'"(consent\.[a-z_0-9]+)"', _HTML)) - _DYNAMIC     # the sheets complete the per-consent keys in code
               | {f"consent.mail_b{n}" for n in (1, 2, 3, 4)} | {f"consent.drive_b{n}" for n in (1, 2, 3)}
               | {"consent.mail_title", "consent.drive_title"}
               | {"consent.kind_terms", "consent.kind_mail", "consent.kind_drive"})


@pytest.mark.parametrize("lang", LANGS)
def test_every_consent_string_the_page_uses_exists_in_every_language(lang):
    dicts = _dicts()[lang]
    assert [k for k in _USED if not dicts.get(k, "").strip()] == []


@pytest.mark.parametrize("lang", LANGS)
def test_the_sheets_say_24_hours_and_the_disclosure_no_longer_promises_30_days(lang):
    dicts = _dicts()[lang]
    assert "24" in dicts["consent.mail_b4"] and "24" in dicts["consent.drive_b3"]
    assert "24" in dicts["drive.index_disclosure"]
    assert "{date}" in dicts["consent.accepted_on"]


def test_the_consent_script_is_served_and_loaded_after_the_scripts_it_uses():
    assert CABINET_ASSETS["cabinet-consents.js"] == "application/javascript"
    order = re.findall(r'<script src="/cabinet/assets/([^"]+)"', _SHELL)
    assert order.count("cabinet-consents.js") == 1
    assert order.index("cabinet-consents.js") > order.index("cabinet-settings.js")


def test_data_and_privacy_is_a_settings_row_whose_body_takes_actions():
    assert re.search(r'SETTINGS_ROWS = \[[^\]]*"data"', _HTML)
    assert 'id="srow-data"' in _SHELL and 'id="srow-data-body"' in _SHELL
    body = _SHELL[_SHELL.index('id="srow-data-body"'):]
    body = body[:body.index("</div>\n              </div>")]
    assert 'id="data-actions"' in body and "privacy@alekbot.app" in body
    assert 'href="/privacy"' in body and 'href="/terms"' in body


def test_the_connect_clicks_open_the_sheets_and_the_address_opens_one():
    assert 'connectWithConsent("drive", `/auth/connect/${encodeURIComponent(kind)}?intent=add`)' in _HTML
    assert "connectWithConsent(consent, link.getAttribute" in _HTML
    assert "consentForConnector(connector.kind)" in _HTML
    assert 'qs.get("consent")' in _HTML and "transcribe=1" in _HTML
