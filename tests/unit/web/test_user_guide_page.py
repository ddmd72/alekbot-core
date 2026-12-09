"""The user guide page (`/cabinet/help/guide`, `src/web/static/user_guide.html`) and its content route: the page is
served revalidated, the content route answers every registered language and English for an unknown code, the script
builds DOM nodes (never an HTML string), has a renderer for every block kind of the domain model, and the Cabinet
Home links to the page with its own language."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.domain import user_guide as model
from src.locales.user_guide import available_languages, guide_for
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
    assert len(kinds) == 9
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


# ── The docs-centre page (USER_GUIDE_DOCS_CENTRE_RFC §5-§6) ──

def test_the_router_handles_a_section_and_a_subsection_hash():
    body = _SCRIPT[_SCRIPT.index("function route()"):_SCRIPT.index("// ── The drawer")]
    assert "location.hash" in body and 'split("/")' in body
    assert "SECTIONS[sectionId]" in body and "viewHome()" in body
    assert '"sub-" + known' in body


def test_chrome_placeholders_are_substituted_and_labels_come_from_the_json():
    assert 'fill(chrome.found, { n: hits.length })' in _SCRIPT
    assert 'fill(chrome.nothing_found, { q: query })' in _SCRIPT
    for key in ("in_short", "start_here", "i_want", "all_sections", "on_this_page", "common_commands", "expand_all",
                "collapse_all", "previous", "next", "quick_answer", "ask_bot", "copy_question", "try_shorter", "home", "lead"):
        assert f"chrome.{key}" in _SCRIPT, key


def test_the_page_holds_no_label_of_its_own():
    for label in ("In short", "Start here", "I want to", "On this page", "Common commands", "Коротко", "Почни тут"):
        assert label not in _PAGE, label
    assert "GROUPS" not in _SCRIPT


# The search functions sit between two markers and touch no DOM, so node can run them.
_CORE = _SCRIPT[_SCRIPT.index("// <search-core>"):_SCRIPT.index("// </search-core>")]


def _run_core(expression: str):
    script = f"const core = new Function({json.dumps(_CORE + '; return {norm, stems, rank, matchUnit, blockText};')})();\n" \
             f"process.stdout.write(JSON.stringify({expression}));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_the_search_region_is_pure():
    assert "document" not in _CORE and "window" not in _CORE and "GUIDE" not in _CORE


_INDEX = [
    {"to": "a/x", "title": "Ключові слова проєкту", "text": "Опис без збігу."},
    {"to": "b/y", "title": "Plain heading", "text": "A reminder fires on Sunday. The reminder repeats."},
    {"to": "c", "title": "Commands", "text": "$new starts a fresh chat. $help lists commands."},
    {"to": "d", "title": "Other", "text": "Remind me: nothing about weekly runs, only a reminder."},
    {"to": "e", "title": "Reminders", "text": "No body match here."},
]


def _hits(query: str) -> list[str]:
    return [h["u"]["to"] for h in _run_core(f"core.rank({json.dumps(_INDEX)}, {json.dumps(query)}).hits")]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_inflected_and_prefix_forms_meet():
    assert _hits("проєкт") == ["a/x"]
    assert "b/y" in _hits("reminders")
    assert _hits("Reminder's") == _hits("reminder")  # apostrophes fold, case folds


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_stems_drop_two_letters_from_long_words_and_one_from_four_letter_words():
    assert _run_core('core.stems("projects chat a $new")') == ["projec", "cha", "$ne"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_every_word_must_match():
    assert _hits("reminder sunday") == ["b/y"]
    assert _hits("reminder zzzz") == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_title_hit_outranks_a_body_only_hit():
    assert _hits("reminder")[0] == "e"
    assert set(_hits("reminder")) == {"b/y", "d", "e"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_command_is_found_by_its_dollar_name():
    assert _hits("$new") == ["c"]


# ── A section made of parts (Projects): the section opens its first part, a part, a subsection inside a part ──

_ROUTE_CORE = _SCRIPT[_SCRIPT.index("// <route-core>"):_SCRIPT.index("// </route-core>")]


def _run_route_core(expression: str):
    script = f"const core = new Function({json.dumps(_ROUTE_CORE + '; return {isTabbed, placeIn};')})();\n" \
             f"const guide = {json.dumps(model.guide_to_dict(guide_for('en')), ensure_ascii=False)};\n" \
             "const section = (id) => guide.sections.find((s) => s.id === id);\n" \
             f"process.stdout.write(JSON.stringify({expression}));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_the_route_region_is_pure():
    assert "document" not in _ROUTE_CORE and "window" not in _ROUTE_CORE and "GUIDE" not in _ROUTE_CORE


def test_the_router_handles_a_part_hash():
    body = _SCRIPT[_SCRIPT.index("function route()"):_SCRIPT.index("// ── The drawer")]
    assert "isTabbed(section)" in body and "placeIn(section, subId)" in body
    assert "viewPart(section, place.part)" in body
    assert '"sub-" + place.sub' in body


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_section_address_and_an_unknown_place_open_how_it_works_and_the_landing_is_gone():
    def run(place_id: str):
        return _run_route_core(f'(() => {{ const p = core.placeIn(section("projects"), {json.dumps(place_id)}); '
                               "return [p.part && p.part.id, p.sub]; })()")

    assert run("") == ["how", ""]          # `#projects`, the address `$project help` sends
    assert run("rule") == ["how", ""]      # an address that names no part or subsection
    assert run("how") == ["how", ""]
    assert run("manager") == ["how", "manager"]
    assert run("before") == ["start", "before"]
    assert run("say") == ["say", ""]
    assert run("brief") == ["say", "brief"]
    assert run("modes") == ["how", "modes"]
    assert _run_route_core('[core.isTabbed(section("projects")), core.isTabbed(section("memory")), '
                           'core.isTabbed(section("why"))]') == [True, False, False]
    route = _SCRIPT[_SCRIPT.index("function route()"):_SCRIPT.index("// ── The drawer")]
    assert "viewPart(section, place.part)" in route
    assert "viewLanding" not in _SCRIPT and '"tiles"' not in _SCRIPT
    part = _SCRIPT[_SCRIPT.index("function viewPart"):_SCRIPT.index("function viewSection")]
    assert "shortBox(section)" in part and "ruleBox(section)" in part


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_search_indexes_a_subsections_more_and_the_mode_grid():
    sub = {"blocks": [{"kind": "paragraph", "text": "Lead words"}],
           "more": [{"kind": "paragraph", "text": "Folded **words**"}]}
    grid = {"kind": "mode_grid", "title": "T", "rows": ["R1", "R2"], "columns": ["C1", "C2"], "note": "N",
            "cells": [{"mode": f"m-{i}", "title": f"Cell {i}", "text": f"Text {i}"} for i in range(4)]}
    script = f"const core = new Function({json.dumps(_CORE + '; return {subText, blockText};')})();\n" \
             f"process.stdout.write(JSON.stringify([core.subText({json.dumps(sub)}), " \
             f"core.blockText({json.dumps(grid)})]));"
    text, grid_text = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                                                check=True).stdout)
    assert "Lead words" in text and "Folded words" in text
    assert all(f"m-{i}" in grid_text and f"Text {i}" in grid_text for i in range(4))


def test_a_section_reads_like_a_part_open_cards_and_its_tails_under_more():
    body = _SCRIPT[_SCRIPT.index("function viewSection"):_SCRIPT.index("// Scroll-spy")]
    assert "appendMore(panel, section.more)" in body and "subCard(" in body
    assert "details.row" not in _SCRIPT and "subRow" not in _SCRIPT
    route = _SCRIPT[_SCRIPT.index("function route()"):_SCRIPT.index("// ── The drawer")]
    known = route[route.index('"sub-" + known'):]
    assert 'querySelectorAll("details.more")' in known[:known.index("}")]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_search_indexes_a_sections_intro_its_more_and_its_summary():
    section = {"summary": "Short **words**", "blocks": [{"kind": "paragraph", "text": "Intro words"}],
               "more": [{"kind": "bullets", "items": ["Folded item"]}]}
    script = f"const core = new Function({json.dumps(_CORE + '; return {introText};')})();\n" \
             f"process.stdout.write(JSON.stringify(core.introText({json.dumps(section)})));"
    text = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                                     check=True).stdout)
    assert "Intro words" in text and "Folded item" in text and "Short words" in text


def test_the_more_toggle_and_the_signal_card_link_take_their_labels_from_the_json():
    for key in ("more", "less"):
        assert f"chrome.{key}" in _SCRIPT, key
    assert "card.to" in _SCRIPT[_SCRIPT.index("function renderSignalCards"):_SCRIPT.index("function renderCommandList")]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_rule_box_shows_its_bold_lead_and_folds_the_rest_behind_more():
    start = _SCRIPT.index("function boldLead")
    lead_fn = _SCRIPT[start:_SCRIPT.index("\n      }\n", start) + len("\n      }")]
    script = f"{lead_fn}\nprocess.stdout.write(JSON.stringify([boldLead('**Say it.** Then wait.\\nMore.'), " \
             f"boldLead('No bold here'), boldLead('**Only bold**')]));"
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                                    check=True).stdout)
    assert out == [{"lead": "**Say it.**", "rest": "Then wait.\nMore."}, None, None]
    rule = _SCRIPT[_SCRIPT.index("function ruleBox"):_SCRIPT.index("function setTabs")]
    assert 'rich("p", "", split.lead)' in rule and "split.rest" in rule and "appendMore(box" in rule
