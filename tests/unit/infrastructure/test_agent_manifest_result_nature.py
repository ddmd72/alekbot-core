"""Every intent of the registry declares what its result is (`AgentDescriptor.result_nature`)."""
from src.domain.result_nature import ResultNature
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS


def test_every_intent_declares_a_nature_and_no_key_is_stray():
    for d in ALL_DESCRIPTORS:
        assert set(d.result_nature) == set(d.capabilities), d.agent_id


def test_every_declared_value_is_a_result_nature():
    for d in ALL_DESCRIPTORS:
        for intent, nature in d.result_nature.items():
            assert isinstance(nature, ResultNature), (d.agent_id, intent)


def test_one_intent_has_one_nature_across_descriptors():
    seen: dict[str, ResultNature] = {}
    for d in ALL_DESCRIPTORS:
        for intent, nature in d.result_nature.items():
            assert seen.setdefault(intent, nature) == nature, intent
