"""The user guide page (`/cabinet/help/guide`, `src/web/static/user_guide.html`) and its content route: the page is
served revalidated, the content route answers every registered language and English for an unknown code, the script
builds DOM nodes (never an HTML string), has a renderer for every block kind of the domain model, and the Cabinet
Home links to the page with its own language."""
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.domain import user_guide as model
from src.locales.user_guide import available_languages
from tests.unit.web.test_cabinet_external_workers_page import LANGS, _SHELL_JS, _dict
from tests.unit.web.test_user_cabinet_app import _app

_STATIC = Path(__file__).resolve().parents[3] / "src" / "web" / "static"
_PAGE = (_STATIC / "user_guide.html").read_text(encoding="utf-8")
_SCRIPT = _PAGE[_PAGE.index("<script>"):]
_MARKUP = _PAGE[:_PAGE.index("<script>")]
_CABINET_HTML = (_STATIC / "cabinet.html").read_text(encoding="utf-8")


def _client_app():
    return _app(email_indexing_service=MagicMock(), email_job_repo=MagicMock(),
                task_queue=MagicMock(), oauth_credentials_port=MagicMock())


def _kinds() -> set[str]:
    return {cls.kind for cls in vars(model).values() if isinstance(cls, type) and "kind" in getattr(cls, "__dict__", {})}


async def test_the_page_is_served_and_revalidated():
    resp = await _client_app().test_client().get("/cabinet/help/guide?lang=uk")
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "no-cache"
    assert await resp.get_data() == _PAGE.encode("utf-8")


@pytest.mark.parametrize("lang", available_languages())
async def test_the_content_route_serves_each_registered_language(lang):
    resp = await _client_app().test_client().get(f"/cabinet/help/guide/content?lang={lang}")
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "no-cache"
    body = await resp.get_json()
    assert body["language"] == lang
    assert [s["id"] for s in body["sections"]] == list(model.SECTION_IDS)


async def test_an_unknown_or_missing_language_gets_english():
    client = _client_app().test_client()
    for url in ("/cabinet/help/guide/content?lang=zz", "/cabinet/help/guide/content"):
        resp = await client.get(url)
        assert (await resp.get_json())["language"] == "en"


def test_the_script_builds_nodes_and_loads_nothing_from_outside():
    assert "innerHTML" not in _SCRIPT and "insertAdjacentHTML" not in _SCRIPT and "document.write" not in _SCRIPT
    assert not re.search(r"""(?:src|href)\s*=\s*["']https?://|url\(\s*["']?https?://|@import""", _MARKUP)
    assert "fonts.googleapis" not in _PAGE


def test_every_block_kind_of_the_model_has_a_renderer():
    kinds = _kinds()
    assert len(kinds) == 8
    table = _SCRIPT[_SCRIPT.index("const RENDERERS = {"):]
    table = table[:table.index("};")]
    assert set(re.findall(r'"(\w+)":', table)) == kinds


def test_the_language_comes_from_the_query_then_the_phone_then_english():
    body = _SCRIPT[_SCRIPT.index("function pickLanguage"):_SCRIPT.index("const LANG = ")]
    assert body.index('get("lang")') < body.index("navigator.language") < body.index('"en"')


def test_the_page_has_light_and_dark_tokens_and_a_phone_viewport():
    assert "prefers-color-scheme: dark" in _MARKUP
    assert 'content="width=device-width, initial-scale=1, viewport-fit=cover"' in _MARKUP


def test_the_cabinet_home_links_to_the_guide_with_its_language():
    assert 'id="home-guide"' in _CABINET_HTML
    assert _CABINET_HTML.index('id="home-tile-settings"') < _CABINET_HTML.index('id="home-guide"')
    assert "/cabinet/help/guide?lang=${encodeURIComponent(_currentLang)}" in _SHELL_JS
    for sel, key in (("#home-guide-title", "home.guide_title"), ("#home-guide-sub", "home.guide_sub")):
        assert re.search(re.escape(f'"{sel}"') + r":\s*" + re.escape(f'"{key}"'), _SHELL_JS)
        assert f'id="{sel[1:]}"' in _CABINET_HTML
    for lang in LANGS:
        assert _dict(lang)["home.guide_title"] and _dict(lang)["home.guide_sub"], lang
