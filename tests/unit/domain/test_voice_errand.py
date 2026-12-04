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
        {"role": "user", "text": " Tell the garden-shed project. "},
        {"role": "lelik", "text": "Shall I add that the roofing felt is by the door?"},
        {"role": "user", "text": "Yes, the felt too."}]


def test_the_owners_words_on_a_call_are_his_last_two_runs_of_lines_in_call_order():
    assert call_owner_words(REQUEST, CALL) == ("The shed door hinge snapped this morning.\n"
                                               "Tell the garden-shed project.\nYes, the felt too.")


@pytest.mark.parametrize("call_context", [
    [],
    [{"role": "lelik", "text": "Which project?"}],
    [{"role": "user", "text": "   "}, {"text": "no role is not his"}, "not an exchange", {"role": "user"}],
])
def test_with_no_line_of_his_the_request_stands_in_as_his_words(call_context):
    assert call_owner_words(f"  {REQUEST}  ", call_context) == REQUEST


def test_a_request_lelik_offers_to_pass_on_and_his_yes_are_both_his_words_and_nothing_of_lelik_s_is():
    call = [{"role": "user", "text": "How are the roses in the north bed?"},
            {"role": "lelik", "text": "They were pruned in March."},
            {"role": "user", "text": "The shed door hinge snapped this morning."},
            {"role": "lelik", "text": "Shall I pass that to the garden-shed project?"},
            {"role": "user", "text": "Yes."}]
    words = call_owner_words(REQUEST, call)
    assert words == "The shed door hinge snapped this morning.\nYes."
    for not_his in ("pruned", "Shall I", "roses", REQUEST):
        assert not_his not in words


@pytest.mark.parametrize("call_context, words", [
    # One run of his lines, the call ending on Lelik's line: that run.
    ([{"role": "user", "text": "The door hinge snapped."}, {"role": "lelik", "text": "I'll pass that on."}],
     "The door hinge snapped."),
    # Two earlier runs and the call ending on Lelik's line: the trailing run is empty, so only the run before it.
    ([{"role": "user", "text": "How are the roses?"}, {"role": "lelik", "text": "Pruned in March."},
      {"role": "user", "text": "The door hinge snapped."}, {"role": "lelik", "text": "I'll pass that on."}],
     "The door hinge snapped."),
    # Lelik speaks twice in a row: still one line not his between his two runs.
    ([{"role": "user", "text": "The door hinge snapped."}, {"role": "lelik", "text": "Noted."},
      {"role": "lelik", "text": "Shall I tell the garden-shed project?"}, {"role": "user", "text": "Yes."}],
     "The door hinge snapped.\nYes."),
])
def test_one_run_is_quoted_alone_and_a_run_of_lelik_s_lines_is_one_break(call_context, words):
    assert call_owner_words(REQUEST, call_context) == words


def test_past_the_cap_only_the_end_of_his_words_is_kept_from_a_whole_word_behind_the_cut_mark():
    long_words = " ".join(f"word{i}" for i in range(400))      # well over the cap, one line
    kept = call_owner_words(REQUEST, [{"role": "user", "text": long_words}])
    assert len(kept) <= CALL_OWNER_WORDS_MAX_CHARS and kept.startswith("… word")
    assert long_words.endswith(kept[len("… "):]) and kept.endswith("word399")
    assert call_owner_words(REQUEST, [{"role": "user", "text": "x" * CALL_OWNER_WORDS_MAX_CHARS}]) == (
        "x" * CALL_OWNER_WORDS_MAX_CHARS)                       # at the cap nothing is cut
