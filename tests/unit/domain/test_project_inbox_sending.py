"""Who sends to a project's inbox and whose words an item rests on (`domain/project_inbox_sending.py`;
PROJECT_INBOX_RFC §4.3, §4.4): read by code from the run's context alone, never from a model. Examples from the
invented universe: the garden-shed project (its roofing felt, the door hinge) and the community garden."""
import pytest

from src.domain.llm import MessagePart
from src.domain.project import HISTORY_SESSION_ID_KEY, PROJECT_RUN_SLUG_KEY, project_session_id
from src.domain.project_inbox import OWNER_TEXT_KEY, InboxSourceKind, InboxWhose
from src.domain.project_inbox_sending import (
    FILE_REF_MAX_CHARS,
    file_ref_problem,
    inbox_sender,
    is_background_run,
    project_room,
    provenance,
)
from src.domain.project_proposal import ProjectPlaceKind
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.voice_errand import CALL_OWNER_WORDS_KEY

U = "u1"
OWNER = "The roofing felt arrived today, 10 m², put it on the garden-shed list."
LABEL = '[File: "invoice-felt.pdf"]'
# The commission Smart reads on a call: Lelik's request, the gateway's header and caveat, the call's lines, Lelik's note.
COMMISSION = ("Tell the garden-shed project that the door hinge is broken.\n\n[Asked by Lelik during a phone call "
              "with the user.\nThe last exchanges on the call:\nuser: The shed door hinge snapped.\n"
              "Lelik's note: he sounded in a hurry]")
CALL_WORDS = "The shed door hinge snapped."


def _chat(**over):
    ctx = {"user_id": U, "interactive_delivery": True, TURN_ID_CONTEXT_KEY: "slack:Ev1", OWNER_TEXT_KEY: OWNER,
           "current_message_parts": [MessagePart(text=OWNER), MessagePart(text=LABEL)]}
    ctx.update(over)
    return ctx


VOICE_CTX = {"user_id": U, "run_origin": "voice:ask_alek", TURN_ID_CONTEXT_KEY: "voice:t1",
             "current_message_parts": [MessagePart(text=COMMISSION)], CALL_OWNER_WORDS_KEY: CALL_WORDS}
BACKGROUND_CTX = {"user_id": U, "run_origin": "background:daily_email_review"}


@pytest.mark.parametrize("kind, context, source, ref, room", [
    (ProjectPlaceKind.PRIMARY, _chat(), InboxSourceKind.MAIN_CHAT, "", None),
    (ProjectPlaceKind.PROJECT, _chat(**{HISTORY_SESSION_ID_KEY: project_session_id(U, "community-garden")}),
     InboxSourceKind.PROJECT, "community-garden", "community-garden"),
    (ProjectPlaceKind.VOICE, VOICE_CTX, InboxSourceKind.VOICE, "", None),
    (ProjectPlaceKind.BACKGROUND, BACKGROUND_CTX, InboxSourceKind.BACKGROUND, "background:daily_email_review", None),
    # A background run delivered into a workroom, and a project's own reminder fired in the main chat, are that
    # project's: the source names it.
    (ProjectPlaceKind.BACKGROUND, {**BACKGROUND_CTX, HISTORY_SESSION_ID_KEY: project_session_id(U, "community-garden")},
     InboxSourceKind.PROJECT, "community-garden", "community-garden"),
    (ProjectPlaceKind.BACKGROUND, {**BACKGROUND_CTX, PROJECT_RUN_SLUG_KEY: "community-garden"},
     InboxSourceKind.PROJECT, "community-garden", "community-garden"),
])
def test_the_source_comes_from_the_place_and_the_context_alone(kind, context, source, ref, room):
    sender = inbox_sender(kind, context, U, "fallback")
    assert (sender.kind, sender.ref, sender.room) == (source, ref, room)


def test_another_users_project_session_is_no_room():
    assert project_room({HISTORY_SESSION_ID_KEY: project_session_id("u2", "garden-shed")}, U) is None
    assert project_room({PROJECT_RUN_SLUG_KEY: "Not A Slug"}, U) is None


def test_a_project_channel_whose_context_names_no_project_takes_the_places_project_or_sends_nothing():
    assert inbox_sender(ProjectPlaceKind.PROJECT, _chat(), U, "f", place_slug="community-garden").room == (
        "community-garden")
    with pytest.raises(ValueError):
        inbox_sender(ProjectPlaceKind.PROJECT, _chat(), U, "f")
    with pytest.raises(ValueError):
        inbox_sender(ProjectPlaceKind.UNBOUND, _chat(), U, "f")


@pytest.mark.parametrize("context, turn_id", [
    (_chat(), "slack:Ev1"),
    ({**BACKGROUND_CTX, "run_fire_key": "reminder:42@2026-12-04T09:00:00+00:00"},
     "reminder:42@2026-12-04T09:00:00+00:00"),
    (BACKGROUND_CTX, "background:daily_email_review:task-1"),
])
def test_the_sending_turn_is_the_runs_turn_id_else_the_fire_key_else_the_fallback(context, turn_id):
    kind = ProjectPlaceKind.PRIMARY if context.get("interactive_delivery") else ProjectPlaceKind.BACKGROUND
    assert inbox_sender(kind, context, U, "background:daily_email_review:task-1").turn_id == turn_id


def test_a_quote_found_in_the_owners_own_words_makes_the_item_his_words():
    sender = inbox_sender(ProjectPlaceKind.PRIMARY, _chat(), U, "f")
    marked = provenance(sender, "  the ROOFING felt arrived   today ")
    assert (marked.whose, marked.quote) == (InboxWhose.OWNER_WORDS, "the ROOFING felt arrived   today")


@pytest.mark.parametrize("quote", [
    LABEL,                                     # a code-written part of the turn: never his words
    "invoice-felt.pdf",
    "the felt is green",                       # words he did not write
    "",                                        # nothing quoted
])
def test_a_quote_not_in_his_own_message_makes_the_item_the_senders_judgement(quote):
    marked = provenance(inbox_sender(ProjectPlaceKind.PRIMARY, _chat(), U, "f"), quote)
    assert (marked.whose, marked.quote) == (InboxWhose.SENDER_JUDGEMENT, "")


def test_a_voice_request_is_his_words_with_his_own_call_lines_as_the_quote_whatever_was_quoted():
    marked = provenance(inbox_sender(ProjectPlaceKind.VOICE, VOICE_CTX, U, "f"), COMMISSION)
    assert (marked.whose, marked.quote) == (InboxWhose.OWNER_WORDS, CALL_WORDS)
    assert "Lelik" not in marked.quote and "[Asked by" not in marked.quote


@pytest.mark.parametrize("words", [None, "  ", ["The shed door hinge snapped."]])
def test_a_call_that_passed_none_of_his_words_is_the_senders_judgement_never_the_commission(words):
    ctx = {k: v for k, v in VOICE_CTX.items() if k != CALL_OWNER_WORDS_KEY}
    if words is not None:
        ctx[CALL_OWNER_WORDS_KEY] = words
    marked = provenance(inbox_sender(ProjectPlaceKind.VOICE, ctx, U, "f"), COMMISSION)
    assert (marked.whose, marked.quote) == (InboxWhose.SENDER_JUDGEMENT, "")


@pytest.mark.parametrize("context", [BACKGROUND_CTX, {**BACKGROUND_CTX, OWNER_TEXT_KEY: OWNER}])
def test_a_background_send_is_the_senders_judgement_whatever_the_payload_quotes(context):
    marked = provenance(inbox_sender(ProjectPlaceKind.BACKGROUND, context, U, "f"), "The roofing felt arrived today")
    assert (marked.whose, marked.quote) == (InboxWhose.SENDER_JUDGEMENT, "")


@pytest.mark.parametrize("context, expected", [
    ({"run_origin": "background:execute_reminder"}, True),
    ({"run_origin": "background:daily_email_review"}, True),
    ({"run_origin": "background:execute_reminder", "interactive_delivery": True}, False),
    ({"run_origin": "voice:ask_alek"}, False),
    ({"interactive_delivery": True}, False),
    ({}, False),
])
def test_a_background_run_is_one_notify_started(context, expected):
    assert is_background_run(context) is expected


@pytest.mark.parametrize("ref, ok", [
    ("workspace:projects/garden-shed/felt.md", True),
    ("drive:od1:01ABCDEF", True),
    ("invoice-felt.pdf", True),                      # a chat upload's name
    ("email:msg-1", False),
    ("skill:shed/plan.md", False),
    ("two\nlines", False),
    ("x" * (FILE_REF_MAX_CHARS + 1), False),
    ("   ", False),
])
def test_a_handed_over_file_is_a_workspace_drive_or_chat_ref_on_one_line(ref, ok):
    assert (file_ref_problem(ref) is None) is ok


@pytest.mark.parametrize("quote", [
    "felt",                                    # one word sits in any message
    "arrived today",                           # two words are still too few
    "the roofing felt arrive",                 # not on a word boundary at its end
    "oofing felt arrived today",               # nor at its start
])
def test_a_quote_too_short_or_off_word_boundaries_is_the_senders_judgement(quote):
    marked = provenance(inbox_sender(ProjectPlaceKind.PRIMARY, _chat(), U, "f"), quote)
    assert (marked.whose, marked.quote) == (InboxWhose.SENDER_JUDGEMENT, "")
