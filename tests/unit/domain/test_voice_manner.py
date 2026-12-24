"""Lelik's manner that follows the talk (decisions/lelik_manner.md): the two slots of the real xAI prompt, every
tone x role composed into it, the ranking request built from the talk, and the pick."""
import itertools
import re

import pytest

from src.domain.llm import build_persona_anchor
from src.domain.ranking import Judgement, RankingResult
from src.domain.voice_manner import (
    DEFAULT_MANNER, Manner, MannerSlots, MannerTexts, MannerTurn, apply_manner, manner_request, manner_texts,
    persona_slots, pick_manner,
)
from src.domain.voice_manner_texts import DEFAULT_ROLE, DEFAULT_TONE, FRIEND_IDENTITY, ROLES, TONES
from tests.support.prompt_render import render_static

SERIOUS_TEACHER = Manner("serious", next(role for role in ROLES if role != DEFAULT_ROLE))


@pytest.fixture(scope="module")
def prompt() -> str:
    return render_static("lelik_xai")


@pytest.fixture(scope="module")
def slots(prompt) -> MannerSlots:
    found = persona_slots(prompt)
    assert found is not None
    return found


def _sentences(slot: str) -> list[str]:
    body = " ".join(line.strip() for line in slot.splitlines()[1:] if line.strip() not in ("", "}"))
    return [sentence for sentence in re.split(r"(?<=[.!?]) ", body) if sentence]


def _care_sentence(prompt: str) -> str:
    (line,) = [line for line in prompt.splitlines() if "real trouble" in line]
    return line


# ------------------------------------------------------------------------------------------------ the prompt's slots

def test_the_slots_are_the_identity_block_and_the_voice_section_of_the_real_prompt(prompt, slots):
    assert slots.identity.strip().startswith("identity {") and slots.identity.endswith("}")
    assert slots.voice.strip().startswith("## Voice & Communication Style")
    assert "spoken_delivery" not in slots.voice and _care_sentence(prompt) not in slots.identity + slots.voice


def test_the_default_manner_gives_the_prompt_back_word_for_word(prompt, slots):
    assert apply_manner(prompt, slots, manner_texts(DEFAULT_MANNER, slots)) == prompt


def test_every_pair_replaces_the_character_whole_and_leaves_the_rest_of_the_prompt(prompt, slots):
    care, anchor = _care_sentence(prompt), build_persona_anchor(prompt)
    rest = prompt.replace(slots.identity, "").replace(slots.voice, "")
    friend = set(_sentences("\n".join(("", *FRIEND_IDENTITY))))
    pairs = list(itertools.product(TONES, ROLES))
    assert len(pairs) == 400
    for tone, role in pairs:
        texts = manner_texts(Manner(tone, role), slots)
        composed = apply_manner(prompt, slots, texts)
        identity, voice = texts.identity or slots.identity, texts.voice or slots.voice
        assert composed.replace(identity, "").replace(voice, "") == rest, (tone, role)
        # What must be gone: the replaced texts' sentences, less those that hold for any manner (the voice section's
        # closing one) or for the same friend in another tone (who he is, not how he sounds).
        gone = set(_sentences(slots.identity)) - (friend if role == DEFAULT_ROLE else set()) if texts.identity else set()
        gone |= set(_sentences(slots.voice)[:-1]) if texts.voice else set()
        assert not {s for s in gone if s in composed}, (tone, role)
        assert composed.count(care) == 1 and "spoken_delivery {" in composed, (tone, role)
        assert build_persona_anchor(composed) == anchor, (tone, role)
        assert persona_slots(composed) == MannerSlots(identity, voice), (tone, role)


def test_only_the_default_pair_keeps_the_whole_character(slots):
    for tone, role in itertools.product(TONES, ROLES):
        texts = manner_texts(Manner(tone, role), slots)
        assert (texts.voice is None) == (tone == DEFAULT_TONE), (tone, role)
        assert (texts.identity is None) == (tone == DEFAULT_TONE and role == DEFAULT_ROLE), (tone, role)


@pytest.mark.parametrize("slot", ["identity", "voice"])
def test_a_prompt_with_a_missing_or_doubled_slot_has_no_slots(prompt, slots, slot):
    text = getattr(slots, slot)
    assert persona_slots(prompt.replace(text, "")) is None
    # The voice section is found by the block after it, so a second one comes with that block.
    second = text + "\n\n        spoken_delivery {\n        }" if slot == "voice" else text
    assert persona_slots(prompt.replace(text, f"{second}\n\n{text}")) is None


def test_the_slots_survive_the_ticket_and_a_malformed_field_is_no_slots(slots):
    assert MannerSlots.from_dict(slots.to_dict()) == slots
    for bad in (None, "text", {}, {"identity": "a"}, {"identity": "a", "voice": ""}, {"identity": 1, "voice": "b"}):
        assert MannerSlots.from_dict(bad) is None


def test_an_unknown_tone_or_role_is_refused():
    with pytest.raises(ValueError):
        Manner("no such tone", DEFAULT_ROLE)
    with pytest.raises(ValueError):
        Manner(DEFAULT_TONE, "no such role")


# ------------------------------------------------------------------------------------------------ the ranking

TALK = [
    MannerTurn("", "Hello, who is there?", DEFAULT_MANNER),
    MannerTurn("My bicycle squeaks.", "Oil the chain.", DEFAULT_MANNER),
    MannerTurn("Teach me how.", "Turn the pedals first.", SERIOUS_TEACHER),
    MannerTurn("And now a riddle.", "A reply already given.", SERIOUS_TEACHER),
]


def test_the_request_labels_each_reply_with_its_manner_and_leaves_the_last_reply_out():
    request = manner_request(TALK, SERIOUS_TEACHER)

    default, teacher = (f"({m.tone}; {m.role})" for m in (DEFAULT_MANNER, SERIOUS_TEACHER))
    assert [(turn.user, turn.reply) for turn in request.history] == [
        ("", f"{default} Hello, who is there?"),
        ("My bicycle squeaks.", f"{default} Oil the chain."),
        ("Teach me how.", f"{teacher} Turn the pedals first.")]
    assert request.input.text == "And now a riddle."
    assert "A reply already given." not in repr(request)
    assert f"{SERIOUS_TEACHER.tone}; {SERIOUS_TEACHER.role}" in request.context[0].text
    assert [[item.key for item in table.items] for table in request.tables] == [list(TONES), list(ROLES)]


@pytest.mark.parametrize("turns", [[], TALK[:1]])
def test_a_talk_that_does_not_end_with_the_caller_is_not_ranked(turns):
    with pytest.raises(ValueError):
        manner_request(turns, DEFAULT_MANNER)


def _result(tones: dict, roles: dict) -> RankingResult:
    def judged(names, best):
        return {name: Judgement(best.get(name, (1.0, 0.0, 0.0, 0.0))) for name in names}
    return RankingResult.of({"tone": judged(TONES, tones), "role": judged(ROLES, roles)})


def test_the_best_graded_tone_and_role_win_each_on_its_own():
    top, good = (0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 0.0)
    result = _result({"serious": top, DEFAULT_TONE: good}, {SERIOUS_TEACHER.role: good})
    assert pick_manner(result, DEFAULT_MANNER) == SERIOUS_TEACHER


@pytest.mark.parametrize("current", [DEFAULT_MANNER, SERIOUS_TEACHER])
def test_on_an_equal_grade_the_manner_in_force_stays(current):
    assert pick_manner(_result({}, {}), current) == current


def test_nothing_to_replace_leaves_the_instructions(slots):
    assert apply_manner("text", slots, MannerTexts(None, None)) == "text"


def test_a_slots_text_standing_a_second_time_elsewhere_gives_no_slots(prompt, slots):
    """In the middle of a line the pattern does not see it, but the replacement could hit it."""
    assert persona_slots(f"{prompt}\nnote:{slots.identity}") is None
