"""Chat commands: what the texts say and what the dispatcher does agree.

The source of truth is `ConversationHandler.handle_command` and the per-verb handlers it calls, read by `ast`
(nothing is executed). Three claims:

1. the inventory read from the code is not empty (a parse failure cannot pass vacuously);
2. every `$verb` any user- or model-facing text mentions is a dispatched verb, and every `` `$verb sub` `` mention of a
   verb with a closed set of sub-verbs names one that verb's handler accepts;
3. every dispatched verb and user-facing sub-verb is listed in `$help` (`UIMessage.COMMANDS_HELP`) of all four languages.

Mention regex: `$` not preceded by a word character, `$` or backslash, then a letter, then letters, digits, `_` or `-`
(`$memory`, `$drive-notes`, `$admin_cache_reset`). `$` followed by a digit is a PIN or a currency amount and never
matches. A sub-verb is read only from a backtick span that starts with `$verb word` and only for verbs whose sub-verbs
are a closed set: for `$agent NAME`, `$project NAME TYPE` and `$geo QUESTION` the next word is free text, so those
verbs get no mention check on the second word (their sub-verbs are still required in `$help`). Lower-case only:
`CODE`, `NAME`, `MODULE` are placeholders and never match.
"""
import ast
import re
from pathlib import Path
from typing import Dict, Iterable, Set, Tuple

import pytest

from src.domain.project_command import NOT_YET_WORDS, RESERVED_WORDS
from src.domain.ui_messages import UIMessage
from src.locales import en, es, fr, uk

_ROOT = Path(__file__).resolve().parents[3]
_HANDLER = _ROOT / "src" / "handlers" / "conversation_handler.py"

_TEXT_SOURCES = (
    [_ROOT / "src/utils/capabilities.py", _ROOT / "src/locales/capability_catalog_en.py", _ROOT / "src/agents/help_agent.py"]
    + [_ROOT / f"src/locales/{lang}.py" for lang in ("en", "uk", "fr", "es")]
    + [_ROOT / f"src/locales/user_guide/{lang}.py" for lang in ("en", "uk", "fr", "es")]
    + sorted((_ROOT / "prompts_snapshot").rglob("*.groovy"))
)

# `$word` that is not a chat command. Each needs its reason.
_NOT_COMMANDS = {
    "schema": "a JSON Schema keyword in the email classifier's output-format token",
}

# Verb -> the handler method that parses its sub-verbs.
_SUBVERB_HANDLERS = {
    "skill": "_handle_skill_command",
    "memory": "_handle_memory_command",
    "drive-notes": "_handle_drive_notes_command",
    "task": "_handle_task_command",
    "devices": "_handle_devices_command",
    "pin": "_handle_pin_command",
    "agent": "_handle_agent_command",
}
# Of those, the verbs whose next word is free text (`$agent NAME`): no mention check on it.
_FREE_SECOND_WORD = {"agent"}

# Dispatched verbs `$help` deliberately omits: none (the admin reset is listed under "Service").
_HIDDEN_VERBS: Set[str] = set()
# Sub-verbs `$help` deliberately omits: the reserved `$project` words with nothing behind them (the parser answers
# "not yet"; no text promises them).
_HIDDEN_SUBVERBS = {("project", word) for word in NOT_YET_WORDS}

_MENTION = re.compile(r"(?<![\w$\\])\$([A-Za-z][\w-]*)")
_SPAN = re.compile(r"`\$([a-z][\w-]*) ([a-z][\w-]*)")
_HELP = {"en": en, "uk": uk, "fr": fr, "es": es}


def _handler_tree() -> ast.Module:
    return ast.parse(_HANDLER.read_text(encoding="utf-8"))


def _method(tree: ast.Module, name: str) -> ast.AST:
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in {_HANDLER.name}")


def _strings(node: ast.AST) -> Iterable[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for item in node.elts:
            yield from _strings(item)


def _verbs() -> Set[str]:
    """Strings `handle_command` compares `command` with (`==`, `in (...)`, `.split()[:1] == [...]`, `.startswith`)."""
    found: Set[str] = set()
    for node in ast.walk(_method(_handler_tree(), "handle_command")):
        if isinstance(node, ast.Compare) and "command" in ast.unparse(node.left):
            for comparator in node.comparators:
                found.update(_strings(comparator))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "startswith"
              and ast.unparse(node.func.value) == "command"):
            for arg in node.args:
                found.update(_strings(arg))
    return found


def _subverbs() -> Dict[str, Set[str]]:
    """Per verb, the strings its handler compares the parsed sub-verb (`sub`, `arg`, `parts[1]`, the split tail) with."""
    tree = _handler_tree()
    result: Dict[str, Set[str]] = {}
    for verb, handler in _SUBVERB_HANDLERS.items():
        subs: Set[str] = set()
        for node in ast.walk(_method(tree, handler)):
            if isinstance(node, ast.Compare):
                left = ast.unparse(node.left)
                if any(key in left for key in ("sub", "arg", "parts[1]", "command.split()[1:]")):
                    for comparator in node.comparators:
                        subs.update(_strings(comparator))
        result[verb] = subs
    result["project"] = set(RESERVED_WORDS)     # parse_project_command's own table
    return result


def _texts() -> Iterable[Tuple[str, str]]:
    for path in _TEXT_SOURCES:
        assert path.exists(), path
        yield str(path.relative_to(_ROOT)), path.read_text(encoding="utf-8")


def test_dispatch_inventory_is_read_from_the_code():
    verbs, subs = _verbs(), _subverbs()
    assert {"help", "guide", "skill", "project", "memory", "task", "pin", "devices"} <= verbs
    assert {"save", "list", "delete"} <= subs["skill"]
    assert {"add", "list", "off", "help", "save"} <= subs["project"]
    assert all(subs[verb] for verb in _SUBVERB_HANDLERS), subs     # no handler parsed to an empty set


def test_prompts_snapshot_is_scanned():
    assert any("prompts_snapshot" in str(path) for path in _TEXT_SOURCES)


def test_every_mentioned_command_is_dispatched():
    verbs, subs = _verbs(), _subverbs()
    problems = []
    for name, text in _texts():
        for match in _MENTION.finditer(text):
            verb = match.group(1)
            if verb not in verbs and verb not in _NOT_COMMANDS:
                problems.append(f"{name}: `${verb}` is not dispatched")
        for match in _SPAN.finditer(text):
            verb, sub = match.groups()
            if verb in _SUBVERB_HANDLERS and verb not in _FREE_SECOND_WORD and sub not in subs[verb]:
                problems.append(f"{name}: `${verb} {sub}` is not a sub-verb of ${verb}")
    assert not problems, "\n".join(sorted(set(problems)))


@pytest.mark.parametrize("lang", sorted(_HELP))
def test_every_dispatched_command_is_in_help(lang):
    help_text = _HELP[lang].UI_STRINGS[UIMessage.COMMANDS_HELP.value]
    missing = []
    for verb in sorted(_verbs() - _HIDDEN_VERBS):
        if not re.search(rf"\${re.escape(verb)}(?![\w-])", help_text):
            missing.append(f"${verb}")
    for verb, subs in sorted(_subverbs().items()):
        for sub in sorted(subs):
            if (verb, sub) in _HIDDEN_SUBVERBS:
                continue
            if not re.search(rf"\${re.escape(verb)}\s+{re.escape(sub)}(?![\w-])", help_text):
                missing.append(f"${verb} {sub}")
    assert not missing, f"{lang}: $help lacks {missing}"
