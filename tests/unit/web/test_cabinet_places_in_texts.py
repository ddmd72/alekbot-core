"""Cabinet places named by texts resolve, both ways (guide drift C3): every `Cabinet -> Settings -> Connections -> Gmail`
chain in a user- or model-facing text lands on a real tab / group / row whose label, in that text's language, is what the
Cabinet shows, and every Cabinet tab and Settings row is explained by the capability catalog or listed with a reason.

Sources of truth:
- tabs: `src/web/static/cabinet.html` nav (`id="nav-<tab>"`, lines ~33-37); their labels `nav.*` in `LANG_DICT`
  (`src/web/static/cabinet-strings.js`), wired by the `I18N_SELECTORS` maps (`cabinet-shell.js`, `cabinet-settings.js`:
  `"#<element id>": "<key>"`).
- Settings groups: `<h2 class="c-glabel" id="settings-*-label">`; rows: each element of class `c-row` (a button, a link or
  the Deep-research switch row) with its `c-row-title` element, whose id names the label key through the same maps; a title
  without a key (Gmail) is a literal of the markup, the same in every language; the account row's title is the signed-in
  email (no label).
- texts: `src/utils/capabilities.py` (English), `src/locales/{en,uk,fr,es}.py`, `src/locales/user_guide/{en,uk,fr,es}.py`,
  scanned as runtime strings (not source), so a sentence split across source lines is one string.

Grammar of a chain: an anchor (the language's word for the Cabinet, or a tab label) followed by the arrow and items
separated by the arrow. An item is a "quoted" phrase or an unquoted run up to `,` `.` `:` `;` `)` `*` a quote or the end
of the line. Resolution: [Cabinet] -> tab -> (group ->) row -> sub-elements. The sub-elements (a button, a field, a
Memory-tab section) are matched against ANY `LANG_DICT` value of that language, since the page gives them no registry.
Excluded by construction, not listed: arrows not starting at an anchor (`search -> read -> send`, `{before} -> {after}`).
"""
import html
import importlib
import json
import re
from dataclasses import fields, is_dataclass
from typing import Any, Iterator

import pytest

from src.utils.capabilities import _GUIDE
from tests.unit.web.cabinet_source import STATIC
from tests.unit.web.test_cabinet_external_workers_page import _dict as _raw_dict

LANGS = ("en", "uk", "fr", "es")
_CABINET_WORD = {"en": "Cabinet", "uk": "Кабінет", "fr": "Cabinet", "es": "Cabinet"}
_SHELL = (STATIC / "cabinet.html").read_text(encoding="utf-8")
_SETTINGS_HTML = _SHELL[_SHELL.index('id="section-settings"'):]
_SETTINGS_HTML = _SETTINGS_HTML[:_SETTINGS_HTML.index("</section>")]

# Rows the catalog need not mention, each with the reason. Keep it small.
SELF_EXPLANATORY = {
    "srow-account": "the account row is the signed-in email; its only content is Log out",
    "admin-entry-row": "owner-only Administration area, not a user setting",
}


def _norm(text: str) -> str:
    return html.unescape(text).replace("’", "'").strip()


def _dict(lang: str) -> dict:
    return {k: _norm(json.loads('"' + v + '"')) for k, v in _raw_dict(lang).items()}


def _selectors() -> dict:
    found: dict = {}
    for path in sorted(STATIC.glob("cabinet*.js")):
        found.update(re.findall(r'"#([A-Za-z0-9_-]+)":\s*"([a-z_.0-9]+)"', path.read_text(encoding="utf-8")))
    return found


_SEL = _selectors()


def _label(lang: str, element_id: str, literal: str) -> str | None:
    key = _SEL.get(element_id)
    if key:
        return _dict(lang)[key]
    return _norm(literal) if literal else None


def _model() -> dict:
    tabs = {}
    for tab in re.findall(r'<button[^>]*class="c-nav-item" id="nav-([a-z]+)"', _SHELL):
        tabs[tab] = {lang: _dict(lang)[_SEL[f"nav-{tab}"]] for lang in LANGS}
    groups: dict = {}   # group id -> {lang: label}
    rows: dict = {}     # row id -> {"group": gid, "labels": {lang: label or None}}
    tokens = re.finditer(
        r'<h2 class="c-glabel" id="settings-([a-z]+)-label">|<h2 class="c-glabel" id="(admin-entry)-label">'
        r'|<(?:button|a|div)\b[^>]*class="c-row"[^>]*>', _SETTINGS_HTML)
    current = ""
    for m in tokens:
        if m.group(1) or m.group(2):
            current = m.group(1) or m.group(2)
            eid = f"settings-{current}-label" if m.group(1) else "admin-entry-label"
            groups[current] = {lang: _label(lang, eid, "") for lang in LANGS}
            continue
        tag = m.group(0)
        tail = _SETTINGS_HTML[m.end():m.end() + 700]
        row_id = (re.search(r'\bid="([^"]+)"', tag) or re.search(r'for="([^"]+)"', tail)).group(1)
        title = re.search(r'<[a-z]+ ([^>]*class="c-row-title"[^>]*)>(?:<span id="([^"]+)">)?([^<]*)', tail)
        own_id = re.search(r'\bid="([^"]+)"', title.group(1)) if title else None
        title_id = (own_id.group(1) if own_id else (title.group(2) or "")) if title else ""
        literal = title.group(3) if title else ""
        rows[row_id] = {"group": current, "labels": {lang: _label(lang, title_id, literal) for lang in LANGS}}
    return {"tabs": tabs, "groups": groups, "rows": rows}


MODEL = _model()


# ---------------------------------------------------------------------------------------------------- the model

def test_the_model_of_the_cabinet_is_read_from_the_markup():
    tabs, groups, rows = MODEL["tabs"], MODEL["groups"], MODEL["rows"]
    assert set(tabs) == {"home", "memory", "inbox", "drives", "reminders", "settings"}
    assert tabs["settings"]["en"] == "Settings" and tabs["settings"]["uk"] == "Налаштування"
    assert tabs["inbox"]["en"] == "Inbox" and tabs["inbox"]["uk"] == "Вхідні"
    assert {g for g in groups} >= {"account", "profile", "connections", "security", "voice", "more"}
    assert groups["connections"]["en"] == "Connections" and groups["connections"]["uk"] == "Підключення"
    assert rows["srow-mail"]["labels"]["en"] == "Gmail" and rows["srow-mail"]["group"] == "connections"
    assert rows["srow-team"]["labels"]["en"] == "Team" and rows["srow-team"]["group"] == "more"
    assert rows["srow-pin"]["labels"]["fr"] and len(rows) >= 18
    missing = [(rid, lang) for rid, r in rows.items() for lang in LANGS
               if r["labels"][lang] is None and rid not in SELF_EXPLANATORY]
    assert not missing


# ---------------------------------------------------------------------------------------------------- the texts

def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif is_dataclass(value) and not isinstance(value, type):
        for f in fields(value):
            yield from _strings(getattr(value, f.name))
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _strings(item)


def _sources() -> list:
    out = [("en", "src/utils/capabilities.py", [_GUIDE])]
    for lang in LANGS:
        mod = importlib.import_module(f"src.locales.{lang}")
        values = [v for name, v in vars(mod).items() if name.isupper() and not name.startswith("_")]
        out.append((lang, f"src/locales/{lang}.py", list(_strings(values))))
        guide = importlib.import_module(f"src.locales.user_guide.{lang}")
        values = [v for name, v in vars(guide).items() if not name.startswith("__")]
        out.append((lang, f"src/locales/user_guide/{lang}.py", list(_strings(values))))
    return out


_ITEM = re.compile(r'\s*(?:"([^"]+)"|([^\s→",.:;)*`(][^→",.:;)*`(\n]*?)(?=\s*(?:→|[,.:;)*"`(\n]|$)))', re.S)
_ARROW = re.compile(r"\s*→")


def _chains(lang: str, text: str) -> list:
    anchors = [_CABINET_WORD[lang]] + [MODEL["tabs"][t][lang] for t in MODEL["tabs"]]
    start = re.compile(r"(?<![\w])(" + "|".join(re.escape(a) for a in sorted(set(anchors), key=len, reverse=True)) + r")\s*→")
    chains, pos = [], 0
    while True:
        m = start.search(text, pos)
        if not m:
            return chains
        items, at = [_norm(m.group(1))], m.end()
        while True:
            item = _ITEM.match(text, at)
            if not item:
                break
            items.append(_norm(item.group(1) or item.group(2)))
            at = item.end()
            arrow = _ARROW.match(text, at)
            if not arrow:
                break
            at = arrow.end()
        chains.append(items)
        pos = max(at, m.end())


def _resolve(lang: str, chain: list) -> str | None:
    """None when the chain resolves, else the step that does not."""
    steps = list(chain)
    if steps[0] == _CABINET_WORD[lang]:
        steps = steps[1:]
    tabs = {v[lang]: t for t, v in MODEL["tabs"].items()}
    if not steps or steps[0] not in tabs:
        return steps[0] if steps else "(empty)"
    tab, rest = tabs[steps[0]], steps[1:]
    if tab == "settings" and rest:
        groups = {v[lang]: g for g, v in MODEL["groups"].items()}
        rows: dict = {}
        for r in MODEL["rows"].values():
            if r["labels"][lang]:
                rows.setdefault(r["labels"][lang], []).append(r["group"])
        group = None
        if rest[0] in groups:
            group, rest = groups[rest[0]], rest[1:]
        if rest:
            if rest[0] not in rows or (group and group not in rows[rest[0]]):
                return rest[0]
            rest = rest[1:]
    known = set(_dict(lang).values())
    for step in rest:
        if step not in known:
            return step
    return None


_CASES = [(lang, where, chain) for lang, where, texts in _sources() for text in texts for chain in _chains(lang, text)]


def test_the_scan_finds_the_known_paths_and_takes_no_arrow_inside_a_sentence_for_one():
    found = {(where, " > ".join(chain)) for _, where, chain in _CASES}
    assert ("src/utils/capabilities.py", "Cabinet > Settings > Connections > Gmail") in found
    assert ("src/utils/capabilities.py", "Cabinet > Settings > More > Data & privacy > Download my data") in found
    assert any(where == "src/locales/uk.py" for _, where, _ in _CASES)
    assert not any("{before}" in " ".join(chain) for _, _, chain in _CASES)
    assert len(_CASES) > 15


@pytest.mark.parametrize("lang,where,chain", _CASES, ids=[f"{w}:{' > '.join(c)}" for _, w, c in _CASES])
def test_every_cabinet_path_in_a_text_resolves_in_its_language(lang, where, chain):
    bad = _resolve(lang, chain)
    assert bad is None, f"{where} ({lang}): {' -> '.join(chain)} - step '{bad}' is not in the Cabinet"


# ---------------------------------------------------------------------------------------------------- the reverse

@pytest.mark.parametrize("tab", sorted(MODEL["tabs"]))
def test_every_cabinet_tab_is_named_in_the_catalog(tab):
    label = MODEL["tabs"][tab]["en"]
    assert label in _GUIDE, f"tab {label!r} is not mentioned in capabilities.py _GUIDE"


@pytest.mark.parametrize("row_id", sorted(MODEL["rows"]))
def test_every_settings_row_is_in_the_catalog_or_self_explanatory(row_id):
    if row_id in SELF_EXPLANATORY:
        assert SELF_EXPLANATORY[row_id].strip()
        return
    label = MODEL["rows"][row_id]["labels"]["en"]
    assert label in _GUIDE, f"Settings row {label!r} ({row_id}) is not in capabilities.py _GUIDE"


def test_self_explanatory_names_only_real_rows():
    assert set(SELF_EXPLANATORY) <= set(MODEL["rows"])


# ---------------------------------------------------------------------------------------------------- foreign tab labels

_TAB_WORD = {"uk": r"вкладк\w+", "fr": r"onglet", "es": r"pestaña"}


def _foreign_tab_labels(lang: str, text: str) -> list:
    """A tab named by its English label where the language's Cabinet shows another one: the label after the word for
    'tab' (вкладка / onglet / pestaña), or an English tab label in quotes. Buttons ('Edit') are not checked: a bare
    English word in a sentence cannot be told from a deliberate English term without false positives."""
    own = {v[lang] for v in MODEL["tabs"].values()}
    foreign = {v["en"] for v in MODEL["tabs"].values()} - own
    found = [w for w in re.findall(_TAB_WORD[lang] + r"\s+[\"«“]?([^\s\"»”:;,.)]+)", text, re.I) if w in foreign]
    found += [q for q in re.findall(r'["«“]([^"»”]+)["»”]', text) if q in foreign]
    return found


def test_no_text_names_a_tab_by_the_english_label_in_another_language():
    bad = [(where, w) for lang, where, texts in _sources() if lang != "en" for text in texts
           for w in _foreign_tab_labels(lang, text)]
    assert not bad, bad
    # the check sees the class it targets
    assert _foreign_tab_labels("fr", "dans l'onglet Memory : supprime") == ["Memory"]
    assert _foreign_tab_labels("uk", "вкладка Пам’ять") == []
