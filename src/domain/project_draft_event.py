"""The owner's save of a project draft, told to Smart as one turn after the save is done
(`docs/05_building_blocks/project_channels/ENGINEERING.md` § 7, "The turn after a save").

Before this, the owner's press of a draft's Save button changed the project and re-drew the button, and Smart heard of
it only when the owner wrote again, so a step agreed before the press waited. Now `ProjectDraftService.save`, once the
applier has written (or has refused for good), queues one `project_draft_event` worker task, and that task starts one
background Smart turn in the place the proposal was made in (`ProjectDraftEventTask`). The event carries the owner's
choice, its result and what changed; it is queued only after the write, never at the press.

Which saves get a turn (owner decisions 2026-12-03): every kind but `unbind` and `archive`, whose press ends the
conversation in that place; a save with an option (a model switch that also starts fresh) gets none, since its
session is folded and the switch lands at the cut. A refusal gets a turn only when it is final (the button is gone:
`FINAL_REFUSALS`); a refusal that keeps the button (unavailable now, a fold running) gets none, as the owner presses
again. A save by `$project save CODE` goes the same way as the button.

Where the turn runs (`ProjectDraftEvent.channel`): a proposal of the projects specialist is answered in its place
(`origin`), which after a create or a bind there is the project's workroom; an owner text (Brief, rules), which has no
place, in the project's workroom (`notify(project_slug=)`).

What history keeps is the frame `draft_event_frame` (the consolidator discards the pair by its own rule,
`CONSOLIDATION_POLICIES` `Domain_Scope.project_setup_event`, which quotes the frame; the fold reads a background turn as
the system's, and its token reads this frame as the owner's press). What the turn's model reads besides is the keyed
header (`project_draft_event_texts`) and the lines here, turn-local.

A saved owner text (a done `rules` or `brief` save) is quoted in full in that frame (`ProjectDraftEvent.saved_text`),
as saved. The running session's prompt never changes before the fold (owner rule 2026-12-04; ProjectPromptService):
its project block keeps the text the session began with, so the frame is where the saved text reaches the model at
once, in this turn and, as stored history, in every later request of the session, while the fold's next block takes it
in. The frame is the turn's own words, stored as sent (`sent_text`), so every later request re-sends the same bytes.

Public interface:
    DRAFT_EVENT_ORIGIN, DRAFT_EVENT_MARK_TTL_S
    EVENT_KINDS, FINAL_REFUSALS
    emits_on_save(kind, option) -> bool, emits_on_refusal(kind, reason, option) -> bool
    DraftEventResult                done or refused
    ProjectDraftEvent               the worker task's payload; `.key`, `.place()`
    draft_event(draft, code, result, outcome, reply, model) -> ProjectDraftEvent
    change_lines(draft, result, outcome) -> list of str
    draft_event_label(slug, code, kind, result, saved_text=None, heading="") -> str     what the frame says
    draft_event_frame(slug, code, kind, result, saved_text=None, heading="") -> str     `[System: <label>]`

The module holds the small types of one concept (the save's event) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

from enum import Enum
from typing import Final, FrozenSet, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from .project import is_valid_slug
from .project_draft import ProjectDraft, ProjectDraftKind, SaveOutcome, SaveRefusal
from .project_draft_receipt import render_model, render_module
from .project_owner_text import OwnerTextPayload
from .project_prompt import own_text
from .project_proposal import BindPayload, ModelPayload, ModulePayload, NewProjectPayload, RenamePayload

# The `notify` origin of the event's turn: its context carries run_origin "background:project_draft_event".
DRAFT_EVENT_ORIGIN: Final[str] = "project_draft_event"
# How long a turn's mark keeps a redelivered or re-queued event from running again: a draft lives 7 days.
DRAFT_EVENT_MARK_TTL_S: Final[int] = 7 * 24 * 3600

EVENT_KINDS: Final[FrozenSet[ProjectDraftKind]] = frozenset(
    set(ProjectDraftKind) - {ProjectDraftKind.UNBIND, ProjectDraftKind.ARCHIVE})
FINAL_REFUSALS: Final[FrozenSet[SaveRefusal]] = frozenset(
    {SaveRefusal.NO_PROJECT, SaveRefusal.STALE, SaveRefusal.REJECTED})


def emits_on_save(kind: ProjectDraftKind, option: Optional[str]) -> bool:
    """Whether a save of `kind` (with `option`, a second button's) gets its turn."""
    return kind in EVENT_KINDS and option is None


def emits_on_refusal(kind: ProjectDraftKind, reason: SaveRefusal, option: Optional[str]) -> bool:
    """Whether a refused save gets its turn: only a final refusal of a kind that gets one."""
    return emits_on_save(kind, option) and reason in FINAL_REFUSALS


class DraftEventResult(str, Enum):
    DONE = "done"
    REFUSED = "refused"


class ProjectDraftEvent(BaseModel):
    """What the worker task is given: whose draft (`user_id`, `code`), its kind and project, whether the save was done
    or refused and the outcome's own value (a `SaveOutcome` or a `SaveRefusal`), the place the proposal was made in
    (`platform:channel_id`, None: the project's workroom), the code-built change lines, the reply the owner was shown
    (in English, for the model), the model a switch now runs on (for the one-time notice), and for a done owner-text
    save the text saved and the heading of the section it replaced (the Brief's; "" for the rules)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: str
    code: str
    kind: ProjectDraftKind
    slug: str
    result: DraftEventResult
    outcome: str
    channel: Optional[str] = None
    changes: List[str] = []
    reply: str = ""
    model: Optional[str] = None
    saved_text: Optional[str] = None
    heading: str = ""

    @property
    def key(self) -> str:
        """One turn per draft and outcome: the Cloud Tasks dedup key and the mark's id."""
        return f"project_draft_event:{self.user_id}:{self.code}:{self.result.value}:{self.outcome}"

    def place(self) -> Optional[Tuple[str, str]]:
        """`(platform, channel_id)` of the place, or None (the workroom, or a place that does not parse)."""
        if not self.channel or ":" not in self.channel:
            return None
        platform, channel_id = self.channel.split(":", 1)
        return (platform, channel_id) if platform and channel_id else None


def draft_event(draft: ProjectDraft, code: str, result: DraftEventResult, outcome: str, reply: str) -> ProjectDraftEvent:
    """The event of the save of `draft` (`code`): its place, its change lines, for a done model switch the model, and
    for a done owner-text save the text saved with its section's heading."""
    payload = draft.payload
    done = result is DraftEventResult.DONE
    model = render_model(payload.execution) if isinstance(payload, ModelPayload) and done else None
    saved = payload if isinstance(payload, OwnerTextPayload) and done else None
    return ProjectDraftEvent(
        user_id=draft.user_id, code=code, kind=draft.kind, slug=draft.slug, result=result, outcome=outcome,
        channel=getattr(payload, "origin", None), changes=change_lines(draft, result, outcome), reply=reply,
        model=model, saved_text=saved.text if saved is not None else None,
        heading=saved.heading if saved is not None and draft.kind is ProjectDraftKind.BRIEF else "")


def change_lines(draft: ProjectDraft, result: DraftEventResult, outcome: str) -> List[str]:
    """What the save changed, in code-built English; one line saying nothing changed for a refusal."""
    slug, payload = draft.slug, draft.payload
    if result is DraftEventResult.REFUSED:
        return [f"Nothing changed: the save of this proposal was refused ({outcome})."]
    if isinstance(payload, NewProjectPayload):
        modules = ", ".join(render_module(m) for m in payload.modules) or "none"
        where = "this channel is its workroom" if payload.channel is not None else "it has no channel yet"
        return [f"Project {slug} was created: type {payload.project_type}; modules: {modules}; model: "
                f"{render_model(payload.execution)}; {where}."]
    if isinstance(payload, BindPayload):
        reopened = "; the project was closed and is open again" if payload.reopens else ""
        return [f"This channel is now the workroom of project {slug}{reopened}."]
    if isinstance(payload, ModulePayload):
        if draft.kind is ProjectDraftKind.ATTACH:
            return [f"Module {render_module(payload.module)} is attached to project {slug}."]
        return [f"Module {render_module(payload.module)} is removed from project {slug}; its files stay as plain "
                f"files and its sections leave the state at the next fold."]
    if isinstance(payload, ModelPayload):
        return [f"Project {slug} runs on {render_model(payload.execution)} instead of "
                f"{render_model(payload.previous)}, from this turn on."]
    if isinstance(payload, RenamePayload):
        aliases = ", ".join(payload.aliases) or "none"
        return [f"Project {slug} is now called {payload.title}; its other names: {aliases}. Its id, files and channel "
                f"are unchanged."]
    if isinstance(payload, OwnerTextPayload):
        part = "rules" if draft.kind is ProjectDraftKind.RULES else payload.heading
        when = ("in force once the fold now running is cut" if outcome == SaveOutcome.SAVED_NEXT_FOLD.value
                else "in force from this turn on")
        return [f"Project {slug}: the drafted {part} text is saved, {when}."]
    return [f"The {draft.kind.value} proposal of project {slug} was saved."]


def draft_event_label(slug: str, code: str, kind: ProjectDraftKind, result: DraftEventResult,
                      saved_text: Optional[str] = None, heading: str = "") -> str:
    """What the frame says: which press, on which proposal of which project, and whether it was done; with
    `saved_text` (a done `rules` or `brief` save; `heading` names the Brief's section) the text saved follows, quoted
    as saved, with why it is here and which text is in force (module docstring)."""
    if not is_valid_slug(slug):
        raise ValueError(f"not a project name: {slug!r}")
    label = f"project {slug} — the owner pressed Save on proposal {code} ({kind.value}): {result.value}"
    if saved_text is None:
        return label
    return label + _saved_text_note(kind, heading, saved_text)


def draft_event_frame(slug: str, code: str, kind: ProjectDraftKind, result: DraftEventResult,
                      saved_text: Optional[str] = None, heading: str = "") -> str:
    """The user part history keeps: the system wrote it, the owner never typed it; it says what his press was, and
    quotes the owner text it saved."""
    return f"[System: {draft_event_label(slug, code, kind, result, saved_text, heading)}]"


def _saved_text_note(kind: ProjectDraftKind, heading: str, text: str) -> str:
    """Why the saved text is quoted here and which text binds the rest of the session, then the text (model-facing)."""
    what = ("the project's rules (rules.md)" if kind is ProjectDraftKind.RULES
            else f"the project's {heading or 'Brief'} (its section of state.md)")
    return (f"\nHe saved this new text of {what}, quoted below as saved. It is here in the conversation because your "
            f"instructions take it only when this stretch of the project is folded: until then the project block in "
            f"them still shows {what} as this session began, and the fold puts this text in its place. So for the "
            f"rest of this session the text below is {what} in force; where it differs from the block, follow it."
            f"\n'''\n{own_text(text)}\n'''")
