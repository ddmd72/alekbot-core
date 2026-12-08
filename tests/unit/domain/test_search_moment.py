"""The moment a memory search serves (MEMORY_SEARCH_RANKING_RFC §3.1): what a moment refuses, and the Router's messages
as finished turns. Examples from the invented universe."""
import pytest

from src.domain.llm import Message, MessagePart
from src.domain.ranking import ConversationTurn
from src.domain.search_moment import (
    DEFAULT_DEPTH, DEPTH_MAX, DEPTH_MIN, Moment, conversation_turns, owner_moment,
)

ASK = "When is the Skoda Fabia's next inspection due?"
NEED = "The date the next inspection of Alex's 2015 Skoda Fabia is due"


def _msg(role, *texts):
    return Message(role=role, parts=[MessagePart(text=t) for t in texts])


# ------------------------------------------------------------------------------------------------ Moment

@pytest.mark.parametrize("fields", [dict(need=NEED), dict(owner_message=ASK), dict(need=NEED, owner_message=ASK)])
def test_a_moment_with_a_need_or_an_owner_message_is_accepted_at_the_built_in_depth(fields):
    assert Moment(**fields).depth == DEFAULT_DEPTH == 80


@pytest.mark.parametrize("fields", [dict(), dict(need="  ", owner_message="\n")])
def test_a_moment_without_a_need_and_without_an_owner_message_is_refused(fields):
    with pytest.raises(ValueError, match="need or an owner message"):
        Moment(**fields)


@pytest.mark.parametrize("depth", [DEPTH_MIN, 80, DEPTH_MAX])
def test_every_whole_depth_from_50_to_100_is_accepted(depth):
    assert Moment(need=NEED, depth=depth).depth == depth


@pytest.mark.parametrize("depth", [DEPTH_MIN - 1, DEPTH_MAX + 1, 0, 80.0, True])
def test_a_depth_outside_50_to_100_or_not_a_whole_number_is_refused(depth):
    with pytest.raises(ValueError, match="depth"):
        Moment(need=NEED, depth=depth)


# ------------------------------------------------------------------------------------------------ conversation_turns

def test_user_and_model_messages_pair_into_finished_turns_oldest_first():
    turns = conversation_turns([
        _msg("user", "Did the Skoda pass its inspection?"),
        _msg("model", "Yes, at Centro de Inspeção Exemplo on 12/09/2025."),
        _msg("user", "And who is my dentist?"),
        _msg("model", "Dr. Marta Quillen, at Clínica Ribeira."),
    ])
    assert turns == (
        ConversationTurn("Did the Skoda pass its inspection?", "Yes, at Centro de Inspeção Exemplo on 12/09/2025."),
        ConversationTurn("And who is my dentist?", "Dr. Marta Quillen, at Clínica Ribeira."),
    )


def test_consecutive_user_messages_join_into_one_turn_and_text_parts_join_by_line():
    turns = conversation_turns([
        _msg("user", "Kim called about the garden."),
        _msg("user", "The plot in Shelbyville,", "the one by the gate."),
        _msg("model", "Noted."),
    ])
    assert turns == (ConversationTurn("Kim called about the garden.\n\nThe plot in Shelbyville,\nthe one by the gate.",
                                      "Noted."),)


def test_a_reply_without_a_user_message_is_a_turn_the_user_did_not_start():
    assert conversation_turns([_msg("model", "A reminder: the next inspection is due before 12/09/2027.")]) == (
        ConversationTurn("", "A reminder: the next inspection is due before 12/09/2027."),)


def test_an_unanswered_user_message_ends_the_turns_with_an_empty_reply():
    turns = conversation_turns([_msg("user", "Book Dr. Marta Quillen"), _msg("model", "Done."),
                                _msg("user", "At Clínica Ribeira")])
    assert turns[-1] == ConversationTurn("At Clínica Ribeira", "")


def test_messages_without_text_and_other_roles_are_skipped():
    image_only = Message(role="user", parts=[MessagePart(file_data={"ref": "photo.jpg", "mime_type": "image/jpeg"})])
    turns = conversation_turns([_msg("system", "ignored"), image_only, _msg("user", "Plate SAMPLE-0000?"),
                                _msg("model", "Yes.")])
    assert turns == (ConversationTurn("Plate SAMPLE-0000?", "Yes."),)


def test_no_messages_are_no_turns():
    assert conversation_turns([]) == ()


# ------------------------------------------------------------------------------------------------ owner_moment
# The ranker never sees a turn with an empty reply: owner text no reply followed joins the next owner message.

def test_no_turn_has_an_empty_reply_when_the_last_user_message_went_unanswered():
    turns = conversation_turns([_msg("user", "Book Dr. Marta Quillen"), _msg("model", "Done."),
                                _msg("user", "At Clínica Ribeira")])
    assert turns == (ConversationTurn("Book Dr. Marta Quillen", "Done."),)


def test_two_owner_messages_in_a_row_in_the_history_are_one_turn_and_the_message_is_unchanged():
    moment = owner_moment(ASK, [
        _msg("user", "Kim called about the garden."),
        _msg("user", "The plot in Shelbyville."),
        _msg("model", "Noted."),
    ], depth=70)
    assert moment.history == (ConversationTurn("Kim called about the garden.\n\nThe plot in Shelbyville.", "Noted."),)
    assert (moment.owner_message, moment.need, moment.depth) == (ASK, "", 70)


def test_an_unanswered_owner_message_before_the_newest_joins_the_owner_message_earlier_text_first():
    moment = owner_moment("And when is the next inspection due?", [
        _msg("user", "Did the Skoda pass its inspection?"),
        _msg("model", "Yes, at Centro de Inspeção Exemplo on 12/09/2025."),
        _msg("user", "What is the Skoda Fabia's plate?"),
    ])
    assert moment.owner_message == "What is the Skoda Fabia's plate?\n\nAnd when is the next inspection due?"
    assert moment.history == (
        ConversationTurn("Did the Skoda pass its inspection?", "Yes, at Centro de Inspeção Exemplo on 12/09/2025."),)
    assert all(turn.reply for turn in moment.history)


def test_a_normal_alternation_keeps_every_turn_and_the_message_as_it_is():
    before = [_msg("user", "Did the Skoda pass its inspection?"),
              _msg("model", "Yes, at Centro de Inspeção Exemplo on 12/09/2025."),
              _msg("user", "And who is my dentist?"),
              _msg("model", "Dr. Marta Quillen, at Clínica Ribeira.")]
    moment = owner_moment(ASK, before)
    assert (moment.owner_message, moment.history, moment.depth) == (ASK, conversation_turns(before), DEFAULT_DEPTH)
    assert len(moment.history) == 2


def test_with_no_conversation_before_the_message_is_alone():
    assert owner_moment(ASK, []) == Moment(owner_message=ASK)
