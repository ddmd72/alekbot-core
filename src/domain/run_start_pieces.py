"""The new text a run begins with, derived from what the run already carries (CHAIN_RANKING S3, owner's hexagonal rule).

The code that starts a run (a reminder, a draft press, the email review) knows nothing of the playbook ranker: it puts
its event in the run's context and message the way it always did. The ranker's side reads them back here, so the
producer never names a ranking input. One rule per run kind, by the run's `run_origin`:

- the owner's turn: his text, then the inbox items the turn shows (`run_inputs.run_start_inputs`);
- a reminder's run (`REMINDER_RUN_ORIGIN`): the reminder alert the run was started with, as a checkpoint;
- a draft event's run (`DRAFT_EVENT_RUN_ORIGIN`): the press, read from the event's label (the message) and its change
  lines (the turn event). The owner pressed a button on a proposal and the bot decides what follows, so it is ranked;
  `RANK_DRAFT_PRESS` is the one switch for it;
- the email review: the `email_for_triage` batch in the context (`run_inputs.run_start_inputs`);
- any run of a Learning project, the owner's turn and the learning clock's run among them
  (`learning_signal.carries_signals`): one code signal per line of its turn event's code-only `signals` (never its
  `lines`, which may quote a model's or the learner's text), after the run's other
  pieces (`learning_signal.signals_in`: by the table's priority, at most three raised ones, a run-start fact besides
  them). The pilot places each one's card by
  the table and never ranks it; the clock round's own lines bring no piece (the round is no moment). A goal's or an
  area's run reads no `signal` line;
- any other run (an external task's delivery, a notice, a document delivery): no start piece. A worker's result is
  ranked when its file is read, as a tool result.

Public interface:
    RANK_DRAFT_PRESS            switch for the draft press
    run_start_pieces(context, message_text, run_origin, owner_turn, project_type="") -> tuple[RunInput, ...]
"""
from __future__ import annotations

from typing import Any, Final, Mapping

from .external_task_entry import REMINDER_RUN_ORIGIN
from .learning_signal import carries_signals, signals_in
from .project_draft_event import COMMAND_MARK, DRAFT_EVENT_ORIGIN, REFUSED_END
from .reminder_alert import reminder_alert_parts
from .run_inputs import RunInput, checkpoint_input, code_signal_input, draft_press_input, run_start_inputs
from .turn_event import TurnEvent

DRAFT_EVENT_RUN_ORIGIN: Final[str] = f"background:{DRAFT_EVENT_ORIGIN}"
RANK_DRAFT_PRESS: Final[bool] = True

_SYSTEM_OPEN: Final[str] = "[System: "


def _unframed(text: str) -> str:
    """The text a background run's message frames as `[System: ...]`, without the frame."""
    stripped = text.strip()
    if stripped.startswith(_SYSTEM_OPEN) and stripped.endswith("]"):
        return stripped[len(_SYSTEM_OPEN):-1].strip()
    return stripped


def run_start_pieces(context: Mapping[str, Any], message_text: str, run_origin: str,
                     owner_turn: bool, project_type: str = "") -> tuple[RunInput, ...]:
    """The pieces the run begins with. `message_text` is the run's current message (the owner's text on his turn, the
    framed alert of a background run); `run_origin` is the context's `run_origin` ("" when absent); `project_type` is
    the run's project type ("" outside a project)."""
    pieces = list(run_start_inputs(owner_text=message_text if owner_turn else "", owner_turn=owner_turn,
                                   context=context))
    body = _unframed(message_text)
    if not owner_turn and body:
        if run_origin == REMINDER_RUN_ORIGIN:
            parts = reminder_alert_parts(body)
            if parts is None:   # not the shape `build_reminder_alert` writes: the first line names it, the rest says
                name, _, instruction = body.partition("\n")
                parts = (name.strip() or body, instruction.strip())
            pieces.append(checkpoint_input(*parts))
        elif run_origin == DRAFT_EVENT_RUN_ORIGIN and RANK_DRAFT_PRESS:
            event = TurnEvent.from_context(context)
            first_line = body.split("\n", 1)[0]
            pieces.append(draft_press_input(
                body, event.lines if event is not None else (),
                command=COMMAND_MARK in first_line, refused=first_line.endswith(REFUSED_END),
            ))
    if carries_signals(project_type, run_origin):
        event = TurnEvent.from_context(context)
        found = signals_in(event.signals if event is not None else ())
        pieces.extend(code_signal_input(signal.kind.value, signal.fact) for signal in found)
    return tuple(pieces)
