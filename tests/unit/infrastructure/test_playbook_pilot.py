"""The playbook engine of the project pilot (`infrastructure/playbook_pilot.py`): the code events, the selectors, the
once-per-run placement (one text the run's request carries, nothing remembered across runs) through a real workspace
handler over a real read-only playbook root, the guidance hook and the commit. The tree is the validation harness's stub tree (its entries read `<tag>…</tag>`); no
shipped text is pinned and text constants are referred to by name."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from src.adapters.filesystem_playbook_loader import load_playbook
from src.domain.exceptions import PlaybookError
from src.domain.llm import ToolCall
from src.domain.playbook import (
    SELECTOR_POINTER_LINE, WORKER_RESULT_RUN_ORIGIN, Playbook, PlaybookEvent, PlaybookTrace,
    PLACED_ENTRIES_HEADER, render_placed_entries, render_pointer_block, render_selector_group,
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
    return PlaybookPilot(PLAYBOOK, selector=selector, **kw)


async def _begin(pilot, *, origin="chat", owner=True, generation=1, project_type="goal") -> PlaybookTrace:
    return await pilot.begin(user_id=USER, slug=SLUG, project_type=project_type, generation=generation,
                             run_origin=origin, owner_turn=owner)


class _Spy:
    """A workspace handler that records every call it gets and answers through the real one."""

    def __init__(self, handler) -> None:
        self.handler, self.calls = handler, []

    async def __call__(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        return await self.handler(call)


async def _views(paths, playbook: Playbook = PLAYBOOK) -> List[str]:
    """Each path's text as a model's own `view` of it reads (the bytes a placement must carry)."""
    handler = _handler(playbook)
    return [(await handler(ToolCall(name="workspace", args={"command": "view", "path": p}))).result_str for p in paths]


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
        assert pilot.note_pointer_block(trace) == render_pointer_block([PLAYBOOK.get(GOAL)], SELECTOR_POINTER_LINE)

    def test_the_note_block_is_empty_without_pointers(self):
        trace = PlaybookTrace(at=NOW, user_id=USER, slug=SLUG, project_type="goal", generation=1, run_origin="chat",
                              owner_turn=True)
        assert _pilot().note_pointer_block(trace) == ""

    async def test_event_block_lists_the_event_pointers(self):
        pilot = _pilot()
        trace = await _begin(pilot, origin=WORKER_RESULT_RUN_ORIGIN, owner=False)
        assert pilot.event_pointer_block(trace) == render_pointer_block([PLAYBOOK.get(WORKER)], SELECTOR_POINTER_LINE)
        assert SELECTOR_POINTER_LINE.format(tag="worker-result", path=WORKER) in pilot.event_pointer_block(trace)


class TestPlace:
    async def test_a_pointed_entry_is_placed_as_the_text_of_a_workspace_view_of_its_path(self):
        pilot, spy = _pilot(), _Spy(_handler())
        trace = await _begin(pilot)
        placement = await pilot.place(spy, [COMMON, GOAL], trace)
        assert [(c.name, c.args) for c in spy.calls] == [
            ("workspace", {"command": "view", "path": COMMON}), ("workspace", {"command": "view", "path": GOAL})]
        common, goal = await _views([COMMON, GOAL])
        assert common.startswith("<stub-common>") and common.endswith("</stub-common>")
        assert placement.text == f"{PLACED_ENTRIES_HEADER}\n\n{common}\n\n{goal}"   # one note, no tool turn
        assert placement.placed == ((COMMON, PLAYBOOK.get(COMMON).sha256), (GOAL, PLAYBOOK.get(GOAL).sha256))
        assert (trace.placed, trace.already_placed) == ([COMMON, GOAL], [])

    async def test_a_path_twice_in_one_call_is_placed_once_and_unknown_paths_are_ignored(self):
        pilot = _pilot()
        placement = await pilot.place(_handler(), [COMMON, COMMON, "playbook/none.md"])
        assert [p for p, _ in placement.placed] == [COMMON]

    async def test_nothing_is_placed_twice_within_a_turn(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, [COMMON], trace)
        again = await pilot.place(handler, [COMMON, GOAL], trace)
        assert [p for p, _ in again.placed] == [GOAL]
        assert trace.already_placed == [COMMON]

    async def test_without_a_handler_nothing_is_placed_and_nothing_is_marked(self):
        pilot = _pilot()
        trace = await _begin(pilot)
        placement = await pilot.place(None, [COMMON], trace)
        assert (placement.text, placement.placed, trace.placed, trace.already_placed) == ("", (), [], [])

    async def test_a_view_the_handler_fails_is_left_out(self):
        good = _handler()

        async def handler(call: ToolCall) -> ToolResult:
            if call.args["path"] == COMMON:
                return ToolResult(name="workspace", result_str="Tool error: no", failed=True)
            return await good(call)

        pilot = _pilot()
        trace = await _begin(pilot)
        placement = await pilot.place(handler, [COMMON, GOAL], trace)
        assert [p for p, _ in placement.placed] == [GOAL] and trace.placed == [GOAL]

    async def test_when_every_view_fails_nothing_is_placed(self):
        async def handler(call: ToolCall) -> ToolResult:
            return ToolResult(name="workspace", result_str="Tool error: no", failed=True)

        placement = await _pilot().place(handler, [COMMON])
        assert (placement.text, placement.placed) == ("", ())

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
        guidance, notes = await pilot.result_guidance(
            trace, _handler(), self._delegate(), ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert guidance == render_pointer_block([PLAYBOOK.get(DELEGATED)], SELECTOR_POINTER_LINE)
        (view,) = await _views([DELEGATED])
        assert view.startswith("<delegated-result>")
        assert notes == [f"{PLACED_ENTRIES_HEADER}\n\n{view}"]          # one note, the body only (no tool turn)
        assert PLACED_ENTRIES_HEADER not in guidance and view not in guidance    # the field only names the entry
        assert trace.guidance == [("search_web", [DELEGATED])] and trace.placed == [DELEGATED]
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

    @staticmethod
    async def _either(ranked: bool):
        """The selector pilot over the stub tree, or the ranked one over the moment tree: (pilot, trace, handler, card)."""
        if ranked:
            pilot = _result_pilot()
            return pilot, await _begin_ranked(pilot), _handler(MOMENT_TREE), _SPECIALIST
        pilot = _pilot()
        return pilot, await _begin(pilot), _handler(), DELEGATED

    @pytest.mark.parametrize("ranked", [False, True])
    async def test_a_real_sync_answer_gets_the_event_card(self, ranked):
        pilot, trace, handler, card = await self._either(ranked)
        guidance, _ = await pilot.result_guidance(
            trace, handler, self._delegate("tasks"), ToolResult(name=DELEGATE_TOOL_NAME, result_str="Task added."))
        assert guidance and trace.events == [PlaybookEvent.DELEGATED_RESULT.value]
        assert trace.guidance == [("tasks", [card])]

    @pytest.mark.parametrize("ranked", [False, True])
    @pytest.mark.parametrize("result", [
        # A started job's acknowledgement: the engine marks it with the intent that answers later.
        ToolResult(name=DELEGATE_TOOL_NAME, result_str='{"status": "started"}', async_intent="deep_research"),
        # The engine's rejection branch and an unavailable intent: refusals.
        ToolResult(name=DELEGATE_TOOL_NAME, result_str="Tool note: Specialist agent rejected the request.", failed=True),
        ToolResult(name=DELEGATE_TOOL_NAME, result_str="Tool error: the intent is turned off", failed=True),
        ToolResult(name=DELEGATE_TOOL_NAME, result_str="AGENT ERROR: Max retries exceeded", failed=True),
        ToolResult(name=DELEGATE_TOOL_NAME, result_str="  "),
    ], ids=["async-start", "rejected", "unavailable", "failed", "blank"])
    async def test_no_answer_gets_no_event_card(self, ranked, result):
        pilot, trace, handler, _ = await self._either(ranked)
        out = await pilot.result_guidance(trace, handler, self._delegate("tasks"), result)
        assert out == (None, [])
        assert trace.events == [] and trace.guidance == [] and trace.placed == []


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
    async def test_a_copy_shares_the_tree_and_no_placement_record_with_its_own_selector(self):
        pilot = _pilot()
        user_copy = pilot.with_selector(Selector(["goal/stub-goal.md"]))
        handler = _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, [COMMON], trace)
        await pilot.commit(trace, "ok")
        assert user_copy.playbook is PLAYBOOK
        later = await _begin(user_copy)                    # a later run of the copy places the entry again
        again = await user_copy.place(handler, [COMMON], later)
        assert again.placed == ((COMMON, PLAYBOOK.get(COMMON).sha256),) and later.already_placed == []
        assert again.text == f"{PLACED_ENTRIES_HEADER}\n\n{(await _views([COMMON]))[0]}"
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
    async def test_the_default_clock_and_a_default_pilots_placement(self):
        pilot = PlaybookPilot(PLAYBOOK)
        trace = await _begin(pilot)
        assert trace.at.tzinfo is not None
        placement = await pilot.place(_handler(), [COMMON, GOAL], trace)
        common, goal = await _views([COMMON, GOAL])
        assert placement.text == f"{PLACED_ENTRIES_HEADER}\n\n{common}\n\n{goal}"
        assert [p for p, _ in placement.placed] == [COMMON, GOAL]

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


# -- the ranked path (chain ranking, PROJECT_PLAYBOOK_RANKING) ---------------------------------------------------------

import functools  # noqa: E402
import logging  # noqa: E402

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files  # noqa: E402
from src.domain.chain_selection import TURN_START_INPUT, ChainSelection  # noqa: E402
from src.domain.moment_cut import Contour, cut  # noqa: E402
from src.domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree  # noqa: E402
from src.domain.moment_playbook import load_moment_playbook  # noqa: E402
from src.domain.moment_vocabulary import ContourType  # noqa: E402
from src.domain.ranking import ConversationTurn  # noqa: E402
from src.domain.playbook import PlaybookHistoryTurn  # noqa: E402
from src.domain.run_inputs import owner_text_input  # noqa: E402

_FILES, _UPDATED = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
MOMENT_TREE = moment_tree(_FILES, _UPDATED)
MOMENTS = load_moment_playbook(_FILES)
SHED = Contour(("Garden shed",), ContourType.GOAL)
OWNER_MESSAGE = "The roofing felt is ordered, 10 m²."
PURPOSE = "A dry garden shed, standing and locking by June."
WORKER_EVENT = "playbook/events/worker-result.md"


def _chains(contour: Contour = SHED):
    return cut(MOMENTS, "moments", [contour], TURN_START_INPUT)


class Ranker:
    """A scripted ranker: answers with `answer` (or raises it), every keyword call recorded."""

    def __init__(self, answer: Any = None) -> None:
        self.answer = answer if answer is not None else ChainSelection(chains=_chains()[:2])
        self.calls: List[Dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> ChainSelection:
        self.calls.append(kwargs)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _ranked(ranker=None, **kw) -> PlaybookPilot:
    kw.setdefault("clock", lambda: NOW)
    kw.setdefault("event_pointers", MOMENT_EVENT_POINTERS)
    return PlaybookPilot(MOMENT_TREE, ranker=ranker or Ranker(),
                         slicer=functools.partial(moment_tree, _FILES, _UPDATED), **kw)


async def _begin_ranked(pilot, *, title="Garden shed", description=PURPOSE, project_type="goal",
                        slug=SLUG, owner=True, origin="chat") -> PlaybookTrace:
    return await pilot.begin(user_id=USER, slug=slug, project_type=project_type, generation=1, run_origin=origin,
                             owner_turn=owner, title=title, description=description)


class TestRankedSelect:
    async def test_the_chosen_cards_are_the_runs_to_place_with_their_relevance_and_the_note_points_nothing(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        chosen = await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
        assert chosen == list(ranker.answer.paths) == trace.note_pointers
        assert trace.selected == {"playbook/moments/": chosen}
        assert trace.relevance == {p: f"{i + 1} of {len(chosen)}" for i, p in enumerate(chosen)}
        assert pilot.note_pointer_block(trace) == ""
        assert pilot.ranked and trace.selector_failures == []

    async def test_the_ranker_is_called_with_the_titled_contour_its_purpose_and_the_message(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
        (call,) = ranker.calls
        assert call["contours"] == [SHED] and call["purposes"] == {("Garden shed",): PURPOSE}
        assert "owner_message" not in call and list(call["pieces"]) == [owner_text_input(OWNER_MESSAGE)]
        assert (call["user_id"], call["account_id"]) == (USER, "acc-1")

    async def test_without_a_title_the_slug_names_the_contour_and_without_a_description_the_type_alone_ranks(self, caplog):
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        with caplog.at_level(logging.INFO):
            for _ in range(2):
                trace = await _begin_ranked(pilot, title=None, description=None, project_type="area", slug="car")
                await pilot.select(trace, OWNER_MESSAGE, account_id=None)
        assert ranker.calls[0]["contours"] == [Contour(("car",), ContourType.AREA)]
        assert ranker.calls[0]["purposes"] == {} and ranker.calls[0]["account_id"] == ""
        assert len([r for r in caplog.records if "no description project=car" in r.getMessage()]) == 1

    async def test_a_work_project_is_ranked_like_any_other(self):
        """A tree of its own, so the shipped cards do not move it: the shipped events, two moments open to every type,
        one for a goal and one for an area mode. A work contour (no modes) reaches exactly the two open moments."""
        entry = "When: when it applies.\n\nDo the thing.\n"
        files = {**{p: t for p, t in _FILES.items() if p.startswith("events/")},
                 "moments/asked-to-choose_by_owner-message.md": entry, "moments/harm-now.md": entry,
                 "moments/step-reported_by_owner-message_for_goal.md": entry,
                 "moments/check-reported_by_owner-message_for_area-standard.md": entry}
        work = Contour(("Roof job",), ContourType.WORK)
        ranker = Ranker(ChainSelection(chains=cut(load_moment_playbook(files), "moments", [work], TURN_START_INPUT)))
        pilot = PlaybookPilot(moment_tree(files, _UPDATED), ranker=ranker, clock=lambda: NOW,
                              slicer=functools.partial(moment_tree, files, _UPDATED), event_pointers=MOMENT_EVENT_POINTERS)
        trace = await _begin_ranked(pilot, title="Roof job", project_type="work")
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert ranker.calls[0]["contours"] == [work]
        assert trace.note_pointers == ["playbook/moments/asked-to-choose_by_owner-message.md",
                                       "playbook/moments/harm-now.md"]

    async def test_the_pointer_filter_drops_a_chains_card_and_its_relevance(self):
        ranker = Ranker()
        dropped = ranker.answer.paths[0]
        pilot = _ranked(ranker, pointer_filter=lambda trace, path: path != dropped)
        trace = await _begin_ranked(pilot)
        chosen = await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert dropped not in chosen and trace.filtered == [dropped]
        kept = [c.moment.path for c in ranker.answer.chains if c.moment.path != dropped]
        assert chosen == kept and trace.relevance == {p: f"{i + 1} of {len(kept)}" for i, p in enumerate(kept)}
        placement = await pilot.place(_handler(MOMENT_TREE), chosen, trace)
        assert f"### 1 of {len(kept)} · {kept[0]}" in placement.text.split("\n") and dropped not in placement.text

    @pytest.mark.parametrize("answer", [RuntimeError("down"), ChainSelection(unavailable="timeout")])
    async def test_a_failed_ranking_chooses_nothing(self, answer):
        pilot = _ranked(Ranker(answer))
        trace = await _begin_ranked(pilot)
        assert await pilot.select(trace, OWNER_MESSAGE, account_id="a") == []
        assert (trace.selector_failures, trace.note_pointers, trace.relevance) == (["ranking"], [], {})
        assert pilot.note_pointer_block(trace) == ""
        assert (await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)).text == ""

    async def test_a_background_run_ranks_nothing(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        assert await pilot.select(await _begin_ranked(pilot, owner=False), "x", account_id="a") == []
        assert ranker.calls == []

    async def test_a_type_outside_the_contour_types_ranks_nothing(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot, project_type="unknown")
        assert await pilot.select(trace, OWNER_MESSAGE, account_id="a") == []
        assert ranker.calls == [] and pilot.served_playbook(trace) is None

    async def test_history_maps_the_generations_turns_and_falls_back_to_the_last_reply(self):
        async def reader(user_id, slug):
            return [PlaybookHistoryTurn("Felt or shingles?", "Felt."), PlaybookHistoryTurn("", "The felt is due.")]
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker, history_reader=reader)
        await pilot.select(await _begin_ranked(pilot), OWNER_MESSAGE, account_id="a")
        assert ranker.calls[0]["history"] == [ConversationTurn("Felt or shingles?", "Felt."),
                                              ConversationTurn("", "The felt is due.")]
        bare = Ranker(ChainSelection())
        pilot = _ranked(bare)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert bare.calls[0]["history"] == []
        await pilot.commit(trace, "Ordered felt.")
        await pilot.select(await _begin_ranked(pilot), OWNER_MESSAGE, account_id="a")
        assert bare.calls[1]["history"] == [ConversationTurn("", "Ordered felt.")]

    async def test_with_selector_keeps_the_ranker_and_the_slicer(self):
        ranker = Ranker()
        copy = _ranked(ranker).with_selector(None)
        trace = await _begin_ranked(copy)
        await copy.select(trace, OWNER_MESSAGE, account_id="a")
        assert copy.ranked and ranker.calls and copy.served_playbook(trace) is not None

    async def test_served_playbook_is_the_slice_of_the_traces_type(self):
        pilot = _ranked()
        goal = pilot.served_playbook(await _begin_ranked(pilot))
        area = pilot.served_playbook(await _begin_ranked(pilot, project_type="area"))
        assert goal.files.keys() == moment_tree(_FILES, _UPDATED, [SHED]).files.keys()
        assert goal.files.keys() != area.files.keys() and WORKER_EVENT in goal.files
        assert PlaybookPilot(MOMENT_TREE, event_pointers=MOMENT_EVENT_POINTERS).served_playbook(await _begin_ranked(pilot)) is None

    async def test_event_pointers_to_events_place_their_entries(self):
        pilot = _ranked()
        trace = await _begin_ranked(pilot, owner=False, origin=WORKER_RESULT_RUN_ORIGIN)
        assert trace.event_pointers == list(MOMENT_EVENT_POINTERS[PlaybookEvent.WORKER_RESULT])
        placement = await pilot.place(_handler(MOMENT_TREE), trace.event_pointers, trace)
        assert [p for p, _ in placement.placed] == trace.event_pointers


class _GenerationReader:
    """A scripted generation reader: answers with `answer` (or raises it), every call recorded."""

    def __init__(self, answer: Any) -> None:
        self.answer, self.calls = answer, []

    async def __call__(self, user_id: str, slug: str):
        self.calls.append((user_id, slug))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


class TestFoldFromStorage:
    """The after-fold marker read from the stored session (a restart or a second instance keeps it)."""
    FOLD_ENTRY = MOMENT_EVENT_POINTERS[PlaybookEvent.FOLD]

    async def test_a_fresh_pilot_whose_reader_says_after_fold_fires_it_on_its_first_begin(self):
        from src.domain.playbook import PlaybookGeneration
        reader = _GenerationReader(PlaybookGeneration(turns=(), after_fold=True))
        pilot = _ranked(generation_reader=reader)                 # empty process memory: the restart case
        trace = await _begin_ranked(pilot)
        assert trace.events == [PlaybookEvent.FOLD.value]
        assert trace.event_pointers == list(self.FOLD_ENTRY)

    async def test_a_reader_saying_false_fires_nothing_on_a_higher_generation_than_the_process_saw(self):
        from src.domain.playbook import PlaybookGeneration
        pilot = _ranked(generation_reader=_GenerationReader(PlaybookGeneration(turns=(), after_fold=False)))
        first = await _begin_ranked(pilot)
        await pilot.commit(first, "Ordered felt.")                # the process now remembers generation 1
        later = await pilot.begin(user_id=USER, slug=SLUG, project_type="goal", generation=2, run_origin="chat",
                                  owner_turn=True)
        assert later.events == [] and later.event_pointers == []

    @pytest.mark.parametrize("failure", [RuntimeError("store down"), None])
    async def test_a_failing_reader_falls_back_to_process_memory(self, failure, caplog):
        reader = _GenerationReader(failure)                       # a raise, or None for a project that is gone
        pilot = _ranked(generation_reader=reader)
        first = await _begin_ranked(pilot)
        assert first.events == [] and first.history_turns is None
        await pilot.commit(first, "Ordered felt.")
        later = await pilot.begin(user_id=USER, slug=SLUG, project_type="goal", generation=2, run_origin="chat",
                                  owner_turn=True)
        assert later.events == [PlaybookEvent.FOLD.value]
        assert "generation read failed; fold from process memory" in caplog.text

    async def test_history_reuses_the_turns_begin_read(self):
        from src.domain.playbook import PlaybookGeneration
        turns = (PlaybookHistoryTurn("The roofing felt is ordered, 10 m².", "Noted."),)
        reader = _GenerationReader(PlaybookGeneration(turns=turns, after_fold=False))

        async def history_reader(user_id, slug):
            raise AssertionError("the history was read a second time")

        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker, generation_reader=reader, history_reader=history_reader)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert len(reader.calls) == 1
        assert ranker.calls[0]["history"] == [ConversationTurn(turns[0].owner_text, "Noted.")]

    async def test_with_selector_carries_the_reader(self):
        from src.domain.playbook import PlaybookGeneration
        reader = _GenerationReader(PlaybookGeneration(turns=(), after_fold=True))
        trace = await _begin_ranked(_ranked(generation_reader=reader).with_selector(None))
        assert trace.events == [PlaybookEvent.FOLD.value]


from datetime import timedelta  # noqa: E402


class TestRunStartEvents:
    """The three events of 2026-12-07 as `begin` gathers their facts: the stored session (the generation reader), the
    run's context and the two knobs, read on each run."""
    EMAIL = {"from": "supplier@example.com", "subject": "Roofing felt shipped"}

    @staticmethod
    def _stored(owner_turn_stored, last_owner_turn_at=None):
        from src.domain.playbook import PlaybookGeneration
        return _GenerationReader(PlaybookGeneration(turns=(), after_fold=False, owner_turn_stored=owner_turn_stored,
                                                    last_owner_turn_at=last_owner_turn_at))

    @staticmethod
    async def _begin(pilot, *, generation=0, owner=True, origin="chat", context=None):
        return await pilot.begin(user_id=USER, slug=SLUG, project_type="goal", generation=generation,
                                 run_origin=origin, owner_turn=owner, title="Garden shed", description=PURPOSE,
                                 context=context)

    async def test_the_first_owner_run_of_a_new_project_places_project_opened(self):
        pilot = _ranked(generation_reader=self._stored(False))
        trace = await self._begin(pilot)
        assert trace.events == [PlaybookEvent.PROJECT_OPENED.value]
        assert trace.event_pointers == ["playbook/events/project-opened.md"]
        placement = await pilot.place(_handler(MOMENT_TREE), trace.event_pointers, trace)
        assert [p for p, _ in placement.placed] == trace.event_pointers

    async def test_a_reminder_first_does_not_open_it_and_the_first_owner_run_does(self):
        pilot = _ranked(generation_reader=self._stored(False))
        reminder = await self._begin(pilot, owner=False, origin=REMINDER_RUN_ORIGIN)
        owner = await self._begin(pilot)
        assert reminder.events == [] and owner.events == [PlaybookEvent.PROJECT_OPENED.value]

    async def test_a_stored_owner_turn_or_an_unread_session_opens_nothing(self):
        assert (await self._begin(_ranked(generation_reader=self._stored(True, NOW - timedelta(hours=2))))).events == []
        assert (await self._begin(_ranked())).events == []

    @pytest.mark.parametrize("days, fires", [(13, False), (14, True)])
    async def test_the_owners_return_after_the_gap(self, days, fires):
        pilot = _ranked(generation_reader=self._stored(True, NOW - timedelta(days=days)))
        trace = await self._begin(pilot, generation=3)
        assert trace.events == ([PlaybookEvent.OWNER_RETURNS.value] if fires else [])
        assert trace.event_pointers == (["playbook/events/owner-returns.md"] if fires else [])

    async def test_no_stored_mark_and_no_reader_fire_no_return(self):
        assert (await self._begin(_ranked(generation_reader=self._stored(True)), generation=3)).events == []
        assert (await self._begin(_ranked(), generation=3)).events == []

    @pytest.mark.parametrize("emails, fires", [(4, False), (5, True)])
    async def test_many_outside_items_in_one_run(self, emails, fires):
        pilot = _ranked()
        trace = await self._begin(pilot, generation=2, owner=False, origin="background:daily_email_review",
                                  context={"email_for_triage": [self.EMAIL] * emails})
        assert trace.events == ([PlaybookEvent.MANY_ITEMS.value] if fires else [])
        assert trace.event_pointers == (["playbook/events/many-items.md"] if fires else [])

    async def test_the_knobs_are_read_on_each_run(self, monkeypatch, caplog):
        pilot = _ranked(generation_reader=self._stored(True, NOW - timedelta(days=3)))
        context = {"email_for_triage": [self.EMAIL] * 2}
        assert (await self._begin(pilot, generation=3, context=context)).events == []
        monkeypatch.setenv("OWNER_RETURN_GAP_DAYS", "3")
        monkeypatch.setenv("MANY_ITEMS_MIN", "2")
        assert (await self._begin(pilot, generation=3, context=context)).events == [
            PlaybookEvent.OWNER_RETURNS.value, PlaybookEvent.MANY_ITEMS.value]
        monkeypatch.setenv("MANY_ITEMS_MIN", "zero")
        with caplog.at_level(logging.WARNING):
            assert (await self._begin(pilot, generation=3, context=context)).events == [
                PlaybookEvent.OWNER_RETURNS.value]
        assert "MANY_ITEMS_MIN='zero' is not a positive integer; using 5" in caplog.text

    async def test_every_event_fires_once_in_a_run(self):
        pilot = _ranked(generation_reader=self._stored(False))
        trace = await self._begin(pilot, context={"email_for_triage": [self.EMAIL] * 9})
        assert trace.events == [PlaybookEvent.PROJECT_OPENED.value, PlaybookEvent.MANY_ITEMS.value]
        assert trace.event_pointers == ["playbook/events/project-opened.md", "playbook/events/many-items.md"]


class TestTypedEvents:
    """A project type's own variant of an event (`moment_index.event_paths`) and its own owner-return gap: a Learning
    run gets its tutor texts, never the manager's, and is met as returning after seven days."""
    from src.domain.moment_index import MOMENT_EVENT_OVERRIDES as OVERRIDES
    BACK = "playbook/moments/back-after-pause_by_owner-message_for_learning.md"

    @staticmethod
    async def _begin(pilot, project_type, *, generation=0, owner=True):
        return await pilot.begin(user_id=USER, slug=SLUG, project_type=project_type, generation=generation,
                                 run_origin="chat", owner_turn=owner, title="Lessons", description=PURPOSE)

    def _pilot(self, reader, quiet=None):
        return _ranked(generation_reader=reader, event_overrides=self.OVERRIDES, quiet_reader=quiet)

    @staticmethod
    def _quiet(days):
        """A scripted silence reader: the learner's silent days at the run's start (`LearningSilenceReader.quiet_days`),
        the measure of a Learning return."""
        async def read(user_id, slug, now):
            return days
        return read

    async def test_a_new_learning_project_places_its_own_opening_text(self):
        pilot = self._pilot(TestRunStartEvents._stored(False))
        trace = await self._begin(pilot, "learning")
        assert trace.events == [PlaybookEvent.PROJECT_OPENED.value]
        assert trace.event_pointers == ["playbook/events/project-opened_for_learning.md"]
        placement = await pilot.place(_handler(MOMENT_TREE), trace.event_pointers, trace)
        assert [p for p, _ in placement.placed] == trace.event_pointers

    async def test_the_first_learning_run_after_a_fold_places_its_own_text(self):
        from src.domain.playbook import PlaybookGeneration
        pilot = self._pilot(_GenerationReader(PlaybookGeneration(turns=(), after_fold=True)))
        trace = await self._begin(pilot, "learning", generation=1)
        assert trace.event_pointers == ["playbook/events/after-fold_for_learning.md"]

    @pytest.mark.parametrize("project_type, days, pointers", [
        ("learning", 6, []),
        ("learning", 7, [BACK]),
        ("goal", 7, []),
        ("goal", 13, []),
        ("goal", 14, ["playbook/events/owner-returns.md"]),
        ("area", 14, ["playbook/events/owner-returns.md"]),
    ])
    async def test_the_owner_return_gap_and_entry_are_the_types(self, project_type, days, pointers):
        # A Learning run's gap is counted in the learner's silent days (the silence reader); another type's in the time
        # since the last stored owner turn.
        quiet = self._quiet(days) if project_type == "learning" else None
        pilot = self._pilot(TestRunStartEvents._stored(True, NOW - timedelta(days=days)), quiet)
        trace = await self._begin(pilot, project_type, generation=3)
        assert trace.events == ([PlaybookEvent.OWNER_RETURNS.value] if pointers else [])
        assert trace.event_pointers == pointers

    async def test_the_general_knob_does_not_move_the_learning_gap(self, monkeypatch):
        monkeypatch.setenv("OWNER_RETURN_GAP_DAYS", "3")
        pilot = self._pilot(TestRunStartEvents._stored(True, NOW - timedelta(days=4)), self._quiet(4))
        assert (await self._begin(pilot, "goal", generation=3)).events == [PlaybookEvent.OWNER_RETURNS.value]
        assert (await self._begin(pilot, "learning", generation=3)).events == []

    async def test_a_goal_run_keeps_the_general_texts_with_the_overrides_installed(self):
        pilot = self._pilot(TestRunStartEvents._stored(False))
        trace = await self._begin(pilot, "goal")
        assert trace.event_pointers == ["playbook/events/project-opened.md"]

    async def test_with_selector_carries_the_overrides(self):
        pilot = self._pilot(TestRunStartEvents._stored(False)).with_selector(None)
        assert (await self._begin(pilot, "learning")).event_pointers == [
            "playbook/events/project-opened_for_learning.md"]

    def test_an_override_the_tree_does_not_hold_fails_the_start(self):
        overrides = {PlaybookEvent.FOLD: {ContourType.LEARNING: ("playbook/events/absent_for_learning.md",)}}
        with pytest.raises(PlaybookError, match="absent_for_learning"):
            PlaybookPilot(MOMENT_TREE, event_pointers=MOMENT_EVENT_POINTERS, event_overrides=overrides)


# -- the run's start pieces and the ranking of tool results (chain ranking S3) ------------------------------------------

import asyncio  # noqa: E402

from src.domain.chain_selection import chain_identity  # noqa: E402
from src.domain.external_task_entry import REMINDER_RUN_ORIGIN  # noqa: E402
from src.domain.playbook import POINTER_NOTE  # noqa: E402
from src.domain.project_inbox import (  # noqa: E402
    InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose, items_to_context,
)
from src.domain.result_nature import ResultNature  # noqa: E402
from src.domain.run_inputs import InputShape  # noqa: E402

_NATURES = {"drive": ResultNature.FINDINGS, "search_web": ResultNature.WEB_CONTENT, "tasks": ResultNature.ACTION_DONE}
_ANSWER = "The roofing felt for 10 m² is delivered."
_SPECIALIST = "playbook/events/specialist-answer.md"


def _relayed_item() -> InboxItem:
    return InboxItem(item_id="i1", user_id=USER, account_id="a", addressee=InboxAddressee(ref="garden-shed"),
                     source=InboxSource(kind=InboxSourceKind.MAIN_CHAT, turn_id="t1"), whose=InboxWhose.OWNER_WORDS,
                     quoted_owner_words="The shed stands by June.", text="Alex said the shed stands by June.",
                     created_at=NOW)


def _result_pilot(start=None, result=None, *, event_pointers=MOMENT_EVENT_POINTERS, **kw) -> PlaybookPilot:
    return _ranked(start or Ranker(ChainSelection()), result_ranker=result or Ranker(ChainSelection()),
                   result_natures=_NATURES, event_pointers=event_pointers, **kw)


def _delegate_call(intent="drive") -> ToolCall:
    return ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": intent}, thought_signature="toolu_x")


def _delegate_result(text=_ANSWER, **kw) -> ToolResult:
    return ToolResult(name=DELEGATE_TOOL_NAME, result_str=text, **kw)


class TestRankRunStart:
    async def test_an_owner_turn_ranks_the_text_and_each_relayed_item_in_one_call(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        context = {"project_inbox": items_to_context([_relayed_item()])}
        chosen = await pilot.rank_run_start(trace, OWNER_MESSAGE, context, account_id="acc-1")
        (call,) = ranker.calls
        assert [p.shape for p in call["pieces"]] == [InputShape.OWNER_TEXT, InputShape.RELAYED_WORDS]
        assert call["pieces"][0].text == OWNER_MESSAGE and call["contours"] == [SHED]
        assert chosen == list(ranker.answer.paths) == trace.note_pointers
        assert trace.run_pieces == list(call["pieces"])
        assert trace.inputs_ranked == ["owner_text:owner-message", "relayed_words:owner-message"]
        assert trace.pointed_chains == {chain_identity(c) for c in ranker.answer.chains}

    async def test_a_reminders_run_ranks_its_checkpoint(self):
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot, owner=False, origin=REMINDER_RUN_ORIGIN)
        await pilot.rank_run_start(trace, "[System: Shed roof\nCheck the felt.]", {}, account_id="a")
        (call,) = ranker.calls
        assert [p.shape for p in call["pieces"]] == [InputShape.CHECKPOINT]
        assert trace.inputs_ranked == ["checkpoint:checkpoint-due"]

    async def test_a_background_run_without_pieces_makes_no_call(self):
        ranker = Ranker()
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot, owner=False, origin="background:notice")
        assert await pilot.rank_run_start(trace, "[System: a notice]", {}, account_id="a") == []
        assert ranker.calls == [] and trace.run_pieces == [] and trace.relevance == {}
        assert trace.note_pointers == [] and pilot.note_pointer_block(trace) == ""

    async def test_chains_of_several_kinds_are_placed_by_relevance_and_no_kind_is_shown(self):
        from src.domain.moment_pointer import RUN_START_ORDER, full_card
        chains = _chains()[:2]
        ranker = Ranker(ChainSelection(chains=tuple(chains), kinds=("kind one", "kind two")))
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        await pilot.rank_run_start(trace, OWNER_MESSAGE, {}, account_id="a")
        paths = [c.moment.path for c in chains]
        assert trace.relevance == {paths[0]: "1 of 2", paths[1]: "2 of 2"}
        placement = await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)
        # No event card here: the rule and the heading, then the order line directly above the ranked cards, in rank order.
        assert placement.text == "\n\n".join([
            "---\n## Behaviour hints for the owner's message that opened this turn", RUN_START_ORDER,
            *(full_card(p, pilot.playbook.get(p).text, f"{i + 1} of 2") for i, p in enumerate(paths))])
        assert "kind one" not in placement.text and "kind two" not in placement.text

    async def test_a_partial_failure_keeps_the_returned_chains_and_records_ranking(self):
        chains = tuple(_chains()[:1])
        ranker = Ranker(ChainSelection(chains=chains, unavailable="timeout"))
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        chosen = await pilot.rank_run_start(trace, OWNER_MESSAGE, {}, account_id="a")
        assert chosen == [chains[0].moment.path] and trace.selector_failures == ["ranking"]

    async def test_select_ranks_the_owners_text_as_a_piece(self):
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
        (call,) = ranker.calls
        assert "owner_message" not in call and call["pieces"][0].text == OWNER_MESSAGE
        assert (call["user_id"], call["account_id"], call["purposes"]) == (USER, "acc-1", {("Garden shed",): PURPOSE})


class TestRankedResultGuidance:
    async def test_a_ranked_delegate_result_gets_the_event_card_and_one_line_per_new_chain_card(self):
        from src.domain.moment_pointer import IN_RUN_ORDER, full_card, hints_block, short_card
        result = Ranker()
        pilot = _result_pilot(result=result)
        trace = await _begin_ranked(pilot)
        guidance, notes = await pilot.result_guidance(
            trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result(), account_id="acc-1")
        chains = list(result.answer.chains)
        assert guidance == hints_block("the drive result", [
            full_card(_SPECIALIST, pilot.playbook.get(_SPECIALIST).text)],
            [short_card(c.moment.path, c.moment.when, f"{i + 1} of {len(chains)}") for i, c in enumerate(chains)],
            IN_RUN_ORDER)
        assert POINTER_NOTE not in guidance and PLACED_ENTRIES_HEADER not in guidance
        (call,) = result.calls
        assert call["piece"].value == "specialist-answer" and call["piece"].text == _ANSWER
        assert call["account_id"] == "acc-1" and call["exclude"] == frozenset()
        paths = [_SPECIALIST, *dict.fromkeys(c.moment.path for c in chains)]
        assert notes == [] and trace.guidance == [("drive", paths)] and trace.placed == [_SPECIALIST]
        assert trace.inputs_ranked == ["tool_result:specialist-answer"]

    async def test_a_chain_pointed_at_run_start_is_excluded_and_the_owner_text_is_the_open_turn(self):
        start, result = Ranker(), Ranker(ChainSelection())
        pilot = _result_pilot(start, result)
        trace = await _begin_ranked(pilot)
        await pilot.rank_run_start(trace, OWNER_MESSAGE, {"project_inbox": items_to_context([_relayed_item()])},
                                   account_id="a")
        await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        (call,) = result.calls
        assert call["exclude"] == {chain_identity(c) for c in start.answer.chains}
        assert call["open_turn"] == OWNER_MESSAGE
        assert [p.shape for p in call["alongside"]] == [InputShape.RELAYED_WORDS]

    @pytest.mark.parametrize("call,result,fixed", [
        (ToolCall(name="use_skill", args={}), ToolResult(name="use_skill", result_str="text"), False),
        (_delegate_call("tasks"), _delegate_result("done"), True),
        # A started job's acknowledgement and a failure are no answer: no event card (`is_answer`).
        (_delegate_call(), _delegate_result("x", async_intent="drive"), False),
        (_delegate_call(), _delegate_result("x", failed=True), False),
    ])
    async def test_a_mechanical_result_makes_no_ranker_call(self, call, result, fixed):
        from src.domain.moment_pointer import full_card, hints_block
        ranker = Ranker()
        pilot = _result_pilot(result=ranker)
        trace = await _begin_ranked(pilot)
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call, result)
        assert ranker.calls == []
        assert guidance == (hints_block(f"the {call.args['intent']} result", [
            full_card(_SPECIALIST, pilot.playbook.get(_SPECIALIST).text)], (), None) if fixed else None)

    async def test_without_the_event_and_with_an_empty_cut_nothing_is_added(self):
        events = {k: v for k, v in MOMENT_EVENT_POINTERS.items() if k is not PlaybookEvent.DELEGATED_RESULT}
        pilot = _result_pilot(event_pointers=events)
        trace = await _begin_ranked(pilot)
        out = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        assert out == (None, []) and trace.guidance == []

    @pytest.mark.parametrize("answer", [RuntimeError("down"), ChainSelection(unavailable="timeout")])
    async def test_a_failing_result_ranker_keeps_the_event_card_and_records_it(self, answer):
        from src.domain.moment_pointer import full_card, hints_block
        pilot = _result_pilot(result=Ranker(answer))
        trace = await _begin_ranked(pilot)
        guidance, notes = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(),
                                                      _delegate_result())
        assert guidance == hints_block("the drive result", [
            full_card(_SPECIALIST, pilot.playbook.get(_SPECIALIST).text)], (), None)
        assert notes == [] and trace.placed == [_SPECIALIST]
        assert trace.selector_failures == ["ranking:result"]

    async def test_a_viewed_inbox_file_is_a_worker_result_piece_with_the_owner_text_as_open_turn(self):
        result = Ranker(ChainSelection())
        pilot = _result_pilot(Ranker(ChainSelection()), result)
        trace = await _begin_ranked(pilot)
        await pilot.rank_run_start(trace, OWNER_MESSAGE, {}, account_id="a")
        call = ToolCall(name="workspace", args={"command": "view", "path": "scratch/inbox/report.md"})
        out = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call,
                                          ToolResult(name="workspace", result_str="The report text."))
        assert out == (None, [])
        (seen,) = result.calls
        assert seen["piece"].value == "worker-result" and seen["open_turn"] == OWNER_MESSAGE
        assert trace.inputs_ranked[-1] == "tool_result:worker-result"

    async def test_a_workspace_result_that_ranks_chains_is_labelled_with_its_path(self):
        ranker = Ranker()
        pilot = _result_pilot(result=ranker)
        trace = await _begin_ranked(pilot)
        own = ToolCall(name="workspace", args={"command": "view", "path": "projects/garden-shed/files/notes.md"})
        out = await pilot.result_guidance(trace, _handler(MOMENT_TREE), own,
                                          ToolResult(name="workspace", result_str="Felt, 10 m²."))
        assert out == (None, []) and ranker.calls == [] and trace.guidance == []   # the project's own file: no input
        call = ToolCall(name="workspace", args={"command": "view", "path": "scratch/inbox/shed-felt-report.md"})
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call,
                                                  ToolResult(name="workspace", result_str="Felt, 10 m²."))
        assert guidance and trace.guidance[0][0] == "workspace:scratch/inbox/shed-felt-report.md"

    async def test_two_results_of_one_batch_place_a_shared_body_once(self):
        from src.domain.moment_pointer import card_when, short_card
        pilot = _result_pilot()
        trace = await _begin_ranked(pilot)
        handler = _handler(MOMENT_TREE)
        results = await asyncio.gather(*(
            pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result()) for _ in range(2)))
        assert [n for _, batch_notes in results for n in batch_notes] == []      # no note follows a tool turn
        assert trace.placed == [_SPECIALIST]
        heads = [g.split("\n").count(f"### {_SPECIALIST}") for g, _ in results]
        assert sorted(heads) == [0, 1]                                          # the body in one field only
        line = short_card(_SPECIALIST, card_when(pilot.playbook.get(_SPECIALIST).text))
        assert [line in g.split("\n") for g, _ in results] == [h == 0 for h in heads]   # the other names it

    async def test_with_selector_carries_the_result_ranker_and_natures(self):
        result = Ranker(ChainSelection())
        pilot = _result_pilot(result=result).with_selector(None)
        trace = await _begin_ranked(pilot)
        await pilot.result_guidance(trace, None, _delegate_call(), _delegate_result())
        assert len(result.calls) == 1


class _GatedRanker:
    """Answers the same chain to every call, each after both calls have started (the exclusion each got was empty)."""

    def __init__(self, chains) -> None:
        self.chains, self.calls, self._started = tuple(chains), [], asyncio.Event()

    async def __call__(self, **kwargs: Any) -> ChainSelection:
        self.calls.append(kwargs)
        if len(self.calls) >= 2:
            self._started.set()
        await asyncio.wait_for(self._started.wait(), timeout=2)
        return ChainSelection(chains=self.chains)


class TestOneChainPointedOncePerRun:
    async def test_two_concurrent_hooks_that_return_the_same_chain_point_it_once(self):
        chain = _chains()[:1]
        ranker = _GatedRanker(chain)
        pilot = _result_pilot(result=ranker)
        trace = await _begin_ranked(pilot)
        handler = _handler(MOMENT_TREE)
        first, second = await asyncio.gather(
            pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result("one")),
            pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result("two")))
        lines = [g for g, _ in (first, second) if g and chain[0].moment.path in g]
        assert len(ranker.calls) == 2 and all(c["exclude"] == frozenset() for c in ranker.calls)
        assert len(lines) == 1 and trace.pointed_chains == {chain_identity(chain[0])}

    async def test_each_trace_has_its_own_placement_lock(self):
        pilot = _result_pilot()
        one, two = await _begin_ranked(pilot), await _begin_ranked(pilot, slug="other")
        assert one.place_lock is not two.place_lock


class TestPlacementRidesTheRun:
    """A placed body is one keyed-later text for the run it was placed for: nothing is remembered across runs."""

    @pytest.mark.parametrize("make", [_pilot, _result_pilot])
    async def test_place_returns_the_header_once_and_the_views_in_pointer_order(self, make):
        from src.domain.moment_pointer import full_card, hints_block
        pilot, handler = make(), _handler(MOMENT_TREE if make is _result_pilot else PLAYBOOK)
        paths = [_SPECIALIST, _chains()[0].moment.path] if make is _result_pilot else [COMMON, GOAL]
        trace = await _begin_ranked(pilot) if make is _result_pilot else await _begin(pilot)
        if make is _result_pilot:
            await pilot.select(trace, OWNER_MESSAGE, account_id="a")     # the owner's message; its ranker picks none
        placement = await pilot.place(handler, paths, trace)
        views = [(await handler(ToolCall(name="workspace", args={"command": "view", "path": p}))).result_str
                 for p in paths]
        if make is _result_pilot:      # ranked: one behaviour hints block, the cards in pointer order, no rank given
            assert placement.text == hints_block("the owner's message that opened this turn", [
                full_card(p, pilot.playbook.get(p).text) for p in paths], (), None)
            assert placement.text.count("## Behaviour hints for") == 1 and PLACED_ENTRIES_HEADER not in placement.text
        else:
            assert placement.text == render_placed_entries(views)
            assert placement.text.count(PLACED_ENTRIES_HEADER) == 1 and placement.text.startswith(PLACED_ENTRIES_HEADER)
        assert trace.placed == paths and [p for p, _ in placement.placed] == paths

    @pytest.mark.parametrize("make", [_pilot, _result_pilot])
    async def test_a_second_place_in_one_run_is_empty_and_lists_the_path(self, make):
        pilot, handler = make(), _handler(MOMENT_TREE if make is _result_pilot else PLAYBOOK)
        path = _SPECIALIST if make is _result_pilot else COMMON
        trace = await _begin_ranked(pilot) if make is _result_pilot else await _begin(pilot)
        await pilot.place(handler, [path], trace)
        again = await pilot.place(handler, [path], trace)
        assert again.text == "" and again.placed == () and trace.already_placed == [path]

    async def test_a_delegated_result_whose_body_the_run_placed_at_start_gets_guidance_and_no_note(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        await pilot.place(handler, [DELEGATED], trace)
        guidance, notes = await pilot.result_guidance(
            trace, handler, ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web"}),
            ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        assert guidance and notes == []

    @pytest.mark.parametrize("selector_copy", [False, True])
    async def test_no_dedupe_across_runs(self, selector_copy):
        pilot, handler = _pilot(), _handler()
        first = await _begin(pilot)
        assert (await pilot.place(handler, [COMMON], first)).text
        await pilot.commit(first, "reply")
        other = pilot.with_selector(None) if selector_copy else pilot
        second = await _begin(other)
        placement = await other.place(handler, [COMMON], second)
        assert PLAYBOOK.get(COMMON).text.strip() in placement.text and second.already_placed == []

    async def test_a_delegated_result_returns_the_pointer_block_and_the_rendered_body_as_one_note(self):
        pilot, handler = _pilot(), _handler()
        trace = await _begin(pilot)
        guidance, notes = await pilot.result_guidance(
            trace, handler, ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web"}),
            ToolResult(name=DELEGATE_TOOL_NAME, result_str="r"))
        view = (await handler(ToolCall(name="workspace", args={"command": "view", "path": DELEGATED}))).result_str
        assert guidance == render_pointer_block([PLAYBOOK.get(DELEGATED)], SELECTOR_POINTER_LINE)
        assert notes == [render_placed_entries([view])]

    async def test_a_ranked_delegate_result_places_the_fixed_body_in_its_field_and_no_chain_body(self):
        from src.domain.moment_pointer import card_text
        result = Ranker()
        pilot, handler = _result_pilot(result=result), _handler(MOMENT_TREE)
        trace = await _begin_ranked(pilot)
        guidance, notes = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result())
        assert notes == [] and trace.placed == [_SPECIALIST]
        assert guidance.count(card_text(pilot.playbook.get(_SPECIALIST).text)) == 1
        for chain in result.answer.chains:                       # a chain card is named by one line, never placed
            body = card_text(pilot.playbook.get(chain.moment.path).text).partition("\n\n")[2]
            assert body and body not in guidance and guidance.count(chain.moment.path) == 1

    def test_the_shared_state_holds_no_placement_record(self):
        assert not hasattr(_pilot()._shared, "placed")
        assert not hasattr(PlaybookTrace(at=NOW, user_id=USER, slug=SLUG, project_type="goal", generation=1,
                                         run_origin="chat", owner_turn=True), "pending")

    def test_no_view_renders_nothing(self):
        assert render_placed_entries([]) == ""


class TestModeInForce:
    """The mode of the record reaches the contour the ranker and the cut read (project mode, M5)."""

    async def test_the_contour_carries_the_mode_and_the_cut_follows_it(self):
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        trace = await pilot.begin(user_id=USER, slug=SLUG, project_type="goal", generation=1, run_origin="chat",
                                  owner_turn=True, title="Garden shed", description=PURPOSE, mode="goal-shaping")
        assert trace.mode == "goal-shaping"
        await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
        (contour,) = ranker.calls[0]["contours"]
        assert contour == Contour(("Garden shed",), ContourType.GOAL, "goal-shaping")
        tiny = load_moment_playbook({"moments/plan_for_goal-shaping.md": "When: x\n\nT.",
                                     "moments/dispatch_for_goal-dispatcher.md": "When: y\n\nT."})
        kept = [c.moment.path for c in cut(tiny, "moments", [contour], TURN_START_INPUT)]
        assert kept == ["playbook/moments/plan_for_goal-shaping.md"]

    async def test_a_goal_without_a_mode_is_logged_once_per_project_and_a_typeless_one_never(self, caplog):
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        with caplog.at_level(logging.INFO):
            for _ in range(2):
                await pilot.select(await _begin_ranked(pilot), OWNER_MESSAGE, account_id="a")
            work = await _begin_ranked(pilot, title="Roof job", project_type="work", slug="roof-job")
            await pilot.select(work, OWNER_MESSAGE, account_id="a")
        lines = [r.getMessage() for r in caplog.records if "no mode project=" in r.getMessage()]
        assert lines == [f"[PlaybookPilot] no mode project={SLUG}: an unmigrated record; only moments open to every "
                         "goal mode reach it"]
        assert ranker.calls[0]["contours"] == [SHED]



# -- the behaviour hints block (owner, 2026-12-07, Markdown): run start and in run --------------------------------------

from src.domain.moment_pointer import (  # noqa: E402
    IN_RUN_ORDER, RUN_START_ORDER, card_when, full_card, hints_block, short_card,
)
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS, Intent  # noqa: E402
from src.infrastructure.playbook_tool_inputs import result_natures_by_intent  # noqa: E402

_REAL_NATURES = result_natures_by_intent(ALL_DESCRIPTORS)
_MESSAGE = "the owner's message that opened this turn"
_DRIVE = 'the drive result'          # `_delegate_call()` carries the intent and no query


def _text(pilot, path) -> str:
    return pilot.playbook.get(path).text


class TestHintsAtRunStart:
    async def test_ranked_cards_ride_one_block_with_their_relevance_and_nothing_is_pointed(self):
        ranker = Ranker(ChainSelection(chains=tuple(_chains()[:3])))
        pilot = _result_pilot(ranker)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        paths = [c.moment.path for c in ranker.answer.chains]
        assert pilot.note_pointer_block(trace) == "" and pilot.event_pointer_block(trace) == ""
        placement = await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)
        assert placement.text == hints_block(_MESSAGE, (), [
            full_card(p, _text(pilot, p), f"{i + 1} of 3") for i, p in enumerate(paths)], RUN_START_ORDER)
        lines = placement.text.split("\n")
        assert lines[:5] == ["---", f"## Behaviour hints for {_MESSAGE}", "", RUN_START_ORDER, ""]
        assert lines[5] == f"### 1 of 3 · {paths[0]}" and lines[6].startswith("When: ")
        assert PLACED_ENTRIES_HEADER not in placement.text and trace.placed == paths
        served = [_text(pilot, p).split("\n\n", 1) for p in paths]     # the shipped cards: one When line, then the body
        assert all(when.startswith("When: ") and "\n" not in when for when, _ in served)
        assert not any(line.startswith("# ") for _, body in served for line in body.split("\n"))   # carry no title
        assert not any(line.startswith("# ") for line in lines)                             # and the block shows none
        assert "<" not in placement.text.split("\n")[0] + placement.text.split("\n")[1]      # no XML frame

    async def test_event_cards_come_first_in_the_block_without_relevance(self):
        ranker = Ranker(ChainSelection(chains=tuple(_chains()[:1])))
        pilot = _result_pilot(ranker)
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        card = _chains()[0].moment.path
        placement = await pilot.place(_handler(MOMENT_TREE), [card, WORKER_EVENT], trace)   # an event's card too
        assert placement.text == hints_block(_MESSAGE, [full_card(WORKER_EVENT, _text(pilot, WORKER_EVENT))],
                                             [full_card(card, _text(pilot, card), "1 of 1")], RUN_START_ORDER)
        lines = placement.text.split("\n")
        assert lines.index(f"### {WORKER_EVENT}") < lines.index(RUN_START_ORDER) < lines.index(f"### 1 of 1 · {card}")

    async def test_a_run_with_event_cards_only_names_its_input_and_has_no_order_line(self):
        pilot = _result_pilot(Ranker(ChainSelection()))
        trace = await _begin_ranked(pilot, owner=False, origin=WORKER_RESULT_RUN_ORIGIN)
        await pilot.rank_run_start(trace, "[System: the felt prices task is done]", {}, account_id="a")
        assert pilot.event_pointer_block(trace) == ""
        placement = await pilot.place(_handler(MOMENT_TREE), trace.event_pointers, trace)
        assert placement.text == hints_block("the worker's result that started this run",
                                             [full_card(WORKER_EVENT, _text(pilot, WORKER_EVENT))], (), None)
        assert RUN_START_ORDER not in placement.text

    async def test_a_reminders_run_names_the_reminder(self):
        ranker = Ranker(ChainSelection(chains=tuple(_chains()[:1])))
        pilot = _result_pilot(ranker)
        trace = await _begin_ranked(pilot, owner=False, origin=REMINDER_RUN_ORIGIN)
        await pilot.rank_run_start(trace, "[System: Shed roof\nCheck the felt.]", {}, account_id="a")
        placement = await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)
        assert placement.text.split("\n")[1] == "## Behaviour hints for the reminder that started this run"

    async def test_no_card_adds_nothing(self):
        pilot = _result_pilot(Ranker(ChainSelection()))
        trace = await _begin_ranked(pilot)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert (await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)).text == ""


class TestHintsInRun:
    async def test_the_field_is_one_block_the_event_card_with_its_text_then_one_line_per_ranked_card(self):
        result = Ranker()
        pilot = _result_pilot(result=result)
        trace = await _begin_ranked(pilot)
        call = ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web", "query": "roofing felt price"})
        guidance, notes = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call, _delegate_result())
        chains = list(result.answer.chains)
        assert guidance == hints_block('the search_web result "roofing felt price"', [
            full_card(_SPECIALIST, _text(pilot, _SPECIALIST))],
            [short_card(c.moment.path, c.moment.when, f"{i + 1} of 2") for i, c in enumerate(chains)], IN_RUN_ORDER)
        assert guidance.split("\n")[-2:] == [f"- {i + 1} of 2 · When: {c.moment.when} · {c.moment.path}"
                                             for i, c in enumerate(chains)]
        assert notes == [] and trace.placed == [_SPECIALIST]
        assert trace.guidance == [("search_web", [_SPECIALIST, *(c.moment.path for c in chains)])]

    async def test_a_card_placed_earlier_gets_one_line_and_is_not_placed_again(self):
        chain = _chains()[0]
        pilot = _result_pilot(result=Ranker(ChainSelection(chains=(chain,))))
        handler = _handler(MOMENT_TREE)
        trace = await _begin_ranked(pilot)
        await pilot.place(handler, [chain.moment.path, _SPECIALIST], trace)          # both placed earlier in the run
        guidance, notes = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result())
        assert notes == [] and trace.placed == [chain.moment.path, _SPECIALIST]
        assert guidance == hints_block(_DRIVE, [short_card(_SPECIALIST, card_when(_text(pilot, _SPECIALIST)))],
                                       [short_card(chain.moment.path, chain.moment.when, "1 of 1")], IN_RUN_ORDER)
        lines = guidance.split("\n")
        assert lines.index(IN_RUN_ORDER) == lines.index(short_card(chain.moment.path, chain.moment.when, "1 of 1")) - 2

    async def test_each_in_run_call_numbers_its_own_cards(self):
        chains = _chains()[:3]
        answers = iter([ChainSelection(chains=tuple(chains[:2])), ChainSelection(chains=(chains[2],))])

        async def ranker(**_: Any) -> ChainSelection:
            return next(answers)
        pilot = _result_pilot(result=ranker)
        trace = await _begin_ranked(pilot)
        handler = _handler(MOMENT_TREE)
        first, _ = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result("one"))
        second, _ = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result("two"))
        assert short_card(chains[0].moment.path, chains[0].moment.when, "1 of 2") in first.split("\n")
        assert short_card(chains[1].moment.path, chains[1].moment.when, "2 of 2") in first.split("\n")
        assert short_card(chains[2].moment.path, chains[2].moment.when, "1 of 1") in second.split("\n")

    async def test_the_event_card_alone_has_no_order_line(self):
        pilot = _result_pilot(result=Ranker(ChainSelection()))
        trace = await _begin_ranked(pilot)
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        assert guidance == hints_block(_DRIVE, [full_card(_SPECIALIST, _text(pilot, _SPECIALIST))], (), None)

    async def test_a_workspace_view_is_named_by_its_path_on_one_line_cut_to_sixty_characters(self):
        pilot = _result_pilot(result=Ranker())
        trace = await _begin_ranked(pilot)
        path = "scratch/inbox/" + "garden-shed-roofing-felt-offers-" * 3 + ".md"
        call = ToolCall(name="workspace", args={"command": "view", "path": path})
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call,
                                                  ToolResult(name="workspace", result_str="Felt: 4 offers."))
        heading = guidance.split("\n")[1]
        argument = heading.split('"')[1]
        assert heading.startswith('## Behaviour hints for the workspace result "scratch/inbox/garden-shed')
        assert len(argument) == 60 and argument.endswith("…")


class TestTheTaskQueueIsNotRanked:
    """The queue's own writes and acknowledgements are no decision input; a worker's result still is, in its own run."""

    async def test_a_task_queue_result_makes_no_ranking_call(self):
        ranker = Ranker()
        pilot = _ranked(Ranker(ChainSelection()), result_ranker=ranker, result_natures=_REAL_NATURES)
        trace = await _begin_ranked(pilot)
        guidance, _ = await pilot.result_guidance(
            trace, _handler(MOMENT_TREE), _delegate_call(Intent.WORK_WITH_EXTERNAL_TASKS),
            _delegate_result("Task t-1 (roofing felt prices) waits for the owner's confirmation."))
        assert ranker.calls == [] and trace.inputs_ranked == []
        assert guidance == hints_block(f"the {Intent.WORK_WITH_EXTERNAL_TASKS} result",
                                       [full_card(_SPECIALIST, _text(pilot, _SPECIALIST))], (), None)

    async def test_a_workers_result_still_ranks_in_the_run_it_starts(self):
        ranker = Ranker()
        pilot = _ranked(Ranker(ChainSelection()), result_ranker=ranker, result_natures=_REAL_NATURES)
        trace = await _begin_ranked(pilot, owner=False, origin=WORKER_RESULT_RUN_ORIGIN)
        assert trace.event_pointers == [WORKER_EVENT]
        await pilot.rank_run_start(trace, "[System: the felt prices task is done]", {}, account_id="a")
        call = ToolCall(name="workspace", args={"command": "view", "path": "scratch/inbox/felt-prices.md"})
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), call,
                                                  ToolResult(name="workspace", result_str="Roofing felt: 4 offers."))
        (seen,) = ranker.calls
        assert seen["piece"].value == "worker-result" and seen["piece"].text == "Roofing felt: 4 offers."
        assert guidance.split("\n")[:4] == [
            "---", '## Behaviour hints for the workspace result "scratch/inbox/felt-prices.md"', "", IN_RUN_ORDER]
        assert trace.inputs_ranked == ["tool_result:worker-result"]


# -- subprojects: one contour per open child; placed cards name every part they were ranked for (SP6) -----------------

from src.domain.moment_pointer import FOR_EACH, part_name  # noqa: E402
from src.domain.playbook import PlaybookGeneration  # noqa: E402
from src.domain.chain_ranking_texts import ContourState  # noqa: E402
from src.domain.project_mode import ProjectModeEntry  # noqa: E402
from src.domain.subproject import Subproject  # noqa: E402

OAK_TITLE = "Home at 12 Oak Street"
OAK = Contour((OAK_TITLE,), ContourType.AREA, "area-standard")
S1_CONTOUR = Contour((OAK_TITLE, "Garden shed"), ContourType.GOAL, "goal-dispatcher")
S2_CONTOUR = Contour((OAK_TITLE, "Kitchen garden"), ContourType.GOAL, "goal-shaping")
S1_NAME = part_name(S1_CONTOUR, "S1")
S2_NAME = part_name(S2_CONTOUR, "S2")
OAK_NAME = part_name(OAK, None)
CHOOSE = "playbook/moments/asked-to-choose_by_owner-message.md"
SHAPING = "playbook/moments/ready-to-plan_by_owner-message_for_goal-shaping.md"
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _child(sid, title, template, mode, purpose):
    return Subproject(id=sid, title=title, description=purpose, template=template,
                      modes=[ProjectModeEntry(mode=mode, since=_T0, generation=0)], created_at=_T0, generation=1,
                      proposal="K7")


S1 = _child("S1", "Garden shed", "goal", "goal-dispatcher", "A dry garden shed, standing by June.")
S2 = _child("S2", "Kitchen garden", "goal", "goal-shaping", "Beds on the lawn for radishes and peas.")


def _oak_chains(*contours, tags=("asked-to-choose_by_owner-message",)):
    return [c for c in cut(MOMENTS, "moments", list(contours), TURN_START_INPUT) if c.moment.tag in tags]


def _choose(*contours):
    return [c for c in _oak_chains(*contours) if c.moment.path == CHOOSE]


async def _begin_oak(pilot, subprojects=()):
    return await pilot.begin(user_id=USER, slug="oak-street", project_type="area", generation=1, run_origin="chat",
                             owner_turn=True, title=OAK_TITLE, description="The house and its upkeep.",
                             mode="area-standard", subprojects=subprojects)


def _moment_handler():
    return _handler(MOMENT_TREE)


class _SliceSpy:
    def __init__(self) -> None:
        self.calls: List[Any] = []
        self._slice = functools.partial(moment_tree, _FILES, _UPDATED)

    def __call__(self, contours):
        self.calls.append(tuple(contours))
        return self._slice(contours)


class TestSubprojectContours:
    async def test_the_ranker_gets_the_project_and_each_open_child_with_purposes_and_states(self):
        ranker = Ranker(ChainSelection())
        reader = _GenerationReader(PlaybookGeneration(
            turns=(), after_fold=False, state_text="Roof inspected.", folded_at=NOW,
            child_states={"S1": "Felt ordered, 10 m2.", "S2": "   "}))
        pilot = _ranked(ranker, generation_reader=reader)
        trace = await _begin_oak(pilot, [S1, S2])
        await pilot.select(trace, OWNER_MESSAGE, account_id="acc-1")
        (call,) = ranker.calls
        assert call["contours"] == [OAK, S1_CONTOUR, S2_CONTOUR]
        assert call["purposes"] == {(OAK_TITLE,): "The house and its upkeep.", S1_CONTOUR.path: S1.description,
                                    S2_CONTOUR.path: S2.description}
        assert call["states"] == {(OAK_TITLE,): ContourState("Roof inspected.", NOW.date()),
                                  S1_CONTOUR.path: ContourState("Felt ordered, 10 m2.", NOW.date())}

    async def test_the_slicer_receives_all_three_contours_and_a_shaping_moment_reaches_the_cut_for_the_second_child_only(self):
        spy = _SliceSpy()
        pilot = PlaybookPilot(MOMENT_TREE, ranker=Ranker(), slicer=spy, clock=lambda: NOW,
                              event_pointers=MOMENT_EVENT_POINTERS)
        trace = await _begin_oak(pilot, [S1, S2])
        assert pilot.served_playbook(trace) is not None
        assert spy.calls == [(OAK, S1_CONTOUR, S2_CONTOUR)]
        shaping = [c for c in cut(MOMENTS, "moments", [OAK, S1_CONTOUR, S2_CONTOUR], TURN_START_INPUT)
                   if c.moment.path == SHAPING]
        assert [c.contour.path for c in shaping] == [S2_CONTOUR.path]

    async def test_a_child_of_a_type_outside_the_contour_types_is_skipped_and_logged_once(self, caplog):
        odd = S1.model_copy(update={"template": "mystery", "modes": []})
        ranker = Ranker(ChainSelection())
        pilot = _ranked(ranker)
        for _ in range(2):
            trace = await _begin_oak(pilot, [odd, S2])
            await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        assert [c["contours"] for c in ranker.calls] == [[OAK, S2_CONTOUR]] * 2
        assert caplog.text.count("is no contour type; it is not ranked") == 1

    async def test_the_in_run_ranking_reads_the_same_contours(self):
        result = Ranker(ChainSelection())
        pilot = _result_pilot(result=result)
        trace = await _begin_oak(pilot, [S1])
        await pilot.rank_run_start(trace, OWNER_MESSAGE, {}, account_id="a")
        await pilot.result_guidance(trace, _moment_handler(), _delegate_call(), _delegate_result(), account_id="a")
        assert result.calls[0]["contours"] == [OAK, S1_CONTOUR]
        assert S1_CONTOUR.path in result.calls[0]["purposes"]


class TestHintsNameTheirParts:
    """In a run with open subprojects a ranked card names the parts it was ranked for (SP6, mapped onto the Markdown
    block): `### N of M · <path> · for <names>` at run start, `- N of M · When: … · <path> · for <names>` in a run, and
    `FOR_EACH` under the heading when some card names several parts. A run without subprojects renders as before (the
    classes above)."""

    async def _placed(self, chains, subprojects=(S1, S2)):
        pilot = _ranked(Ranker(ChainSelection(chains=tuple(chains))))
        trace = await _begin_oak(pilot, subprojects)
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        return pilot, trace, await pilot.place(_moment_handler(), trace.note_pointers, trace)

    async def test_a_card_for_the_project_and_a_part_names_both_and_the_block_says_it_is_one_for_each(self):
        pilot, trace, placement = await self._placed(_choose(OAK, S1_CONTOUR))
        lines = placement.text.split("\n")
        assert lines[:3] == ["---", f"## Behaviour hints for {_MESSAGE}", FOR_EACH]
        assert f"### 1 of 1 · {CHOOSE} · for {OAK_NAME} and {S1_NAME}" in lines
        assert trace.card_parts == {CHOOSE: [OAK.path, S1_CONTOUR.path]}

    async def test_a_card_for_one_part_names_it_and_needs_no_for_each_line(self):
        _, _, placement = await self._placed(_choose(S1_CONTOUR))
        assert f"### 1 of 1 · {CHOOSE} · for {S1_NAME}" in placement.text.split("\n")
        assert FOR_EACH not in placement.text

    async def test_in_a_run_with_parts_a_card_on_the_project_alone_names_the_project(self):
        _, _, placement = await self._placed(_choose(OAK))
        assert f"### 1 of 1 · {CHOOSE} · for {OAK_NAME}" in placement.text.split("\n")
        assert FOR_EACH not in placement.text

    async def test_without_parts_the_heading_has_no_names(self):
        _, _, placement = await self._placed(_choose(OAK), subprojects=())
        assert f"### 1 of 1 · {CHOOSE}" in placement.text.split("\n") and " · for " not in placement.text

    async def test_an_in_run_line_names_the_parts_of_its_call(self):
        start = Ranker(ChainSelection(chains=tuple(_choose(S1_CONTOUR))))
        later = Ranker(ChainSelection(chains=tuple(_choose(OAK, S2_CONTOUR))))
        pilot = _result_pilot(start, later)
        trace = await _begin_oak(pilot, [S1, S2])
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        handler = _moment_handler()
        await pilot.place(handler, trace.note_pointers, trace)
        guidance, notes = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result(),
                                                      account_id="a")
        assert notes == [] and guidance is not None
        when = card_when(_text(pilot, CHOOSE))
        assert f"- 1 of 1 · When: {when} · {CHOOSE} · for {OAK_NAME} and {S2_NAME}" in guidance.split("\n")
        assert guidance.split("\n")[2] == FOR_EACH

    async def test_a_card_for_two_parts_is_one_heading_and_one_text(self):
        from src.domain.moment_pointer import card_text
        pilot, _, placement = await self._placed(_choose(OAK, S1_CONTOUR))
        heads = [ln for ln in placement.text.split("\n") if ln.startswith("### ")]
        assert heads == [f"### 1 of 1 · {CHOOSE} · for {OAK_NAME} and {S1_NAME}"]
        body = card_text(_text(pilot, CHOOSE)).split("\n\n", 1)[1]
        assert placement.text.count(body) == 1

    async def test_the_parts_are_named_in_record_order_whatever_the_ranking_order(self):
        chains = _choose(OAK, S1_CONTOUR, S2_CONTOUR)
        assert len(chains) == 3
        _, trace, placement = await self._placed(list(reversed(chains)))
        assert f"### 1 of 1 · {CHOOSE} · for {OAK_NAME}, {S1_NAME} and {S2_NAME}" in placement.text.split("\n")
        assert trace.card_parts == {CHOOSE: [OAK.path, S1_CONTOUR.path, S2_CONTOUR.path]}

    async def test_an_in_run_call_whose_cards_name_one_part_each_has_no_for_each_line_and_its_event_card_no_names(
            self):
        start = Ranker(ChainSelection(chains=tuple(_choose(OAK, S1_CONTOUR))))   # several parts at run start only
        later = Ranker(ChainSelection(chains=tuple(_choose(S2_CONTOUR))))
        pilot = _result_pilot(start, later)
        trace = await _begin_oak(pilot, [S1, S2])
        await pilot.select(trace, OWNER_MESSAGE, account_id="a")
        handler = _moment_handler()
        await pilot.place(handler, trace.note_pointers, trace)
        guidance, _ = await pilot.result_guidance(trace, handler, _delegate_call(), _delegate_result(), account_id="a")
        assert guidance is not None and FOR_EACH not in guidance
        lines = guidance.split("\n")
        assert f"- 1 of 1 · When: {card_when(_text(pilot, CHOOSE))} · {CHOOSE} · for {S2_NAME}" in lines
        events = [ln for ln in lines if (ln.startswith("### ") or ln.startswith("- ")) and CHOOSE not in ln]
        assert events and all(" · for " not in ln for ln in events)



# --- code signals: worked out at the run's start, read by every ranker call, a card placed only when ranked (U3) -----

from datetime import date  # noqa: E402

from src.domain.learning_clock_texts import EVENT_HEADER, leech_fact, round_line  # noqa: E402
from src.domain.learning_signal import LEARNING_CLOCK_RUN_ORIGIN, CodeSignal, SignalKind  # noqa: E402
from src.domain.moment_pointer import FACTS_PREAMBLE  # noqa: E402
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent  # noqa: E402
from src.domain.word_leech import LeechReason  # noqa: E402

_LEECH = "playbook/moments/word-leech_by_code-signal_for_learning.md"
_VOKABELN = Contour(("Vokabeln",), ContourType.LEARNING, "learning-words")


def _leech_signal(record_id: str = "W3", word: str = "phrase one") -> CodeSignal:
    return CodeSignal(SignalKind.WORD_LEECH, leech_fact(record_id, word, LeechReason.FAILS_AFTER_PASS, 3),
                      subject=record_id)


def _learning_chains(value: str):
    return cut(MOMENTS, "moments", [_VOKABELN], value)


def _signal_chain(path: str):
    """The one code-signal chain whose card is `path` (the table holds a card per signal kind)."""
    [chain] = [c for c in _learning_chains("code-signal") if c.moment.path == path]
    return chain


async def _begin_learning(pilot, signals=(), *, owner=True, origin="chat", context=None) -> PlaybookTrace:
    return await pilot.begin(user_id=USER, slug="vokabeln", project_type="learning", generation=1, run_origin=origin,
                             owner_turn=owner, title="Vokabeln", mode="learning-words", context=context,
                             signals=signals)


class TestCodeSignalsRanked:
    async def test_the_runs_signals_are_recorded_and_reach_every_ranker_call_but_point_nothing(self):
        start, result = Ranker(ChainSelection()), Ranker(ChainSelection())
        pilot = _result_pilot(start, result)
        signal = _leech_signal()
        trace = await _begin_learning(pilot, [signal])
        assert trace.signals == ["word-leech"] and trace.code_signals == (signal,) and trace.event_pointers == []
        await pilot.rank_run_start(trace, "Shall we go on?", {}, account_id="a")
        await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        assert [c["signals"] for c in start.calls + result.calls] == [(signal,), (signal,)]
        assert [p.shape for p in start.calls[0]["pieces"]] == [InputShape.OWNER_TEXT]      # never a piece of its own

    async def test_a_ranked_signal_card_is_placed_with_its_facts_under_its_heading_and_no_other_card_has_them(self):
        leech = _signal_chain(_LEECH)
        overload = _learning_chains("owner-message")[0]
        pilot = _result_pilot(Ranker(ChainSelection(chains=(leech, overload))))
        signals = [_leech_signal("W3"), _leech_signal("W5", "phrase two")]
        trace = await _begin_learning(pilot, signals)
        await pilot.select(trace, "Shall we go on?", account_id="a")
        placement = await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)
        lines = placement.text.split("\n")
        head = lines.index(f"### 1 of 2 · {_LEECH}")
        assert lines[head + 1:head + 4] == [FACTS_PREAMBLE, *(f"- {s.line()}" for s in signals)]
        assert placement.text.count(FACTS_PREAMBLE) == 1 and placement.text.count(signals[0].line()) == 1

    async def test_both_kinds_pending_each_placed_card_carries_only_its_own_facts(self):
        from src.domain.learning_signal_texts import target_stuck_fact
        from src.domain.target_stuck import ItemKind, StuckFinding
        stuck_path = "playbook/moments/target-stuck_by_code-signal_for_learning.md"
        finding = StuckFinding(ItemKind.FORM, 2, date(2026, 11, 2), date(2026, 11, 16))
        leech = _leech_signal("W3")
        stuck = CodeSignal(SignalKind.TARGET_STUCK, target_stuck_fact("G01", "a test form", finding), subject="G01")
        pilot = _result_pilot(Ranker(ChainSelection(chains=(_signal_chain(_LEECH), _signal_chain(stuck_path)))))
        trace = await _begin_learning(pilot, [leech, stuck])
        await pilot.select(trace, "Shall we go on?", account_id="a")
        placement = await pilot.place(_handler(MOMENT_TREE), trace.note_pointers, trace)
        sections = {}
        current = None
        for line in placement.text.split("\n"):
            if line.startswith("### "):
                current = line
                sections[current] = []
            elif current is not None:
                sections[current].append(line)
        by_path = {next(p for p in (_LEECH, stuck_path) if p in heading): "\n".join(body)
                   for heading, body in sections.items() if _LEECH in heading or stuck_path in heading}
        assert set(by_path) == {_LEECH, stuck_path}
        assert f"- {leech.line()}" in by_path[_LEECH] and f"- {stuck.line()}" not in by_path[_LEECH]
        assert f"- {stuck.line()}" in by_path[stuck_path] and f"- {leech.line()}" not in by_path[stuck_path]
        assert by_path[_LEECH].count(FACTS_PREAMBLE) == by_path[stuck_path].count(FACTS_PREAMBLE) == 1
        assert placement.text.count(leech.line()) == placement.text.count(stuck.line()) == 1

    async def test_an_unranked_signal_card_is_not_placed_and_its_facts_reach_nothing(self):
        overload = _learning_chains("owner-message")[0]
        pilot = _result_pilot(Ranker(ChainSelection(chains=(overload,))))
        signal = _leech_signal()
        trace = await _begin_learning(pilot, [signal])
        await pilot.select(trace, "Shall we go on?", account_id="a")
        placement = await pilot.place(_handler(MOMENT_TREE), [*trace.note_pointers, *trace.event_pointers], trace)
        assert _LEECH not in trace.placed and signal.fact not in placement.text and FACTS_PREAMBLE not in placement.text

    async def test_an_in_run_ranked_signal_card_carries_its_facts_under_its_line(self):
        leech = _signal_chain(_LEECH)
        pilot = _result_pilot(result=Ranker(ChainSelection(chains=(leech,))))
        signal = _leech_signal()
        trace = await _begin_learning(pilot, [signal])
        guidance, _ = await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        assert f"\n  {FACTS_PREAMBLE}\n  - {signal.line()}" in guidance

    async def test_the_clock_run_ranks_its_task_with_the_signals(self):
        start = Ranker(ChainSelection())
        pilot = _result_pilot(start)
        context = {TURN_EVENT_KEY: TurnEvent(EVENT_HEADER, (round_line(3),)).to_context()}
        trace = await _begin_learning(pilot, [_leech_signal()], owner=False, origin=LEARNING_CLOCK_RUN_ORIGIN,
                                      context=context)
        await pilot.rank_run_start(trace, "[System: the learning clock]", context, account_id="a")
        [call] = start.calls
        assert [p.shape for p in call["pieces"]] == [InputShape.LEARNING_TASK] and call["signals"] == trace.code_signals


class TestReadSignals:
    class _Reader:
        def __init__(self, answer=(), fail=False):
            self.answer, self.fail, self.calls = answer, fail, []

        async def __call__(self, user_id, slug, day):
            self.calls.append((user_id, slug, day))
            if self.fail:
                raise RuntimeError("the words file could not be read")
            return self.answer

    async def test_a_learning_run_reads_its_signals_for_the_learners_local_day(self):
        reader = self._Reader((_leech_signal(),))
        pilot = _ranked(clock=lambda: datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc), signal_reader=reader)
        read = await pilot.read_signals(user_id=USER, slug="vokabeln", project_type="learning",
                                        timezone_name="Europe/Berlin")
        assert read == (_leech_signal(),) and reader.calls == [(USER, "vokabeln", date(2026, 12, 10))]
        assert await pilot.with_selector(None).read_signals(user_id=USER, slug="vokabeln", project_type="learning",
                                                            timezone_name="Not/AZone") == read   # an unknown zone: UTC

    async def test_another_type_reads_none_and_a_failed_read_runs_on_without_signals(self, caplog):
        reader = self._Reader((_leech_signal(),))
        pilot = _ranked(signal_reader=reader)
        assert await pilot.read_signals(user_id=USER, slug=SLUG, project_type="goal", timezone_name="UTC") == ()
        assert reader.calls == []
        failing = _ranked(signal_reader=self._Reader(fail=True))
        assert await failing.read_signals(user_id=USER, slug="vokabeln", project_type="learning",
                                          timezone_name="UTC") == ()
        assert "signal read failed" in caplog.text
        assert await _ranked().read_signals(user_id=USER, slug="vokabeln", project_type="learning",
                                            timezone_name="UTC") == ()


# ------------------------------------------------------------------------------------------------ the lesson's events
# Owner 2026-12-17, narrowed 2026-12-19 (design learning_state_layer §4.3, D12-D13): on a Learning owner turn while the
# project's open session is a lesson the pilot fires the lesson's event, unranked, and places the open card in full;
# there is no lapsed card, and the pilot reads no pause.

from src.domain.learning_run_start import LearningRunStart  # noqa: E402
from src.domain.lesson_pause import LessonPause  # noqa: E402
from src.domain.moment_index import MOMENT_EVENT_OVERRIDES  # noqa: E402

LESSON_OPEN_CARD = "playbook/events/lesson-open_for_learning.md"
_IDLE = timedelta(seconds=7500)


class _PauseReader:
    def __init__(self, answer=None) -> None:
        self.answer, self.calls = answer, []

    async def __call__(self, user_id, slug):
        self.calls.append((user_id, slug))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _lesson_pilot(pause=None, **kw) -> PlaybookPilot:
    return _ranked(Ranker(ChainSelection()), event_overrides=MOMENT_EVENT_OVERRIDES, pause_reader=pause, **kw)


async def _begin_lesson(pilot, *, lesson_open=True, owner=True, origin="chat", project_type="learning"):
    return await pilot.begin(user_id=USER, slug="vokabeln", project_type=project_type, generation=1,
                             run_origin=origin, owner_turn=owner, title="Vokabeln", mode="learning-words",
                             lesson_open=lesson_open)


class TestLessonEvents:
    async def test_an_open_lesson_places_the_open_card_in_full(self):
        pause = _PauseReader(LessonPause(previous_owner_turn_at=NOW - timedelta(minutes=20), idle_delay=_IDLE))
        pilot = _lesson_pilot(pause)
        trace = await _begin_lesson(pilot)
        assert trace.events == ["lesson_open"] and trace.event_pointers == [LESSON_OPEN_CARD]
        assert pause.calls == []        # the pause is not the pilot's to read: a lapse is the skill's general rule
        placement = await pilot.place(_handler(MOMENT_TREE), [*trace.note_pointers, *trace.event_pointers], trace)
        body = MOMENT_TREE.files[LESSON_OPEN_CARD].text.split("\n\n", 1)[1].strip()
        assert body.split("\n")[0] in placement.text and "load the lang-lesson skill" in placement.text

    @pytest.mark.parametrize("kw", [
        dict(lesson_open=False),                                  # the lesson's sheet was sent
        dict(lesson_open=None),                                   # the lesson's state not read
        dict(owner=False, origin=LEARNING_CLOCK_RUN_ORIGIN),      # the learning clock's run
        dict(owner=False, origin="reminder"),                     # a reminder's run
        dict(project_type="goal"),                                # not a Learning project
    ])
    async def test_no_lesson_card_and_no_session_read(self, kw):
        pause = _PauseReader(LessonPause(restarted=True))
        trace = await _begin_lesson(_lesson_pilot(pause), **kw)
        assert not {"lesson_open", "lesson_lapsed"} & set(trace.events) and pause.calls == []


class TestReadRunStart:
    class _StartReader:
        def __init__(self, answer=None) -> None:
            self.answer, self.calls = answer, []

        async def __call__(self, user_id, slug, day, now):
            self.calls.append((user_id, slug, day))
            if isinstance(self.answer, BaseException):
                raise self.answer
            return self.answer

    async def test_the_start_reader_gives_the_signals_and_the_lesson_in_one_read(self):
        start = LearningRunStart(signals=(_leech_signal(),), session_read=True)
        reader = self._StartReader(start)
        pilot = _ranked(start_reader=reader)
        read = await pilot.read_run_start(user_id=USER, slug="vokabeln", project_type="learning", timezone_name="UTC")
        assert read == start and reader.calls == [(USER, "vokabeln", NOW.date())]
        assert await pilot.read_signals(user_id=USER, slug="vokabeln", project_type="learning",
                                        timezone_name="UTC") == start.signals

    async def test_a_failed_read_knows_no_lesson_and_another_type_reads_nothing(self, caplog):
        from src.domain.learning_state_inputs import LearningStateInputs, LearningStateSource
        failing = _ranked(start_reader=self._StartReader(RuntimeError("the journal could not be read")))
        failed = await failing.read_run_start(user_id=USER, slug="vokabeln", project_type="learning",
                                              timezone_name="UTC")
        assert failed == LearningRunStart(state=LearningStateInputs(now=NOW, today=NOW.date(),
                                                                    unread=frozenset(LearningStateSource)))
        assert failed.signals == () and failed.session_read is False and failed.lesson_open is None
        assert "signal read failed" in caplog.text
        reader = self._StartReader(LearningRunStart(session_read=True))
        assert await _ranked(start_reader=reader).read_run_start(
            user_id=USER, slug=SLUG, project_type="goal", timezone_name="UTC") == LearningRunStart()
        assert reader.calls == []


# ------------------------------------------------------------------------------------------- the Learning state block
# The run-start read gives the state's inputs; the pilot completes them with the stage's level, the learner's own turn's
# pause and the note, and the rendered lines ride the trace to every ranker call (`LEARNING STATE`).
from src.domain.learning_session import new_session  # noqa: E402
from src.domain.learning_state_inputs import LearningStateInputs  # noqa: E402
from src.domain.turn_note import TurnNote  # noqa: E402

_STAGES = {"learning-words": "A1", "learning-grammar": "B1"}
_STATE_NOTE = TurnNote(reply_purpose="a", expected_answer="b", next_step="c", run_started_at=NOW - timedelta(hours=3))


def _state_start() -> LearningRunStart:
    session = new_session("a check", "why", ["one"], None, NOW - timedelta(days=1))
    return LearningRunStart(session=session, session_read=True, at=NOW,
                            state=LearningStateInputs(now=NOW, today=NOW.date(), session=session))


class TestLearningStateRead:
    async def _read(self, pilot, **kw):
        return await pilot.read_run_start(user_id=USER, slug="vokabeln", project_type="learning", timezone_name="UTC",
                                          **kw)

    async def test_the_state_gets_the_stage_level_of_the_mode_and_the_latest_note(self):
        pilot = _ranked(start_reader=TestReadRunStart._StartReader(_state_start()), stage_level=_STAGES.get)
        state = (await self._read(pilot, mode="learning-grammar", note=_STATE_NOTE)).state
        assert (state.stage_level, state.note) == ("B1", _STATE_NOTE)
        assert (await self._read(pilot, mode="no-such-mode")).state.stage_level is None
        assert (await self._read(pilot)).state.stage_level is None and (await self._read(pilot)).state.note is None

    async def test_the_pause_is_read_on_the_learners_own_turn_with_a_session_open_and_on_no_other_run(self):
        pause = LessonPause(previous_owner_turn_at=NOW - timedelta(hours=5), idle_delay=_IDLE)
        reader = _PauseReader(pause)
        pilot = _ranked(start_reader=TestReadRunStart._StartReader(_state_start()), pause_reader=reader)
        assert (await self._read(pilot, owner_turn=True)).state.pause == pause and reader.calls == [(USER, "vokabeln")]
        reader.calls.clear()
        assert (await self._read(pilot, owner_turn=False)).state.pause == LessonPause() and reader.calls == []
        none_open = LearningRunStart(session_read=True, at=NOW, state=LearningStateInputs(now=NOW, today=NOW.date()))
        quiet = _ranked(start_reader=TestReadRunStart._StartReader(none_open), pause_reader=reader)
        assert (await self._read(quiet, owner_turn=True)).state.pause == LessonPause() and reader.calls == []

    async def test_a_failed_or_missing_pause_read_is_an_unread_pause_and_is_logged(self, caplog):
        pilot = _ranked(start_reader=TestReadRunStart._StartReader(_state_start()),
                        pause_reader=_PauseReader(RuntimeError("down")))
        assert (await self._read(pilot, owner_turn=True)).state.pause == LessonPause(unread=True)
        assert "pause read failed" in caplog.text
        gone = _ranked(start_reader=TestReadRunStart._StartReader(_state_start()), pause_reader=_PauseReader(None))
        assert (await self._read(gone, owner_turn=True)).state.pause == LessonPause(unread=True)
        unwired = _ranked(start_reader=TestReadRunStart._StartReader(_state_start()))
        assert (await self._read(unwired, owner_turn=True)).state.pause == LessonPause(unread=True)

    async def test_a_start_without_a_state_stays_without_one(self):
        pilot = _ranked(start_reader=TestReadRunStart._StartReader(LearningRunStart(session_read=True)),
                        stage_level=_STAGES.get)
        assert (await self._read(pilot, mode="learning-words")).state is None

    async def test_the_rendered_lines_are_kept_on_the_trace_and_reach_every_ranker_call(self):
        start, result = Ranker(ChainSelection()), Ranker(ChainSelection())
        pilot = _result_pilot(start, result)
        trace = await pilot.begin(user_id=USER, slug="vokabeln", project_type="learning", generation=1,
                                  run_origin="chat", owner_turn=True, title="Vokabeln", mode="learning-words",
                                  learning_state=["Words: 1 due today."])
        assert trace.learning_state == ("Words: 1 due today.",)
        await pilot.rank_run_start(trace, "Shall we go on?", {}, account_id="a")
        await pilot.result_guidance(trace, _handler(MOMENT_TREE), _delegate_call(), _delegate_result())
        assert [c["learning_state"] for c in start.calls + result.calls] == [("Words: 1 due today.",)] * 2


    async def test_a_start_read_that_fails_as_a_whole_still_gives_a_state_naming_every_source_unread(self, caplog):
        from src.domain.learning_state_inputs import LearningStateSource
        pilot = _ranked(start_reader=TestReadRunStart._StartReader(RuntimeError("down")))
        start = await self._read(pilot, note=_STATE_NOTE)
        assert start.signals == () and start.state.unread == frozenset(LearningStateSource)
        assert start.state.note == _STATE_NOTE and "signal read failed" in caplog.text
