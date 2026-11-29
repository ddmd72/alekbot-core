"""Every drive-index string of the Cabinet exists in en/uk/fr/es (USER_DRIVE_INDEXING_RFC §6, §17.7)."""
import re

import pytest

from src.domain.drive_index import ErrorCategory
from tests.unit.web.cabinet_source import cabinet_source

LANGS = ("en", "uk", "fr", "es")
NEW_KEYS = (
    "drive.index_title", "drive.index_disclosure", "drive.index_off_confirm", "drive.needs_reconnect",
    "drive.reconnect_hint", "drive.reconnect", "drive.index_searchable",
    "drive.index_pending", "drive.index_failed", "drive.index_building", "drive.index_full",
    "drive.index_last_sync", "drive.index_never", "drive.index_problem", "toast.drive_index_on",
    "toast.drive_index_off", "toast.drive_index_failed",
    *(f"drive.err.{c.value}" for c in ErrorCategory),
)


def _dicts():
    html = cabinet_source()
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", html, re.S).group(1)
    out = {}
    for lang in LANGS:
        block = re.search(rf"\n        {lang}: \{{(.*?)\n        \}},", body, re.S).group(1)
        out[lang] = dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))
    return html, out


def test_parser_reads_existing_keys():
    _, dicts = _dicts()
    for lang in LANGS:
        assert dicts[lang].get("platform.drive_title"), lang


@pytest.mark.parametrize("lang", LANGS)
def test_every_new_key_in_every_language(lang):
    _, dicts = _dicts()
    missing = [k for k in NEW_KEYS if not dicts[lang].get(k)]
    assert missing == []


def test_translations_are_not_copies_of_english():
    _, dicts = _dicts()
    for lang in ("uk", "fr", "es"):
        same = [k for k in NEW_KEYS if dicts[lang][k] == dicts["en"][k]]
        assert same == [], lang


def test_every_drive_key_the_page_uses_exists():
    html, dicts = _dicts()
    used = set(re.findall(r'\bt\("((?:drive\.|toast\.drive)[\w.]*)"\)', html))
    assert used and all(k in dicts[lang] for lang in LANGS for k in used), sorted(used)


def test_error_categories_match_the_domain():
    html, _ = _dicts()
    shown = re.search(r"const DRIVE_ERROR_CATEGORIES = \[(.*?)\];", html).group(1)
    assert sorted(re.findall(r'"(\w+)"', shown)) == sorted(c.value for c in ErrorCategory)


# Every clause §6 requires, per language: what is copied (names, text, vectors), excerpts to the model,
# 30 days of telemetry, model-read scans, deletion on off, excerpts kept in chat, and the deletion of the index and
# the transcripts 24 hours after a disconnect or lost access (owner decision, decisions/consent_records_and_legal_pages.md;
# it replaces the 30-day keep, whose promise must be gone: RETIRED_FRAGMENTS).
DISCLOSURE_FRAGMENTS = {
    "en": ("names", "text it extracts", "search vectors", "AI model", "30 days", "Scans", "PDF",
           "deletes the index", "conversation", "transcripts are deleted 24 hours after", "disconnect", "lost access"),
    "uk": ("назви", "текст", "пошукові вектори", "ШІ-моделі", "30 днів", "Скани", "PDF", "видаляє індекс",
           "розмові", "розшифровки видаляються через 24 години", "відключення", "втрати доступу"),
    "fr": ("noms", "texte", "vecteurs de recherche", "modèle d'IA", "30 jours", "scans", "PDF",
           "supprime l'index", "conversation", "transcriptions sont supprimés 24 heures après", "déconnexion",
           "perte d'accès"),
    "es": ("nombres", "texto", "vectores de búsqueda", "modelo de IA", "30 días", "escaneos", "PDF",
           "borra el índice", "conversación", "transcripciones se borran 24 horas después", "desconexión",
           "perder el acceso"),
}
RETIRED_FRAGMENTS = {
    "en": ("about 30 days", "is kept"), "uk": ("близько 30 днів", "зберігається близько"),
    "fr": ("environ 30 jours", "est conservé"), "es": ("unos 30 días", "se conserva"),
}


@pytest.mark.parametrize("lang", LANGS)
def test_disclosure_says_what_rfc_6_requires(lang):
    _, dicts = _dicts()
    text = dicts[lang]["drive.index_disclosure"]
    missing = [f for f in DISCLOSURE_FRAGMENTS[lang] if f not in text]
    assert missing == []
    retired = [f for f in RETIRED_FRAGMENTS[lang] if f in text]
    assert retired == []

