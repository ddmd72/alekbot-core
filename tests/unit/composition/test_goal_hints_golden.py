"""What a goal project's run sends to the ranker, what it keeps and what it places, pinned byte for byte.

A coaching type's own cards go through the same channel as every project's (`List:` cards, one hint per list). This file
was written from the code before that work: it holds what a goal run of the installed pilot (the composition's own
cutoffs) does with a small invented tree on the owner's message, a due reminder and a specialist's answer, ranked by the
primary engine and by the fallback: a project of another type is not touched by it.

`UPDATE_GOLDEN=1` rewrites the file from the current code; the diff of such a rewrite is read by the reviewer, never
taken on trust.
"""
import json
import os
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from src.composition import playbook_pilot_setup
from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
from src.domain.llm import ToolCall
from src.domain.playbook import PlaybookHistoryTurn
from src.domain.ranking import Judgement
from src.domain.subproject import Subproject
from src.infrastructure.delegation_engine import DELEGATE_TOOL_NAME, ToolResult
from tests.support.fake_ranker import FakeRanker

GOLDEN = Path(__file__).with_name("goal_hints_golden.json")
NOW = datetime(2026, 5, 4, 9, 0, tzinfo=timezone.utc)
TREE = {
    "moments/step-reported_by_owner-message_for_goal.md":
        "When: a step of the goal was reported\nRank: the message says a planned step is done\n\nMark the step done.\n",
    "moments/date-near_for_goal.md": "When: a date of the goal is near\n\nLook at what must be ready by then.\n",
    "moments/harm-now.md": "When: something is being damaged now\n\nStop the damage first.\n",
    "moments/quotes-to-compare.md": "When: two prices lie side by side\n\nCompare them on what they leave out.\n",
    "moments/price-moved_by_web-search.md": "When: a price moved\n\nWeigh it against the plan.\n",
    "moments/check-missed_by_checkpoint-due.md": "When: a check was missed\n\nAsk what stood in the way.\n",
    "moments/felt-ordered_by_owner-message_for_learning.md": "When: a word for the roof is asked\n\nGive the word.\n",
    **{f"events/{name}.md": f"When: {name} came\n\nRead it.\n" for name in (
        "worker-result", "specialist-answer", "after-fold", "project-opened", "owner-returns", "many-items")},
    # a course's own event entries, which the installed pilot asks of every tree: the golden holds that a goal gets none
    **{f"events/{name}_for_learning-or-learning-assessment.md": f"When: {name} came\n\nSay a line.\n" for name in (
        "week-of-silence", "long-pause-note", "the-agreed-day-back", "call-report-in")},
}


def _judgement(top: float) -> Judgement:
    return Judgement((1.0 - top, 0.0, top, 0.0))


# Three cards that support one another, a fourth past the bar but too far below, one under the bar: the rank cut works.
MASSES = {"step-reported_by_owner-message_for_goal": 0.90, "date-near_for_goal": 0.82, "harm-now": 0.78,
          "quotes-to-compare": 0.60, "check-missed_by_checkpoint-due": 0.75, "price-moved_by_web-search": 0.80}


class _ByTag(FakeRanker):
    """Judges a chain by its card's name; `whole`: a point scale, every listed card at a full grade."""

    def __init__(self, whole: bool = False, fail: bool = False) -> None:
        super().__init__(fail=fail)
        self.whole = whole

    def _judge(self, table: Any, item: Any) -> Judgement:
        return _judgement(1.0) if self.whole else _judgement(MASSES.get(item.key.split(":", 1)[1], 0.0))


def _install(monkeypatch: pytest.MonkeyPatch, primary: FakeRanker, fallback: FakeRanker, **kw: Any) -> Any:
    monkeypatch.setenv("PROJECT_PLAYBOOK_PILOT", "1")
    monkeypatch.setenv("PROJECT_PLAYBOOK_RANKING", "1")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *a, **k: primary)
    monkeypatch.setattr(playbook_pilot_setup, "LlmRanker", lambda *a, **k: fallback)
    container = SimpleNamespace(workspace_service=None, playbook_pilot=None, prompt_content_store=None)
    bundle = playbook_pilot_setup.install_playbook_pilot(container, gemini_api_key="k", fallback_llm=object(), **kw)
    return bundle.pilot


async def _runs(pilot: Any, rankers: List[FakeRanker]) -> List[Dict[str, Any]]:
    """The owner's turn with one tool result in it, then a reminder's run: what each asked, kept and placed."""
    async def handler(call: ToolCall) -> ToolResult:
        return ToolResult(name=call.name, result_str=pilot.playbook.get(call.args["path"]).text)

    shed = Subproject(id="S1", title="Garden shed", description="A dry shed by June.", template="work", created_at=NOW,
                      generation=0, proposal=None)
    out = []
    for owner, origin, words in ((True, "chat", "The roofing felt is ordered, 10 m²."),
                                 (False, REMINDER_RUN_ORIGIN, "[System: Felt check\nSee whether the felt arrived.]")):
        trace = await pilot.begin(user_id="usr-1", slug="house", project_type="goal", generation=1, run_origin=origin,
                                  owner_turn=owner, title="House repairs", description="The house is dry and warm.",
                                  mode="goal-dispatcher", subprojects=(shed,))
        trace.state_text, trace.folded_on = "The roof is open.", date(2026, 5, 1)
        trace.history_turns = [PlaybookHistoryTurn("Felt or shingles?", "Felt."), PlaybookHistoryTurn("", "It is due.")]
        chosen = await pilot.rank_run_start(trace, words, {}, account_id="acc-1")
        placement = await pilot.place(handler, [*trace.note_pointers, *trace.event_pointers], trace)
        call = ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web", "query": "roofing felt price"})
        result = ToolResult(name="search_web", result_str="Felt went up.")
        guidance, _ = await pilot.result_guidance(trace, handler, call, result, account_id="acc-1")
        out.append({"chosen": chosen, "relevance": dict(trace.relevance), "placed": placement.text,
                    "guidance": guidance})
    out.append({"requests": [[asdict(request) for _, _, request in ranker.calls] for ranker in rankers]})
    return json.loads(json.dumps(out, ensure_ascii=False, default=str))


async def test_a_goal_run_asks_keeps_and_places_what_it_did_before_the_listed_cards(monkeypatch, tmp_path):
    for name, text in TREE.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    got = {}
    for engine, primary in (("primary", _ByTag()), ("fallback", _ByTag(fail=True))):
        fallback = _ByTag(whole=True)
        pilot = _install(monkeypatch, primary, fallback, moment_root=tmp_path)
        got[engine] = await _runs(pilot, [primary, fallback])
    text = json.dumps(got, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(text, encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert [len(run["chosen"]) for run in got["primary"][:2]] == [3, 3]      # the golden holds a cut that chose
    assert len(got["fallback"][0]["chosen"]) == 4                            # the fallback keeps its own rule


async def test_a_registered_coaching_types_counted_cards_change_nothing_for_another_project(monkeypatch, tmp_path):
    """The same runs with every counted card of a coaching type declared and in the tree."""
    from src.domain.coaching_types.learning.learning_signal import SIGNAL_CARDS
    from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
    cards = {path.removeprefix("playbook/"): "When: a word fails\nRank: its line stands\n\nChange one thing.\n"
             for path in SIGNAL_CARDS.values()}
    for name, text in {**TREE, **cards}.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    primary, fallback = _ByTag(), _ByTag(whole=True)
    pilot = _install(monkeypatch, primary, fallback, moment_root=tmp_path,
                     signal_cards=playbook_pilot_setup.coaching_signal_cards(REGISTRY))
    assert await _runs(pilot, [primary, fallback]) == json.loads(GOLDEN.read_text(encoding="utf-8"))["primary"]
