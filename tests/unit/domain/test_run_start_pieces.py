"""`run_start_pieces`: the run's start text read back from what the run already carries, per run kind; and the guard
that no service names a ranking input (the producer of a run never knows the ranker)."""
import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.domain import run_start_pieces as module
from src.domain.agent_note import AgentNote
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event
from src.domain.reminder_alert import build_reminder_alert
from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX
from tests.support.project_draft_events import draft
from src.domain.project_inbox import (
    PROJECT_INBOX_KEY, InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose, items_to_context,
)
from src.domain.run_inputs import InputShape
from src.domain.run_start_pieces import run_start_pieces
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
DRAFT_ORIGIN = "background:project_draft_event"


def _item(item_id, whose, text, quoted="", minute=0):
    return InboxItem(item_id=item_id, user_id="u", account_id="a", addressee=InboxAddressee(ref="garden-shed"),
                     source=InboxSource(kind=InboxSourceKind.MAIN_CHAT, turn_id="t1"), whose=whose,
                     quoted_owner_words=quoted, text=text, created_at=NOW.replace(minute=minute))


def test_owner_turn_gives_his_text_then_each_inbox_item():
    items = [_item("r1", InboxWhose.OWNER_WORDS, "Booked.", quoted="Book the car service for Nov 5."),
             _item("n1", InboxWhose.SENDER_JUDGEMENT, "The felt supplier offers a second roll at half price.", minute=1)]
    context = {PROJECT_INBOX_KEY: items_to_context(items)}
    pieces = run_start_pieces(context, "The roofing felt is ordered, 10 m².", "chat", True)
    assert [(p.shape, p.text) for p in pieces] == [
        (InputShape.OWNER_TEXT, "The roofing felt is ordered, 10 m²."),
        (InputShape.RELAYED_WORDS, "Book the car service for Nov 5."),
        (InputShape.SENDER_NOTE, "The felt supplier offers a second roll at half price.")]


def test_a_reminder_run_recovers_the_note_from_the_alert_the_reminder_task_builds():
    """The message is built as `notify` frames it (`[System: {alert}{framing_suffix}]`, inline in the service: no
    helper to call) from the producer's own `build_reminder_alert` and the task's own suffix."""
    note = AgentNote(note_id="n1", user_id="u1", text="Shed roof before the rain",
                     instruction="Check whether the felt arrived and the roof is fixed.", created_at=NOW, due=NOW)
    message = f"[System: {build_reminder_alert(note)}{REMINDER_FRAMING_SUFFIX}]"
    [piece] = run_start_pieces({}, message, "background:execute_reminder", False)
    assert piece.shape is InputShape.CHECKPOINT and piece.value == "checkpoint-due"
    assert note.text in piece.text.splitlines()[0]
    assert note.instruction in piece.text


@pytest.mark.parametrize("kind", [ProjectDraftKind.BRIEF, ProjectDraftKind.ATTACH])
def test_a_draft_event_run_recovers_the_label_and_change_lines_from_the_events_own_builders(kind, monkeypatch):
    event = draft_event(draft(kind), "ab12", DraftEventResult.DONE, "applied", "Saved.")
    context = {TURN_EVENT_KEY: TurnEvent(header="h", lines=tuple(event.changes)).to_context()}
    [piece] = run_start_pieces(context, event.frame(), DRAFT_ORIGIN, False)
    assert piece.shape is InputShape.DRAFT_PRESS and piece.value == "owner-message"
    assert piece.text.splitlines()[0] == event.label().splitlines()[0]
    assert piece.text == "\n".join([event.label(), *event.changes])
    monkeypatch.setattr(module, "RANK_DRAFT_PRESS", False)
    assert run_start_pieces(context, event.frame(), DRAFT_ORIGIN, False) == ()
    # The task's own extra line ("The reply the owner was shown: ...") is composed inside the service's `_turn` and
    # reaches the piece through the turn event's lines; that composition is not reachable from a pure test.


def test_the_email_review_gives_its_batch():
    emails = [{"from": "supplier@example.com", "subject": "Roofing felt shipped"}]
    [piece] = run_start_pieces({"email_for_triage": emails}, "[System: review]", "background:daily_email_review",
                               False)
    assert piece.shape is InputShape.EMAIL_BATCH


@pytest.mark.parametrize("origin", ["background:external_task_deliver", "background:document_delivery", ""])
def test_other_runs_give_no_start_piece(origin):
    assert run_start_pieces({}, "[System: a result arrived]", origin, False) == ()


def test_a_background_run_ignores_inbox_items():
    items = [_item("n1", InboxWhose.SENDER_JUDGEMENT, "The felt supplier offers a second roll at half price.")]
    assert run_start_pieces({PROJECT_INBOX_KEY: items_to_context(items)}, "[System: x]", "background:x", False) == ()


def test_no_service_imports_the_ranking_inputs():
    root = Path(module.__file__).resolve().parents[1] / "services"
    banned = {"run_inputs", "run_start_pieces", "ranking_texts"}
    # The ranker's own modules, named one by one: its service consumes the pieces; the LLM fallback engine behind
    # RankerPort renders the request with the shared `ranking_texts`, as the Decisions API adapter does.
    consumers = {"chain_ranking_service.py", "llm_ranker.py"}
    offenders = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or "", *(a.name for a in node.names)]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            if banned & {part for n in names for part in n.split(".")}:
                if path.name not in consumers:
                    offenders.append(path.name)
    assert offenders == []


@pytest.mark.parametrize("command, result, shape", [
    ("", DraftEventResult.DONE, InputShape.DRAFT_PRESS),
    ("", DraftEventResult.REFUSED, InputShape.DRAFT_PRESS_REFUSED),
    ("$project add garden-shed module", DraftEventResult.DONE, InputShape.DRAFT_COMMAND),
    ("$project add garden-shed module", DraftEventResult.REFUSED, InputShape.DRAFT_COMMAND_REFUSED),
])
def test_a_draft_event_run_reads_press_or_command_and_done_or_refused_from_the_label(command, result, shape):
    event = draft_event(draft(ProjectDraftKind.BRIEF), "ab12", result, "applied", "Saved.")
    event = event.model_copy(update={"command": command})
    context = {TURN_EVENT_KEY: TurnEvent(header="h", lines=tuple(event.changes)).to_context()}
    [piece] = run_start_pieces(context, event.frame(), DRAFT_ORIGIN, False)
    assert piece.shape is shape


def test_a_reminder_run_piece_carries_the_checkpoint_due_value():
    note = AgentNote(note_id="n2", user_id="u1", text="Shed roof before the rain",
                     instruction="Check whether the felt arrived.", created_at=NOW, due=NOW)
    message = f"[System: {build_reminder_alert(note)}{REMINDER_FRAMING_SUFFIX}]"
    [piece] = run_start_pieces({}, message, "background:execute_reminder", False)
    assert piece.value == "checkpoint-due"


def _clock_context(*lines: str) -> dict:
    return {TURN_EVENT_KEY: TurnEvent(header="Today's round: 7 words are due.", lines=lines).to_context()}


def test_a_learning_clock_run_brings_one_code_signal_per_signal_line_and_none_for_the_round():
    from src.domain.learning_signal import LEARNING_CLOCK_RUN_ORIGIN, CodeSignal, SignalKind
    leech = CodeSignal(SignalKind.WORD_LEECH, "word W3 'die Tür': the third fail after its first pass")
    context = _clock_context("W1 · das Haus", leech.line(), "W2 · der Tisch")
    pieces = run_start_pieces(context, "[System: the learning clock]", LEARNING_CLOCK_RUN_ORIGIN, False)
    assert [(p.shape, p.value, p.kind, p.text) for p in pieces] == [
        (InputShape.CODE_SIGNAL, "code-signal", "fact code raised, word-leech", leech.fact)]
    assert run_start_pieces(_clock_context("W1 · das Haus"), "[System: x]", LEARNING_CLOCK_RUN_ORIGIN, False) == ()
    assert run_start_pieces({}, "[System: x]", LEARNING_CLOCK_RUN_ORIGIN, False) == ()


def test_a_learning_clock_run_carries_at_most_three_signals():
    from src.domain.learning_signal import LEARNING_CLOCK_RUN_ORIGIN, CodeSignal, SignalKind
    lines = [CodeSignal(SignalKind.WORD_LEECH, f"word W{n}: the third fail after its first pass").line()
             for n in range(1, 6)]
    pieces = run_start_pieces(_clock_context(*lines), "[System: x]", LEARNING_CLOCK_RUN_ORIGIN, False)
    assert [p.text for p in pieces] == [f"word W{n}: the third fail after its first pass" for n in (1, 2, 3)]


def _leech_lines(*words: str) -> list:
    from src.domain.learning_signal import CodeSignal, SignalKind
    return [CodeSignal(SignalKind.WORD_LEECH, f"word {w}: the third fail after its first pass").line() for w in words]


def _signals_context(*signals: str, lines: tuple = ()) -> dict:
    """A turn event whose code-only `signals` carry the given lines (as the learning clock writes them)."""
    return {TURN_EVENT_KEY: TurnEvent(header="h", lines=lines, signals=signals).to_context()}


def test_a_learning_owner_turn_carrying_a_signal_line_gets_its_code_signal_after_the_owner_text():
    context = _signals_context(*_leech_lines("W3"))
    pieces = run_start_pieces(context, "Shall we go on?", "chat", True, "learning")
    assert [(p.shape, p.text) for p in pieces] == [(InputShape.OWNER_TEXT, "Shall we go on?"),
                                                   (InputShape.CODE_SIGNAL, "word W3: the third fail after its first pass")]


def test_a_learning_reminder_run_gets_its_checkpoint_and_its_code_signals_capped():
    note = AgentNote(note_id="n3", user_id="u1", text="Ask about the lesson", instruction="Ask how it went.",
                     created_at=NOW, due=NOW)
    message = f"[System: {build_reminder_alert(note)}{REMINDER_FRAMING_SUFFIX}]"
    pieces = run_start_pieces(_signals_context(*_leech_lines("W1", "W2", "W3", "W4")), message,
                              "background:execute_reminder", False, "learning")
    assert [p.shape for p in pieces] == [InputShape.CHECKPOINT] + [InputShape.CODE_SIGNAL] * 3


@pytest.mark.parametrize("project_type", ["goal", "area", ""])
def test_a_goal_or_area_run_reads_no_signal_line(project_type):
    context = _signals_context(*_leech_lines("W3"))
    assert [p.shape for p in run_start_pieces(context, "Shall we go on?", "chat", True, project_type)] == [
        InputShape.OWNER_TEXT]
    assert run_start_pieces(context, "[System: x]", "background:x", False, project_type) == ()


def test_a_signal_look_alike_among_the_event_lines_is_never_a_code_signal():
    # A call review's lines are the call file (a learner's transcribed reply may read "signal word-leech: ...").
    context = _signals_context(lines=tuple(_leech_lines("W3")))
    assert run_start_pieces(context, "[System: call]", "background:tutor_call", False, "learning") == ()
    assert run_start_pieces(context, "Shall we go on?", "chat", True, "learning")[-1].shape is InputShape.OWNER_TEXT
