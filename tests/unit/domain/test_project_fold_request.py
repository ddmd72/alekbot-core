"""The fold request's final message (PROJECT_CHANNELS_RFC §5.5): the turns index, the live-state rule, the block
order and the one keyed note. Pure functions, asserted on their output."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.project import ProjectTurn, TurnKind
from src.domain.project_fold_request import (
    FOLD_BLOCK_ORDER, render_fold_message, render_state_body, render_turns_block, state_block_needed,
)
from src.domain.system_fingerprint import wrap_system

KEY = "lamp-orbit-fern"
DAY = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)


def _turn(seq: int, kind: TurnKind, created_at: datetime = DAY, **kw) -> ProjectTurn:
    extra = {}
    if kind is TurnKind.OWNER:
        extra["started_at"] = created_at
    if kind is TurnKind.MEMBER:
        extra.update(author_user_id="u2", author_display_name="Member")
    return ProjectTurn(seq=seq, kind=kind, created_at=created_at, text="Topic alpha", **extra, **kw)


class TestTurnsBlock:
    @pytest.mark.parametrize("turn, line", [
        (_turn(4, TurnKind.OWNER), "4 · 2026-11-02 · owner"),
        (_turn(5, TurnKind.MEMBER), "5 · 2026-11-02 · member"),
        (_turn(6, TurnKind.OWNER, unanswered="fallback"), "6 · 2026-11-02 · unanswered owner"),
        (_turn(7, TurnKind.BACKGROUND), "7 · 2026-11-02 · system note"),
    ])
    def test_one_line_per_turn_by_kind(self, turn, line):
        assert render_turns_block([turn], kept_seqs=[]) == line

    def test_the_day_is_the_utc_day_and_kept_turns_are_marked(self):
        late_evening_east = datetime(2026, 11, 3, 1, 30, tzinfo=timezone(timedelta(hours=3)))   # 22:30 UTC on the 2nd
        turns = [_turn(2, TurnKind.OWNER), _turn(9, TurnKind.MEMBER, late_evening_east)]
        assert render_turns_block(turns, kept_seqs={2}).split("\n") == [
            "2 · 2026-11-02 · owner · kept", "9 · 2026-11-02 · member"]

    def test_a_naive_time_is_read_as_utc(self):
        assert render_turns_block([_turn(1, TurnKind.OWNER, datetime(2026, 11, 2, 23, 59))], []) == (
            "1 · 2026-11-02 · owner")


class TestStateBlockNeeded:
    @pytest.mark.parametrize("live, frame_generation, needed", [
        (None, 3, False),                 # not read: no block
        ("snap", 3, False),               # the frame's snapshot already shows it
        ("snap edited", 3, True),         # the agent or the owner changed it during the session
        ("snap", 2, True),                # the frame is of an earlier generation: its snapshot is older
        ("snap", None, True),             # a frame stored before generations were recorded
    ])
    def test_the_rule(self, live, frame_generation, needed):
        assert state_block_needed(live, "snap", frame_generation, 3) is needed

    def test_the_state_body_is_the_live_file_in_the_untrusted_wrapper(self):
        body = render_state_body("## Next step\nTopic beta\n", "demo-project", "n0nce123")
        assert body.startswith("<") and 'nonce="n0nce123"' in body
        assert "workspace:projects/demo-project/state.md" in body and "Topic beta" in body


class TestFoldMessage:
    def test_the_instruction_then_the_blocks_in_order_inside_one_keyed_note(self):
        blocks = {name: f"{name} body" for name in reversed(FOLD_BLOCK_ORDER)}
        message = render_fold_message("Fold the session.", blocks, KEY)
        opening, closing = wrap_system("BODY", KEY).split("BODY")
        assert message.startswith(opening + "Fold the session.\n\n") and message.endswith(closing)
        positions = [message.index(f"{name} {{\n    {name} body\n}}") for name in FOLD_BLOCK_ORDER]
        assert positions == sorted(positions)

    def test_an_empty_block_is_left_out_and_bodies_are_indented(self):
        message = render_fold_message("Fold.", {"session": "trigger: idle\n\nday: 2026-11-02", "views": "  "}, KEY)
        assert "session {\n    trigger: idle\n\n    day: 2026-11-02\n}" in message
        assert "views {" not in message

    def test_an_unknown_block_is_refused(self):
        with pytest.raises(ValueError, match="surprise"):
            render_fold_message("Fold.", {"surprise": "x"}, KEY)

    def test_an_invalid_key_is_refused(self):
        with pytest.raises(ValueError):
            render_fold_message("Fold.", {}, "not-a-key")


def test_the_awaiting_answers_block_lands_between_rules_and_registry_lines():
    assert FOLD_BLOCK_ORDER.index("awaiting_answers") == FOLD_BLOCK_ORDER.index("rules") + 1
    assert FOLD_BLOCK_ORDER.index("registry_lines") == FOLD_BLOCK_ORDER.index("awaiting_answers") + 1
    message = render_fold_message("Fold.", {"registry_lines": "r", "awaiting_answers": "a", "rules": "x"}, KEY)
    assert message.index("rules {") < message.index("awaiting_answers {") < message.index("registry_lines {")


def test_the_subprojects_block_follows_the_state_block():
    assert FOLD_BLOCK_ORDER.index("subprojects") == FOLD_BLOCK_ORDER.index("state") + 1
    message = render_fold_message("Fold.", {"state": "s", "subprojects": "p", "rules": "x"}, KEY)
    assert message.index("state {") < message.index("subprojects {") < message.index("rules {")
