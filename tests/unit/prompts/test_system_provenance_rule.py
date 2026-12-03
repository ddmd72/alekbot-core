"""The provenance class of the blueprints (SYSTEM_TURN_FINGERPRINT_RFC §4.1) and the profiles that listed its rule.
The rule token itself was dropped by the owner (decisions/system_provenance_rule_dropped.md); the class stays in the
blueprints, empty, and an empty class renders nothing."""
import pytest

from src.domain.prompt_v3.blueprint import Blueprint
from src.domain.system_fingerprint import PROVENANCE_CLASS
from tests.support import prompt_vocabulary as pv


def _class_of(token_id):
    """The class of the token file, wherever the snapshot keeps it (system/ or user/); None if no file."""
    for scope in ("system", "user"):
        path = pv.SNAPSHOT / "tokens" / scope / f"{token_id}.groovy"
        if path.exists():
            return pv.ser.token_from_file(path.read_text(encoding="utf-8"))["class"]
    return None


# The profiles whose prompts receive keyed notes, and which listed the rule until it was dropped: Smart (main chat and
# project turns), Quick, and Lelik's LELIK-mode profiles (the call-opening note, decisions/lelik_call_opening.md).
ASSIGNING = {"smart", "smart_project", "quick", "lelik", "lelik_xai"}


@pytest.mark.parametrize("blueprint_id", ["universal_agent_v1", "lelik_agent_v1"])
def test_blueprint_lists_the_class_first_and_validates(blueprint_id):
    doc = pv.load_blueprint(blueprint_id)
    assert doc["class_order"][0] == PROVENANCE_CLASS
    Blueprint(id=doc["blueprint_id"], outer_class=doc["outer_class"], class_order=list(doc["class_order"])).validate()


def test_the_assigning_profiles_fit_their_blueprint():
    for agent_id in sorted(ASSIGNING):
        profile = pv.load_profile(agent_id)
        class_order = pv.load_blueprint(profile["blueprint_id"])["class_order"]
        for token_id in profile["tokens"]:
            klass = _class_of(token_id)
            assert klass is not None, (agent_id, token_id, "no token file")
            assert klass in class_order, (agent_id, token_id, klass)
