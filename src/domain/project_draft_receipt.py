"""What the owner is shown for a project draft (`domain.project_draft`; decision `project_owner_texts_by_draft.md`).

Shared by every kind: the delivery item type, the Save button (`PROJECT_DRAFT_SAVE_KIND`, one binding for every
kind), the command and the answers of a save. Kind-specific: the notice `render` builds and the button's label
(`button_label`): for the owner-text kinds (`brief`, `rules`) the text as the file and «Save»; for a new project
(`create`) its Brief as the file, then its name, type, mode, modules and model each with the reason, the model with its cost
class and its ratio to the owner's main setting, its other names and its description, and «Create project here» or
«Create without a channel»; for a bind (`bind`) no file, the project and the reason, and «Bind here». The changes of a
project have no file either: a module attached (`attach`, «Add module»), a module removed with what stays and what goes
(`detach`, «Remove module»), another model with its cost, the trade-off and the one-time cost of the switch (`model`,
«Switch», and «Switch and start fresh» when the proposal offers it: a second option on the same message, `option_id`),
the channel unbound (`unbind`, «Unbind»), the project closed with its outcome and what stays and what changes
(`archive`, «Close project»), its new title and aliases with what stays, and its new description when the proposal
changes it (`rename`, «Rename»), the mode the work runs in from now on (`mode`, «Set mode»); a bind of a closed project is shown as its reopen («Reopen here»). A notice names the project as the owner knows it: its title, then its id (`display_name`). Every kind but the owner texts answers its own save (the
`$project` replies of what it did) and carries that answer on the save's result or on its refusal (`saved_answer`,
`refusal_answer`).

The draft is shown the way an external task's held text is (`external_task_receipt`): a literal notice whose FILE is
the exact new text, byte for byte (`domain.literal_notice`), with a message naming the project, the part and the
draft's reason; then the save command alone, `$project save <code>`, the easiest thing to paste back. On a platform
with buttons (`SAVE_BUTTON_PLATFORMS`, Slack) the command message is an interactive message whose one option is a
«Save» button: the binding names the project (`PROJECT_DRAFT_SAVE_KIND`, the slug), the option id is the code, so a
click ends in the same save as the pasted command. The owner never saves text they were not shown: the caller sends
the command only after the notice was posted.

Public interface:
    PROJECT_DRAFT_DELIVERY                                       the `DeliveryItem.type` of a draft made on a turn
    PROJECT_DRAFT_SAVE_KIND                                      the binding kind of the Save button
    SAVE_BUTTON_PLATFORMS                                        where the command message carries the button
    SAVE_COMMAND                                                 the command word pair
    draft_data(draft, code) -> dict                              the item's `data`
    part_label(data, strings) -> str                             "section Brief" / "rules (rules.md)", localized
    render(data, strings) -> (LiteralNotice, command)            the notice and the command text
    button_label(kind, has_channel) -> UIMessage                 the button's label of a kind
    save_button_message(slug, code, label, fresh_label) -> InteractiveMessage   the command message with its buttons
    option_id(code, option) / split_option(option_id)          a button's id: the code, or the code and an option
    saved_reply(draft) -> ProjectReply                           the answer of an owner text's save that wrote
    refusal_reply(refusal, draft) -> ProjectReply                the answer of a refused save
    saved_answer(saved) -> ProjectReply                          the answer of any save that wrote
    refusal_answer(refused) -> ProjectReply                      the answer of any refused save
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Final, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from .exceptions import ProjectDraftRefused
from .interactive_binding import InteractiveBinding
from .interactive_message import InteractiveMessage
from .interactive_option import InteractiveOption
from .literal_notice import LiteralNotice, render_literal_notice
from .project import AttachedModule, ProjectExecutionSetting
from .project_command import ProjectReply
from .project_cost_table import CostClass, render_ratio
from .project_draft import (
    FRESH_START,
    SAVE_OPTIONS,
    DraftOrigin,
    ProjectDraft,
    ProjectDraftKind,
    ProjectDraftSaved,
    SaveRefusal,
)
from .project_owner_text import OwnerTextPayload
from .project_proposal import (
    ArchivePayload,
    BindPayload,
    ModePayload,
    ModelPayload,
    ModulePayload,
    NewProjectPayload,
    RenamePayload,
    StructurePayload,
    UnbindPayload,
)
from .project_names import display_name
from .ui_messages import UIMessage

PROJECT_DRAFT_DELIVERY: Final[str] = "project_draft"
PROJECT_DRAFT_SAVE_KIND: Final[str] = "project_draft_save"
SAVE_BUTTON_PLATFORMS: Final[FrozenSet[str]] = frozenset({"slack"})
SAVE_COMMAND: Final[str] = "$project save"

Strings = Callable[[UIMessage], str]


def render_module(module: AttachedModule) -> str:
    """A module in the `$project` grammar's own form: `name` or `name:k=v,k=v1,v2`."""
    if not module.params:
        return module.name
    items = [f"{key}={','.join(value) if isinstance(value, list) else value}" for key, value in module.params.items()]
    return f"{module.name}:" + ",".join(items)


def render_model(setting: ProjectExecutionSetting) -> str:
    """`provider · tier[ · pinned model][ · thinking]`."""
    parts = [setting.provider, setting.tier.value]
    if setting.model:
        parts.append(setting.model)
    if setting.thinking_effort:
        parts.append(setting.thinking_effort)
    return " · ".join(parts)


def draft_data(draft: ProjectDraft, code: str, heading: str = "") -> Dict[str, Any]:
    """The data the notice and the command are built from: the project, the kind, who drafted it, the reason, the code
    and the kind's payload (an owner text: the text and the section heading; a new project: its Brief as the text, the
    type's Brief `heading`, its type, modules, model, cost and reasons, and whether it binds a channel)."""
    data: Dict[str, Any] = {"slug": draft.slug, "kind": draft.kind.value, "origin": draft.origin.value,
                            "reason": draft.reason, "code": code, **({"title": draft.title} if draft.title else {})}
    payload = draft.payload
    if isinstance(payload, OwnerTextPayload):
        data.update(text=payload.text, heading=payload.heading)
    elif isinstance(payload, NewProjectPayload):
        data.update(text=payload.brief, heading=heading, project_type=payload.project_type,
                    modules=[render_module(m) for m in payload.modules], model=render_model(payload.execution),
                    cost_class=payload.cost_class, ratio=payload.ratio, type_reason=payload.type_reason,
                    modules_reason=payload.modules_reason, model_reason=payload.model_reason,
                    channel=payload.channel is not None, **({"aliases": list(payload.aliases)} if payload.aliases else {}),
                    **({"mode": payload.mode, "mode_reason": payload.mode_reason or ""} if payload.mode else {}),
                    **({"description": payload.description} if payload.description else {}))
    elif isinstance(payload, ModulePayload):
        data.update(text="", module=render_module(payload.module), files=list(payload.files),
                    sections=list(payload.sections))
    elif isinstance(payload, ModelPayload):
        data.update(text="", model=render_model(payload.execution), current=render_model(payload.previous),
                    cost_class=payload.cost_class, ratio=payload.ratio, trade_off=payload.trade_off,
                    fresh=payload.fresh_offered)
    elif isinstance(payload, ModePayload):
        data.update(text="", channel=True, mode=payload.mode, current=payload.previous or "",
                    **({"subproject": payload.subproject} if payload.subproject else {}))
    elif isinstance(payload, StructurePayload):
        data.update(text="", channel=True, opens=[o.model_dump(mode="json") for o in payload.opens],
                    closes=[c.model_dump(mode="json") for c in payload.closes],
                    moves=[m.model_dump(mode="json") for m in payload.moves],
                    stays=[st.model_dump(mode="json") for st in payload.stays])
    elif isinstance(payload, BindPayload):
        data.update(text="", channel=True, reopens=payload.reopens)
    elif isinstance(payload, UnbindPayload):
        data.update(text="", channel=True)
    elif isinstance(payload, ArchivePayload):
        data.update(text="", channel=True, outcome=payload.outcome,
                    **({"closes": [c.model_dump(mode="json") for c in payload.subproject_closes]}
                       if payload.subproject_closes else {}))
    elif isinstance(payload, RenamePayload):
        data.update(text="", channel=payload.channel_id is not None, new_title=payload.title,
                    aliases=list(payload.aliases),
                    **({"subproject": payload.subproject} if payload.subproject else {}),
                    **({"description": payload.description}
                       if payload.description and payload.description != payload.previous_description else {}))
    return data


def _project(data: Mapping[str, Any]) -> str:
    """The project as the owner knows it (`display_name`): its title, then its id; its id alone without a title."""
    title = data.get("title")
    return display_name(str(data.get("slug") or ""), str(title) if title else None)


def part_label(data: Mapping[str, Any], strings: Strings) -> str:
    """The part a draft replaces, as the owner reads it."""
    if data.get("kind") == ProjectDraftKind.RULES.value:
        return strings(UIMessage.PROJECT_TEXT_PART_RULES)
    return strings(UIMessage.PROJECT_TEXT_PART_BRIEF).format(heading=data.get("heading") or "")


_COSTS: Mapping[str, UIMessage] = {
    CostClass.LOW.value: UIMessage.PROJECT_COST_LOW, CostClass.MEDIUM.value: UIMessage.PROJECT_COST_MEDIUM,
    CostClass.HIGH.value: UIMessage.PROJECT_COST_HIGH, CostClass.VERY_HIGH.value: UIMessage.PROJECT_COST_VERY_HIGH,
}


def _file_name(slug: str, name: str) -> str:
    return f"{re.sub(r'[^a-z0-9-]', '', slug) or 'project'}-{name}.md"


def _render_create(data: Mapping[str, Any], strings: Strings) -> LiteralNotice:
    slug = str(data.get("slug") or "")
    header_message = UIMessage.PROJECT_NEW_DRAFT_HERE if data.get("channel") else UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL
    header = strings(header_message).format(slug=slug, project=_project(data), heading=str(data.get("heading") or ""))
    modules = ", ".join(str(m) for m in data.get("modules") or []) or strings(UIMessage.PROJECT_NEW_MODULES_NONE)
    ratio = data.get("ratio")
    lines: List[str] = [
        strings(UIMessage.PROJECT_NEW_TYPE_LINE).format(type=str(data.get("project_type") or ""),
                                                        reason=str(data.get("type_reason") or "")),
        *([strings(UIMessage.PROJECT_NEW_MODE_LINE).format(mode=str(data["mode"]),
                                                           reason=str(data.get("mode_reason") or ""))]
          if data.get("mode") else []),
        strings(UIMessage.PROJECT_NEW_MODULES_LINE).format(modules=modules,
                                                           reason=str(data.get("modules_reason") or "")),
        strings(UIMessage.PROJECT_NEW_MODEL_LINE).format(
            model=str(data.get("model") or ""),
            cost=strings(_COSTS.get(str(data.get("cost_class")), UIMessage.PROJECT_COST_UNKNOWN)),
            ratio=(strings(UIMessage.PROJECT_RATIO_CLAUSE).format(ratio=render_ratio(float(ratio)))
                   if isinstance(ratio, (int, float)) else ""),     # an unknown ratio: no clause
            reason=str(data.get("model_reason") or "")),
    ]
    if data.get("aliases"):
        lines.append(strings(UIMessage.PROJECT_NEW_ALIASES_LINE).format(
            aliases=", ".join(str(a) for a in data.get("aliases") or [])))
    lines.extend(_description(data, strings))
    filename = _file_name(slug, "brief")
    return render_literal_notice(header, str(data.get("text") or ""), filename=filename, title=filename, lines=lines)


def _description(data: Mapping[str, Any], strings: Strings) -> List[str]:
    """The description's line when the draft shows one (a new project's, a rename's new one), else none."""
    description = data.get("description")
    return [strings(UIMessage.PROJECT_DESCRIPTION_LINE).format(description=str(description))] if description else []


def _render_bind(data: Mapping[str, Any], strings: Strings) -> LiteralNotice:
    message = UIMessage.PROJECT_REOPEN_DRAFT if data.get("reopens") else UIMessage.PROJECT_BIND_DRAFT
    header = strings(message).format(slug=str(data.get("slug") or ""), project=_project(data),
                                     reason=str(data.get("reason") or ""))
    return render_literal_notice(header, "", filename="", title="")


def _no_file(template: str, lines: Sequence[str] = (), **fields: str) -> LiteralNotice:
    """A notice with no file: the template's lines, each formatted on its own (a field's text never splits a line or
    merges two), then `lines`."""
    first, *rest = [line.format(**fields) for line in template.split("\n")]
    return render_literal_notice(first, "", filename="", title="", lines=[*rest, *lines])


def _listed(items: Any, strings: Strings) -> str:
    names = [f"`{item}`" for item in items or []]
    return ", ".join(names) or strings(UIMessage.PROJECT_NEW_MODULES_NONE)


def _render_change(data: Mapping[str, Any], strings: Strings) -> LiteralNotice:
    kind = data.get("kind")
    if kind in _STRUCTURE_KINDS:
        return _render_structure(data, strings)
    fields = {"slug": str(data.get("slug") or ""), "project": _project(data), "reason": str(data.get("reason") or ""),
              "module": str(data.get("module") or ""), "outcome": str(data.get("outcome") or "")}
    if kind == ProjectDraftKind.ATTACH.value:
        return _no_file(strings(UIMessage.PROJECT_ATTACH_DRAFT), **fields)
    if kind == ProjectDraftKind.DETACH.value:
        return _no_file(strings(UIMessage.PROJECT_DETACH_DRAFT), files=_listed(data.get("files"), strings),
                        sections=_listed(data.get("sections"), strings), **fields)
    if kind == ProjectDraftKind.MODEL.value:
        ratio = data.get("ratio")
        fresh = [strings(UIMessage.PROJECT_MODEL_FRESH_LINE)] if data.get("fresh") else []
        return _no_file(strings(UIMessage.PROJECT_MODEL_DRAFT), fresh, model=str(data.get("model") or ""),
                        current=str(data.get("current") or ""),
                        cost=strings(_COSTS.get(str(data.get("cost_class")), UIMessage.PROJECT_COST_UNKNOWN)),
                        ratio=(strings(UIMessage.PROJECT_RATIO_CLAUSE).format(ratio=render_ratio(float(ratio)))
                               if isinstance(ratio, (int, float)) else ""),     # an unknown ratio: no clause
                        trade_off=str(data.get("trade_off") or ""), **fields)
    if kind == ProjectDraftKind.ARCHIVE.value and data.get("closes"):
        # The close of a project with open subprojects shows each part's close and summary after the header line.
        first, *rest = [line.format(**fields) for line in strings(UIMessage.PROJECT_CLOSE_DRAFT).split("\n")]
        return render_literal_notice(first, "", filename="", title="", lines=[*_close_lines(data, strings), *rest])
    if kind == ProjectDraftKind.ARCHIVE.value:
        return _no_file(strings(UIMessage.PROJECT_CLOSE_DRAFT), **fields)
    if kind == ProjectDraftKind.MODE.value and data.get("subproject"):
        return _no_file(strings(UIMessage.PROJECT_SUBPROJECT_MODE_DRAFT), mode=str(data.get("mode") or ""),
                        current=str(data.get("current") or ""), subproject=str(data["subproject"]), **fields)
    if kind == ProjectDraftKind.MODE.value:
        # One text per case: a change from the mode in force, or the first mode of a project made before modes.
        current = str(data.get("current") or "")
        if not current:
            return _no_file(strings(UIMessage.PROJECT_MODE_DRAFT_FIRST), mode=str(data.get("mode") or ""), **fields)
        return _no_file(strings(UIMessage.PROJECT_MODE_DRAFT), mode=str(data.get("mode") or ""), current=current,
                        **fields)
    if kind == ProjectDraftKind.RENAME.value and data.get("subproject"):
        aliases = ", ".join(str(a) for a in data.get("aliases") or []) or strings(UIMessage.PROJECT_NEW_MODULES_NONE)
        first, *rest = [line.format(title=str(data.get("new_title") or ""), aliases=aliases,
                                    subproject=str(data["subproject"]), **fields)
                        for line in strings(UIMessage.PROJECT_SUBPROJECT_RENAME_DRAFT).split("\n")]
        return render_literal_notice(first, "", filename="", title="", lines=[*_description(data, strings), *rest])
    if kind == ProjectDraftKind.RENAME.value:
        aliases = ", ".join(str(a) for a in data.get("aliases") or []) or strings(UIMessage.PROJECT_NEW_MODULES_NONE)
        # The new description, when the proposal changes it, follows the new names, before what stays.
        first, *rest = [line.format(title=str(data.get("new_title") or ""), aliases=aliases, **fields)
                        for line in strings(UIMessage.PROJECT_RENAME_DRAFT).split("\n")]
        return render_literal_notice(first, "", filename="", title="", lines=[*_description(data, strings), *rest])
    return _no_file(strings(UIMessage.PROJECT_UNBIND_DRAFT), **fields)


def _close_lines(data: Mapping[str, Any], strings: Strings) -> List[str]:
    """The lines of each subproject close of a draft: its id and outcome, then the three parts of its summary."""
    lines: List[str] = []
    for close in data.get("closes") or []:
        summary = close["summary"]
        lines.extend(line.format(id=close["id"], outcome=close["outcome"], done=summary["done"],
                                 result=summary["result"], ending=summary["ending"])
                     for line in strings(UIMessage.PROJECT_STRUCTURE_CLOSE_LINE).split("\n"))
    return lines


def _render_structure(data: Mapping[str, Any], strings: Strings) -> LiteralNotice:
    """The notice of a change of subprojects: per child opened its id, title, type, mode and why, its purpose under a
    label that says it is the one short line the bot sees for the part, then its Brief; per close the outcome and the
    three summary lines; per move the item line and where it goes; per item that stays why. The header and the footer
    are one message of two lines."""
    kind = str(data.get("kind") or "")
    header, *footer = [line.format(project=_project(data), reason=str(data.get("reason") or ""),
                                   button=strings(_LABELS[kind]))
                       for line in strings(UIMessage.PROJECT_STRUCTURE_DRAFT).split("\n")]
    lines: List[str] = []
    for spec in data.get("opens") or []:
        what = f"{spec['template']}, {spec['mode']}" if spec.get("mode") else str(spec["template"])
        why = f" — {spec['mode_reason']}" if spec.get("mode_reason") else ""
        lines.append(strings(UIMessage.PROJECT_STRUCTURE_OPEN_LINE).format(
            id=spec["id"], title=spec["title"], kind=what, reason=why))
        lines.append(strings(UIMessage.PROJECT_STRUCTURE_PURPOSE_LINE).format(purpose=spec["description"]))
        lines.append(strings(UIMessage.PROJECT_STRUCTURE_BRIEF_LINE).format(brief=spec["brief"]))
    lines.extend(_close_lines(data, strings))
    whole = strings(UIMessage.PROJECT_STRUCTURE_THE_PROJECT)
    for move in data.get("moves") or []:
        lines.append(strings(UIMessage.PROJECT_STRUCTURE_MOVE_LINE).format(line=move["line"],
                                                                           target=move["target"] or whole))
    for stay in data.get("stays") or []:
        lines.append(strings(UIMessage.PROJECT_STRUCTURE_STAY_LINE).format(line=stay["item"], reason=stay["reason"]))
    return render_literal_notice(header, "", filename="", title="", lines=[*lines, *footer])


_STRUCTURE_KINDS: FrozenSet[str] = frozenset(k.value for k in (ProjectDraftKind.SUBPROJECT,
                                                                ProjectDraftKind.RESTRUCTURE,
                                                                ProjectDraftKind.CLOSE_SUBPROJECT))
_CHANGES: FrozenSet[str] = frozenset(k.value for k in (ProjectDraftKind.ATTACH, ProjectDraftKind.DETACH,
                                                        ProjectDraftKind.MODEL, ProjectDraftKind.UNBIND,
                                                        ProjectDraftKind.ARCHIVE, ProjectDraftKind.RENAME,
                                                        ProjectDraftKind.MODE)) | _STRUCTURE_KINDS


def render(data: Mapping[str, Any], strings: Strings) -> Tuple[LiteralNotice, str]:
    """The literal notice (the file holds the text unchanged; the message the header and the reason line; a bind has
    no file: its notice's text is empty) and the command as it is posted, in backticks."""
    command = f"`{SAVE_COMMAND} {data.get('code')}`"
    if data.get("kind") == ProjectDraftKind.CREATE.value:
        return _render_create(data, strings), command
    if data.get("kind") == ProjectDraftKind.BIND.value:
        return _render_bind(data, strings), command
    if data.get("kind") in _CHANGES:
        return _render_change(data, strings), command
    slug = str(data.get("slug") or "")
    header_message = (UIMessage.PROJECT_TEXT_DRAFT_FOLD if data.get("origin") == DraftOrigin.FOLD.value
                      else UIMessage.PROJECT_TEXT_DRAFT_TURN)
    part = part_label(data, strings)
    header = strings(header_message).format(slug=slug, part=part)
    reason = strings(UIMessage.PROJECT_TEXT_REASON_LINE).format(reason=str(data.get("reason") or ""))
    name = "rules" if data.get("kind") == ProjectDraftKind.RULES.value else "brief"
    filename = _file_name(slug, name)
    notice = render_literal_notice(header, str(data.get("text") or ""), filename=filename, title=filename,
                                   lines=[reason])
    return notice, command


_LABELS: Mapping[str, UIMessage] = {
    ProjectDraftKind.BIND.value: UIMessage.PROJECT_BIND_HERE_BUTTON,
    ProjectDraftKind.ATTACH.value: UIMessage.PROJECT_ATTACH_BUTTON,
    ProjectDraftKind.DETACH.value: UIMessage.PROJECT_DETACH_BUTTON,
    ProjectDraftKind.MODEL.value: UIMessage.PROJECT_SWITCH_BUTTON,
    ProjectDraftKind.UNBIND.value: UIMessage.PROJECT_UNBIND_BUTTON,
    ProjectDraftKind.ARCHIVE.value: UIMessage.PROJECT_CLOSE_BUTTON,
    ProjectDraftKind.RENAME.value: UIMessage.PROJECT_RENAME_BUTTON,
    ProjectDraftKind.MODE.value: UIMessage.PROJECT_MODE_BUTTON,
    ProjectDraftKind.SUBPROJECT.value: UIMessage.PROJECT_SUBPROJECT_BUTTON,
    ProjectDraftKind.RESTRUCTURE.value: UIMessage.PROJECT_RESTRUCTURE_BUTTON,
    ProjectDraftKind.CLOSE_SUBPROJECT.value: UIMessage.PROJECT_CLOSE_SUBPROJECT_BUTTON,
}


def button_label(kind: Optional[str], has_channel: bool = True, reopens: bool = False) -> UIMessage:
    """The label of a draft's button: «Create project here» / «Create without a channel» for a new project,
    «Bind here» («Reopen here» for a closed project), «Add module», «Remove module», «Switch», «Unbind»,
    «Close project», «Rename», «Set mode» by kind, «Save» for an owner text (and for a draft no longer found)."""
    if kind == ProjectDraftKind.CREATE.value:
        return UIMessage.PROJECT_CREATE_HERE_BUTTON if has_channel else UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON
    if kind == ProjectDraftKind.BIND.value and reopens:
        return UIMessage.PROJECT_REOPEN_BUTTON
    return _LABELS.get(kind or "", UIMessage.PROJECT_DRAFT_SAVE_BUTTON)


def fresh_offered(draft: Optional[ProjectDraft]) -> bool:
    """Whether a stored draft's message carries the second button «Switch and start fresh»."""
    return draft is not None and isinstance(draft.payload, ModelPayload) and draft.payload.fresh_offered


_OPTION_SEPARATOR = "."


def option_id(code: str, option: Optional[str] = None) -> str:
    """A button's id: the code for the plain save, `code.option` for an option of the kind (`SAVE_OPTIONS`)."""
    return code if option is None else f"{code}{_OPTION_SEPARATOR}{option}"


def split_option(value: str) -> Tuple[str, Optional[str]]:
    """`(code, option or None)` of a button's id (`option_id`)."""
    code, _, option = value.partition(_OPTION_SEPARATOR)
    return code, option or None


def option_allowed(kind: ProjectDraftKind, option: Optional[str]) -> bool:
    """Whether a save of a draft of `kind` may carry `option` (None: the plain save, always)."""
    return option is None or option in SAVE_OPTIONS.get(kind, frozenset())


def draft_button_label(draft: Optional[ProjectDraft]) -> UIMessage:
    """`button_label` of a stored draft (None: «Save»)."""
    if draft is None:
        return UIMessage.PROJECT_DRAFT_SAVE_BUTTON
    payload = draft.payload
    return button_label(draft.kind.value, not isinstance(payload, NewProjectPayload) or payload.channel is not None,
                        isinstance(payload, BindPayload) and payload.reopens)


_OWNER_SEPARATOR = ":"      # a slug never holds it; an owner's platform id is refused when it does


def draft_binding_id(slug: str, owner: Optional[str] = None) -> str:
    """The button binding's id: `<owner>:<slug>` when the asking owner's platform id is known, else the bare slug (a
    button posted before the id was carried). Raises ValueError for an owner id that holds a colon or whitespace."""
    if owner is None:
        return slug
    if not owner or _OWNER_SEPARATOR in owner or any(ch.isspace() for ch in owner):
        raise ValueError("the owner's platform user id must be one word without a colon")
    return f"{owner}{_OWNER_SEPARATOR}{slug}"


def parse_draft_binding_id(value: str) -> Tuple[Optional[str], str]:
    """The owner (None for a bare-slug binding) and the slug of a `draft_binding_id`."""
    owner, separator, slug = (value or "").partition(_OWNER_SEPARATOR)
    return (owner, slug) if separator and owner else (None, value)


def save_button_message(slug: str, code: str, label: str, fresh_label: Optional[str] = None,
                        owner: Optional[str] = None) -> InteractiveMessage:
    """The command message as an interactive message: the prompt is the command exactly as `render` returns it, the
    first option is the button (`label`) whose id is the code, a second one (`fresh_label`, when given) saves with the
    option `fresh` (`option_id`), and the binding names the project and, when `owner` is given, the asking owner's platform id. Raises ValueError for a slug or a code the
    mechanism cannot carry."""
    options = [InteractiveOption(id=code, label=label)]
    if fresh_label is not None:
        options.append(InteractiveOption(id=option_id(code, FRESH_START), label=fresh_label))
    return InteractiveMessage(
        prompt=f"`{SAVE_COMMAND} {code}`",
        options=tuple(options),
        binding=InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=draft_binding_id(slug, owner)),
        min_options=1,
    )


_REFUSALS: Mapping[SaveRefusal, UIMessage] = {
    SaveRefusal.NOT_FOUND: UIMessage.PROJECT_DRAFT_NOT_FOUND, SaveRefusal.NO_PROJECT: UIMessage.PROJECT_TEXT_NO_PROJECT,
    SaveRefusal.STALE: UIMessage.PROJECT_TEXT_STALE, SaveRefusal.REJECTED: UIMessage.PROJECT_DRAFT_REJECTED,
    SaveRefusal.UNAVAILABLE: UIMessage.PROJECT_DRAFT_UNAVAILABLE,
}


def _part(draft: ProjectDraft) -> ProjectReply:
    if draft.kind is ProjectDraftKind.RULES:
        return ProjectReply.of(UIMessage.PROJECT_TEXT_PART_RULES)
    heading = draft.payload.heading if isinstance(draft.payload, OwnerTextPayload) else ""
    return ProjectReply.of(UIMessage.PROJECT_TEXT_PART_BRIEF, heading=heading)


def saved_reply(draft: ProjectDraft) -> ProjectReply:
    """The answer to a save that wrote, by the click and by the command alike."""
    return ProjectReply.of(UIMessage.PROJECT_TEXT_SAVED, slug=draft.slug, part=_part(draft))


def refusal_reply(refusal: SaveRefusal, draft: Optional[ProjectDraft]) -> ProjectReply:
    """The answer to a refused save, by the click and by the command alike (a refusal with no draft names nothing)."""
    if draft is None:
        return ProjectReply.of(_REFUSALS[refusal], slug="", part="")
    if draft.kind not in (ProjectDraftKind.BRIEF, ProjectDraftKind.RULES):
        message = {SaveRefusal.STALE: UIMessage.PROJECT_PROPOSAL_STALE,
                   SaveRefusal.NO_PROJECT: UIMessage.PROJECT_PROPOSAL_NO_PROJECT}.get(refusal, _REFUSALS[refusal])
        return ProjectReply.of(message, slug=draft.slug, part="")
    return ProjectReply.of(_REFUSALS[refusal], slug=draft.slug, part=_part(draft))


def saved_answer(saved: ProjectDraftSaved) -> ProjectReply:
    """The answer to any save that wrote: the kind's own reply when it carries one, else `saved_reply`."""
    if saved.reply is not None:
        return saved.reply
    return saved_reply(saved.draft)


def refusal_answer(refused: ProjectDraftRefused) -> ProjectReply:
    """The answer to any refused save: the kind's own reply when the refusal carries one, else `refusal_reply`."""
    if isinstance(refused.reply, ProjectReply):
        return refused.reply
    return refusal_reply(refused.reason, refused.draft)
