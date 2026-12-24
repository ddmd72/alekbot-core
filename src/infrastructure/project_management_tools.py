"""The projects specialist's local tools (alek-ops design `project_conversational_management.md`): two reads and the
proposals, served by the DelegationEngine of `ProjectsAgent`, built per execution with the owner and the place bound
by the caller (`ProjectManagementService.place`), never taken from the model. Which proposals a place offers
(`declarations`): a new project in a channel bound to nothing and in the main chat, a bind in a channel bound to
nothing (which reopens a closed project), the changes of a project (a module attached or removed, another model, the
channel unbound) in that project's own channel, and its close or rename in its own channel or in the main chat.

A project has an id (its slug: the folder, the record, every link; it never changes) and the names the owner calls it
by: a title and a few aliases (`domain.project_names`), and a one-sentence description of what it is about, which
`list_projects` shows on each project's line. The tools that find a project (`get_project`, `propose_bind`,
and `propose_close` / `propose_rename` in the main chat) take it in the field `project`: any of these names, as the
owner said it; words that name no project exactly are never resolved to a guess. Only `propose_new_project` takes a
`slug`, the id it creates.

The reads change nothing. A proposal changes nothing either: it is checked and stored as a project draft, and the tool
returns the delivery item the chat handler posts after the answer (the notice with the Brief as a file, the reasons and
the cost, the `$project save` command and the button). Only the owner's click or pasted command writes.

Public interface:
    build_get_project_declaration(place_kind) -> dict
    build_list_projects_declaration() -> dict
    build_propose_new_project_declaration(place_kind, types, modules, providers, efforts) -> dict
    build_propose_bind_declaration() -> dict
    make_get_project_handler(read) / make_list_projects_handler(read)
    make_propose_new_project_handler(propose) / make_propose_bind_handler(propose)
    build_propose_module_attach_declaration(modules) / build_propose_module_detach_declaration()
    build_propose_model_declaration(providers, efforts) / build_propose_unbind_declaration()
    make_propose_module_attach_handler(propose) / make_propose_module_detach_handler(propose)
    make_propose_model_handler(propose) / make_propose_unbind_handler(propose)
    build_propose_close_declaration(place_kind) / make_propose_close_handler(propose)
    build_propose_rename_declaration(place_kind) / make_propose_rename_handler(propose)
    build_propose_mode_declaration(modes) / make_propose_mode_handler(propose)
    build_propose_subproject_declaration(types, modes) / build_propose_restructure_declaration(types, modes) /
    build_propose_close_subproject_declaration() / make_structure_handler(propose)
    build_send_to_project_inbox_declaration(place_kind) / make_send_to_project_inbox_handler(send)
    build_withdraw_inbox_item_declaration() / make_withdraw_inbox_item_handler(withdraw)

The inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.4): a project's files are written only from its own channel, so what
another place wants a project to have is handed to its inbox (`send_to_project_inbox`) and shown on the owner's next
message there. The tool names the project, the text and an optional file ref, nothing else: where the item comes from
and whose words it rests on are set by code from the run's context. `withdraw_inbox_item` takes back an item still
waiting. A send or a withdrawal changes no project file and starts no run in the project.
"""
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..domain.agent import DeliveryItem
from ..domain.exceptions import InboxSendRefused, ProjectDraftRejected
from ..domain.llm import ToolCall
from ..domain.project_cost_table import SMART_TIERS
from ..domain.project_draft import ProjectDraftStored
from ..domain.project_draft_receipt import PROJECT_DRAFT_DELIVERY, draft_data, render_model
from ..domain.project_inbox import TEXT_MAX_CHARS
from ..domain.project_management_texts import (
    GET_PROJECT_TOOL,
    LIST_PROJECTS_TOOL,
    PROPOSE_BIND_TOOL,
    PROPOSE_CLOSE_SUBPROJECT_TOOL,
    PROPOSE_CLOSE_TOOL,
    PROPOSE_MODE_TOOL,
    PROPOSE_MODEL_TOOL,
    PROPOSE_MODULE_ATTACH_TOOL,
    PROPOSE_MODULE_DETACH_TOOL,
    PROPOSE_NEW_PROJECT_TOOL,
    PROPOSE_RENAME_TOOL,
    PROPOSE_RESTRUCTURE_TOOL,
    PROPOSE_SUBPROJECT_TOOL,
    PROPOSE_UNBIND_TOOL,
    SEND_TO_PROJECT_INBOX_TOOL,
    WITHDRAW_INBOX_ITEM_TOOL,
    render_inbox_refused,
)
from ..domain.project_names import ALIAS_MAX_CHARS, DESCRIPTION_MAX_CHARS, MAX_ALIASES, TITLE_MAX_CHARS
from ..domain.project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS
from ..domain.project_proposal import NewProjectPayload, ProjectPlaceKind
from ..domain.subproject import (
    MAX_OPEN_SUBPROJECTS,
    SUBPROJECT_PURPOSE_MAX_CHARS,
    SUMMARY_FIELD_MAX_CHARS,
)
from ..utils.logger import logger
from .delegation_engine import LocalToolHandler, ToolResult

ReadOne = Callable[[Optional[str], Optional[str], bool], Awaitable[str]]   # (project, subproject, closed) -> the view
ReadAll = Callable[[], Awaitable[str]]
ProposeNew = Callable[[Mapping[str, Any]], Awaitable[Tuple[ProjectDraftStored, str]]]
ProposeBind = Callable[[str, str], Awaitable[ProjectDraftStored]]
ProposeChange = Callable[[Mapping[str, Any]], Awaitable[ProjectDraftStored]]
Send = Callable[[str, str, Optional[str]], Awaitable[str]]        # (project, text, file_ref) -> the result line
Withdraw = Callable[[str, str], Awaitable[str]]                   # (project, item label) -> the result line

_REASON = (f"At most {REASON_MAX_CHARS} characters, in the owner's response language (the output-language rule of your "
           "instructions), whatever language the instruction came in: he reads it next to the proposal.")
_MODE = ("The mode the project starts in. A mode says how the project's work is run now, and the model that leads the "
         "project is pointed to the playbook entries written for the mode in force, so it shapes the work from the "
         "first session on. Each mode belongs to one type (its value starts with the type's name): choose it together "
         "with the type, by the tests the catalogue gives for that type's modes, read against the owner's words. A goal "
         "whose result he cannot yet state as something he could check without you starts in goal-shaping, or in "
         "goal-mapping when the way to the result is unknown too, because dispatcher and engineer plan toward a result "
         "that can be checked. Choose what fits the work as it stands now: when the work moves on, the mode is changed "
         "by a proposal of its own. Left out only for a type whose catalogue entry says its programme sets the mode.")
_NAMED = ("The project's name exactly as the owner said it, in his words and his script: its title, one of its "
          "aliases, or its id. Do not translate or transliterate it into an id: code compares his words with every "
          "name of every project of his, and only an exact name finds one. When none matches, the result says so and, "
          "in the main chat, lists the near ones, so you ask the owner which he means instead of choosing.")
_TITLE = (f"What the owner calls the project, shown to him first wherever the project is named and the name he finds "
          f"it by from any chat: in his response language and his own words where he gave them, short and telling the "
          f"work apart from his other projects. One line, at most {TITLE_MAX_CHARS} characters, without backticks, '<' "
          f"or '>'. No other project of his, closed ones included, may already have it as a name.")
_ALIASES = (f"Other short names the owner uses or is likely to use for the project, so a later mention by that name "
            f"finds it; at most {MAX_ALIASES}, each one line of at most {ALIAS_MAX_CHARS} characters, none equal to the "
            f"title or to another project's name.")
_DESCRIPTION = (f"One sentence on what the project is about. The owner's list of his projects gives each project one "
                f"line: the title is what he calls it, and this sentence is what tells him at a glance which work it "
                f"is and sets it apart from his other projects, so it names the work and its aim, not the type or the "
                f"setup. In his response language, in his own words where he gave them. One line of at most "
                f"{DESCRIPTION_MAX_CHARS} characters, without backticks, '<' or '>'. It is no name: no project is "
                f"found by it.")


def build_get_project_declaration(place_kind: ProjectPlaceKind) -> Dict[str, Any]:
    here = {
        ProjectPlaceKind.PROJECT: " In this channel only its own project can be read, and the name may be left out.",
        ProjectPlaceKind.UNBOUND: (" In a channel bound to nothing, which other people may read, it says only whether "
                                   "the owner has a project of that name and its type."),
    }.get(place_kind, "")
    return {
        "name": GET_PROJECT_TOOL,
        "description": (
            "Reads one of the owner's projects and changes nothing: its type, its modules, the model it runs on with "
            "that model's cost, its channel, how many times its session has been folded into its files, its "
            "description (or that it has none yet), the path of "
            "each of its registry files and its notes folder, and, from its state file as it stands now (a Brief the "
            "owner saved this session already shows there), the Passport (status and dates), the owner's Brief and the "
            "next step, then one line for each of its open subprojects (its id, title, type, mode and purpose; a "
            "subproject is a part of the project led another way, with a state of its own). A part's own state is "
            "read with `subproject`, and the closed parts, which are never shown otherwise, with "
            "`closed_subprojects`. Use it to answer the owner about a project, and before proposing anything that "
            "depends on one." + here
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": _NAMED},
                "subproject": {"type": "string", "description": "read one subproject's full state by its id"},
                "closed_subprojects": {"type": "boolean", "description": (
                    "true to list every closed subproject of this project, each with its outcome and summary; open "
                    "subprojects are always shown.")},
            },
            "required": [],
        },
    }


def build_list_projects_declaration(place_kind: Optional[ProjectPlaceKind] = None,
                                    proposals: bool = True) -> Dict[str, Any]:
    """`place_kind` VOICE or BACKGROUND, or `proposals` False, word the tool for a run that cannot propose."""
    if place_kind is ProjectPlaceKind.BACKGROUND:
        description = (
            "Lists the names of the owner's open projects, one line each, and changes nothing: a run started by code "
            "may have read outside content, so it is shown no project's description, channel or setup, only the "
            "names a send to a project's inbox is addressed by.")
    elif place_kind is ProjectPlaceKind.VOICE or not proposals:
        description = (
            "Lists every project of the owner, one line each: its names, its one-sentence description, its type, "
            "modules and channel; it changes nothing. Use it to find the project the owner means before handing "
            "something to its inbox. Nobody but the owner reads this conversation, so it answers in full here.")
    else:
        description = (
            "Lists every project of the owner, one line each: its names, its one-sentence description, its type, "
            "modules and channel; it changes nothing. A project made before descriptions reads 'no description yet' "
            "there: such a project gets one proposed once, with propose_rename, the first time it matters to the "
            "owner (he asks about it, works on it or names it), because the list helps him only when every line says "
            "what its project is, and a proposal he passed over is his answer, never repeated. It names every project "
            "and where it lives, so it answers only in the owner's main chat; anywhere else it says so.")
    return {
        "name": LIST_PROJECTS_TOOL,
        "description": description,
        "parameters": {"type": "object", "properties": {}, "required": []},
    }


def build_propose_new_project_declaration(place_kind: ProjectPlaceKind, types: Sequence[str], modules: Sequence[str],
                                          providers: Sequence[str], efforts: Sequence[str],
                                          modes: Sequence[str] = ()) -> Dict[str, Any]:
    """`types`, `modules`, `providers` and `efforts` are the built types, the built modules, the providers Smart runs on
    here and the thinking efforts it takes; `modes` the modes of the built types."""
    where = ("It is proposed with this channel as the project's workroom: the owner's click creates the project and "
             "binds this channel to it." if place_kind is ProjectPlaceKind.UNBOUND else
             "It is proposed without a channel: the owner's click creates the project, and he binds it later by "
             "telling you in a new channel that the channel is for it.")
    return {
        "name": PROPOSE_NEW_PROJECT_TOOL,
        "description": (
            "Proposes a new project, whole: its id, title and description, its type, its modules, its Brief and the "
            "model it runs on, each "
            "choice with the reason the owner reads next to it. It creates nothing by itself. Code checks the "
            "proposal (the name is free and well formed, the type is built, the modules and their parameters "
            "compose with it, the Brief fits, the model is one Smart runs on here) and either refuses it with the "
            "reason, which you fix and propose again, or stores it and posts it to the owner after your answer: the "
            "Brief as a file, each choice with its reason, the model with its cost class and its ratio to the "
            "owner's main setting, and a button. " + where + " A later proposal in the same place replaces this "
            "one, so a correction from the owner is simply a new proposal; the same proposal made twice is refused, "
            "because an ignored proposal is the owner's answer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": (
                    "The project's id: lower-case Latin letters, digits and hyphens, at most 64, short and telling "
                    "the work apart from the owner's other projects. It names the project's folder and never changes; "
                    "the owner reads the title first, so the id may be a plain transliteration of it.")},
                "title": {"type": "string", "description": _TITLE},
                "aliases": {"type": "array", "items": {"type": "string"}, "description": _ALIASES},
                "description": {"type": "string", "description": _DESCRIPTION},
                "project_type": {"type": "string", "enum": list(types), "description": (
                    "The built type whose shape fits the work, as the catalogue in your instructions describes it.")},
                "modules": {
                    "type": "array",
                    "description": (
                        "The modules the work needs from the start, each with its parameters as the catalogue gives "
                        "them; an empty list when it needs none. A module the work may need later is not proposed "
                        "now."),
                    "items": _module_schema(modules),
                },
                "brief": {"type": "string", "description": (
                    "The body of the type's owner-only section (its heading is in the catalogue; leave the heading "
                    "out). It is shown to the owner as a file and saved into the project exactly as written, so it "
                    "holds the Brief alone, written in the owner's response language: the fields of the starting "
                    "shape the catalogue shows, with their names and in that order (what the project is for, when it "
                    "is done; for an Area, the standard kept; and the other fields that shape lists). Each field "
                    "starts its own line with its name; a field with several items lists them under it, one per "
                    "line starting with '- '. Each field holds the owner's wording where he said something, your "
                    "concrete proposal for this work otherwise, and '-' only where he said there is nothing, or where "
                    "the type's catalogue entry says its programme asks him for it. Which "
                    "fields are your proposals goes into your note, and the text carries no mark of it. No line may "
                    f"start with '## '. At most {BRIEF_MAX_CHARS} characters.")},
                "provider": {"type": "string", "enum": list(providers), "description": (
                    "The provider of the model the project runs on, from the cost table.")},
                "tier": {"type": "string", "enum": [t.value for t in SMART_TIERS], "description": (
                    "The tier of that provider, from the cost table.")},
                "thinking_effort": {"type": "string", "enum": list(efforts), "description": (
                    "How hard the model thinks before answering: more effort is slower and costs more output. The "
                    "main setting's effort (in the cost table) is the starting point; left out, the provider's "
                    "default applies.")},
                "owner_named_model": {"type": "boolean", "description": (
                    "true only when the owner himself named a provider, a tier or an effort for this project. A type "
                    "whose catalogue entry gives a model of its own is proposed on that one whatever you name here, "
                    "unless this is true. The general default for project work is not a model he named.")},
                "mode": {"type": "string", "enum": list(modes), "description": _MODE},
                "mode_reason": {"type": "string", "description": (
                    "Why this mode fits the work as the owner describes it now: for a goal, how clear its result and "
                    "the way to it are in his words; for an area, whether he keeps a standard or follows a topic. "
                    + _REASON)},
                "type_reason": {"type": "string", "description": "Why this type fits the work. " + _REASON},
                "modules_reason": {"type": "string", "description": (
                    "Why these modules, or why none is needed yet. " + _REASON)},
                "model_reason": {"type": "string", "description": (
                    "Why this model for this work, against the owner's main setting: what the work needs and what "
                    "it costs. " + _REASON)},
            },
            "required": ["slug", "title", "description", "project_type", "modules", "brief", "provider", "tier",
                         "type_reason", "modules_reason", "model_reason"],
        },
    }


def _module_schema(modules: Sequence[str]) -> Dict[str, Any]:
    """One module with its parameters, as `propose_new_project` and `propose_module_attach` take it."""
    return {
        "type": "object",
        "properties": {
            "name": {"type": "string", **({"enum": list(modules)} if modules else {})},
            "params": {
                "type": "array",
                "description": "The module's parameters; a list parameter takes several values.",
                "items": {
                    "type": "object",
                    "properties": {"name": {"type": "string"},
                                   "values": {"type": "array", "items": {"type": "string"}}},
                    "required": ["name", "values"],
                },
            },
        },
        "required": ["name", "params"],
    }


def build_propose_module_attach_declaration(modules: Sequence[str]) -> Dict[str, Any]:
    """`modules`: the built modules."""
    return {
        "name": PROPOSE_MODULE_ATTACH_TOOL,
        "description": (
            "Proposes attaching one module to the project of this channel. A module makes the project keep one more "
            "kind of record across sessions (its catalogue entry says what), and the project's model follows its "
            "rules from the owner's next message. It changes nothing by itself: code checks that the module and "
            "its parameters compose with the project's type and modules, that the project does not have it already "
            "and that the session is not being folded, and stores the proposal, posted to the owner after your "
            "answer with a button. A registry file still there from when the same module was removed is taken back "
            "when it still reads as one; any other file at a path the module writes, or a registry that does not "
            "read, is named to the owner and the attach is refused until he fixes or moves it. Propose it when the work keeps returning to what the module "
            "keeps, or when the owner asks what else the project could keep. A proposal he passed over is his "
            "answer: the same one made again is refused."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "module": _module_schema(modules),
                "reason": {"type": "string", "description": (
                    "What in the work calls for this module, in one or two sentences. " + _REASON)},
            },
            "required": ["module", "reason"],
        },
    }


def build_propose_module_detach_declaration() -> Dict[str, Any]:
    return {
        "name": PROPOSE_MODULE_DETACH_TOOL,
        "description": (
            "Proposes removing one module from the project of this channel. The owner is shown what stays (the "
            "module's files, kept as plain files nobody updates) and what goes (its sections of the project's state, "
            "at the next fold); attaching the same module again later takes its files back when they still read "
            "correctly. It changes nothing by itself: code checks that the project has the module and that the "
            "session is not being folded, and stores the proposal, posted to the owner after your answer with a "
            "button. Propose it only when the owner wants the project to stop keeping what the module keeps."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "module": {"type": "string", "description": (
                    "The module exactly as get_project lists it among the project's modules, parameters included.")},
                "reason": {"type": "string", "description": (
                    "Which of the owner's words this follows from, in one sentence. " + _REASON)},
            },
            "required": ["module", "reason"],
        },
    }


def build_propose_model_declaration(providers: Sequence[str], efforts: Sequence[str]) -> Dict[str, Any]:
    """`providers` and `efforts`: the providers Smart runs on here and the thinking efforts it takes."""
    return {
        "name": PROPOSE_MODEL_TOOL,
        "description": (
            "Proposes running the project of this channel on another model. Every message in the project's channel "
            "is answered, and paid for, at the project's model; the owner's main setting does not apply there. Once "
            "the owner presses the button, the switch applies from his next message, which also tells him the model "
            "it now runs on. That first message reads the project's whole conversation again without the cache, so "
            "it costs more once: the owner is told so. Code checks that the model is one Smart runs on here and not "
            "the one the project runs on now, prices it from the cost table and stores the proposal, posted to the "
            "owner after your answer with a button. Propose it when the owner asks about the project's cost, speed "
            "or the quality of its answers, or asks for another model."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "provider": {"type": "string", "enum": list(providers), "description": (
                    "The provider of the new model, from the cost table.")},
                "tier": {"type": "string", "enum": [t.value for t in SMART_TIERS], "description": (
                    "The tier of that provider, from the cost table.")},
                "thinking_effort": {"type": "string", "enum": list(efforts), "description": (
                    "How hard the model thinks before answering: more effort is slower and costs more output. Give "
                    "the project's current effort (get_project shows it after the tier) unless the owner's request is "
                    "about effort; left out, the provider's default applies.")},
                "reason": {"type": "string", "description": (
                    "Why this model suits the project's work better than the one it runs on now. " + _REASON)},
                "trade_off": {"type": "string", "description": (
                    "What the owner gives up and what he gets for it, against the current model and in cost against "
                    "his main setting, from the cost table. " + _REASON)},
                "offer_fresh_start": {"type": "boolean", "description": (
                    "True adds a second button that switches and also folds the conversation so far into the "
                    "project's files, as the owner's $new does, so the new model works from the files and its first "
                    "message stays small. Offer it when the current session is long (get_project gives its turn "
                    "count); otherwise false.")},
            },
            "required": ["provider", "tier", "reason", "trade_off", "offer_fresh_start"],
        },
    }


def build_propose_unbind_declaration() -> Dict[str, Any]:
    return {
        "name": PROPOSE_UNBIND_TOOL,
        "description": (
            "Proposes making this channel an ordinary chat again, so the project has no workroom until it is bound "
            "to a channel again. On the owner's click the conversation held here is folded into the project's files "
            "first; the project and all its files stay. A project is never deleted. It changes nothing by itself: "
            "code stores the proposal, posted to the owner after your answer with a button. Propose it only when "
            "the owner wants this channel back for other talk or to move the work elsewhere. Work the owner has "
            "finished or given up is closed with propose_close, which also frees the channel."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": (
                    "Which of the owner's words this follows from, in one sentence. " + _REASON)},
            },
            "required": ["reason"],
        },
    }


def build_propose_close_declaration(place_kind: ProjectPlaceKind) -> Dict[str, Any]:
    """In the main chat the project is named; in a project's channel it is that channel's project."""
    which = ("This channel's project is the one closed." if place_kind is ProjectPlaceKind.PROJECT else
             "Name the project in the field project, by any of its names as the owner said it.")
    properties: Dict[str, Any] = {
        "outcome": {"type": "string", "description": (
            "How the project ended, in the owner's own words mapped to one of its type's closing statuses: for a Goal "
            "reached (its done criteria are met) or dropped (he gave the result up); for an Area closed (he stops "
            "keeping it for good; an Area he only sets aside for a while stays open as dormant through the "
            "conversation). Code records it as the project's final status and its last fold writes from it.")},
        "reason": {"type": "string", "description": (
            "Which of the owner's words this follows from, in one sentence. " + _REASON)},
    }
    properties["subproject_closes"] = {"type": "array", "description": (
        "Needed while the project has open subprojects (get_project shows them), and then one entry for each: closing "
        "the project closes its subprojects with it, in the same press, and each leaves its own summary in the "
        "project's record. Read each part with get_project's `subproject` first, so the summary says what its state "
        "shows. Leave the list out for a project with none open."), "items": {"type": "object", "properties": {
            "subproject": {"type": "string", "description": "The id of the open subproject, for example S1."},
            "outcome": {"type": "string", "description": (
                "How that part ended, one of its own type's close statuses (a goal: reached or dropped; an area: "
                "closed); it need not be the project's.")},
            "done": {"type": "string", "description": _DONE},
            "result": {"type": "string", "description": _RESULT},
            "ending": {"type": "string", "description": _ENDING},
        }, "required": ["subproject", "outcome", "done", "result", "ending"]}}
    required = ["outcome", "reason"]
    if place_kind is ProjectPlaceKind.PRIMARY:
        properties["project"] = {"type": "string", "description": _NAMED}
        required.append("project")
    return {
        "name": PROPOSE_CLOSE_TOOL,
        "description": (
            "Proposes closing one of the owner's projects for good, when he says the work is done, given up or no "
            "longer kept. A closed project keeps its files, which stay readable from any chat, and its name, which no "
            "new project takes; its channel, if any, becomes an ordinary chat, its session is folded into its files "
            "one last time with the outcome as its status (for a Goal, with its lessons), and it leaves the list of "
            "open projects. Binding it to a channel later reopens it. It changes nothing by itself: code checks the "
            "outcome against the project's type and stores the proposal, posted to the owner after your answer with "
            "what stays, what changes, and a button. " + which + " When the owner's words leave the outcome open, your "
            "note asks him which it is, and you propose once he has answered."
        ),
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


def build_propose_rename_declaration(place_kind: ProjectPlaceKind) -> Dict[str, Any]:
    """In the main chat the project is named; in a project's channel it is that channel's project."""
    which = ("This channel's project is the one renamed." if place_kind is ProjectPlaceKind.PROJECT else
             "Name the project in the field project, by any of its names as the owner said it.")
    properties: Dict[str, Any] = {
        "title": {"type": "string", "description": _TITLE},
        "aliases": {"type": "array", "items": {"type": "string"}, "description": (
            _ALIASES + " The full list the project answers to after the rename: an alias left out is dropped. Leave "
            "the field out to keep the aliases it has.")},
        "description": {"type": "string", "description": (
            _DESCRIPTION + " Give it to set or change the description; leave it out to keep the one the project has. "
            "When only the description changes, the title is the one the project already has.")},
        "reason": {"type": "string", "description": (
            "Which of the owner's words this follows from, in one sentence. " + _REASON)},
    }
    required = ["title", "reason"]
    if place_kind is ProjectPlaceKind.PRIMARY:
        properties["project"] = {"type": "string", "description": _NAMED}
        required.append("project")
    else:
        properties["subproject"] = {"type": "string", "description": (
            "The id of an open subproject (for example S1) renamed instead of the project: `title` and `aliases` are "
            f"then the part's names, none already a name of another of the owner's projects, of this project or of "
            f"another part, and `description` is the part's purpose, one line of at most {SUBPROJECT_PURPOSE_MAX_CHARS} "
            "characters (left out, the purpose it has). Leave the field out to rename the project.")}
    return {
        "name": PROPOSE_RENAME_TOOL,
        "description": (
            "Proposes a new title, aliases or description for one of the owner's open projects, when he asks to call "
            "it otherwise or to describe it otherwise, when a name he keeps using is missing, or when it has no "
            "description yet. Only the names he reads and finds it by and the sentence that tells him what it is "
            "change: its id, its files, its channel and its history stay as they are. A project with no description "
            "yet gets one proposed once, the first time it matters to the owner, so that his list of projects tells "
            "each one apart; a proposal he passed over is his answer, and the same one made again in the same place "
            "before the project's next fold is refused. It changes nothing by itself: code checks the names (well "
            "formed, no name of another of his projects, closed ones included) and the description, and stores the "
            "proposal, posted to the owner after your answer with a button. A closed project keeps its names and its "
            "description. " + which
        ),
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


def build_propose_mode_declaration(modes: Sequence[str]) -> Dict[str, Any]:
    """`modes` are the modes of the built types; the project's own type is read with get_project."""
    return {
        "name": PROPOSE_MODE_TOOL,
        "description": (
            "Proposes running this channel's project in another mode from now on. A mode says how the project's work "
            "is run, and the model that leads the project is pointed to the playbook entries written for the mode in "
            "force, so a mode the work has outgrown keeps leading it the wrong way. Propose a change when the owner asks "
            "for one, or when the work's signs show the mode in force no longer fits: a goal whose result is now stated "
            "with how it will be judged, a way to it that has proven out or failed, an area that took up or dropped a "
            "standard. That second kind of change comes from the leading model's reading, passed on in the "
            "orchestrator's instruction, not from the owner's words, so the reason states it as that reading, for him "
            "to judge at the press. Read the project "
            "with get_project first: its type, the mode in force and its mode history. The mode is one of that type's "
            "modes, and a goal moves to dispatcher or engineer only once its result is written as something the owner "
            "could check without you. It changes nothing by itself: code checks the mode against the project's type "
            "and stores the proposal, posted to the owner after your answer with a button. His press appends the mode "
            "to the project's mode history and changes nothing else: its files, its conversation and its other "
            "settings stay. A proposal he passed over is his answer, and the same one made again here before the "
            "project's next fold is refused."),
        "parameters": {"type": "object", "properties": {
            "mode": {"type": "string", "enum": list(modes), "description": (
                "The mode the project runs in from the owner's press on: one of its type's modes, not the one in "
                "force.")},
            "reason": {"type": "string", "description": (
                "What in the work shows that this mode now fits better than the one in force, in one or two sentences "
                "the owner reads next to the button; for a project with no mode yet, why this mode fits its work. "
                + _REASON)},
            "subproject": {"type": "string", "description": (
                "The id of an open subproject (for example S1) whose own mode this is, instead of the project's: the "
                "mode must be one of that part's type, not the one it runs in. Left out, the project's own mode.")},
        }, "required": ["mode", "reason"]},
    }


def build_propose_bind_declaration() -> Dict[str, Any]:
    return {
        "name": PROPOSE_BIND_TOOL,
        "description": (
            "Proposes making this channel the workroom of one of the owner's existing projects (moving it here if it "
            "has another channel; the conversation there continues here). It changes nothing by itself: code checks "
            "that the project exists and stores the proposal, posted to the owner after your answer with a button. "
            "Use it when the owner says this channel is for one of his projects. A closed project is reopened by "
            "this bind, and the owner is shown it as a reopen. The same proposal made twice is refused."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": _NAMED},
                "reason": {"type": "string", "description": (
                    "Which of the owner's words this follows from, in one sentence. " + _REASON)},
            },
            "required": ["project", "reason"],
        },
    }


_INBOX_TARGET = ("The project's name exactly as the owner or the request names it, in those words and that script: its "
                 "title, one of its aliases, or its id. Do not translate or transliterate it into an id: code compares "
                 "it with every name of every project of the owner's, and only an exact name finds one.")
_INBOX_HERE = {
    ProjectPlaceKind.PRIMARY: (" When the words name no project exactly, the result lists the near ones: ask the owner "
                               "which he means in your note, and never pick one for him."),
    ProjectPlaceKind.VOICE: (" When the words name no project exactly, the result lists the near ones: say in your "
                             "note which he may mean, and never pick one for him."),
    ProjectPlaceKind.PROJECT: (" This channel's own project takes nothing through its inbox: what concerns it is said "
                               "and written here. Another project is found only by its exact name, and no near names "
                               "are listed here, because other members may read this channel."),
    ProjectPlaceKind.BACKGROUND: (" Pass one name from its line in list_projects: the title, the id in brackets, "
                                  "or one alias, never the whole line. Every item from this run is the sender's "
                                  "judgement, whatever the request says, and the project puts it to the owner before "
                                  "acting on it."),
}


def build_send_to_project_inbox_declaration(place_kind: ProjectPlaceKind) -> Dict[str, Any]:
    """The send tool; its last sentences depend on where the run is (how a project is found, who may read)."""
    return {
        "name": SEND_TO_PROJECT_INBOX_TOOL,
        "description": (
            "Hands one item to one of the owner's projects, into its inbox. A project's files are written only by "
            "the project's own runs (its channel, its reminders), so that its conversation and its fold (the summary that keeps its files current) stay "
            "the one account of the work; the inbox is how anything said or found elsewhere reaches the project. "
            "Nothing runs when the item arrives: the project reads its inbox on the owner's next message in its "
            "channel, which may be days away, and shows him what came. Its bot reads the item there without this "
            "conversation, in a channel other members may read, so the item holds what belongs to the project's work "
            "and nothing private beyond it. Code marks whether an item rests on the owner's own words, from where "
            "this run is and from the owner's words code holds for it (the words the orchestrator quoted from his "
            "message, or on a call his own last lines), and the result says which mark the item got and why. The project may carry out the owner's quoted words themselves; whatever your text adds "
            "beyond them it puts to him first. A workspace file goes as a copy that code keeps in the project's folder, "
            "because a project's run reads only its own folder; a drive or chat file goes by its ref and may be gone "
            "by the time the project reads it. One call per item: the same text sent again in this turn is stored once, an item withdrawn in "
            "this turn is not sent again in it, and the result lists what this turn already sent to that project, so "
            "a thing sent is not sent again in other words." + _INBOX_HERE.get(place_kind, "")
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": _INBOX_TARGET},
                "text": {"type": "string", "description": (
                    f"The item, at most {TEXT_MAX_CHARS} characters, in the owner's response language: one "
                    "self-contained piece the project can act on when it reads it days later with nothing else of "
                    "where it came from: what it is, which part of the work it concerns, and every figure, date or "
                    "name it needs.")},
                "file_ref": {"type": "string", "description": (
                    "Optional: the ref of one file that goes with the item, exactly as it was given (a workspace path "
                    "with its workspace: prefix, a drive ref, or a chat file's ref). A workspace file outside the "
                    "project's folder is copied into it by code and the item names the copy; the project never sees "
                    "later changes to the original. A drive or chat file goes by its ref only.")},
            },
            "required": ["project", "text"],
        },
    }


def build_withdraw_inbox_item_declaration() -> Dict[str, Any]:
    return {
        "name": WITHDRAW_INBOX_ITEM_TOOL,
        "description": (
            "Takes back one item still waiting in a project's inbox, when the owner asks for it to be withdrawn, so "
            "the project never shows it. An item the project has already shown to the owner cannot be withdrawn: its "
            "conversation has it, and a correction is then said in that project's channel."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": _INBOX_TARGET},
                "item": {"type": "string", "description": (
                    "The item's label, the eight characters its send's result named it by.")},
            },
            "required": ["project", "item"],
        },
    }


def make_send_to_project_inbox_handler(send: Send) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        project, text, file_ref = args.get("project"), args.get("text"), args.get("file_ref")
        if not isinstance(project, str) or not isinstance(text, str):
            return _inbox_refused(tool_call, "project and text must be text")
        if file_ref is not None and not isinstance(file_ref, str):
            return _inbox_refused(tool_call, "file_ref must be text or left out")
        return await _inbox_call(tool_call, lambda: send(project, text, file_ref), "Tool error: the item was not sent.")
    return handle


def make_withdraw_inbox_item_handler(withdraw: Withdraw) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        project, item = args.get("project"), args.get("item")
        if not isinstance(project, str) or not isinstance(item, str):
            return _inbox_refused(tool_call, "project and item must be text")
        return await _inbox_call(tool_call, lambda: withdraw(project, item),
                                 "Tool error: the item was not withdrawn.")
    return handle


async def _inbox_call(tool_call: ToolCall, call: Callable[[], Awaitable[str]], error: str) -> ToolResult:
    try:
        return ToolResult(name=tool_call.name, result_str=await call())
    except InboxSendRefused as e:
        logger.info("[%s] refused: %s", tool_call.name, e)
        return _inbox_refused(tool_call, str(e))
    except Exception as e:
        logger.error("[%s] failed: %s", tool_call.name, type(e).__name__)
        return ToolResult(name=tool_call.name, result_str=error, failed=True)


def _inbox_refused(tool_call: ToolCall, line: str) -> ToolResult:
    return ToolResult(name=tool_call.name, failed=True,
                      result_str=render_inbox_refused(line, withdrawing=tool_call.name == WITHDRAW_INBOX_ITEM_TOOL))


def make_get_project_handler(read: ReadOne) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        slug, part, closed = args.get("project"), args.get("subproject"), args.get("closed_subprojects")
        return await _read(tool_call, lambda: read(slug if isinstance(slug, str) and slug else None,
                                                   part if isinstance(part, str) and part else None, closed is True))
    return handle


def make_list_projects_handler(read: ReadAll) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        return await _read(tool_call, read)
    return handle


async def _read(tool_call: ToolCall, read: Callable[[], Awaitable[str]]) -> ToolResult:
    try:
        return ToolResult(name=tool_call.name, result_str=await read())
    except Exception as e:
        logger.error("[%s] read failed: %s", tool_call.name, type(e).__name__)
        return ToolResult(name=tool_call.name, result_str="Tool error: the project could not be read just now.",
                          failed=True)


def _model_note(payload: object) -> str:
    """What the tool's answer adds when code put the project on its type's own model (`model_reason` ""), else ""."""
    if not isinstance(payload, NewProjectPayload) or payload.model_reason:
        return ""
    return (f" The model proposed is {render_model(payload.execution)}, not the one you named: it is the one projects of "
            "this type run on, and the general default for project work gives way to it. When the owner did name another "
            "model himself, it is changed in the project's channel once the project exists.")


def make_propose_new_project_handler(propose: ProposeNew) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        texts = ("slug", "project_type", "brief", "provider", "tier", "type_reason", "modules_reason", "model_reason")
        if not all(isinstance(args.get(k), str) for k in texts) or not isinstance(args.get("modules"), list):
            return _rejected(tool_call, f"{', '.join(texts)} must be text and modules a list")
        effort = args.get("thinking_effort")
        if effort is not None and not isinstance(effort, str):
            return _rejected(tool_call, "thinking_effort must be text or left out")
        if not all(isinstance(args.get(k) or "", str) for k in ("mode", "mode_reason")):
            return _rejected(tool_call, "mode and mode_reason must be text, or left out where the type says so")
        names = _names_shape(args)
        if names is not None:
            return _rejected(tool_call, names)
        if not isinstance(args.get("title"), str) or not args["title"].strip():
            # Required here, not in the service: a `$project` command creates an untitled project on purpose.
            return _rejected(tool_call, "title is missing: add the project's title, what the owner calls it, in his "
                                        "response language and in his own words where he gave them, then propose again")
        if not isinstance(args.get("description"), str) or not args["description"].strip():
            # Required here for the same reason: a `$project` command creates a project with no description.
            return _rejected(tool_call, "description is missing: add one sentence on what the project is about, in "
                                        "the owner's response language, then propose again")
        try:
            stored, heading = await propose(args)
        except ProjectDraftRejected as e:
            logger.info("[%s] rejected: %s", tool_call.name, e)
            return _rejected(tool_call, str(e))
        except Exception as e:
            logger.error("[%s] not stored: %s", tool_call.name, type(e).__name__)
            return ToolResult(name=tool_call.name, result_str="Tool error: the proposal could not be stored.",
                              failed=True)
        return ToolResult(
            name=tool_call.name,
            result_str=(
                f"Tool note: Done. The proposal of project {stored.draft.slug} is stored and is posted to the owner "
                "right after the answer: its Brief as a file, each choice with your reason, the model's cost, and a "
                "button. Nothing exists yet: the owner's click creates it. The orchestrator tells the owner in one or "
                "two sentences what is proposed and why; a correction from the owner goes back to the projects "
                "specialist, whose new proposal replaces this one." + _model_note(stored.draft.payload)),
            delivery_items=[DeliveryItem(type=PROJECT_DRAFT_DELIVERY,
                                         data=draft_data(stored.draft, stored.code, heading))],
        )
    return handle


def make_propose_bind_handler(propose: ProposeBind) -> LocalToolHandler:
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        slug, reason = args.get("project"), args.get("reason")
        if not isinstance(slug, str) or not isinstance(reason, str):
            return _rejected(tool_call, "project and reason must be text")
        try:
            stored = await propose(slug, reason)
        except ProjectDraftRejected as e:
            logger.info("[%s] rejected: %s", tool_call.name, e)
            return _rejected(tool_call, str(e))
        except Exception as e:
            logger.error("[%s] not stored: %s", tool_call.name, type(e).__name__)
            return ToolResult(name=tool_call.name, result_str="Tool error: the proposal could not be stored.",
                              failed=True)
        return ToolResult(
            name=tool_call.name,
            result_str=(
                f"Tool note: Done. The proposal to bind this channel to project {stored.draft.slug} is stored and is "
                "posted to the owner right after the answer, with a button. Nothing has changed yet: the owner's "
                "click binds it. The orchestrator tells the owner in one or two sentences what is proposed and why; a "
                "correction from the owner goes back to the projects specialist, whose new proposal replaces this "
                "one."),
            delivery_items=[DeliveryItem(type=PROJECT_DRAFT_DELIVERY, data=draft_data(stored.draft, stored.code))],
        )
    return handle


def _names_shape(args: Mapping[str, Any]) -> Optional[str]:
    """The type refusal of `title`, `aliases` and `description` (each may be left out here; the handler or the service
    decides what is required), or None."""
    title, aliases = args.get("title"), args.get("aliases")
    if title is not None and not isinstance(title, str):
        return "title must be text"
    if args.get("description") is not None and not isinstance(args["description"], str):
        return "description must be text"
    if aliases is not None and not (isinstance(aliases, list) and all(isinstance(a, str) for a in aliases)):
        return "aliases must be a list of texts"
    return None


_CHANGE_DONE = {
    PROPOSE_MODULE_ATTACH_TOOL: "attach the module",
    PROPOSE_MODULE_DETACH_TOOL: "remove the module",
    PROPOSE_MODEL_TOOL: "switch the model",
    PROPOSE_UNBIND_TOOL: "unbind this channel",
    PROPOSE_CLOSE_TOOL: "close the project",
    PROPOSE_RENAME_TOOL: "give it a new title, aliases or description",
    PROPOSE_MODE_TOOL: "run it in another mode",
}
_CHANGE_TEXTS: Dict[str, Tuple[str, ...]] = {
    PROPOSE_MODULE_ATTACH_TOOL: ("reason",), PROPOSE_MODULE_DETACH_TOOL: ("module", "reason"),
    PROPOSE_MODEL_TOOL: ("provider", "tier", "reason", "trade_off"), PROPOSE_UNBIND_TOOL: ("reason",),
    PROPOSE_CLOSE_TOOL: ("outcome", "reason"), PROPOSE_RENAME_TOOL: ("title", "reason"),
    PROPOSE_MODE_TOOL: ("mode", "reason"),
}


def _change_handler(propose: ProposeChange) -> LocalToolHandler:
    """The handler of a change of the project in this channel: the arguments' types, then the proposal."""
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        texts = _CHANGE_TEXTS[tool_call.name]
        if not all(isinstance(args.get(k), str) for k in texts):
            return _rejected(tool_call, f"{', '.join(texts)} must be text")
        if (tool_call.name in (PROPOSE_CLOSE_TOOL, PROPOSE_RENAME_TOOL) and args.get("project") is not None
                and not isinstance(args["project"], str)):
            return _rejected(tool_call, "project must be text")
        if args.get("subproject") is not None and not isinstance(args["subproject"], str):
            return _rejected(tool_call, "subproject must be text")
        if not _objects(args.get("subproject_closes")):
            return _rejected(tool_call, "subproject_closes must be a list of objects")
        if tool_call.name == PROPOSE_RENAME_TOOL and _names_shape(args) is not None:
            return _rejected(tool_call, str(_names_shape(args)))
        if tool_call.name == PROPOSE_MODULE_ATTACH_TOOL and not isinstance(args.get("module"), dict):
            return _rejected(tool_call, "module must be an object with a name and its parameters")
        if tool_call.name == PROPOSE_MODEL_TOOL:
            effort = args.get("thinking_effort")
            if effort is not None and not isinstance(effort, str):
                return _rejected(tool_call, "thinking_effort must be text or left out")
            if not isinstance(args.get("offer_fresh_start"), bool):
                return _rejected(tool_call, "offer_fresh_start must be true or false")
        try:
            stored = await propose(args)
        except ProjectDraftRejected as e:
            logger.info("[%s] rejected: %s", tool_call.name, e)
            return _rejected(tool_call, str(e))
        except Exception as e:
            logger.error("[%s] not stored: %s", tool_call.name, type(e).__name__)
            return ToolResult(name=tool_call.name, result_str="Tool error: the proposal could not be stored.",
                              failed=True)
        return ToolResult(
            name=tool_call.name,
            result_str=(
                f"Tool note: Done. The proposal for project {stored.draft.slug} to {_CHANGE_DONE[tool_call.name]} is "
                "stored and is posted to the owner right after the answer, with what it changes and a button. "
                "Nothing has changed yet: the owner's click does it. The orchestrator tells the owner in one or two "
                "sentences what is proposed and why; a correction from the owner goes back to the projects specialist, "
                "whose new proposal replaces this one."),
            delivery_items=[DeliveryItem(type=PROJECT_DRAFT_DELIVERY, data=draft_data(stored.draft, stored.code))],
        )
    return handle


def make_propose_module_attach_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_module_detach_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_model_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_unbind_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_close_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_rename_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


def make_propose_mode_handler(propose: ProposeChange) -> LocalToolHandler:
    return _change_handler(propose)


_SUBPROJECT_WHAT = (
    "A subproject is a part of this project that needs the project's resources (its channel, its rules, its "
    "materials, this conversation) but is led another way: it has its own type, mode, Brief and state file, and lives "
    "in this channel. It is never a project of its own and has no parts of its own. The owner's press of the "
    "proposal is what makes the change: code opens a part at once, so it is in the project's list of parts from then "
    "on, and closes a part with its summary; the items move, and a new part's state file is written, when the "
    "project's session is next folded into its files. Nothing is moved or written by you. A project holds at most "
    f"{MAX_OPEN_SUBPROJECTS} open subprojects, and a part is closed for good only with the summary below. ")
_SUBPROJECT_MOVES = (
    "An item moves by its id: the ids of the project's own items are in the project's state the orchestrator's "
    "instruction carries, and get_project with the `subproject` argument shows those inside a part. "
    "Where it lands is fixed by code, never by you: an item keeps its kind of section (milestones, risks, waiting-fors, "
    "parked ideas, lessons, notes and the agent's agenda go to the same section of another goal; an area's topics go "
    "to a goal's notes, an area's ideas to a goal's parked ideas, and back). An item whose section has no home in the "
    "target's type is not moved: an area's recurring checks and spawned goals have none in a goal; a goal's milestones, "
    "risks, waiting-fors and lessons have none in an area. The owner sees such an item in the receipt as staying, "
    "with the reason, and the rest of the proposal goes on, so name it when it belongs with the part. Decisions in "
    "force, open questions, the handoff, registry records and notes files belong to the whole project and never move: "
    "naming one, an id that leads no line, or a move that would fill a section past its cap refuses the whole "
    "proposal, and the refusal lists each one to fix.")
_PURPOSE = (f"What the part is for, as one line of at most {SUBPROJECT_PURPOSE_MAX_CHARS} characters, in the owner's "
            "response language. It is the line the leading model reads for the part in every request of this project "
            "and the line the ranker of playbook moments reads in its tree of parts, and the owner sees it labelled as "
            "such in the receipt: name the work and its aim, not the type. No line break; a longer one is refused "
            "naming its length and the cap.")
_CHILD_TYPE = ("The built type whose shape fits the part's work, as the catalogue in your instructions describes it; "
               "it may differ from the project's own.")
_CHILD_BRIEF = ("The body of the part's owner-only section (leave the heading out), written as a Brief of the type is "
                "written for a new project: the fields of the starting shape the catalogue shows, with their names, in "
                "that order, each on its own line, the owner's wording where he gave it, '-' only where he said "
                "there is nothing. It is saved into the part's state file exactly as written. No line may start with "
                f"'## '. At most {BRIEF_MAX_CHARS} characters.")
_CHILD_MODE_REASON = ("Why this mode fits the part's work as the owner describes it now, by the tests the catalogue "
                      "gives for the type's modes. " + _REASON)
_SUMMARY = (f"Each of the three parts of a closing summary is one paragraph of at most {SUMMARY_FIELD_MAX_CHARS} "
            "characters, in the owner's response language, without line breaks. Together they are the closed part's "
            "record in the project: what the owner reads later to learn what became of it, and what the bot reads "
            "when he asks whether something was already done. The owner sees them in the receipt and writes them "
            "into the record by his press.")
_DONE = "What was done in the part, as it stands. " + _SUMMARY
_RESULT = "What came of it: the result the part produced, or why it produced none. " + _SUMMARY
_ENDING = "How it ended: the reason the part is closed now, in the owner's terms. " + _SUMMARY


def _moves_schema(target: str) -> Dict[str, Any]:
    return {"type": "array", "description": _SUBPROJECT_MOVES, "items": {"type": "object", "properties": {
        "item": {"type": "string", "description": "The id of the item to move, as it leads its line, for example T3."},
        "to": {"type": "string", "description": target},
    }, "required": ["item", "to"]}}


def _open_properties(types: Sequence[str], modes: Sequence[str]) -> Dict[str, Any]:
    return {
        "title": {"type": "string", "description": (
            f"What the owner calls the part, in his response language and his own words where he gave them: one line "
            f"of at most {TITLE_MAX_CHARS} characters, without backticks, '<' or '>'. No project of his, no other "
            "part of this project and not the project itself may already have it as a name.")},
        "aliases": {"type": "array", "items": {"type": "string"}, "description": (
            f"Other short names the owner uses for the part, at most {MAX_ALIASES}, each one line of at most "
            f"{ALIAS_MAX_CHARS} characters, none equal to a name already taken.")},
        "description": {"type": "string", "description": _PURPOSE},
        "type": {"type": "string", "enum": list(types), "description": _CHILD_TYPE},
        "mode": {"type": "string", "enum": list(modes), "description": (
            "The part's own mode, one of its type's modes, which need not be the project's. " + _MODE)},
        "mode_reason": {"type": "string", "description": _CHILD_MODE_REASON},
        "brief": {"type": "string", "description": _CHILD_BRIEF},
    }


def build_propose_subproject_declaration(types: Sequence[str], modes: Sequence[str]) -> Dict[str, Any]:
    """`types` and `modes` are the built types and the modes of them."""
    return {
        "name": PROPOSE_SUBPROJECT_TOOL,
        "description": (
            "Proposes opening one subproject of this channel's project, with the items it takes over. "
            + _SUBPROJECT_WHAT
            + "Propose one when the owner asks for a part, or when a piece of the work needs another type or mode than "
            "the project runs in. Propose it then without asking him first: the proposal posted with its button is how "
            "he is asked, and his press is his agreement. Read get_project first for the parts the project has; with "
            "`subproject` it gives a part's items, and the project's own item ids are in the project's state the "
            "orchestrator's instruction carries. It changes nothing by itself: code checks the proposal "
            "(the type is built and the mode is its own, the purpose is one short line, the names are free, the "
            "project has room for another open part, the moves are possible) and either refuses it with the reason, "
            "which you fix and propose again, or stores it and posts it to the owner after your answer, with the part, "
            "its purpose, its Brief, each move, each item that stays with the reason, and a button. A proposal he "
            "passed over is his answer; the same one is refused when made again. " + _SUBPROJECT_MOVES),
        "parameters": {"type": "object", "properties": {
            **_open_properties(types, modes),
            "moves": _moves_schema("`new` for the part this proposal opens, the id of an open subproject, or "
                                   "`project` for the project itself."),
            "reason": {"type": "string", "description": "Why the work needs this part. " + _REASON},
        }, "required": ["title", "description", "type", "mode", "mode_reason", "brief", "reason"]},
    }


def build_propose_restructure_declaration(types: Sequence[str], modes: Sequence[str]) -> Dict[str, Any]:
    """`types` and `modes` as `build_propose_subproject_declaration`."""
    open_properties = {"key": {"type": "string", "description": (
        "A short word that names this open inside the proposal, so a move can say `to` it; it is never stored.")},
        **_open_properties(types, modes),
        "replaces": {"type": "string", "description": (
            "The id of an open subproject this one replaces, when the part's type must change: a part keeps its "
            "type for good, so a different type is a new part that replaces the old. The replaced part must be "
            "closed in the same proposal, in closes; code records it as replaced, whatever outcome you give.")}}
    close_properties = {
        "subproject": {"type": "string", "description": "The id of the open subproject to close, for example S1."},
        "outcome": {"type": "string", "description": (
            "How it ended, one of its type's close statuses (a goal: reached or dropped; an area: closed), as the "
            "owner's words say; ignored, and recorded as replaced, for a part an open replaces.")},
        "done": {"type": "string", "description": _DONE},
        "result": {"type": "string", "description": _RESULT},
        "ending": {"type": "string", "description": _ENDING},
    }
    return {
        "name": PROPOSE_RESTRUCTURE_TOOL,
        "description": (
            "Proposes any mix of changes to this channel's project's subprojects in one proposal and one press: parts "
            "to open, parts to close with their summaries, and items to move between the project and its parts. "
            + _SUBPROJECT_WHAT
            + "Propose it when the owner asks to split the work into parts, to regroup it, or to retire parts, or when "
            "the work shows its parts need regrouping. Propose it then without asking him first: the proposal posted "
            "with its button is how he is asked, and his press is his agreement. Read get_project first, with "
            "`subproject` for each part you touch; the project's own item ids are in the project's state the "
            "orchestrator's instruction carries. It changes nothing by itself: code "
            "checks every part of the proposal as it does for a single open or close, and either refuses it with "
            "the reasons, which you fix and propose again, or stores it and posts it to the owner after your answer, "
            "with each part opened, each part closed with its summary, each move, each item that stays with the "
            "reason, and a button. " + _SUBPROJECT_MOVES),
        "parameters": {"type": "object", "properties": {
            "opens": {"type": "array", "items": {"type": "object", "properties": open_properties,
                                                 "required": ["key", "title", "description", "type", "mode",
                                                              "mode_reason", "brief"]},
                      "description": "The parts to open; leave the list out when none opens."},
            "closes": {"type": "array", "items": {"type": "object", "properties": close_properties,
                                                  "required": ["subproject", "outcome", "done", "result", "ending"]},
                       "description": "The parts to close, each with its summary; leave the list out when none closes."},
            "moves": _moves_schema("`project` for the project itself, the id of an open subproject that stays open, "
                                   "or the `key` of a part opened in this proposal."),
            "reason": {"type": "string", "description": "Why the work needs this change of its parts. " + _REASON},
        }, "required": ["reason"]},
    }


def build_propose_close_subproject_declaration() -> Dict[str, Any]:
    return {
        "name": PROPOSE_CLOSE_SUBPROJECT_TOOL,
        "description": (
            "Proposes closing one open subproject of this channel's project with its summary. " + _SUBPROJECT_WHAT
            + "Propose it when the owner says a part is finished or given up, or the work shows it is. Read the part "
            "with get_project (its `subproject` argument) first, so the summary says what its state shows. It "
            "changes nothing by itself: code checks the outcome against the part's type and stores the proposal, "
            "posted to the owner after your answer with the summary and a button. His press closes the part: it "
            "leaves the open list and its prompt line, its summary stays on the record, and its state file is "
            "folded one last time. Items still in it stay in its file; to carry some to the project or another part, "
            "use propose_restructure instead."),
        "parameters": {"type": "object", "properties": {
            "subproject": {"type": "string", "description": "The id of the open subproject to close, for example S1."},
            "outcome": {"type": "string", "description": (
                "How it ended, one of its type's close statuses (a goal: reached or dropped; an area: closed), as "
                "the owner's words say.")},
            "done": {"type": "string", "description": _DONE},
            "result": {"type": "string", "description": _RESULT},
            "ending": {"type": "string", "description": _ENDING},
            "reason": {"type": "string", "description": "Why the part is closed now. " + _REASON},
        }, "required": ["subproject", "outcome", "done", "result", "ending", "reason"]},
    }


_STRUCTURE_DONE = {
    PROPOSE_SUBPROJECT_TOOL: "open a subproject",
    PROPOSE_RESTRUCTURE_TOOL: "restructure its subprojects",
    PROPOSE_CLOSE_SUBPROJECT_TOOL: "close a subproject",
}
_STRUCTURE_TEXTS: Dict[str, Tuple[str, ...]] = {
    PROPOSE_SUBPROJECT_TOOL: ("title", "description", "type", "mode", "mode_reason", "brief", "reason"),
    PROPOSE_RESTRUCTURE_TOOL: ("reason",),
    PROPOSE_CLOSE_SUBPROJECT_TOOL: ("subproject", "outcome", "done", "result", "ending", "reason"),
}


def _objects(value: Any) -> bool:
    return value is None or (isinstance(value, list) and all(isinstance(v, dict) for v in value))


def make_structure_handler(propose: ProposeChange) -> LocalToolHandler:
    """The handler of a proposal about subprojects: the arguments' types, then the proposal."""
    async def handle(tool_call: ToolCall) -> ToolResult:
        args = tool_call.args or {}
        texts = _STRUCTURE_TEXTS[tool_call.name]
        if not all(isinstance(args.get(k), str) for k in texts):
            return _rejected(tool_call, f"{', '.join(texts)} must be text")
        aliases = args.get("aliases")
        if aliases is not None and not (isinstance(aliases, list) and all(isinstance(a, str) for a in aliases)):
            return _rejected(tool_call, "aliases must be a list of texts")
        if not all(_objects(args.get(k)) for k in ("opens", "closes", "moves")):
            return _rejected(tool_call, "opens, closes and moves must be lists of objects")
        try:
            stored = await propose(args)
        except ProjectDraftRejected as e:
            logger.info("[%s] rejected: %s", tool_call.name, e)
            return _rejected(tool_call, str(e))
        except Exception as e:
            logger.error("[%s] not stored: %s", tool_call.name, type(e).__name__)
            return ToolResult(name=tool_call.name, result_str="Tool error: the proposal could not be stored.",
                              failed=True)
        return ToolResult(
            name=tool_call.name,
            result_str=(
                f"Tool note: Done. The proposal for project {stored.draft.slug} to {_STRUCTURE_DONE[tool_call.name]} "
                "is stored and is posted to the owner right after the answer, with each part, each move, each item "
                "that stays and why, and a button. Nothing has changed yet. His press opens and closes the parts at "
                "once; the items move, and a new part's state file is written, at the project's next fold. The "
                "orchestrator tells the owner in one or two sentences "
                "what is proposed and why; a correction from the owner goes back to the projects specialist, whose "
                "new proposal replaces this one."),
            delivery_items=[DeliveryItem(type=PROJECT_DRAFT_DELIVERY, data=draft_data(stored.draft, stored.code))],
        )
    return handle


def _rejected(tool_call: ToolCall, line: str) -> ToolResult:
    return ToolResult(name=tool_call.name,
                      result_str=f"Tool note: proposal refused — {line}. Nothing was stored.", failed=True)


def declarations(place_kind: ProjectPlaceKind, types: Sequence[str], modules: Sequence[str],
                 providers: Sequence[str], efforts: Sequence[str], *, proposals: bool = True,
                 modes: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """The tools of a place: both reads everywhere a chat is (on a call and in a background run the list only); a new
    project in an unbound channel and the main chat; a bind in an unbound channel only; the changes of a project in
    its own channel only; a close and a rename in a project's channel and in the main chat; then the inbox: a send
    everywhere but an unbound channel, a withdrawal where the owner himself asks (not in a background run).
    `proposals` False (a main chat whose platform cannot post a proposal's button): the reads and the inbox only."""
    if place_kind in (ProjectPlaceKind.VOICE, ProjectPlaceKind.BACKGROUND):
        tools = [build_list_projects_declaration(place_kind), build_send_to_project_inbox_declaration(place_kind)]
        if place_kind is ProjectPlaceKind.VOICE:
            tools.append(build_withdraw_inbox_item_declaration())
        return tools
    if not proposals:
        tools = [build_get_project_declaration(place_kind), build_list_projects_declaration(place_kind, proposals)]
        if place_kind is ProjectPlaceKind.PRIMARY:
            tools.extend([build_send_to_project_inbox_declaration(place_kind), build_withdraw_inbox_item_declaration()])
        return tools
    tools = [build_get_project_declaration(place_kind), build_list_projects_declaration()]
    if place_kind in (ProjectPlaceKind.UNBOUND, ProjectPlaceKind.PRIMARY):
        tools.append(build_propose_new_project_declaration(place_kind, types, modules, providers, efforts, modes))
    if place_kind is ProjectPlaceKind.UNBOUND:
        tools.append(build_propose_bind_declaration())
    if place_kind is ProjectPlaceKind.PROJECT:
        tools.extend([build_propose_module_attach_declaration(modules), build_propose_module_detach_declaration(),
                      build_propose_model_declaration(providers, efforts), build_propose_mode_declaration(modes),
                      build_propose_subproject_declaration(types, modes),
                      build_propose_restructure_declaration(types, modes),
                      build_propose_close_subproject_declaration(), build_propose_unbind_declaration()])
    if place_kind in (ProjectPlaceKind.PROJECT, ProjectPlaceKind.PRIMARY):
        tools.extend([build_propose_close_declaration(place_kind), build_propose_rename_declaration(place_kind)])
        tools.extend([build_send_to_project_inbox_declaration(place_kind), build_withdraw_inbox_item_declaration()])
    return tools
