"""The playbook engine of the project pilot (`infrastructure/playbook_pilot.py`): the code events, the selectors, the
once-per-generation placement through a real workspace handler over a real read-only playbook root, the guidance hook
and the success-only ledger. The tree is the validation harness's stub tree (its entries read `<tag>…</tag>`); no
shipped text is pinned and text constants are referred to by name."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.exceptions import PlaybookError
from src.domain.llm import ToolCall
from src.domain.playbook import (
    POINTER_LINE, WORKER_RESULT_RUN_ORIGIN, Playbook, PlaybookEvent, PlaybookFile, PlaybookTrace, render_pointer_block,
    render_selector_group,
)
from src.domain.workspace import WorkspaceReferences
from src.infrastructure.delegation_engine import DELEGATE_TOOL_NAME, ToolResult
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.infrastructure.workspace_tools import make_workspace_handler
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

STUB = Path(__file__).resolve().parents[3] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"
PLAYBOOK = load_playbook(STUB)
COMMON, GOAL, AREA = "playbook/common/stub-common.md", "playbook/goal/stub-goal.md", "playbook/area/stub-area.md"
WORKER = "playbook/common/events/worker-result.md"
DELEGATED = "playbook/common/events/delegated-result.md"
FOLD = "playbook/common/events/after-fold.md"
USER, SLUG = "usr-1", "garden-shed"
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _handler(playbook: Playbook = PLAYBOOK):
    service = WorkspaceService(InMemoryWorkspaceStore()).with_playbook(playbook)
    return make_workspace_handler(service, USER, "chat", None, WorkspaceReferences(), playbook=True)


class Selector:
    """A scripted selector: answers with `answer` (or raises it), every call recorded."""

    def __init__(self, answer: Any = ()) -> None:
        self.answer, self.calls = answer, []

    async def __call__(self, **kwargs: Any) -> List[str]:
        self.calls.append(kwargs)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return list(self.answer)


def _pilot(selector=None, **kw) -> PlaybookPilot:
    kw.setdefault("clock", lambda: NOW)
    ids = iter(range(1000))
    kw.setdefault("call_id", lambda: f"toolu_{next(ids)}")
    return PlaybookPilot(PLAYBOOK, selector=selector, **kw)


async def _begin(pilot, *, origin="chat", owner=True, generation=1, project_type="goal") -> PlaybookTrace:
    return await pilot.begin(user_id=USER, slug=SLUG, project_type=project_type, generation=generation,
                             run_origin=origin, owner_turn=owner)


def _view_results(placement) -> List[str]:
    return [p.tool_response["response"]["result"] for m in placement.messages for p in m.parts if p.tool_response]


class TestConstruction:
    def test_an_event_pointer_naming_no_entry_refuses_to_start(self):
        with pytest.raises(PlaybookError) as e:
            PlaybookPilot(PLAYBOOK, event_pointers={PlaybookEvent.FOLD: ("playbook/common/events/none.md",)})
        assert "playbook/common/events/none.md" in str(e.value)

    def test_the_tree_is_exposed(self):
        assert _pilot().playbook is PLAYBOOK


class TestBegin:
    async def test_a_plain_run_sees_no_event(self):
        trace = await _begin(_pilot())
        assert (trace.events, trace.event_pointers, trace.at) == ([], [], NOW)

    async def test_a_workers_result_points_to_its_entry(self):
        trace = await _begin(_pilot(), origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert (trace.events, trace.event_pointers) == ([PlaybookEvent.WORKER_RESULT.value], [WORKER])

    async def test_the_first_run_of_a_higher_generation_is_the_fold_once(self):
        pilot = _pilot()
        first = await _begin(pilot, generation=1)
        await pilot.commit(first, "reply")
        assert first.events == []                           # nothing seen before: not a fold
        second = await _begin(pilot, generation=2)
        assert (second.events, second.event_pointers) == ([PlaybookEvent.FOLD.value], [FOLD])
        await pilot.commit(second, "reply")
        assert (await _begin(pilot, generation=2)).events == []       # the generation is seen now

    async def test_an_uncommitted_run_does_not_mark_the_generation_seen(self):
        pilot = _pilot()
        await pilot.commit(await _begin(pilot, generation=1), "r")
        await _begin(pilot, generation=2)                              # failed turn: never committed
        assert (await _begin(pilot, generation=2)).events == [PlaybookEvent.FOLD.value]

    async def test_both_events_keep_their_order_without_repeats(self):
        pilot = _pilot()
        await pilot.commit(await _begin(pilot, generation=1), "r")
        trace = await _begin(pilot, generation=2, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert trace.event_pointers == [WORKER, FOLD]

    async def test_the_generation_is_seen_per_project(self):
        pilot = _pilot()
        await pilot.commit(await _begin(pilot, generation=1), "r")
        other = await pilot.begin(user_id=USER, slug="other", project_type="goal", generation=5, run_origin="chat",
                                  owner_turn=True)
        assert other.events == []

    async def test_the_filter_switches_a_pointer_off_and_the_trace_lists_it_once(self):
        pilot = _pilot(pointer_filter=lambda trace, path: path != WORKER)
        trace = await _begin(pilot, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert (trace.event_pointers, trace.filtered) == ([], [WORKER])
        assert pilot.event_pointer_block(trace) == ""


class TestSelect:
    async def test_no_selector_chooses_nothing(self):
        pilot = _pilot()
        assert await pilot.select(await _begin(pilot), "hello", account_id="acc-1") == []

    async def test_only_the_owners_turn_selects(self):
        selector = Selector(["common/stub-common.md"])
        pilot = _pilot(selector)
        trace = await _begin(pilot, owner=False)
        assert await pilot.select(trace, "hello", account_id="acc-1") == [] and selector.calls == []

    async def test_one_call_for_both_groups_with_the_union_of_choices_and_both_inputs(self):
        selector = Selector(["common/stub-common.md", "goal/stub-goal.md"])
        pilot = _pilot(selector)
        await pilot.commit(await _begin(pilot), "the last reply")
        trace = await _begin(pilot)
        chosen = await pilot.select(trace, "the owner's words", account_id="acc-1")
        assert chosen == [COMMON, GOAL] == trace.note_pointers
        assert trace.selected == {"playbook/common/": [COMMON], "playbook/goal/": [GOAL]}
        [call] = selector.calls
        blocks = call["group_block"].split("\n\n")
        assert [b.split("\n", 1)[0] for b in blocks if b.startswith("Group folder")] == [
            "Group folder: common/", "Group folder: goal/"]
        assert call["choices"] == ["common/stub-common.md", "goal/stub-goal.md"]   # never the events folder's
        assert (call["owner_message"], call["last_reply"]) == ("the owner's words", "the last reply")
        assert (call["user_id"], call["account_id"]) == (USER, "acc-1")

    async def test_each_group_block_is_rendered_by_the_domain(self):
        selector = Selector()
        pilot = _pilot(selector)
        await pilot.select(await _begin(pilot), "x", account_id=None)
        expected = "\n\n".join(render_selector_group(PLAYBOOK, g) for g in ("playbook/common/", "playbook/goal/"))
        assert selector.calls[0]["group_block"] == expected

    async def test_a_selector_failure_chooses_nothing_and_is_recorded_once(self):
        pilot = _pilot(Selector(RuntimeError("boom")))
        trace = await _begin(pilot)
        assert await pilot.select(trace, "x", account_id=None) == []
        assert (trace.selector_failures, trace.selected, trace.note_pointers) == (["all"], {}, [])

    async def test_an_answer_outside_the_union_is_dropped_and_repeats_collapse(self):
        pilot = _pilot(Selector(["goal/stub-goal.md", "common/stub-common.md", "../x.md", "area/stub-area.md",
                                 "goal/stub-goal.md", "common/events/worker-result.md"]))
        trace = await _begin(pilot)
        assert await pilot.select(trace, "x", account_id=None) == [GOAL, COMMON]
        assert trace.selected == {"playbook/common/": [COMMON], "playbook/goal/": [GOAL]}

    async def test_a_group_nothing_was_chosen_in_is_listed_empty(self):
        pilot = _pilot(Selector(["goal/stub-goal.md"]))
        trace = await _begin(pilot)
        await pilot.select(trace, "x", account_id=None)
        assert trace.selected == {"playbook/common/": [], "playbook/goal/": [GOAL]}

    async def test_a_project_type_without_a_folder_asks_only_the_common_group(self):
        selector = Selector(["common/stub-common.md"])
        pilot = _pilot(selector)
        trace = await _begin(pilot, project_type="nothing")
        assert await pilot.select(trace, "x", account_id=None) == [COMMON]
        assert selector.calls[0]["choices"] == ["common/stub-common.md"]
        assert list(trace.selected) == ["playbook/common/"]

    async def test_the_common_type_does_not_ask_its_group_twice(self):
        selector = Selector()
        pilot = _pilot(selector)
        await pilot.select(await _begin(pilot, project_type="common"), "x", account_id=None)
        assert selector.calls[0]["choices"] == ["common/stub-common.md"]

    async def test_a_group_without_entries_is_left_out_of_the_call(self):
        tree = Playbook(files={p: f for p, f in PLAYBOOK.files.items() if p != GOAL}, updated=NOW)
        selector = Selector()
        pilot = PlaybookPilot(tree, selector=selector, event_pointers={})
        trace = await _begin(pilot)
        await pilot.select(trace, "x", account_id=None)
        assert selector.calls[0]["choices"] == ["common/stub-common.md"]
        assert "Group folder: goal/" not in selector.calls[0]["group_block"]
        assert list(trace.selected) == ["playbook/common/"]

    async def test_no_choices_at_all_makes_no_call(self):
        selector = Selector()
        pilot = PlaybookPilot(Playbook(files={"playbook/common/index.md": PLAYBOOK.get("playbook/common/index.md")},
                                       updated=NOW), selector=selector, event_pointers={})
        assert await pilot.select(await _begin(pilot), "x", account_id=None) == [] and selector.calls == []

    async def test_the_filter_drops_a_chosen_pointer_and_the_note_block_follows(self):
        pilot = _pilot(Selector(["common/stub-common.md", "goal/stub-goal.md"]),
                       pointer_filter=lambda trace, path: path != COMMON)
        trace = await _begin(pilot)
        assert await pilot.select(trace, "x", account_id=None) == [GOAL]
        assert trace.filtered == [COMMON]
        assert pilot.note_pointer_block(trace) == render_pointer_block([PLAYBOOK.get(GOAL)])

    def test_the_note_block_is_empty_without_pointers(self):
        trace = PlaybookTrace(at=NOW, user_id=USER, slug=SLUG, project_type="goal", generation=1, run_origin="chat",
                              owner_turn=True)
        assert _pilot().note_pointer_block(trace) == ""

    async def test_event_block_lists_the_event_pointers(self):
        pilot = _pilot()
        trace = await _begin(pilot, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert pilot.event_pointer_block(trace) == render_pointer_block([PLAYBOOK.get(WORKER)])
        assert POINTER_LINE.format(tag="worker-result", path=WORKER) in pilot.event_pointer_block(trace)


class TestPlace:
    async def test_a_pointed_entry_is_placed_as_a_workspace_view_of_its_path(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        placement = await pilot.place(_handler(), USER, SLUG, 1, [COMMON, GOAL], trace)
        assert [m.role for m in placement.messages] == ["model", "user"]
        calls = [p.tool_call for p in placement.messages[0].parts if p.tool_call]
        assert [c.args for c in calls] == [{"command": "view", "path": COMMON}, {"command": "view", "path": GOAL}]
        assert [c.thought_signature for c in calls] == ["toolu_0", "toolu_1"]
        results = _view_results(placement)
        assert results[0].startswith("<stub-common>") and results[0].endswith("</stub-common>")
        assert placement.placed == ((COMMON, PLAYBOOK.get(COMMON).sha256), (GOAL, PLAYBOOK.get(GOAL).sha256))
        assert (trace.placed, trace.pending) == ([COMMON, GOAL], list(placement.placed))

    async def test_a_path_twice_in_one_call_is_placed_once_and_unknown_paths_are_ignored(self):
        pilot = _pilot()
        placement = await pilot.place(_handler(), USER, SLUG, 1, [COMMON, COMMON, "playbook/none.md"])
        assert [p for p, _ in placement.placed] == [COMMON]

    async def test_nothing_is_placed_twice_within_a_turn(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        again = await pilot.place(handler, USER, SLUG, 1, [COMMON, GOAL], trace)
        assert [p for p, _ in again.placed] == [GOAL]
        assert trace.already_placed == [COMMON]

    async def test_the_ledger_is_written_only_by_commit(self):
        pilot, handler = _pilot(), _handler()
        failed = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], failed)
        pilot.end(failed)                                          # the turn did not succeed
        retry = await _begin(pilot)
        assert (await pilot.place(handler, USER, SLUG, 1, [COMMON], retry)).placed != ()
        await pilot.commit(retry, "ok")
        later = await _begin(pilot)
        assert (await pilot.place(handler, USER, SLUG, 1, [COMMON, GOAL], later)).placed == (
            (GOAL, PLAYBOOK.get(GOAL).sha256),)
        assert later.already_placed == [COMMON]

    async def test_a_new_generation_places_again(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        await pilot.commit(trace, "ok")
        folded = await _begin(pilot, generation=2)
        assert (await pilot.place(handler, USER, SLUG, 2, [COMMON], folded)).placed != ()

    async def test_the_ledger_belongs_to_the_project(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        await pilot.commit(trace, "ok")
        assert (await pilot.place(handler, USER, "other", 1, [COMMON])).placed != ()

    async def test_a_changed_body_is_placed_again(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        await pilot.commit(trace, "ok")
        files = dict(PLAYBOOK.files)
        files[COMMON] = PlaybookFile(path=COMMON, text="new body", sha256="0" * 64)
        edited = Playbook(files=files, updated=NOW)
        edited_pilot = _pilot()
        edited_pilot._shared = pilot._shared                  # the same process memory, the entry's text changed
        edited_pilot._playbook = edited
        placement = await edited_pilot.place(_handler(edited), USER, SLUG, 1, [COMMON])
        assert placement.placed == ((COMMON, "0" * 64),)

    async def test_without_a_handler_nothing_is_placed_and_nothing_is_marked(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        placement = await pilot.place(None, USER, SLUG, 1, [COMMON], trace)
        assert (placement.messages, placement.placed, trace.pending, trace.placed) == ((), (), [], [])

    async def test_a_view_the_handler_fails_is_left_out(self):
        good = _handler()

        async def handler(call: ToolCall) -> ToolResult:
            if call.args["path"] == COMMON:
                return ToolResult(name="workspace", result_str="Tool error: no", failed=True)
            return await good(call)

        pilot = _pilot()
        trace = await _begin(pilot)
        placement = await pilot.place(handler, USER, SLUG, 1, [COMMON, GOAL], trace)
        assert [p for p, _ in placement.placed] == [GOAL] and trace.placed == [GOAL]

    async def test_when_every_view_fails_nothing_is_placed(self):
        async def handler(call: ToolCall) -> ToolResult:
            return ToolResult(name="workspace", result_str="Tool error: no", failed=True)

        placement = await _pilot().place(handler, USER, SLUG, 1, [COMMON])
        assert (placement.messages, placement.placed) == ((), ())

    async def test_without_a_trace_the_ledger_still_decides(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        await pilot.commit(trace, "ok")
        assert (await pilot.place(handler, USER, SLUG, 1, [COMMON])).placed == ()


class TestResultGuidance:
    @staticmethod
    def _delegate(intent="search_web"):
        return ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": intent}, thought_signature="toolu_d")

    async def test_another_tool_gets_nothing(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        out = await pilot.result_guidance(trace, _handler(), ToolCall(name="workspace", args={}),
                                          ToolResult(name="workspace", result_str="r"))
        assert out == (None, []) and trace.guidance == []

    async def test_a_delegated_result_gets_the_pointer_block_and_the_unplaced_body(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        guidance, messages = await pilot.result_guidance(
            trace, _handler(), self._delegate(), ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert guidance == render_pointer_block([PLAYBOOK.get(DELEGATED)])
        assert [m.role for m in messages] == ["model", "user"] and "<delegated-result>" in _view_results_of(messages)[0]
        assert trace.guidance == [("search_web", [DELEGATED])]
        assert trace.events == [PlaybookEvent.DELEGATED_RESULT.value]

    async def test_a_second_delegated_result_places_nothing_again_and_the_event_is_listed_once(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        result = ToolResult(name=DELEGATE_TOOL_NAME, result_str="r")
        await pilot.result_guidance(trace, handler, self._delegate(), result)
        guidance, messages = await pilot.result_guidance(trace, handler, self._delegate("other"), result)
        assert guidance and messages == []
        assert trace.events == [PlaybookEvent.DELEGATED_RESULT.value] and len(trace.guidance) == 2

    async def test_a_call_without_an_intent_is_recorded_with_an_empty_one(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        await pilot.result_guidance(trace, None, ToolCall(name=DELEGATE_TOOL_NAME, args={}),
                                    ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert trace.guidance == [("", [DELEGATED])]

    async def test_a_filtered_pointer_gives_no_guidance(self):
        pilot = _pilot(pointer_filter=lambda trace, path: path != DELEGATED)
        trace = await _begin(pilot)
        out = await pilot.result_guidance(trace, _handler(), self._delegate(),
                                          ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert out == (None, []) and trace.filtered == [DELEGATED] and trace.guidance == []


def _view_results_of(messages) -> List[str]:
    return [p.tool_response["response"]["result"] for m in messages for p in m.parts if p.tool_response]


class TestCommitAndEnd:
    async def test_commit_keeps_the_reply_for_the_next_selector_and_marks_the_trace(self):
        pilot = _pilot(Selector())
        trace = await _begin(pilot)
        await pilot.commit(trace, "the reply")
        assert (trace.committed, trace.ended) == (True, True)
        selector = Selector()
        copy = pilot.with_selector(selector)
        await copy.select(await _begin(copy), "x", account_id=None)
        assert selector.calls[0]["last_reply"] == "the reply"

    async def test_an_empty_reply_keeps_the_previous_one(self):
        pilot = _pilot()
        await pilot.commit(await _begin(pilot), "first")
        await pilot.commit(await _begin(pilot), "")
        selector = Selector()
        copy = pilot.with_selector(selector)
        await copy.select(await _begin(copy), "x", account_id=None)
        assert selector.calls[0]["last_reply"] == "first"

    async def test_a_higher_generation_drops_the_folded_ledger_only(self):
        pilot, handler = _pilot(), _handler()
        for generation, project in ((1, SLUG), (1, "other")):
            trace = await pilot.begin(user_id=USER, slug=project, project_type="goal", generation=generation,
                                      run_origin="chat", owner_turn=True)
            await pilot.place(handler, USER, project, generation, [COMMON], trace)
            await pilot.commit(trace, "ok")
        trace = await _begin(pilot, generation=2)
        await pilot.commit(trace, "ok")
        assert (USER, SLUG, 1) not in pilot._shared.placed and (USER, "other", 1) in pilot._shared.placed

    async def test_a_late_commit_of_an_older_generation_does_not_move_the_seen_one_back(self):
        pilot = _pilot()
        await pilot.commit(await _begin(pilot, generation=3), "ok")
        await pilot.commit(await _begin(pilot, generation=2), "ok")
        assert (await _begin(pilot, generation=3)).events == []

    async def test_end_hands_the_trace_to_the_sink_once(self):
        sunk: List[PlaybookTrace] = []
        pilot = _pilot(trace_sink=sunk.append)
        trace = await _begin(pilot)
        pilot.end(trace)
        pilot.end(trace)
        await pilot.commit(trace, "late")
        assert sunk == [trace] and trace.committed is True

    async def test_a_failing_sink_never_breaks_the_turn(self):
        def sink(trace):
            raise RuntimeError("sink down")

        pilot = _pilot(trace_sink=sink)
        trace = await _begin(pilot)
        await pilot.commit(trace, "ok")
        assert trace.ended is True


class TestPerUserCopies:
    async def test_a_copy_shares_the_ledger_and_the_tree_with_its_own_selector(self):
        pilot = _pilot()
        user_copy = pilot.with_selector(Selector(["goal/stub-goal.md"]))
        handler = _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, USER, SLUG, 1, [COMMON], trace)
        await pilot.commit(trace, "ok")
        assert user_copy.playbook is PLAYBOOK
        assert (await user_copy.place(handler, USER, SLUG, 1, [COMMON])).placed == ()
        chosen = await user_copy.select(await _begin(user_copy), "x", account_id=None)
        assert chosen == [GOAL] and await pilot.select(await _begin(pilot), "x", account_id=None) == []

    async def test_a_copy_keeps_the_sink_filter_clock_and_events(self):
        sunk = []
        pilot = _pilot(trace_sink=sunk.append, pointer_filter=lambda t, p: p != WORKER)
        copy = pilot.with_selector(None)
        trace = await _begin(copy, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert (trace.at, trace.filtered) == (NOW, [WORKER])
        copy.end(trace)
        assert sunk == [trace]


class TestDefaults:
    async def test_the_default_clock_and_call_ids(self):
        pilot = PlaybookPilot(PLAYBOOK)
        trace = await _begin(pilot)
        assert trace.at.tzinfo is not None
        placement = await pilot.place(_handler(), USER, SLUG, 1, [COMMON, GOAL], trace)
        ids = [p.tool_call.thought_signature for p in placement.messages[0].parts if p.tool_call]
        assert len(set(ids)) == 2 and all(i.startswith("toolu_") for i in ids)

    async def test_a_path_the_filter_keeps_switching_off_is_listed_once(self):
        pilot = _pilot(pointer_filter=lambda trace, path: False)
        trace = await _begin(pilot)
        call = ToolCall(name=DELEGATE_TOOL_NAME, args={})
        for _ in range(2):
            await pilot.result_guidance(trace, None, call, ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert trace.filtered == [DELEGATED]


class TestSelectorHistory:
    async def test_the_selector_gets_the_history_the_reader_returns(self):
        from src.domain.playbook import PlaybookHistoryTurn
        turns = [PlaybookHistoryTurn("first", "answer one")]

        async def reader(user_id, slug):
            return turns
        selector = Selector()
        pilot = _pilot(selector, history_reader=reader)
        await pilot.select(await _begin(pilot), "now", account_id=None)
        assert selector.calls[0]["history"] == turns

    async def test_a_failed_read_selects_with_an_empty_history(self, caplog):
        async def reader(user_id, slug):
            raise RuntimeError("store down")
        selector = Selector(["common/stub-common.md"])
        pilot = _pilot(selector, history_reader=reader)
        assert await pilot.select(await _begin(pilot), "now", account_id=None) == [COMMON]
        assert selector.calls[0]["history"] == [] and "history read failed" in caplog.text

    async def test_a_copy_for_a_user_keeps_the_reader(self):
        from src.domain.playbook import PlaybookHistoryTurn

        async def reader(user_id, slug):
            return [PlaybookHistoryTurn("w", "a")]
        selector = Selector()
        pilot = _pilot(history_reader=reader).with_selector(selector)
        await pilot.select(await _begin(pilot), "now", account_id=None)
        assert selector.calls[0]["history"] == [PlaybookHistoryTurn("w", "a")]
