"""The code-written texts of the projects specialist (alek-ops design `project_conversational_management.md`): its tool
names, the lines it answers with when it may not run, what it is told about where the turn is, and the project views its
read tools return; and the board of open projects Smart reads in the owner's main chat and on a call
(`render_open_projects`). English: the orchestrator and the specialist read them, never the owner directly.

Public interface:
    GET_PROJECT_TOOL, LIST_PROJECTS_TOOL, PROPOSE_NEW_PROJECT_TOOL, PROPOSE_BIND_TOOL, PROPOSE_MODULE_ATTACH_TOOL,
    PROPOSE_MODULE_DETACH_TOOL, PROPOSE_MODEL_TOOL, PROPOSE_UNBIND_TOOL, PROPOSE_CLOSE_TOOL, PROPOSE_RENAME_TOOL,
    PROPOSE_MODE_TOOL, PROPOSE_SUBPROJECT_TOOL, PROPOSE_RESTRUCTURE_TOOL, PROPOSE_CLOSE_SUBPROJECT_TOOL,
    SEND_TO_PROJECT_INBOX_TOOL, WITHDRAW_INBOX_ITEM_TOOL
    ANSWER_UNAVAILABLE_TURN, ANSWER_UNAVAILABLE_PLACE, ANSWER_UNAVAILABLE_SYSTEM, ANSWER_EMPTY, ANSWER_CUT,
    ANSWER_CUT_BEFORE_ANY_TOOL, ANSWER_RESULTS_HEAD, ANSWER_NOTE_HEAD, ERROR_FAILED
    render_place(place, proposals) -> str            the state block's line on where the turn is
    render_project(project, view) -> str             one project as get_project returns it
    render_project_spend(spend) -> str               what the project cost, for that view
    render_project_files(project, ...) -> str        where its registries and notes live, for that view
    render_board_line(project) -> str                a project's names and description: the board's one line format
    render_project_list(projects) -> str             the owner's projects as list_projects returns them
    render_open_projects(projects) -> str?           the main chat's `open_projects` prompt block (PROJECT_INBOX_RFC §4.9)
    render_description(project) -> str               its description, or NO_DESCRIPTION
    render_open_proposal(draft) -> str               the place's open proposal, in the state block
    render_project_names(projects) -> str            the open projects' names only (a background run's list)
    render_inbox_sent(...) / render_inbox_not_resent(...) / render_inbox_withdrawn(...) / render_inbox_refused(line)
                                                     the inbox tools' results
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from .moment_vocabulary import MODES
from .project import Project
from .project_inbox import InboxDropReason, InboxItem, InboxSourceKind, InboxState, InboxWhose
from .project_cost_table import render_ratio
from .project_draft import ProjectDraft, ProjectDraftKind
from .project_draft_receipt import render_model, render_module
from .project_files import project_folder
from .project_mode import modes_of
from .project_names import model_name
from .project_spend import ProjectSpend, ProjectSpendKind, format_usd
from .subproject import StructureEvent, Subproject
from .project_proposal import (
    ArchivePayload,
    BindPayload,
    ModelPayload,
    ModulePayload,
    NewProjectPayload,
    ProjectPlace,
    ProjectPlaceKind,
    RenamePayload,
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
PROPOSE_RENAME_TOOL = "propose_rename"
PROPOSE_MODE_TOOL = "propose_mode"
PROPOSE_SUBPROJECT_TOOL = "propose_subproject"
PROPOSE_RESTRUCTURE_TOOL = "propose_restructure"
PROPOSE_CLOSE_SUBPROJECT_TOOL = "propose_close_subproject"
SEND_TO_PROJECT_INBOX_TOOL = "send_to_project_inbox"     # PROJECT_INBOX_RFC §4.4
WITHDRAW_INBOX_ITEM_TOOL = "withdraw_inbox_item"

ANSWER_UNAVAILABLE_TURN = (
    "Tool note: the projects specialist runs only on the owner's own message in Slack or in his main chat, on his "
    "request relayed from a voice call, or in a run code started (a reminder, a background review), each reached "
    "straight from that run. Nothing was read, proposed or sent.")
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
ERROR_FAILED = "Tool error: the projects could not be read just now. Nothing was proposed or sent."

_PLACES = {
    ProjectPlaceKind.PROJECT: (
        "This turn is in the channel of the owner's project {slug}: its workroom. Read that project when asked about "
        "it, and propose its changes here: a module attached or removed, another model, this channel unbound, a new "
        "title, aliases or description, or the project closed. A new project starts in a new channel or in the owner's main chat, and the list of all "
        "projects answers only in the main chat. What the owner explicitly hands over to another of his projects, or "
        "says for that project to have, goes to its inbox, the project named exactly; so does what the orchestrator hands "
        "over on its own judgement because that project's work needs it, which code marks as its judgement and the "
        "project puts to the owner before acting on it; a question about another "
        "project is no item, and is read in that project's channel or in the main chat. What concerns this project is "
        "said and written here."),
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
        "his projects or giving one a new title, aliases or description, naming it as the owner does. Its other changes (a module, "
        "its model, unbinding) are proposed only in that project's own channel: say so in your note. What the owner "
        "explicitly hands over to one of his projects, or says for that project to have, goes to that project's "
        "inbox, so does what the orchestrator hands over on its own judgement because that project's work needs it, "
        "which code marks as its judgement and the project puts to the owner before acting on it; and an item still "
        "waiting there can be withdrawn when he asks; a question about a project is no item: "
        "it is answered by reading the project."),
    ProjectPlaceKind.VOICE: (
        "This run is the owner's request relayed from a voice call with him; nobody else hears or reads it. Here you "
        "can hand information to the inbox of one of his projects, withdraw an item still waiting there when he asks, "
        "and list his projects to find the one he means. Code marks an item from a call as resting on his own words "
        "and quotes his last lines on the call for it: the request that started this errand, and his answer to "
        "Lelik's offer to pass it on, if there was one; whatever your text adds beyond them the project puts to him "
        "first. Nothing is proposed or read in detail here: a project's setup and its changes are made in his chats, "
        "so say so in your note when that is what he asked for."),
    ProjectPlaceKind.BACKGROUND: (
        "This run was started by code, not by the owner (a reminder's run, a background review), and may have read "
        "outside content. Here you can only hand information to the inbox of one of his projects, named by one name "
        "from its line in list_projects, and list the projects' names. Every item from here is put to the owner as "
        "the sender's judgement and acted on only after his yes in the project's channel. The project whose run this "
        "is (its own reminder, a review delivered to its channel) takes nothing from it: what concerns that project "
        "is said in this run's answer. Nothing is proposed or read in detail here."),
}

# The owner's main chat on a platform where a proposal cannot be posted (its button lives in Slack, A3).
_PRIMARY_NO_PROPOSALS = (
    "This turn is in the owner's main chat, on a platform where a proposal cannot be posted (its button lives in "
    "Slack). Here you can list and read all his projects, hand to a project's inbox what he explicitly hands over "
    "to it or says for it to have, or what the orchestrator judges that project's work needs (marked as its "
    "judgement), and withdraw an item still waiting there when he asks; a question about a project "
    "is no item: it is answered by reading the project. A new project, a close, a rename or any other change of a "
    "project is proposed only in Slack: say so in your note.")


def render_place(place: ProjectPlace, proposals: bool = True) -> str:
    """Where the turn is, as the specialist reads it; `proposals` False in a main chat where none can be posted."""
    if place.kind is ProjectPlaceKind.PRIMARY and not proposals:
        return _PRIMARY_NO_PROPOSALS
    return _PLACES[place.kind].format(slug=place.slug or "")


def _channel(project: Project, show_channel: bool, here: Optional[str]) -> str:
    if project.bound_channel is None:
        return "no channel"
    if here is not None and project.bound_channel == here:
        return "this channel"
    return f"<#{project.bound_channel}>" if show_channel else "another channel"


def render_project_files(project: Project, own: Sequence[str], per_module: Sequence[Sequence[str]],
                         notes_folder: Optional[str]) -> str:
    """Where the project's records live: its folder, each registry with its full path and the module that keeps it (the
    type's own registries first; `per_module` follows `project.modules`), and its notes folder. The reader answers about
    the project's contents from these files: the state's sections are a summary as of the session's start, and a search
    for the project's name misses a registry that never names it."""
    folder = project_folder(project.slug)
    entries = [f"{folder}{path} (the type's)" for path in own]
    entries += [f"{folder}{path} ({render_module(module)})"
                for module, paths in zip(project.modules, per_module) for path in paths]
    notes = f" Notes: {folder}{notes_folder}/." if notes_folder else ""
    return (f"Files: under {folder} (view that folder for every file). Registries: {'; '.join(entries) or 'none'}."
            f"{notes} A count, a list or a record of the project's work is exact only from its registry file as it "
            f"is now: open it by that path; when it cannot be read, say so instead of giving a precise figure.")


def _mode(project: Project, programme_mode: bool) -> str:
    """The mode part of the project line, one text per case: the mode in force; none yet for a type that has modes (a
    record made before modes: the token says what to do about it), or not set yet by the programme that keeps it;
    nothing for a type without modes."""
    if project.mode:
        return f"; mode: {project.mode}"
    if programme_mode:
        return "; mode: not set yet (its programme sets it, nobody proposes one)"
    if modes_of(project.template):
        return "; mode: none yet (made before projects had modes)"
    return ""


def render_project(project: Project, *, state_sections: Sequence[Tuple[str, str]], model_cost: str, show_channel: bool,
                   here: Optional[str] = None, files: str = "", spend: str = "", programme_mode: bool = False) -> str:
    """One project: its names (`model_name`), type, modules, model with its cost, channel (named only where
    `show_channel`), folds so far, the
    turns of the current session, whether a fold is running, then its description (`render_description`), then
    `spend` (`render_project_spend`) and `files` (`render_project_files`) when given, then the named sections of the
    live state file as it stands now. `programme_mode`: the type's programme keeps the mode."""
    modules = ", ".join(render_module(m) for m in project.modules) or "none"
    lines = [
        f"Project {model_name(project)}{_closed(project)}: type {project.template}{_mode(project, programme_mode)}; modules: "
        f"{modules}; model: "
        f"{render_model(project.execution)}"
        f" ({model_cost}); channel: {_channel(project, show_channel, here)}; folds so far: "
        f"{project.session.generation}; a fold is being written now: "
        f"{'yes' if project.pending_fold_id is not None else 'no'}. Turns in the current session: "
        f"{_session_turns(project)}.",
        f"Description: {render_description(project)}.",
    ]
    if project.modes:
        how = {True: "the owner's press of a proposal",
               False: "at its creation, or its programme" if programme_mode else "the owner's command"}    # no draft code: he may be quoted
        lines.append("Mode history: " + "; ".join(
            f"{e.mode} since {e.since.date().isoformat()} ({how[e.proposal is not None]})" for e in project.modes)
            + " (oldest first; the last is in force).")
    if project.open_subprojects:
        lines.append(render_subprojects_index(project))
    if spend:
        lines.append(spend)
    if files:
        lines.append(files)
    for heading, body in state_sections:
        lines.append(f"{heading} (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n"
                     f"{body if body else '-'}")
    return "\n".join(lines)


def _kind(child: Subproject) -> str:
    """`type, mode` of a subproject (the type alone for one without modes)."""
    return f"{child.template}, {child.mode}" if child.mode else child.template


def render_subprojects_index(project: Project) -> str:
    """The project's open subprojects, one line each (`S1 Garden shed — goal, goal-dispatcher — <purpose>`), and one
    sentence on where a part's own state is read. No part's state and no closed part is here: the project's state
    holds the project's own work, and each part keeps its own."""
    parts = "\n".join(f"{c.id} {c.title} — {_kind(c)} — {c.description}" for c in project.open_subprojects)
    return (f"Subprojects (open):\n{parts}\n"
            "A part's own state is not shown here: get_project with the part's `subproject` shows its record and its "
            "state as it stands now, and with `closed_subprojects` true it lists the closed parts too.")


def render_subproject(project: Project, child: Subproject, state_sections: Sequence[Tuple[str, str]],
                      path: str, *, opened: Optional[StructureEvent] = None,
                      moves_in: Sequence[StructureEvent] = (), moves_out: Sequence[StructureEvent] = ()) -> str:
    """One subproject as the specialist reads it: its record line (id, names, type, mode, purpose, when it opened),
    its mode history, then for an open part its live state file's sections as the project's own are headed, or for a
    closed part its outcome, close date and the three parts of its summary, and where its last state is.

    The owner's press writes the record only and the next fold writes the files (`subproject_moves`), so a part opened
    since the last fold has no file yet: with its OPENED event (`opened`) the view says so and shows the Brief it
    opened with instead of sections. Each item a press sends into the part (`moves_in`, MOVED events no fold applied
    yet) is listed as moving at the next fold: until then it stays where it is, under its id. So is each item a press
    sends out of it (`moves_out`), which stays in its file until then."""
    names = child.title + (f"; also called {', '.join(child.aliases)}" if child.aliases else "")
    lines = [f"Subproject {child.id} of project {model_name(project)}: {names}; type {child.template}"
             f"{'; mode: ' + child.mode if child.mode else ''}; opened {child.created_at.date().isoformat()}"
             f"{'; replaces ' + child.replaces if child.replaces else ''}.",
             f"Purpose: {child.description}."]
    if child.modes:
        how = {True: "the owner's press of a proposal", False: "the owner's command"}
        lines.append("Mode history: " + "; ".join(
            f"{e.mode} since {e.since.date().isoformat()} ({how[e.proposal is not None]})" for e in child.modes)
            + " (oldest first; the last is in force).")
    closed = child.closed
    if closed is not None:
        lines.append(f"Closed on {closed.closed_at.date().isoformat()} as {closed.outcome}. Done: {closed.summary.done} "
                     f"Came of it: {closed.summary.result} Ended: {closed.summary.ending} Its last state is in "
                     f"{path}.")
    if opened is not None and child.closed is None:
        lines.append(f"{child.id} was opened since the last fold, so its state file {path} is not written yet: the "
                     "project's next fold writes it, from the Brief below and the items moved into it, and fills its "
                     "other sections. Until then this is the part as it was opened.")
        lines.append(f"Brief (as it was opened):\n{opened.brief or '-'}")
    else:
        for heading, body in state_sections:
            lines.append(f"{heading} ({child.id}'s state file as it stands now, as of the last fold):\n"
                         f"{body if body else '-'}")
    if moves_in and child.closed is None:
        lines.append(f"Items to move into {child.id}, each of which moves at the next fold: until then it stays where "
                     "it is, under its id; an item of another kind of section takes a new id there.")
        lines.extend(f"- {event.value or event.item} (now in {event.source or 'the project'}) — moves at the next "
                     "fold" for event in moves_in)
    if moves_out and child.closed is None:
        lines.append(f"Items to move out of {child.id} at the next fold; until then they stay in its file, under their "
                     "ids:")
        lines.extend(f"- {event.value or event.item} (to {event.subproject or 'the project'}) — moves at the next fold"
                     for event in moves_out)
    return "\n".join(lines)


SPEND_UNREADABLE = "Spend: it could not be read now; say so if the owner asks what the project cost."


def render_project_spend(spend: ProjectSpend) -> str:
    """What the project cost, for the reader who answers the owner's question about it. The amounts are what the
    project's own model calls cost in US dollars, counted from the first day anything was recorded (the day counting
    began: work before it was never counted, so the figure is not the project's whole lifetime when the project is
    older); the week is a rolling one in UTC. The kinds say where the money went."""
    if spend.since is None:
        return ("Spend: nothing has been counted for this project yet. Counting covers the project's own model calls "
                "from the day it was turned on; work before that was never counted.")
    total, week = spend.all_time.by_kind, spend.last_week.by_kind

    def both(kind: ProjectSpendKind) -> str:
        return f"{format_usd(total[kind])} in all, {format_usd(week[kind])} in the last 7 days"

    checks = (f"; plan checks, where a second reader looks over a coaching plan before it counts, "
              f"{both(ProjectSpendKind.PLAN_CHECK)}") if total[ProjectSpendKind.PLAN_CHECK] else ""
    reads = (f"; readings, where a second reader goes over a finished coaching sitting's talk, "
             f"{both(ProjectSpendKind.TALK_READ)}") if total[ProjectSpendKind.TALK_READ] else ""
    return (f"Spend, in US dollars, of this project's own model calls, counted since {spend.since.isoformat()} (the day "
            f"counting began; earlier work was never counted): {format_usd(spend.all_time.total)} in all, "
            f"{format_usd(spend.last_week.total)} in the last 7 days (today and the 6 days before it, UTC). By kind: "
            f"turns in the project (the owner's and members' turns in its channel and its background runs, with the "
            f"specialists they called) {both(ProjectSpendKind.TURN)}; prompt-cache keep-alive pings, which keep the "
            f"project's cached history warm between turns, {both(ProjectSpendKind.KEEPALIVE)}; folds, which summarise "
            f"the session into the project's state, {both(ProjectSpendKind.FOLD)}{checks}{reads}. An amount shown as <$0.01 is "
            f"above zero but under a cent.")


def _session_turns(project: Project) -> int:
    """The turns of the current generation: the kept ones and every one from `active_from_seq`."""
    state = project.session
    return len(state.kept_seqs) + max(state.next_seq - state.active_from_seq, 0)


def _closed(project: Project) -> str:
    """` (closed on <day> as <outcome>)` for a closed project, else nothing."""
    if project.archived is None:
        return ""
    return f" (closed on {project.archived.archived_at.date().isoformat()} as {project.archived.outcome})"


NO_DESCRIPTION = "no description yet"


def render_description(project: Project) -> str:
    """The project's one-sentence description as the specialist reads it, or `NO_DESCRIPTION` for a project that has
    none (made before descriptions, or by a `$project` command)."""
    return project.description or NO_DESCRIPTION


def render_board_line(project: Project) -> str:
    """The head of the project's line on the board: its names (`model_name`: title, id, aliases) and its description
    (`render_description`). One format for every reader of the board: the specialist's list adds its setup after it,
    the main chat's `open_projects` block shows it alone."""
    parts = ", ".join(f"{c.id} {c.title} ({c.template}{', ' + MODES[c.mode].word if c.mode else ''})"
                      for c in project.open_subprojects)
    return f"{model_name(project)}: {render_description(project)}" + (f"; subprojects: {parts}" if parts else "")


def render_project_list(projects: Sequence[Project]) -> str:
    """Every project of the owner, one line each: `render_board_line`, then its type, modules, channel; the closed ones
    after the others, with when and how each was closed (their names stay taken; binding one reopens it)."""
    if not projects:
        return "The owner has no projects yet."
    active = [p for p in projects if p.archived is None]
    closed = [p for p in projects if p.archived is not None]
    lines = ["The owner's projects:" if active else "The owner has no open projects."]
    for p in active:
        modules = ", ".join(render_module(m) for m in p.modules) or "none"
        channel = f"<#{p.bound_channel}>" if p.bound_channel else "no channel"
        lines.append(f"- {render_board_line(p)}; type {p.template}; modules: {modules}; channel: {channel}")
    if closed:
        lines.append("Closed projects (their names stay taken; binding one to a channel reopens it):")
        lines.extend(f"- {render_board_line(p)}; type {p.template}{_closed(p)}" for p in closed)
    return "\n".join(lines)


# The board in the main chat's prompt (PROJECT_INBOX_RFC §4.9, A7): what the block is for comes first, then the rule.
OPEN_PROJECTS_HEADER = (
    "    // The owner's open projects, one line each: the project's names (its title with its id in parentheses, or\n"
    "    // the id alone, then the other names it answers to) and a sentence on what it is about, once the owner\n"
    "    // has written one.\n"
    "    // A project's files are written only by the project's own runs (its channel, its reminders), so that its\n"
    "    // conversation and its fold stay the one account of the work; its folder projects/<its id>/ is open to\n"
    "    // read with the workspace tool. Something the project's work needs reaches it from here only as an item in\n"
    "    // its inbox, through the projects specialist, and waits there until the owner next writes in the project's\n"
    "    // channel (a project without a channel keeps it until it has one). Never write a project's files from\n"
    "    // here.\n"
    "    // The list is here so that a skill in available_skills that routes his words to a project can fire, and so\n"
    "    // that you know which project he means when he asks to pass something on. Hand an item over when such a\n"
    "    // skill or his own request says so, and also on your own judgement when his message or your work carries\n"
    "    // something a project's work needs: the project learns of it only through its inbox, and every item waits\n"
    "    // there for the owner's word in the project's channel; an item that rests on your judgement is marked so,\n"
    "    // and the project asks him before acting on it. Say in your answer what you handed over and to which\n"
    "    // project. A question about a project, or a project merely named, is answered, never handed over.\n"
    "    // Names and descriptions only. The projects specialist has the rest: a project's type, modules and\n"
    "    // channel, and in the main chat also its state; on a call, only its list.\n"
    "    // A snapshot taken when the request started, not refreshed between delegation turns; closed projects\n"
    "    // are left out.")


def render_open_projects(projects: Sequence[Project]) -> Optional[str]:
    """The `open_projects` block of Smart's prompt in the owner's main chat and on a call: the header, then one
    `    - ` line per open project (`render_board_line`) in the order given (the store's: oldest first). None when no
    project is open: no block at all."""
    active = [p for p in projects if p.archived is None]
    if not active:
        return None
    lines = "\n".join(f"    - {render_board_line(p)}" for p in active)
    return "open_projects {\n" + OPEN_PROJECTS_HEADER + "\n" + lines + "\n}"


def render_open_proposal(draft: ProjectDraft) -> str:
    """The place's open proposal: what its save would write, and the reasons shown with it."""
    head = "The current proposal here, posted to the owner and not taken yet:"
    payload = draft.payload
    if isinstance(payload, NewProjectPayload):
        modules = ", ".join(render_module(m) for m in payload.modules) or "none"
        where = "with this channel as its workroom" if payload.channel is not None else "without a channel"
        names = (f" titled {payload.title}" if payload.title else "") + (
            f" (also called {', '.join(payload.aliases)})" if payload.aliases else "") + (
            f", described as: {payload.description}" if payload.description else "")
        return (f"{head} a new project {draft.slug}{names}, {where}; type {payload.project_type} (why: "
                f"{payload.type_reason}); "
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
    if isinstance(payload, RenamePayload):
        aliases = ", ".join(payload.aliases) or "none"
        described = (f" and the description: {payload.description}"
                     if payload.description and payload.description != payload.previous_description else "")
        return (f"{head} give project {draft.slug} the title {payload.title} and the aliases {aliases}{described} "
                f"(why: {draft.reason}).")
    return f"{head} a {draft.kind.value} of project {draft.slug} (why: {draft.reason})."


def render_project_names(projects: Sequence[Project]) -> str:
    """The open projects by their names only (`model_name`), for a run that may only send: a background run may have
    read outside content, so it is shown no description, channel or setup."""
    active = [p for p in projects if p.archived is None]
    if not active:
        return "The owner has no open projects."
    return "\n".join(["The owner's open projects, by name:", *(f"- {model_name(p)}" for p in active)])


def _inbox_items(items: Sequence[InboxItem]) -> str:
    return ", ".join(item.label for item in items) or "none"


def render_inbox_sent(item: InboxItem, project: Project, why: str, this_turn: Sequence[InboxItem], *,
                      repeated: bool, copied: Optional[str] = None) -> str:
    """The result of a send: the item's label and the project, how it is marked and why, where it waits, the copy of a
    workspace file code kept in the project's folder (`copied`, its ref), and the items this turn already sent there
    (so the model does not send one twice in other words). An item sent from a call is withdrawn on that call, or
    later by its label in the owner's main chat, where he can read the label."""
    head = ("Tool note: already sent. An item with the same text (resting on the same quoted words of the owner, when "
            "it rests on any) was stored earlier in this turn, and it is not stored twice: " if repeated
            else "Tool note: Done. ")
    mark = ("marked as the owner's own words, which the project may act on" if item.whose is InboxWhose.OWNER_WORDS
            else "marked as the sender's judgement, which the project puts to the owner before acting on it")
    waits = ("It waits for the owner's next message in the project's channel; nothing runs there before."
             if project.bound_channel else
             "The project has no channel now, so it waits until the project has a channel again and the owner "
             "writes there.")
    withdrawn = ("it can be withdrawn while it waits: on this call when he asks, or later by its label in his main "
                 "chat" if item.source.kind is InboxSourceKind.VOICE else "it can be withdrawn by its label while it "
                 "waits")
    part = f" (for its subproject {item.addressee.subproject})" if item.addressee.subproject else ""
    if copied:
        waits += (f" Its file went as a copy kept in the project's folder, {copied}; the project never sees later "
                  "changes to the original.")
    return (f"{head}Item {item.label} is in the inbox of project {model_name(project)}{part}, {mark} ({why}). {waits} "
            f"Items this turn has sent to that project: {_inbox_items(this_turn)}. The orchestrator tells the owner in "
            f"one line where it went, under which label and how it is marked; {withdrawn}.")


def render_inbox_not_resent(item: InboxItem, project: Project) -> str:
    """The result of a send whose item this turn already sent and that no longer waits: withdrawn on the owner's
    request, shown by the project, or dropped when the project was closed. Nothing is stored again."""
    name = model_name(project)
    if item.state is InboxState.DROPPED and item.drop_reason is InboxDropReason.OWNER:
        return (f"Tool note: not sent again. Item {item.label}, with this same text, was withdrawn from the inbox of "
                f"project {name} earlier in this turn, and a withdrawn item is not sent again in the same turn: "
                f"nothing was stored, and the project will not see it. If the owner wants it sent after all, it is "
                f"sent from his next message, or from his next request on a call.")
    if item.state is InboxState.TAKEN:
        return (f"Tool note: not sent again. Item {item.label}, with this same text, was sent earlier in this turn "
                f"and project {name} has already shown it to the owner: nothing was stored again.")
    return (f"Tool note: not sent again. Item {item.label}, with this same text, was sent earlier in this turn and "
            f"dropped when project {name} was closed: nothing was stored again.")


def render_inbox_withdrawn(label: str, project: Project) -> str:
    return (f"Tool note: Done. Item {label} was withdrawn from the inbox of project {model_name(project)}; the project "
            f"will not see it.")


def render_inbox_refused(line: str, *, withdrawing: bool = False) -> str:
    """A refusal of a send or a withdrawal: a result the model reads and acts on, never an error."""
    if withdrawing:
        return f"Tool note: nothing withdrawn — {line}."
    return f"Tool note: not sent — {line}. Nothing was stored."
