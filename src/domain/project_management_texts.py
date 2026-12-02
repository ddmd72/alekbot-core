"""The code-written texts of the projects specialist (alek-ops design `project_conversational_management.md`): its tool
names, the lines it answers with when it may not run, what it is told about where the turn is, and the project views its
read tools return. English: the orchestrator and the specialist read them, never the owner directly.

Public interface:
    GET_PROJECT_TOOL, LIST_PROJECTS_TOOL, PROPOSE_NEW_PROJECT_TOOL, PROPOSE_BIND_TOOL, PROPOSE_MODULE_ATTACH_TOOL,
    PROPOSE_MODULE_DETACH_TOOL, PROPOSE_MODEL_TOOL, PROPOSE_UNBIND_TOOL, PROPOSE_CLOSE_TOOL
    ANSWER_UNAVAILABLE_TURN, ANSWER_UNAVAILABLE_PLACE, ANSWER_UNAVAILABLE_SYSTEM, ANSWER_EMPTY, ANSWER_CUT,
    ANSWER_CUT_BEFORE_ANY_TOOL, ANSWER_RESULTS_HEAD, ANSWER_NOTE_HEAD, ERROR_FAILED
    render_place(place) -> str                       the state block's line on where the turn is
    render_project(project, view) -> str             one project as get_project returns it
    render_project_list(projects) -> str             the owner's projects as list_projects returns them
    render_open_proposal(draft) -> str               the place's open proposal, in the state block
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from .project import Project
from .project_cost_table import render_ratio
from .project_draft import ProjectDraft, ProjectDraftKind
from .project_draft_receipt import render_model, render_module
from .project_proposal import (
    ArchivePayload,
    BindPayload,
    ModelPayload,
    ModulePayload,
    NewProjectPayload,
    ProjectPlace,
    ProjectPlaceKind,
    UnbindPayload,
)

GET_PROJECT_TOOL = "get_project"
LIST_PROJECTS_TOOL = "list_projects"
PROPOSE_NEW_PROJECT_TOOL = "propose_new_project"
PROPOSE_BIND_TOOL = "propose_bind"
PROPOSE_MODULE_ATTACH_TOOL = "propose_module_attach"
PROPOSE_MODULE_DETACH_TOOL = "propose_module_detach"
PROPOSE_MODEL_TOOL = "propose_model"
PROPOSE_UNBIND_TOOL = "propose_unbind"
PROPOSE_CLOSE_TOOL = "propose_close"

ANSWER_UNAVAILABLE_TURN = (
    "Tool note: project management runs only on the owner's own message in Slack, reached straight from that turn. "
    "Nothing was read or proposed.")
ANSWER_UNAVAILABLE_PLACE = (
    "Tool note: projects are managed only in the owner's project channel, in a channel bound to nothing that could "
    "become a project's workroom (a private channel of his, not his main chat, not a direct message or a group "
    "conversation), or in his main chat. This conversation is none of these. Tell the owner where to ask.")
ANSWER_UNAVAILABLE_SYSTEM = "Tool note: projects are not available in this deployment."
ANSWER_EMPTY = "Tool note: the projects specialist did nothing and said nothing."
ANSWER_CUT = "Tool note: the projects specialist was cut off before it finished; the results above are what ran."
ANSWER_CUT_BEFORE_ANY_TOOL = "Tool note: the projects specialist was cut off before it did anything."
ANSWER_RESULTS_HEAD = "Results of the projects specialist's tools, in order:"
ANSWER_NOTE_HEAD = "The projects specialist's note:"
ERROR_FAILED = "Tool error: the projects could not be read just now. Nothing was proposed."

_PLACES = {
    ProjectPlaceKind.PROJECT: (
        "This turn is in the channel of the owner's project {slug}: its workroom. Read that project when asked about "
        "it, and propose its changes here: a module attached or removed, another model, this channel unbound, or the "
        "project closed. A new project starts in a new channel or in the owner's main chat, and the list of all "
        "projects answers only in the main chat."),
    ProjectPlaceKind.UNBOUND: (
        "This turn is in a channel bound to nothing, which passed every check a project's workroom needs. Here you can "
        "propose a new project with this channel as its workroom, or propose binding one of the owner's existing "
        "projects here, which reopens it when it is closed. Other people may read this channel: the list of all "
        "projects answers only in the main chat. A change of an existing project (a module, its model, unbinding, "
        "closing it) is proposed in that project's own channel, and closing also in the main chat: say so in your "
        "note."),
    ProjectPlaceKind.PRIMARY: (
        "This turn is in the owner's main chat, where reminders and alerts arrive; it can never be a project's "
        "workroom. Here you can list and read all his projects, propose a new project created without a channel (he "
        "binds it later by telling you, in a new channel, that the channel is for it), and propose closing one of "
        "his projects by its name. Its other changes (a module, its model, unbinding) are proposed only in that "
        "project's own channel: say so in your note."),
}


def render_place(place: ProjectPlace) -> str:
    """Where the turn is, as the specialist reads it."""
    return _PLACES[place.kind].format(slug=place.slug or "")


def _channel(project: Project, show_channel: bool, here: Optional[str]) -> str:
    if project.bound_channel is None:
        return "no channel"
    if here is not None and project.bound_channel == here:
        return "this channel"
    return f"<#{project.bound_channel}>" if show_channel else "another channel"


def render_project(project: Project, *, snapshot_sections: Sequence[Tuple[str, str]], model_cost: str, show_channel: bool,
                   here: Optional[str] = None) -> str:
    """One project: type, modules, model with its cost, channel (named only where `show_channel`), folds so far, the
    turns of the current session, whether a fold is running, then the named sections of the state as the current
    session started from it."""
    modules = ", ".join(render_module(m) for m in project.modules) or "none"
    lines = [
        f"Project {project.slug}{_closed(project)}: type {project.template}; modules: {modules}; model: "
        f"{render_model(project.execution)}"
        f" ({model_cost}); channel: {_channel(project, show_channel, here)}; folds so far: "
        f"{project.session.generation}; a fold is being written now: "
        f"{'yes' if project.pending_fold_id is not None else 'no'}. Turns in the current session: "
        f"{_session_turns(project)}.",
    ]
    for heading, body in snapshot_sections:
        lines.append(f"{heading} (as this session started):\n{body if body else '-'}")
    return "\n".join(lines)


def _session_turns(project: Project) -> int:
    """The turns of the current generation: the kept ones and every one from `active_from_seq`."""
    state = project.session
    return len(state.kept_seqs) + max(state.next_seq - state.active_from_seq, 0)


def _closed(project: Project) -> str:
    """` (closed on <day> as <outcome>)` for a closed project, else nothing."""
    if project.archived is None:
        return ""
    return f" (closed on {project.archived.archived_at.date().isoformat()} as {project.archived.outcome})"


def render_project_list(projects: Sequence[Project]) -> str:
    """Every project of the owner, one line each: name, type, modules, channel; the closed ones after the others,
    with when and how each was closed (their names stay taken; binding one reopens it)."""
    if not projects:
        return "The owner has no projects yet."
    active = [p for p in projects if p.archived is None]
    closed = [p for p in projects if p.archived is not None]
    lines = ["The owner's projects:" if active else "The owner has no open projects."]
    for p in active:
        modules = ", ".join(render_module(m) for m in p.modules) or "none"
        channel = f"<#{p.bound_channel}>" if p.bound_channel else "no channel"
        lines.append(f"- {p.slug}: type {p.template}; modules: {modules}; channel: {channel}")
    if closed:
        lines.append("Closed projects (their names stay taken; binding one to a channel reopens it):")
        lines.extend(f"- {p.slug}: type {p.template}{_closed(p)}" for p in closed)
    return "\n".join(lines)


def render_open_proposal(draft: ProjectDraft) -> str:
    """The place's open proposal: what its save would write, and the reasons shown with it."""
    head = "The current proposal here, posted to the owner and not taken yet:"
    payload = draft.payload
    if isinstance(payload, NewProjectPayload):
        modules = ", ".join(render_module(m) for m in payload.modules) or "none"
        where = "with this channel as its workroom" if payload.channel is not None else "without a channel"
        return (f"{head} a new project {draft.slug}, {where}; type {payload.project_type} (why: {payload.type_reason}); "
                f"modules: {modules} (why: {payload.modules_reason}); model: {render_model(payload.execution)} (why: "
                f"{payload.model_reason}). Its Brief:\n{payload.brief}")
    if isinstance(payload, BindPayload):
        verb = "reopen the closed project" if payload.reopens else "bind this channel to project"
        return f"{head} {verb} {draft.slug}{' here' if payload.reopens else ''} (why: {draft.reason})."
    if isinstance(payload, ArchivePayload):
        return f"{head} close project {draft.slug} as {payload.outcome} (why: {draft.reason})."
    if isinstance(payload, ModulePayload) and draft.kind is ProjectDraftKind.ATTACH:
        return f"{head} add module {render_module(payload.module)} to project {draft.slug} (why: {draft.reason})."
    if isinstance(payload, ModulePayload):
        return (f"{head} remove module {render_module(payload.module)} from project {draft.slug}; its files stay as "
                f"plain files: {', '.join(payload.files) or 'none'}; the state.md sections that leave at the next "
                f"fold: {', '.join(payload.sections) or 'none'} (why: {draft.reason}).")
    if isinstance(payload, ModelPayload):
        ratio = f", {render_ratio(payload.ratio)} the main setting's price" if payload.ratio is not None else ""
        fresh = "a second button also starts fresh" if payload.fresh_offered else "no fresh start offered"
        return (f"{head} switch project {draft.slug} from {render_model(payload.previous)} to "
                f"{render_model(payload.execution)} (cost {payload.cost_class or 'unknown'}{ratio}; {fresh}) (why: "
                f"{draft.reason}; trade-off: {payload.trade_off}).")
    if isinstance(payload, UnbindPayload):
        return f"{head} unbind this channel from project {draft.slug} (why: {draft.reason})."
    return f"{head} a {draft.kind.value} of project {draft.slug} (why: {draft.reason})."
