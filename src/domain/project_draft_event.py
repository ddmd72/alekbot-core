"""The owner's save of a project draft, told to Smart as one turn after the save is done
(`docs/05_building_blocks/project_channels/ENGINEERING.md` § 7, "The turn after a save").

Before this, the owner's press of a draft's Save button changed the project and re-drew the button, and Smart heard of
it only when the owner wrote again, so a step agreed before the press waited. Now `ProjectDraftService.save`, once the
applier has written (or has refused for good), queues one `project_draft_event` worker task, and that task starts one
background Smart turn in the place the proposal was made in (`ProjectDraftEventTask`). The event carries the owner's
choice, its result and what changed; it is queued only after the write, never at the press.

Which saves get a turn (owner decisions 2026-12-03): every kind but `unbind` and `archive`, whose press ends the
conversation in that place; a save with an option (a model switch that also starts fresh) gets none, since its
session is folded and the switch lands at the cut. A refusal gets a turn only when it is final and
the receipt does not already say all there is (`TOLD_REFUSALS`); a refusal that keeps the button (unavailable now, a
fold running) gets none, as the owner presses again, and a stale refusal gets none, since its receipt is the whole
answer and the turn's model cannot know that a newer draft is being saved at the same moment. A save by `$project save CODE` goes the same way as the button.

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

A module attached or removed between folds goes the same way (`ProjectDraftEvent.module_text`): the block's procedure
(`project_skill`) takes a module's agent text only at the next fold, so the frame of a done `attach` quotes the agent
text the module adds as in force for the rest of the session, and the frame of a done `detach` quotes the text that no
longer applies, so the model can tell which part of `project_skill` to set aside. Only when the module's name enters or
leaves the project: a second module of a name already attached adds no text (the block holds one per name), and a
removal that leaves another of its name keeps it in force.

A module the owner attaches with the `$project add` command (no draft: the command and its reply never enter the
conversation) gets the same event and turn (`command_event`, queued by the command service through the same sender): a
fresh code, the project's channel as its place, and a frame that names the command instead of a press
(`ProjectDraftEvent.command`). There is no command that removes a module; a removal is always a proposal's save.

Public interface:
    DRAFT_EVENT_ORIGIN, DRAFT_EVENT_MARK_TTL_S, COMMAND_OUTCOME
    EVENT_KINDS, TOLD_REFUSALS
    emits_on_save(kind, option) -> bool, emits_on_refusal(kind, reason, option) -> bool
    DraftEventResult                done or refused
    COMMAND_MARK, RESULT_SEP, REFUSED_END   pieces of a label a reader of it needs
    ProjectDraftEvent               the worker task's payload; `.key`, `.place()`
    draft_event(draft, code, result, outcome, reply, packages=None) -> ProjectDraftEvent
    command_event(user_id, code, slug, channel, module, before, command, reply, packages) -> ProjectDraftEvent
    mode_command_event(user_id, code, slug, channel, mode, previous, command, reply) -> ProjectDraftEvent
    module_procedure(draft, packages), procedure_change(kind, module, before, packages) -> agent text or None
    change_lines(draft, result, outcome) -> list of str
    draft_event_label(slug, code, kind, result, saved_text=None, heading="", *, module="", module_text=None,
                      command="", mode="", previous_mode="") -> str
    draft_event_frame(... the same ...) -> str     `[System: <label>]`
    ProjectDraftEvent.label() / .frame()           the two of an event's own fields

The module holds the small types of one concept (the save's event) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

from enum import Enum
from typing import Final, FrozenSet, List, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict

from .moment_vocabulary import MODES
from .project import AttachedModule, is_valid_slug
from .project_draft import ProjectDraft, ProjectDraftKind, SaveRefusal
from .project_draft_receipt import render_model, render_module
from .project_owner_text import OwnerTextPayload
from .project_packages import ProjectPackages
from .project_prompt import own_text
from .project_template import TemplateError
from .project_proposal import (
    BindPayload,
    ModePayload,
    ModelPayload,
    ModulePayload,
    NewProjectPayload,
    RenamePayload,
    StructurePayload,
)
from .subproject import subproject_state_path

# The `notify` origin of the event's turn: its context carries run_origin "background:project_draft_event".
DRAFT_EVENT_ORIGIN: Final[str] = "project_draft_event"
# The outcome of a done `$project add` or `$project mode` command's event (`command_event`, `mode_command_event`): no
# draft, so no `SaveOutcome`.
COMMAND_OUTCOME: Final[str] = "added"
# How long a turn's mark keeps a redelivered or re-queued event from running again: a draft lives 7 days.
DRAFT_EVENT_MARK_TTL_S: Final[int] = 7 * 24 * 3600

EVENT_KINDS: Final[FrozenSet[ProjectDraftKind]] = frozenset(
    set(ProjectDraftKind) - {ProjectDraftKind.UNBIND, ProjectDraftKind.ARCHIVE})
# Final refusals that get a turn. STALE is final too but left out: its receipt says what to do, and a turn could
# contradict the newer save that made it stale.
TOLD_REFUSALS: Final[FrozenSet[SaveRefusal]] = frozenset({SaveRefusal.NO_PROJECT, SaveRefusal.REJECTED})


def emits_on_save(kind: ProjectDraftKind, option: Optional[str]) -> bool:
    """Whether a save of `kind` (with `option`, a second button's) gets its turn."""
    return kind in EVENT_KINDS and option is None


def emits_on_refusal(kind: ProjectDraftKind, reason: SaveRefusal, option: Optional[str]) -> bool:
    """Whether a refused save gets its turn: only a told refusal of a kind that gets one."""
    return emits_on_save(kind, option) and reason in TOLD_REFUSALS


class DraftEventResult(str, Enum):
    DONE = "done"
    REFUSED = "refused"


# What `draft_event_label` writes: the act of a `$project` command (as against a press) and the separator before the
# result, so a refused event's label ends with `REFUSED_END`. The ranking's reader of a label (`run_start_pieces`) uses
# the same constants.
COMMAND_MARK = "the owner ran the command "
RESULT_SEP = ": "
REFUSED_END = f"{RESULT_SEP}{DraftEventResult.REFUSED.value}"


class ProjectDraftEvent(BaseModel):
    """What the worker task is given: whose draft (`user_id`, `code`), its kind and project, whether the save was done
    or refused and the outcome's own value (a `SaveOutcome` or a `SaveRefusal`), the place the proposal was made in
    (`platform:channel_id`, None: the project's workroom), the code-built change lines, the reply the owner was shown
    (in English, for the model), the model a switch now runs on (for the one-time notice), for a done owner-text save
    the text saved and the heading of the section it replaced (the Brief's; "" for the rules), and for a done attach or
    detach whose module name enters or leaves the project the module (rendered) and its agent text; for the event of a
    `$project add` or `$project mode` command the command as it reads, else ""; for a done `mode` event the mode now in
    force and the one before ("": none); `programme` for a done creation or bind of a project led by a programme, whose
    next step waits for the owner's own message."""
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
    module: str = ""
    module_text: Optional[str] = None
    command: str = ""
    mode: str = ""
    previous_mode: str = ""
    structure_note: str = ""
    programme: bool = False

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

    def label(self) -> str:
        """`draft_event_label` of this event."""
        return draft_event_label(self.slug, self.code, self.kind, self.result, self.saved_text, self.heading,
                                 module=self.module, module_text=self.module_text, command=self.command,
                                 mode=self.mode, previous_mode=self.previous_mode, structure_note=self.structure_note)

    def frame(self) -> str:
        """`draft_event_frame` of this event."""
        return f"[System: {self.label()}]"


def draft_event(draft: ProjectDraft, code: str, result: DraftEventResult, outcome: str, reply: str,
                packages: Optional[ProjectPackages] = None) -> ProjectDraftEvent:
    """The event of the save of `draft` (`code`): its place, its change lines, for a done model switch the model, for
    a done owner-text save the text saved with its section's heading, and for a done attach or detach the module's agent
    text from `packages` (`module_procedure`)."""
    payload = draft.payload
    done = result is DraftEventResult.DONE
    model = render_model(payload.execution) if isinstance(payload, ModelPayload) and done else None
    saved = payload if isinstance(payload, OwnerTextPayload) and done else None
    module_text = module_procedure(draft, packages) if done and packages is not None else None
    return ProjectDraftEvent(
        user_id=draft.user_id, code=code, kind=draft.kind, slug=draft.slug, result=result, outcome=outcome,
        channel=getattr(payload, "origin", None), changes=change_lines(draft, result, outcome), reply=reply,
        model=model, saved_text=saved.text if saved is not None else None,
        heading=saved.heading if saved is not None and draft.kind is ProjectDraftKind.BRIEF else "",
        module=render_module(payload.module) if module_text is not None and isinstance(payload, ModulePayload) else "",
        module_text=module_text,
        mode=payload.mode if isinstance(payload, ModePayload) and done and not payload.subproject else "",
        previous_mode=((payload.previous or "") if isinstance(payload, ModePayload) and done
                       and not payload.subproject else ""),
        structure_note=_note_of(draft, done), programme=done and _led_by_programme(draft, packages))


def _led_by_programme(draft: ProjectDraft, packages: Optional[ProjectPackages]) -> bool:
    payload = draft.payload
    if isinstance(payload, BindPayload):
        return payload.programme
    return (isinstance(payload, NewProjectPayload) and packages is not None
            and packages.is_coaching(payload.project_type))


def command_event(user_id: str, code: str, slug: str, channel: str, module: AttachedModule,
                  before: Sequence[AttachedModule], command: str, reply: str,
                  packages: ProjectPackages) -> ProjectDraftEvent:
    """The event of a done `$project add` (`command`, as the owner's command reads in canonical form) of `module` to
    `slug` in `channel` (`platform:channel_id`), the project's modules having been `before`: the same turn as a saved
    attach proposal, under a fresh `code`, with the module's agent text when its name enters the project."""
    module_text = procedure_change(ProjectDraftKind.ATTACH, module, before, packages)
    return ProjectDraftEvent(
        user_id=user_id, code=code, kind=ProjectDraftKind.ATTACH, slug=slug, result=DraftEventResult.DONE,
        outcome=COMMAND_OUTCOME, channel=channel,
        changes=[f"Module {render_module(module)} is attached to project {slug}."], reply=reply,
        module=render_module(module) if module_text is not None else "", module_text=module_text, command=command)


def mode_command_event(user_id: str, code: str, slug: str, channel: str, mode: str, previous: Optional[str],
                       command: str, reply: str, subproject: str = "") -> ProjectDraftEvent:
    """The event of a done `$project mode` (`command`) that set `slug` in `channel` (`platform:channel_id`) to `mode`
    from `previous` (None: none yet): the same turn as a saved mode proposal, under a fresh `code`. With `subproject`
    (an id) the part's mode was set: the change line and the note name the part, and the project's own mode is not
    restated."""
    if subproject:
        return ProjectDraftEvent(
            user_id=user_id, code=code, kind=ProjectDraftKind.MODE, slug=slug, result=DraftEventResult.DONE,
            outcome=COMMAND_OUTCOME, channel=channel, changes=_child_mode_lines(slug, subproject, mode, previous),
            reply=reply, command=command, structure_note=_child_mode_note(subproject, mode, previous))
    return ProjectDraftEvent(
        user_id=user_id, code=code, kind=ProjectDraftKind.MODE, slug=slug, result=DraftEventResult.DONE,
        outcome=COMMAND_OUTCOME, channel=channel, changes=_mode_lines(slug, mode, previous), reply=reply,
        command=command, mode=mode, previous_mode=previous or "")


def module_procedure(draft: ProjectDraft, packages: ProjectPackages) -> Optional[str]:
    """`procedure_change` of a module proposal's save; None for any other kind."""
    payload = draft.payload
    if not isinstance(payload, ModulePayload):
        return None
    return procedure_change(draft.kind, payload.module, payload.expected, packages)


def procedure_change(kind: ProjectDraftKind, module: AttachedModule, before: Sequence[AttachedModule],
                     packages: ProjectPackages) -> Optional[str]:
    """The agent text an `attach` of `module` adds to the block's procedure, or a `detach` takes from it, the
    project's modules having been `before`: only when the module's name enters or leaves the project (the procedure
    holds one text per name), and only a text that says something. None otherwise, for any other kind, and for a
    module no package holds."""
    if kind not in (ProjectDraftKind.ATTACH, ProjectDraftKind.DETACH):
        return None
    others = list(before)
    if kind is ProjectDraftKind.DETACH and module in others:
        others.remove(module)
    if any(m.name == module.name for m in others):
        return None
    try:
        text = packages.module_package(module.name).agent_text
    except TemplateError:
        return None
    return text if text.strip() else None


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
                f"{render_model(payload.previous)}, from now on."]
    if isinstance(payload, RenamePayload):
        aliases = ", ".join(payload.aliases) or "none"
        return [f"Project {slug} is now called {payload.title}; its other names: {aliases}. Its id, files and channel "
                f"are unchanged."]
    if isinstance(payload, ModePayload) and payload.subproject:
        return _child_mode_lines(slug, payload.subproject, payload.mode, payload.previous)
    if isinstance(payload, ModePayload):
        return _mode_lines(slug, payload.mode, payload.previous)
    if isinstance(payload, RenamePayload) and payload.subproject:
        aliases = ", ".join(payload.aliases) or "none"
        return [f"Subproject {payload.subproject} of project {slug} is now called {payload.title}; its other names: "
                f"{aliases}; its purpose: {payload.description}. Its id and its state file are unchanged."]
    if isinstance(payload, StructurePayload):
        return [f"The structure of project {slug} changed: {len(payload.opens)} subproject(s) opened, "
                f"{len(payload.closes)} closed, {len(payload.moves)} item(s) to move at the project's next fold, "
                f"{len(payload.stays)} left in place."]
    if isinstance(payload, OwnerTextPayload):
        part = "rules" if draft.kind is ProjectDraftKind.RULES else payload.heading
        return [f"Project {slug}: the drafted {part} text is saved, in force from now on."]
    return [f"The {draft.kind.value} proposal of project {slug} was saved."]


def _note_of(draft: ProjectDraft, done: bool) -> str:
    """The structure note of a done save that changed a subproject: a structure change, a part's mode or its names."""
    payload = draft.payload
    if not done:
        return ""
    if isinstance(payload, StructurePayload):
        return structure_note(draft.slug, payload)
    if isinstance(payload, ModePayload) and payload.subproject:
        return _child_mode_note(payload.subproject, payload.mode, payload.previous)
    if isinstance(payload, RenamePayload) and payload.subproject:
        return (f"The owner's press renamed subproject {payload.subproject} to {payload.title} (it was "
                f"{payload.previous_title}); its purpose is now: {payload.description}. It is stated here because the "
                f"project block in your instructions shows the subprojects index as this stretch of the conversation "
                f"began, and shows the new names only once this stretch is folded into the project's files. So for the "
                f"rest of this stretch these are the part's names in force.")
    return ""


def _child_mode_lines(slug: str, sid: str, mode: str, previous: Optional[str]) -> List[str]:
    was = f"instead of {previous}" if previous else "where it had no mode before"
    return [f"Subproject {sid} of project {slug} now runs in mode {mode} ({MODES[mode].meaning}) {was}, from now on. "
            f"The project's own mode, the files and the conversation are unchanged."]


def _child_mode_note(sid: str, mode: str, previous: Optional[str]) -> str:
    """Why a part's new mode is stated here and which mode binds the rest of this stretch (model-facing)."""
    before = f"; before it was {previous}" if previous else "; it had no mode before"
    return (f"The mode of subproject {sid} is now {mode} ({MODES[mode].meaning}){before}. It is stated here because "
            f"the project block in your instructions shows the subprojects index as this stretch of the conversation "
            f"began and shows the new mode only once this stretch is folded into the project's files. So for the rest "
            f"of this stretch {mode} is the mode of {sid} in force, until a later note like this one names another, "
            f"and the playbook entries you are pointed to for {sid} are written for it.")


def _mode_lines(slug: str, mode: str, previous: Optional[str]) -> List[str]:
    """The change line of a done mode change; one text per value of `previous` (None: the project had no mode)."""
    was = f"instead of {previous}" if previous else "where it had no mode before"
    return [f"Project {slug} now runs in mode {mode} ({MODES[mode].meaning}) {was}, from now on. Its files, its "
            f"conversation and its other settings are unchanged."]


def draft_event_label(slug: str, code: str, kind: ProjectDraftKind, result: DraftEventResult,
                      saved_text: Optional[str] = None, heading: str = "", *, module: str = "",
                      module_text: Optional[str] = None, command: str = "", mode: str = "",
                      previous_mode: str = "", structure_note: str = "") -> str:
    """What the frame says: which press, on which proposal of which project, and whether it was done; with
    `saved_text` (a done `rules` or `brief` save; `heading` names the Brief's section) the text saved follows, and with
    `module_text` (a done `attach` or `detach` of `module`) the module's procedure, each quoted with why it is here and
    what is in force (module docstring). With `command` the act was the owner's `$project` command, not a press."""
    if not is_valid_slug(slug):
        raise ValueError(f"not a project name: {slug!r}")
    label = (f"project {slug} — {COMMAND_MARK}{command}{RESULT_SEP}{result.value}" if command
             else f"project {slug} — the owner pressed Save on proposal {code} ({kind.value}){RESULT_SEP}{result.value}")
    if kind is ProjectDraftKind.MODE and result is DraftEventResult.DONE and mode:
        return label + _mode_note(mode, previous_mode)
    if structure_note and result is DraftEventResult.DONE:
        return label + "\n" + structure_note
    if saved_text is not None:
        return label + _saved_text_note(kind, heading, saved_text)
    if module_text is not None:
        return label + _module_note(kind, module, module_text)
    return label


def draft_event_frame(slug: str, code: str, kind: ProjectDraftKind, result: DraftEventResult,
                      saved_text: Optional[str] = None, heading: str = "", *, module: str = "",
                      module_text: Optional[str] = None, command: str = "", mode: str = "",
                      previous_mode: str = "", structure_note: str = "") -> str:
    """The user part history keeps: the system wrote it, the owner never typed it; it says what his press was, and
    quotes the owner text it saved or the module procedure it added or removed."""
    label = draft_event_label(slug, code, kind, result, saved_text, heading, module=module, module_text=module_text,
                              command=command, mode=mode, previous_mode=previous_mode,
                              structure_note=structure_note)
    return f"[System: {label}]"


def _saved_text_note(kind: ProjectDraftKind, heading: str, text: str) -> str:
    """Why the saved text is quoted here and which text binds the rest of this stretch of the conversation, then the
    text (model-facing)."""
    what = ("the project's rules (rules.md)" if kind is ProjectDraftKind.RULES
            else f"the project's {heading or 'Brief'} (its section of state.md)")
    return (f"\nHe saved this new text of {what}, quoted below as saved. It is here in the conversation because your "
            f"instructions take it only when this stretch of the conversation is folded into the project's files: "
            f"until then the project block in them still shows {what} as this stretch of the conversation began, and "
            f"the fold puts this text in its place. So for the rest of this stretch of the conversation the text below "
            f"is {what} in force, until a later note like this one quotes a newer text of it; where it differs from "
            f"the block, follow it."
            f"\n'''\n{own_text(text)}\n'''")


def structure_note(slug: str, payload: StructurePayload) -> str:
    """The note of a done structure change (model-facing): why the tree is stated here and which tree binds the rest of
    this stretch of the conversation, then each child opened (id, title, type, mode, purpose, file), each closed
    (outcome and summary as saved), each item that moves at the next fold (where from, where to; the id it takes there
    is the fold's) and each that stayed with code's reason."""
    lines = [
        "The owner's press changed this project's subprojects, the parts it holds besides its own work. What changed "
        "is listed below as saved. It is stated here because the project block in your instructions shows the "
        "subprojects index as this stretch of the conversation began and shows the new one only once this stretch is "
        "folded into the project's files. So for the rest of this stretch the parts in force are that index with the "
        "changes below applied, until a later note like this one changes them."]
    if payload.moves:
        lines.append(
            "The subprojects opened and closed below are on the project's record from the press. The items listed to "
            "move are not moved yet: code moves them when this stretch is folded into the project's files, and only "
            "then are they in their new places, an item whose section prefix differs taking a new id there. Until "
            "then each stays in the file that holds it now, under its id, and is read there.")
    for spec in payload.opens:
        kind = f"{spec.template}, {spec.mode}" if spec.mode else spec.template
        replacing = f", replacing {spec.replaces}" if spec.replaces else ""
        lines.append(f"Opened {spec.id} · {spec.title} ({kind}{replacing}): {spec.description} Its state file, "
                     f"{subproject_state_path(slug, spec.id)}, is written at the project's next fold from its Brief "
                     f"and the items moved into it; until then it does not exist yet.")
    for close in payload.closes:
        lines.append(f"Closed {close.id} as {close.outcome}. Done: {close.summary.done} Came of it: "
                     f"{close.summary.result} Ended: {close.summary.ending}")
    for move in payload.moves:
        lines.append(f"To move at the next fold: {move.item} from {move.source or 'the project'} to "
                     f"{move.target or 'the project'}.")
    for stay in payload.stays:
        lines.append(f"{stay.item} stays in {stay.source or 'the project'}: {stay.reason}.")
    return "\n".join(lines)


def _mode_note(mode: str, previous: str) -> str:
    """Why the new mode is stated here and which mode binds the rest of this stretch of the conversation
    (model-facing); one text per value of `previous` ("": the project had no mode, so the block shows none)."""
    if previous:
        head = (f"\nThe project's mode is now {mode} ({MODES[mode].meaning}); before it was {previous}. It is stated "
                f"here because the project block in your instructions shows the mode as this stretch of the "
                f"conversation began and shows the new one only once this stretch is folded into the project's files.")
    else:
        head = (f"\nThe project's mode is now {mode} ({MODES[mode].meaning}); it had no mode before. It is stated here "
                f"because the project block in your instructions shows no mode, as the project had none when this "
                f"stretch of the conversation began, and shows the new one only once this stretch is folded into the "
                f"project's files.")
    return (head + f" So for the rest of this stretch {mode} is the mode in force, until a later note like this one "
                   f"names another, and the playbook entries you are pointed to from this turn on are written for it.")


def _module_note(kind: ProjectDraftKind, module: str, text: str) -> str:
    """Why a module's procedure is quoted here and what the rest of the session follows, then the text
    (model-facing)."""
    if kind is ProjectDraftKind.ATTACH:
        note = (f"\nThe procedure module {module} adds to this project is quoted below, as the project block will carry "
                f"it inside project_skill from the next fold. It is here in the conversation because your instructions "
                f"take it only when this stretch of the conversation is folded into the project's files: until then "
                f"project_skill in them does not hold it. So for the rest of this stretch of the conversation this "
                f"procedure is part of the project's procedure in force; follow it together with project_skill.")
    else:
        note = (f"\nThe procedure module {module} added to this project no longer applies. It is quoted below so you "
                f"can tell which part it is: your instructions still carry it inside project_skill until this stretch "
                f"of the conversation is folded into the project's files, when the block drops it. So for the rest of "
                f"this stretch of the conversation do not follow that part of project_skill.")
    return note + f"\n'''\n{own_text(text)}\n'''"
