"""The owner inbox digest (VOICE_NOTES_RFC §9.6): numbering, the plain-text layout, the reply grammar, how an entry ends,
the button binding and the options the chat offers."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.domain.owner_inbox import (
    MAX_ATTEMPTS,
    InboxStep,
    OwnerInboxState,
    attempt_failed,
    decided,
    prepared,
    proposed,
    received_item,
)
from src.domain.owner_inbox_digest import (
    DigestEntry,
    DigestOption,
    InboxDigest,
    OutcomeKind,
    ReplyKind,
    chat_options,
    entry_outcome,
    item_binding,
    number_entries,
    parse_digest_reply,
    parse_item_binding_id,
)
from src.domain.owner_inbox_policy import (
    RETRY_OPTION,
    ChatDetail,
    InboxExecution,
    InboxInvariants,
    InboxOption,
    OptionEffect,
)
from src.domain.owner_inbox_proposal import InboxDecision, InboxProposal, InboxSurface

UTC = timezone.utc
AT = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
INVARIANTS = InboxInvariants(
    chat_detail=ChatDetail.FULL, execution=InboxExecution.immediate(),
    options=(InboxOption("discard", OptionEffect.DISCARD), InboxOption("defer", OptionEffect.DEFER),
             InboxOption("accept", OptionEffect.ACCEPT)))


def pending(source: str, type_id: str = "voice_note", at: datetime = AT):
    item = received_item(user_id="usr-1", account_id="acc-1", type_id=type_id, source_id=source, body_hash="h",
                         payload={}, occurred_at=at, now=at)
    return prepared(item, {}, at).item


def a_proposed(source: str = "n1", options=("defer", "discard", "accept")):
    return proposed(pending(source), InboxProposal(action="keep", options=options), AT).item


def entry(number: int, lines=("Lukas Weber owns the Q3 budget",), outcome: str = "") -> DigestEntry:
    return DigestEntry(number=number, item_id=f"id{number}", revision=1, type_id="voice_note", type_name="Voice notes",
                       time_label="08:30", lines=lines,
                       options=() if outcome else (DigestOption(name="accept", label="Accept"),
                                                   DigestOption(name="defer", label="To Cabinet")),
                       outcome=outcome)


def digest(entries, **kw) -> InboxDigest:
    fields = dict(header="Your inbox: 2 to decide", entries=tuple(entries),
                  summary_lines=("1 new — Other: review in the Cabinet",),
                  more_line="and 3 more in the Cabinet: https://cab", reply_hint="Reply 1 3 or cabinet 2")
    fields.update(kw)
    return InboxDigest(**fields)


def test_entries_are_numbered_by_type_then_occurrence_then_id():
    early, late = AT - timedelta(hours=2), AT
    items = [pending("z", "voice_note", late), pending("a", "voice_note", early),
             pending("m", "memory_submission", late)]
    numbered = number_entries(items)
    assert [n for n, _ in numbered] == [1, 2, 3]
    assert [(i.type_id, i.occurred_at) for _, i in numbered] == [
        ("memory_submission", late), ("voice_note", early), ("voice_note", late)]


def test_same_type_and_instant_order_by_item_id():
    items = [pending("b"), pending("a"), pending("c")]
    assert [i.item_id for _, i in number_entries(items)] == sorted(i.item_id for i in items)


def test_to_data_from_data_round_trips_every_field():
    original = digest([entry(1), entry(2, outcome="✓ Accepted")])
    data = original.to_data()
    assert InboxDigest.from_data(data) == original
    assert InboxDigest.from_data(data).entries[1].outcome == "✓ Accepted"
    assert data["entries"][0]["options"][1] == {"name": "defer", "label": "To Cabinet", "accepts": False}


def test_plain_text_in_full_when_it_fits():
    text = digest([entry(1)]).plain_text(10_000)
    assert text.splitlines()[0] == "Your inbox: 2 to decide"
    assert "1 · Voice notes · 08:30" in text
    assert "Lukas Weber owns the Q3 budget" in text
    assert "— Accept  To Cabinet" in text
    assert text.endswith("Reply 1 3 or cabinet 2")


def test_plain_text_cuts_only_render_lines_to_fit():
    long = "x" * 400
    shown = digest([entry(1, lines=(long, long)), entry(2, lines=(long,), outcome="✓ Accepted")])
    full = shown.plain_text(10_000)
    text = shown.plain_text(len(full) - 500)
    assert len(text) <= len(full) - 500
    assert "…" in text
    for kept in ("1 · Voice notes · 08:30", "2 · Voice notes · 08:30", "— Accept  To Cabinet", "✓ Accepted",
                 "1 new — Other: review in the Cabinet", "and 3 more in the Cabinet: https://cab",
                 "Reply 1 3 or cabinet 2", "Your inbox: 2 to decide"):
        assert kept in text


def test_plain_text_drops_render_lines_before_it_cuts_anything_else():
    shown = digest([entry(1, lines=("Q" * 300,))])
    bare = shown.plain_text(1)
    assert "Q" not in bare
    for kept in ("1 · Voice notes · 08:30", "— Accept  To Cabinet", "Reply 1 3 or cabinet 2"):
        assert kept in bare


@pytest.mark.parametrize("text,kind,numbers", [
    ("1 3", ReplyKind.ACCEPT, (1, 3)),
    ("2", ReplyKind.ACCEPT, (2,)),
    ("cabinet 2", ReplyKind.DEFER, (2,)),
    ("CABINET 1, 3.", ReplyKind.DEFER, (1, 3)),
    ("`Cabinet: 2`", ReplyKind.DEFER, (2,)),
    ("5", ReplyKind.UNKNOWN, ()),
    ("cabinet 5", ReplyKind.UNKNOWN, ()),
    ("cabinets 2", ReplyKind.UNKNOWN, ()),
    ("cabinet", ReplyKind.UNKNOWN, ()),
    ("2: call dad", ReplyKind.UNKNOWN, ()),
    ("thanks", ReplyKind.UNKNOWN, ()),
    ("", ReplyKind.UNKNOWN, ()),
])
def test_parse_digest_reply_of_three_entries(text, kind, numbers):
    reply = parse_digest_reply(text, count=3, cabinet_word="cabinet")
    assert (reply.kind, reply.numbers) == (kind, numbers)


def test_a_lone_cabinet_word_defers_only_a_one_entry_digest():
    lone = parse_digest_reply("Cabinet", count=1, cabinet_word="cabinet")
    assert (lone.kind, lone.numbers) == (ReplyKind.DEFER, (1,))
    assert parse_digest_reply("call dad", count=1, cabinet_word="cabinet").kind is ReplyKind.UNKNOWN


def test_the_cabinet_word_is_the_owners_language():
    reply = parse_digest_reply("Кабінет 2", count=2, cabinet_word="кабінет")
    assert (reply.kind, reply.numbers) == (ReplyKind.DEFER, (2,))


def test_entry_outcome_over_every_state():
    states = {
        OwnerInboxState.PROPOSED: None, OwnerInboxState.FAILED: None,
        OwnerInboxState.ACCEPTED: OutcomeKind.ACCEPTED, OwnerInboxState.DONE: OutcomeKind.ACCEPTED,
        OwnerInboxState.DEFERRED: OutcomeKind.DEFERRED, OwnerInboxState.DISCARDED: OutcomeKind.DISCARDED,
        OwnerInboxState.EXPIRED: OutcomeKind.EXPIRED, OwnerInboxState.PENDING: OutcomeKind.PROCESSING,
        OwnerInboxState.RECEIVED: OutcomeKind.PROCESSING,
    }
    assert set(states) == set(OwnerInboxState)
    for state, expected in states.items():
        assert entry_outcome(state, 1, 1) is expected


def test_entry_outcome_of_a_newer_revision_is_replaced_whatever_the_state():
    for state in OwnerInboxState:
        assert entry_outcome(state, 2, 1) is OutcomeKind.REPLACED


def test_entry_outcome_of_a_gone_item():
    assert entry_outcome(None, 0, 1) is OutcomeKind.GONE


def test_item_binding_round_trips():
    binding = item_binding("a1b2c3", 2)
    assert (binding.kind, binding.id) == ("owner_inbox", "a1b2c3.2")
    assert parse_item_binding_id(binding.id) == ("a1b2c3", 2)


@pytest.mark.parametrize("bad", ["", "abc", ".2", "abc.", "abc.x", "abc.-1"])
def test_parse_item_binding_id_refuses_a_malformed_id(bad):
    assert parse_item_binding_id(bad) is None


def test_chat_options_are_accept_then_defer_and_never_discard():
    assert chat_options(a_proposed(options=("discard", "defer", "accept")), INVARIANTS) == ("accept", "defer")


def test_chat_options_skip_an_option_the_type_does_not_declare():
    assert chat_options(a_proposed(options=("accept", "ghost")), INVARIANTS) == ("accept",)


def test_a_failed_item_offers_retry_only():
    item = pending("f")
    for _ in range(MAX_ATTEMPTS):
        item = attempt_failed(item, InboxStep.PROCESS, "boom", AT).item
    assert item.state is OwnerInboxState.FAILED
    assert chat_options(item, INVARIANTS) == (RETRY_OPTION,)


def test_digest_models_are_frozen():
    with pytest.raises(ValidationError):
        entry(1).number = 2    # type: ignore[misc]


def test_a_discarded_item_is_offered_nothing():
    gone = decided(a_proposed(), InboxDecision(option="discard", surface=InboxSurface.CABINET, at=AT),
                   OptionEffect.DISCARD, AT, timedelta(days=30)).item
    assert gone.state is OwnerInboxState.DISCARDED
    assert chat_options(gone, INVARIANTS) == ()


def accepting_entry(number: int, lines) -> DigestEntry:
    return DigestEntry(number=number, item_id=f"id{number}", revision=1, type_id="voice_note", type_name="Voice notes",
                       time_label="08:30", lines=lines,
                       options=(DigestOption(name="accept", label="Accept", accepts=True),
                                DigestOption(name="defer", label="To Cabinet")))


def test_a_telegram_cut_marks_only_the_entries_it_cut_and_they_keep_only_the_cabinet():
    short, long = accepting_entry(1, ("call dad",)), accepting_entry(2, ("w" * 6000,))
    shown = digest([short, long])
    cut = shown.cut_numbers("telegram")
    assert cut == {2}
    marked = shown.with_cut(cut)
    assert [o.name for o in marked.entries[0].options] == ["accept", "defer"]
    assert marked.entries[1].cut and [o.name for o in marked.entries[1].options] == ["defer"]
    assert "— To Cabinet" in marked.plain_text(4096) and marked.plain_text(4096).count("Accept") == 1


def test_a_digest_that_fits_whole_marks_nothing_on_telegram():
    assert digest([accepting_entry(1, ("call dad",))]).cut_numbers("telegram") == frozenset()


def test_a_slack_section_over_its_limit_is_cut_and_other_platforms_cut_nothing():
    shown = digest([accepting_entry(1, ("call dad",)), accepting_entry(2, ("w" * 3000,))])
    assert shown.cut_numbers("slack") == {2}
    assert shown.cut_numbers("web") == frozenset()


def test_the_telegram_limit_is_the_channels_message_length():
    from src.adapters.telegram.response_channel import TelegramResponseChannel
    from src.domain.owner_inbox_digest import PLATFORM_TEXT_LIMITS
    from unittest.mock import AsyncMock
    assert PLATFORM_TEXT_LIMITS["telegram"] == TelegramResponseChannel(AsyncMock(), 1).max_message_length
