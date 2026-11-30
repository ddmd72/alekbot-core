"""Cabinet messages, dialogs and modal texts come from LANG_DICT in all four UI languages.

A literal English string in a toast, a confirm, a modal title or a button state shows English inside a page the user
reads in another language. The guard reads every Cabinet script for those call shapes; the key checks cover the keys
that replaced the literals.
"""
import re

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source

LANGS = ("en", "uk", "fr", "es")
NEW_KEYS = (
    "toast.login_first", "toast.facts_load_failed", "toast.search_failed",
    "memory.delete_confirm_body", "memory.delete_fact", "memory.deleting", "toast.fact_changed", "toast.fact_deleted",
    "toast.delete_failed", "memory.current_version", "memory.correct_version", "memory.correct_placeholder",
    "memory.copy_correction", "memory.correct_fact", "toast.enter_correction", "memory.correct_message",
    "toast.correction_copied", "toast.settings_load_failed", "toast.dr_two_pass", "toast.dr_single_pass",
    "toast.dr_save_failed", "toast.tz_enter", "toast.tz_invalid", "toast.location_saved", "toast.location_save_failed",
    "toast.link_failed", "toast.enter_platform_id", "toast.platform_linked", "confirm.disconnect_platform",
    "toast.platform_disconnected", "toast.disconnect_failed", "toast.scope_mail", "toast.scope_tasks",
    "toast.scope_generic", "platform.integration", "toast.platform_connected", "toast.connect_other_account",
    "toast.connect_error", "toast.auto_index_on", "toast.auto_index_off", "toast.auto_index_save_failed",
    "gmail.coverage", "gmail.coverage_up_to", "gmail.not_indexed", "gmail.delete_data", "gmail.index_title",
    "gmail.index_mode", "gmail.mode_incremental", "gmail.mode_backfill", "gmail.backfill_until", "gmail.max_pages",
    "gmail.max_pages_hint", "gmail.start_indexing", "gmail.starting", "toast.backfill_date_needed",
    "toast.indexing_started", "toast.error_detail", "toast.indexing_done", "gmail.cancel_confirm", "gmail.canceling",
    "toast.indexing_canceled", "toast.cancel_failed", "gmail.delete_data_confirm", "toast.data_deleted",
)
# The same word is the right translation there.
SAME_AS_ENGLISH = {("es", "toast.error_detail")}

LITERAL_UI_TEXT = (
    re.compile(r"showToast\(\s*[\"'`][A-Za-z]"),
    re.compile(r"showToast\([^;]*\|\|\s*[\"'`][A-Za-z]"),
    re.compile(r"confirm\(\s*[\"'`]"),
    re.compile(r"renderModal\(\s*\"[\w-]+\",\s*[\"'`]"),
    re.compile(r"\.textContent\s*=\s*[\"'`][A-Za-z]"),
    re.compile(r"toLocale\w*String\(\s*[\"']en"),
)


def _dicts():
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", cabinet_source(), re.S).group(1)
    out = {}
    for lang in LANGS:
        block = re.search(rf"\n        {lang}: \{{(.*?)\n        \}},", body, re.S).group(1)
        out[lang] = dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))
    return out


@pytest.mark.parametrize("lang", LANGS)
def test_every_new_key_in_every_language(lang):
    dicts = _dicts()
    assert [k for k in NEW_KEYS if not dicts[lang].get(k)] == []


def test_translations_are_not_copies_of_english():
    dicts = _dicts()
    same = [(lang, k) for lang in LANGS[1:] for k in NEW_KEYS
            if dicts[lang][k] == dicts["en"][k] and (lang, k) not in SAME_AS_ENGLISH]
    assert same == []


def test_placeholders_match_english():
    dicts = _dicts()
    slots = lambda s: sorted(re.findall(r"\{\w+\}", s))  # noqa: E731
    wrong = [(lang, k) for lang in LANGS[1:] for k in NEW_KEYS if slots(dicts[lang][k]) != slots(dicts["en"][k])]
    assert wrong == []


def test_every_new_key_is_used_by_a_script():
    scripts = "".join(p.read_text(encoding="utf-8") for p in STATIC.glob("cabinet-*.js") if p.name != "cabinet-strings.js")
    assert [k for k in NEW_KEYS if f'"{k}"' not in scripts] == []


@pytest.mark.parametrize("script", sorted(p.name for p in STATIC.glob("cabinet-*.js") if p.name != "cabinet-strings.js"))
def test_no_literal_ui_text(script):
    text = (STATIC / script).read_text(encoding="utf-8")
    hits = [(text.count("\n", 0, m.start()) + 1, m.group(0)) for rx in LITERAL_UI_TEXT for m in rx.finditer(text)]
    assert hits == []
