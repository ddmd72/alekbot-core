"""The capability catalog's content (`src/locales/capability_catalog_en.py`) agrees with what it points at: every guide
reference lands in the English guide, every command is one the dispatcher runs, every Cabinet path lands on a real tab,
group and row, every intent exists and every user-facing intent is some feature's, and the manifest's stated size of
the help answer stays true. The Cabinet model and the command inventory are the ones the text-wide checks use
(`tests/unit/web/test_cabinet_places_in_texts.py`, `tests/unit/handlers/test_command_mentions.py`)."""
import re

import pytest

from src.agents.help_agent import HelpAgent
from src.domain.agent import AgentConfig
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS, HELP, Intent
from src.locales.capability_catalog_en import CATALOG
from src.locales.user_guide import guide_for
from tests.unit.handlers.test_command_mentions import _FREE_SECOND_WORD, _SUBVERB_HANDLERS, _subverbs, _verbs
from tests.unit.web.test_cabinet_places_in_texts import _chains, _resolve

_EN = guide_for("en")
_FEATURES = CATALOG.features

# Non-internal manifest intents no feature names, each with the reason. Keep it empty unless a reason holds.
NOT_USER_FACING: dict[str, str] = {}


@pytest.mark.parametrize("feature", _FEATURES, ids=[f.id for f in _FEATURES])
def test_every_guide_reference_resolves_in_the_english_guide(feature):
    for to in feature.guide:
        assert _EN.target(to) is not None, f"{feature.id}: guide target {to!r}"


_COMMAND_CASES = [(f.id, c) for f in _FEATURES for c in f.commands]


@pytest.mark.parametrize("feature_id, command", _COMMAND_CASES, ids=[f"{f}:{c}" for f, c in _COMMAND_CASES])
def test_every_command_is_dispatched(feature_id, command):
    verbs, subs = _verbs(), _subverbs()
    words = command.split()
    assert words[0].startswith("$") and words[0][1:] in verbs, f"{feature_id}: {command!r} is not dispatched"
    verb = words[0][1:]
    if len(words) > 1 and re.fullmatch(r"[a-z][\w-]*", words[1]) and verb in subs and verb not in _FREE_SECOND_WORD:
        assert words[1] in subs[verb], f"{feature_id}: {command!r} names no sub-verb of ${verb}"


def test_the_command_check_reaches_the_sub_verbs():
    assert {"memory", "drive-notes", "skill"} <= set(_SUBVERB_HANDLERS) and _COMMAND_CASES


_WHERE_CASES = [(f.id, path) for f in _FEATURES for path in f.where]


@pytest.mark.parametrize("feature_id, path", _WHERE_CASES, ids=[f"{f}:{p}" for f, p in _WHERE_CASES])
def test_every_cabinet_path_resolves(feature_id, path):
    chains = _chains("en", f"{CATALOG.cabinet} → {path}")
    assert len(chains) == 1, f"{feature_id}: {path!r} reads as {chains}"
    assert len(chains[0]) == path.count("→") + 2, f"{feature_id}: {path!r} reads as {chains[0]}"
    bad = _resolve("en", chains[0])
    assert bad is None, f"{feature_id}: {path!r} - step {bad!r} is not in the Cabinet"


def test_every_named_intent_exists():
    known = {v for k, v in vars(Intent).items() if k.isupper()}
    named = {i for f in _FEATURES for i in f.intents}
    assert named and named <= known, named - known


def test_every_user_facing_intent_is_named_by_a_feature_or_listed_with_a_reason():
    offered = {intent for d in ALL_DESCRIPTORS if not d.internal for intent in d.capabilities}
    named = {i for f in _FEATURES for i in f.intents}
    assert offered - named - set(NOT_USER_FACING) == set()
    assert set(NOT_USER_FACING) <= offered and all(reason.strip() for reason in NOT_USER_FACING.values())


def test_the_manifest_states_the_help_answer_size_within_a_quarter():
    text = HelpAgent(AgentConfig(agent_id="help_agent_u1", agent_type="help"),
                     guide_page_url="https://bot.example.test/cabinet/help/guide")._build_text("en")
    stated = re.search(r"about (\d[\d ]*) tokens", HELP.capability_descriptions[Intent.USER_GUIDE])
    assert stated, "the user_guide description states no size"
    tokens = int(stated.group(1).replace(" ", ""))
    assert abs(len(text) / 4 - tokens) <= 0.25 * tokens, (tokens, len(text) / 4)
