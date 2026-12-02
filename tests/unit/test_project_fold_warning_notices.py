"""The project fold's owner notices (PROJECT_CHANNELS_RFC §5.5): every line of the warnings notice is a UI string of
src/locales in all four languages, and what the code passes for it matches the string's placeholders."""
import ast
import json
import re
from pathlib import Path
from typing import Dict, List, Set

import pytest

from src.domain.ui_messages import UIMessage
from src.locales import en, es, fr, uk
from src.services.project_fold_task import _read_skip_warning, _skip_warning

_KEYS = [m for m in UIMessage if m.name.startswith("PROJECT_FOLD_WARN_")]
_LOCALES = {"en": en.UI_STRINGS, "uk": uk.UI_STRINGS, "fr": fr.UI_STRINGS, "es": es.UI_STRINGS}
_SRC = Path(__file__).resolve().parents[2] / "src"


def _placeholders(text: str) -> Set[str]:
    return set(re.findall(r"{(\w+)}", text))


def _call_fields() -> Dict[str, List[Set[str]]]:
    """For each warning key, the keyword names of every call site that passes it (`warning(...)` in the domain,
    `_skip_warning(...)` in the fold task)."""
    found: Dict[str, List[Set[str]]] = {}
    for rel in ("domain/project_fold.py", "domain/project_registry.py", "services/project_fold_task.py"):
        for node in ast.walk(ast.parse((_SRC / rel).read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("warning", "_skip_warning")):
                continue
            keys = {a.attr for a in ast.walk(node) if isinstance(a, ast.Attribute)
                    and isinstance(a.value, ast.Name) and a.value.id == "UIMessage"
                    and a.attr.startswith("PROJECT_FOLD_WARN_")}
            names = {k.arg for k in node.keywords if k.arg is not None}
            for key in keys:
                found.setdefault(key, []).append(names)
    return found


@pytest.mark.parametrize("message", _KEYS, ids=lambda m: m.name)
def test_a_warning_line_exists_in_every_language_with_the_same_fields(message):
    sets = {lang: _placeholders(strings[message.value]) for lang, strings in _LOCALES.items()}
    assert len({frozenset(s) for s in sets.values()}) == 1, sets


def test_every_warning_key_is_used_and_no_call_passes_a_field_its_string_lacks():
    calls = _call_fields()
    used = {m.name for m in _KEYS if f"UIMessage.{m.name}" in "".join(
        (_SRC / rel).read_text() for rel in ("domain/project_fold.py", "domain/project_registry.py",
                                              "services/project_fold_task.py"))}
    assert used == {m.name for m in _KEYS}
    assert set(calls) <= used
    for message in _KEYS:
        expected = _placeholders(en.UI_STRINGS[message.value])
        for names in calls.get(message.name, []):
            # the quarantine notice adds its branch's field through a `**extra` dict, so a call may pass fewer
            assert names <= expected, (message.name, names, expected)


def test_a_skipped_path_warning_round_trips_through_its_stored_form():
    stored = _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED, file="review.md")
    assert json.loads(stored)["fields"] == {"file": "review.md"}
    assert _read_skip_warning(stored) == (UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED, {"file": "review.md"})
    assert _read_skip_warning("a plain line from before") == (None, {})
