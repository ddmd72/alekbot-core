"""send_to_chat: one word for the session tool and the errand intent it runs as (VOICE_COMPANION_RFC §4.15.2,
revised 2026-10-29)."""
import pytest

from src.domain.voice_errand import (
    CALL_OWNER_WORDS_MAX_CHARS, SEND_TO_CHAT, SEND_TO_CHAT_INTENT, call_owner_words, delegation_arguments, is_errand,
)


def test_the_tool_and_the_intent_are_one_word():
    assert SEND_TO_CHAT == SEND_TO_CHAT_INTENT == "send_to_chat"


def test_a_send_to_chat_call_runs_as_the_errand_intent_with_its_request_as_the_query():
    args = delegation_arguments("send_to_chat", {"request": "the garage rules for guests, as a file"})

    assert args == {"intent": "send_to_chat", "query": "the garage rules for guests, as a file"}
    assert is_errand(args)


def test_a_send_to_chat_call_without_a_request_still_runs_as_an_errand():
    args = delegation_arguments("send_to_chat", {})

    assert args == {"intent": "send_to_chat", "query": ""}
    assert is_errand(args)


def test_an_ask_alek_delegation_passes_through_unchanged_and_is_no_errand():
    original = {"intent": "ask_alek", "query": "what do the garage rules say about guests?"}

    args = delegation_arguments("delegate_to_specialist", original)

    assert args == original and args is not original
    assert not is_errand(args)


def test_a_call_with_no_tool_name_passes_through():
    assert delegation_arguments(None, {"intent": "search_memory", "query": "q"}) == {
        "intent": "search_memory", "query": "q"}


REQUEST = "Tell the garden-shed project the door hinge is broken"
CALL = [{"role": "user", "text": "How are the roses in the north bed?"},
        {"role": "lelik", "text": "They were pruned in March."},
        {"role": "user", "text": "The shed door hinge snapped this morning."},
        {"role": "user", "text": " Tell the garden-shed project, and that the roofing felt is by the door. "}]


def test_the_owners_words_on_a_call_are_his_lines_after_the_last_line_not_his_in_call_order():
    assert call_owner_words(REQUEST, CALL) == ("The shed door hinge snapped this morning.\n"
                                               "Tell the garden-shed project, and that the roofing felt is by the door.")


@pytest.mark.parametrize("call_context", [
    [],
    [{"role": "lelik", "text": "Which project?"}],
    [{"role": "user", "text": "   "}, {"text": "no role is not his"}, "not an exchange", {"role": "user"}],
    [{"role": "user", "text": "How are the roses?"}, {"role": "lelik", "text": "Pruned in March."}],
])
def test_with_no_line_of_his_the_request_stands_in_as_his_words(call_context):
    assert call_owner_words(f"  {REQUEST}  ", call_context) == REQUEST


def test_past_the_cap_only_the_end_of_his_words_is_kept_from_a_whole_word_behind_the_cut_mark():
    long_words = " ".join(f"word{i}" for i in range(400))      # well over the cap, one line
    kept = call_owner_words(REQUEST, [{"role": "user", "text": long_words}])
    assert len(kept) <= CALL_OWNER_WORDS_MAX_CHARS and kept.startswith("… word")
    assert long_words.endswith(kept[len("… "):]) and kept.endswith("word399")
    assert call_owner_words(REQUEST, [{"role": "user", "text": "x" * CALL_OWNER_WORDS_MAX_CHARS}]) == (
        "x" * CALL_OWNER_WORDS_MAX_CHARS)                       # at the cap nothing is cut
