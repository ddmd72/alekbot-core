"""Variant B of the fold's answer (PROJECT_CHANNELS_RFC §5.5): the model gives an item's fields and code writes the
line; a decision's basis points at the owner turn and code copies the owner's words from it; code writes the
`[decision]` log line of each decision added."""
import json
from typing import Any, Dict, Mapping, Optional, Sequence

import pytest

from src.domain.project_fold import BasisRef, FoldCheck, apply_fold, parse_fold_output
from src.domain.project_quote_span import closest_span, quoted
from src.domain.project_template import split_fields
from tests.unit.domain.test_project_fold import K_BARE, K_DAY, K_GOAL_BODIES, K_LOG, K_SECTIONS, K_SESSION, _k_state

OWNER_TURNS = {2: "From now on   Decision Three holds, and the shed roof waits.", 4: "Fine."}


def _apply(items: Sequence[Dict[str, Any]], log: Sequence[Any] = (K_LOG,),
           turns: Optional[Mapping[int, str]] = OWNER_TURNS):
    fold = {"sections": K_SECTIONS, "items": list(items), "log": list(log), "keep": [], "off_topic": [],
            "status": "active"}
    registries = {ledger.path: _empty() for ledger in K_BARE.registries()}
    return apply_fold(_k_state(K_BARE, K_GOAL_BODIES), parse_fold_output(json.dumps(fold)), K_BARE, K_SESSION, K_DAY,
                      registries=registries, project_name="Demo project", owner_turns_by_seq=turns)


def _empty():
    from src.domain.project_registry import RegistryInput
    return RegistryInput("", seen="")


def _decision(basis: Any, since: str = "2026-11-02", item_id: str = "D3") -> Dict[str, Any]:
    return {"op": "add", "id": item_id, "fields": {"decision": "Decision three", "since": since, "basis": basis}}


def _checks(result) -> set:
    return {v.check for v in result.violations}


class TestFieldsAreRendered:
    def test_code_writes_the_line_from_the_fields_in_the_templates_order(self):
        result = _apply([{"op": "update", "id": "MS1",
                          "fields": {"status": "done", "milestone": "Milestone one", "target": "2026-11-20"}}])
        assert result.ok, result.violations
        assert "MS1 Milestone one · 2026-11-20 · done" in result.state_text.splitlines()

    def test_an_empty_field_is_written_as_the_empty_mark(self):
        result = _apply([{"op": "update", "id": "MS1", "fields": {"milestone": "", "target": "2026-11-20",
                                                                  "status": "open"}}])
        assert result.ok, result.violations
        assert "MS1 - · 2026-11-20 · open" in result.state_text.splitlines()

    def test_a_milestone_the_owner_set_no_date_for_folds_with_the_empty_mark(self):
        # The Goal skill tells the model to write `-` when the owner set no target date; the template's own fields
        # (`target:date`, no `!`) are the only word on whether a field may be empty, and code adds none.
        result = _apply([{"op": "add", "id": "MS2", "fields": {"milestone": "Milestone two", "target": "-",
                                                               "status": "open"}}])
        assert result.ok, result.violations
        assert "MS2 Milestone two · - · open" in result.state_text.splitlines()

    def test_a_field_the_section_does_not_have_fails_the_item(self):
        result = _apply([{"op": "update", "id": "MS1", "fields": {"milestone": "M", "owner": "x"}}])
        [failure] = [v for v in result.violations if v.check is FoldCheck.ITEM_FIELDS_INVALID]
        assert "unknown fields ['owner']" in failure.detail

    def test_a_value_holding_the_separator_fails_the_item(self):
        result = _apply([{"op": "update", "id": "MS1",
                          "fields": {"milestone": "One · two", "target": "2026-11-20", "status": "open"}}])
        [failure] = [v for v in result.violations if v.check is FoldCheck.ITEM_FIELDS_INVALID]
        assert "field 'milestone' holds '·'" in failure.detail

    def test_a_rendered_value_is_still_checked_against_its_field(self):
        result = _apply([{"op": "update", "id": "MS1",
                          "fields": {"milestone": "Milestone one", "target": "someday", "status": "open"}}])
        assert FoldCheck.ITEM_FIELDS_INVALID in _checks(result)

    @pytest.mark.parametrize("entry, message", [
        ({"op": "add", "id": "MS2", "text": "x", "fields": {"milestone": "x"}}, "fields or text, not both"),
        ({"op": "retire", "id": "MS1", "fields": {"milestone": "x"}}, "a retire edit carries no text and no fields"),
        ({"op": "add", "id": "MS2", "fields": {}}, "must be an object of field name -> value"),
        ({"op": "add", "id": "MS2", "fields": {"milestone": "a\nb"}}, "must be one line of text"),
        ({"op": "add", "id": "D3", "fields": {"basis": {"turn": "2", "quote": "x"}}}, "with a turn number"),
        ({"op": "add", "id": "D3", "fields": {"basis": {"turn": True, "quote": "x"}}}, "with a turn number"),
        ({"op": "add", "id": "D3", "fields": {"basis": {"turn": 2}}}, "with a turn number"),
    ])
    def test_a_malformed_fields_edit_is_a_shape_error(self, entry, message):
        fold = {"sections": {}, "items": [entry], "log": [], "keep": [], "off_topic": []}
        with pytest.raises(ValueError) as caught:
            parse_fold_output(json.dumps(fold))
        assert message in str(caught.value)

    def test_a_basis_object_is_parsed_into_a_pointer(self):
        fold = parse_fold_output(json.dumps({"sections": {}, "items": [_decision({"turn": 2, "quote": "holds"})],
                                             "log": [], "keep": [], "off_topic": []}))
        assert fold.items[0].fields is not None and fold.items[0].fields["basis"] == BasisRef(2, "holds")


class TestTheBasisIsCopiedFromTheOwnersTurn:
    def test_a_quote_with_a_typo_folds_with_the_owners_own_words(self):
        result = _apply([_decision({"turn": 2, "quote": "decison three hold"})])
        assert result.ok, result.violations
        assert 'D3 Decision three · 2026-11-02 · "Decision Three holds,"' in result.state_text.splitlines()

    def test_an_exact_quote_is_written_as_the_owner_wrote_it(self):
        result = _apply([_decision({"turn": 2, "quote": "the shed roof waits"})])
        assert result.ok, result.violations
        assert 'D3 Decision three · 2026-11-02 · "the shed roof waits."' in result.state_text.splitlines()

    def test_a_quote_across_the_owners_line_breaks_folds_with_the_owners_words_on_one_line(self):
        turns = {2: "Shed first\nThe roof waits\nNo second-hand felt", 4: "Fine."}
        result = _apply([_decision({"turn": 2, "quote": "The roof waits\nNo second-hand felt"})], turns=turns)
        assert result.ok, result.violations
        assert 'D3 Decision three · 2026-11-02 · "The roof waits No second-hand felt"' in result.state_text.splitlines()

    @pytest.mark.parametrize("quote", ["the roof waits then the shed", "the rof waits than the shed"])
    def test_a_quote_across_a_dash_and_an_emoji_passes_the_folds_own_check_whole(self, quote):
        turns = {2: "Fine: the roof waits 🙂 —\nthen the shed.", 4: "Fine."}
        result = _apply([_decision({"turn": 2, "quote": quote})], turns=turns)
        assert result.ok, result.violations
        assert 'D3 Decision three · 2026-11-02 · "the roof waits 🙂 — then the shed."' in result.state_text.splitlines()

    @pytest.mark.parametrize("said, quote", [
        ("Keep the roof · felt waits.", "the roof felt"),
        ("Keep the roof · felt waits.", "the rof felt"),
        ("Keep the roof · · felt waits.", "the roof felt waits"),
        ("Keep the roof ·\n· felt waits.", "keep the roof felt"),
    ])
    def test_the_owners_middle_dot_stays_in_the_basis_and_splits_no_field(self, said, quote):
        result = _apply([_decision({"turn": 2, "quote": quote})], turns={2: said, 4: "Fine."})
        assert result.ok, result.violations
        [line] = [line for line in result.state_text.splitlines() if line.startswith("D3 ")]
        decision, since, basis = split_fields(line.removeprefix("D3 "))
        assert (decision, since) == ("Decision three", "2026-11-02")
        assert basis.strip('"') and " ".join(basis.strip('"').split()) in " ".join(said.split())
        assert "roof" in basis and "felt" in basis

    def test_a_basis_with_a_middle_dot_is_carried_unchanged_by_the_next_fold(self):
        turns = {2: "The roof · felt waits.", 4: "Fine."}
        first = _apply([_decision({"turn": 2, "quote": "the roof felt"})], turns=turns)
        assert first.ok, first.violations
        fold = {"status": "active", "sections": K_SECTIONS, "items": [], "log": [K_LOG], "keep": [],
                "off_topic": []}
        registries = {ledger.path: _empty() for ledger in K_BARE.registries()}
        second = apply_fold(first.state_text, parse_fold_output(json.dumps(fold)), K_BARE, K_SESSION, K_DAY, registries=registries,
                            project_name="Demo project", owner_turns_by_seq={2: "Fine.", 4: "Fine."})
        assert second.ok, second.violations
        line = 'D3 Decision three · 2026-11-02 · "The roof ·\u00a0felt"'
        assert line in first.state_text.splitlines() and line in second.state_text.splitlines()

    @pytest.mark.parametrize("space", ["\u00a0", " "])
    def test_an_update_that_restates_a_basis_with_a_middle_dot_keeps_it(self, space):
        # The fold is told to give every field on an update, a kept basis "as the line holds it"; a model reads the
        # no-break space and may write a plain one back. The owner turns here do not hold the words any more.
        first = _apply([_decision({"turn": 2, "quote": "the roof felt"})], turns={2: "The roof · felt waits.", 4: "Fine."})
        assert first.ok, first.violations
        update = {"op": "update", "id": "D3", "fields": {"decision": "Decision three, reworded", "since": "2026-11-02",
                                                         "basis": f'"The roof ·{space}felt"'}}
        fold = {"status": "active", "sections": K_SECTIONS, "items": [update], "log": [K_LOG], "keep": [],
                "off_topic": []}
        second = apply_fold(first.state_text, parse_fold_output(json.dumps(fold)), K_BARE, K_SESSION, K_DAY,
                            registries={ledger.path: _empty() for ledger in K_BARE.registries()},
                            project_name="Demo project", owner_turns_by_seq={2: "Fine.", 4: "Fine."})
        assert second.ok, second.violations
        assert ('D3 Decision three, reworded · 2026-11-02 · "The roof ·\u00a0felt"'
                in second.state_text.splitlines())

    def test_a_quote_of_only_whitespace_is_a_shape_error(self):
        fold = {"sections": {}, "items": [_decision({"turn": 2, "quote": " \n "})], "log": [], "keep": [],
                "off_topic": []}
        with pytest.raises(ValueError, match="basis.quote must be non-empty text"):
            parse_fold_output(json.dumps(fold))

    def test_a_turn_that_is_not_an_owner_turn_is_refused(self):
        result = _apply([_decision({"turn": 3, "quote": "Decision Three holds"})])
        [failure] = result.violations
        assert failure.check is FoldCheck.DECISION_QUOTE_NOT_OWNERS
        assert "turn 3 is not an owner turn of this session" in failure.detail

    def test_a_quote_sharing_no_word_with_the_turn_is_refused(self):
        result = _apply([_decision({"turn": 4, "quote": "the shed roof waits"})])
        [failure] = result.violations
        assert failure.check is FoldCheck.DECISION_QUOTE_NOT_OWNERS
        assert "shares no word with owner turn 4" in failure.detail

    def test_an_accepted_proposal_stays_text(self):
        result = _apply([_decision("accepted your proposal: keep the roof for spring")])
        assert result.ok, result.violations
        assert ("D3 Decision three · 2026-11-02 · accepted your proposal: keep the roof for spring"
                in result.state_text.splitlines())


class TestCodeLogsTheDecision:
    def test_a_decision_added_gets_its_decision_line_from_code(self):
        result = _apply([_decision({"turn": 2, "quote": "Decision Three holds"})])
        assert result.ok, result.violations
        assert "- 2026-11-02 [decision] D3 Decision three" in result.log_lines

    def test_a_decision_the_models_log_names_keeps_the_models_line_only(self):
        mine = "- 2026-11-02 [decision] D3 taken on the owner's word"
        result = _apply([_decision({"turn": 2, "quote": "Decision Three holds"})], log=(K_LOG, mine))
        assert result.ok, result.violations
        assert [line for line in result.log_lines if "[decision]" in line] == [mine]

    def test_a_since_outside_the_session_dates_the_line_on_the_fold_day(self):
        result = _apply([_decision({"turn": 2, "quote": "Decision Three holds"}, since="2026-10-20")])
        assert result.ok, result.violations
        assert "- 2026-11-02 [decision] D3 Decision three" in result.log_lines

    def test_an_update_of_a_decision_writes_no_decision_line(self):
        result = _apply([{"op": "update", "id": "D1", "fields": {"decision": "Decision one", "since": "2026-10-01",
                                                                 "basis": '"decision one holds"'}}])
        assert result.ok, result.violations
        assert not [line for line in result.log_lines if "[decision]" in line]


class TestClosestSpan:
    def test_an_exact_quote_is_the_turns_span(self):
        assert closest_span("We keep  the\nshed green.", "the shed green") == "the shed green."

    def test_a_misspelt_quote_finds_the_nearest_window(self):
        assert closest_span("Paint it blue, then the shed stays green.", "shed stays gren") == "shed stays green."

    def test_case_and_apostrophes_are_folded(self):
        assert closest_span("Don’t move the BEDS.", "don't move the beds") == "Don’t move the BEDS."

    def test_no_shared_word_is_none(self):
        assert closest_span("Fine.", "the roof waits") is None
        assert closest_span("", "x") is None and closest_span("x", "  ") is None

    def test_a_quote_longer_than_the_turn_takes_the_whole_turn(self):
        assert closest_span("Roof waits.", "the roof waits for spring") == "Roof waits."

    @pytest.mark.parametrize("turn, quote, span", [
        ("The roof waits — then the shed.", "waits then the", "waits — then the"),
        ("Paint - tomorrow the shed", "paint tomorrow", "Paint - tomorrow"),
        ("Paint it - blue - then\n— wait.", "it blue then wait", "it - blue - then — wait."),
    ])
    def test_an_exact_quote_across_a_dash_keeps_every_word_and_the_dash(self, turn, quote, span):
        assert closest_span(turn, quote) == span

    def test_a_misspelt_quote_across_a_dash_keeps_every_word_and_the_dash(self):
        assert closest_span("The roof waits — then the shed.", "waits than the") == "waits — then the"
        assert closest_span("Paint - tomorrow the shed", "pant tomorrow") == "Paint - tomorrow"

    def test_a_dash_in_the_quote_is_not_counted_as_a_word(self):
        assert closest_span("The roof waits, then the shed.", "waits — then the") == "waits, then the"

    def test_a_dash_beside_the_span_is_not_copied(self):
        assert closest_span("The roof - the shed waits - for spring", "the shed waits") == "the shed waits"

    def test_a_dash_at_the_end_of_a_turn_shorter_than_the_quote_is_not_copied(self):
        assert closest_span("Roof waits —", "the roof waits for spring") == "Roof waits"

    @pytest.mark.parametrize("mark", ["🙂", "•", "…", "**", ">", "/", "«", "- - -"])
    def test_any_word_with_no_letter_or_digit_is_copied_but_not_counted(self, mark):
        assert closest_span(f"The roof waits {mark} then the shed.", "waits then the") == f"waits {mark} then the"

    def test_a_turn_or_quote_of_dashes_only_is_none(self):
        assert closest_span("— - —", "the roof") is None
        assert closest_span("The roof waits.", "—") is None

    def test_quoted_picks_marks_the_span_does_not_hold(self):
        assert quoted("plain") == '"plain"'
        assert quoted('say "go"') == "“say \"go\"”"
        assert quoted('a "b" “c”') == '«a "b" “c”»'
        assert quoted('a "b" “c” «d»') == '"a b “c” «d»"'
