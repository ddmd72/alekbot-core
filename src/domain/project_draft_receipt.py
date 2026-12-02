"""What the owner is shown for a project draft (`domain.project_draft`; decision `project_owner_texts_by_draft.md`).

Shared by every kind: the delivery item type, the Save button (`PROJECT_DRAFT_SAVE_KIND`, one binding for every
kind), the command and the answers of a save. Kind-specific: the notice `render` builds and the button's label
(`button_label`): for the owner-text kinds (`brief`, `rules`) the text as the file and «Save»; for a new project
(`create`) its Brief as the file, then its name, type, modules and model each with the reason, the model with its cost
class and its ratio to the owner's main setting, and «Create project here» or «Create without a channel»; for a bind
(`bind`) no file, the project and the reason, and «Bind here». A kind that answers its own save (`create`, `bind`:
the `$project` replies of the creation or the bind) carries that answer on the save's result or on its refusal
(`saved_answer`, `refusal_answer`).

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
    save_button_message(slug, code, label) -> InteractiveMessage the command message with the button
    saved_reply(outcome, draft) -> ProjectReply                  the answer of an owner text's save that wrote
    refusal_reply(refusal, draft) -> ProjectReply                the answer of a refused save
    saved_answer(saved) -> ProjectReply                          the answer of any save that wrote
    refusal_answer(refused) -> ProjectReply                      the answer of any refused save
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Final, FrozenSet, List, Mapping, Optional, Tuple

from .exceptions import ProjectDraftRefused
from .interactive_binding import InteractiveBinding
from .interactive_message import InteractiveMessage
from .interactive_option import InteractiveOption
from .literal_notice import LiteralNotice, render_literal_notice
from .project import AttachedModule, ProjectExecutionSetting
from .project_command import ProjectReply
from .project_cost_table import CostClass, render_ratio
from .project_draft import (
    DraftOrigin,
    ProjectDraft,
    ProjectDraftKind,
    ProjectDraftSaved,
    SaveOutcome,
    SaveRefusal,
)
from .project_owner_text import OwnerTextPayload
from .project_proposal import BindPayload, NewProjectPayload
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
    """`provider · tier[ · thinking]`."""
    parts = [setting.provider, setting.tier.value]
    if setting.thinking_effort:
        parts.append(setting.thinking_effort)
    return " · ".join(parts)


def draft_data(draft: ProjectDraft, code: str, heading: str = "") -> Dict[str, Any]:
    """The data the notice and the command are built from: the project, the kind, who drafted it, the reason, the code
    and the kind's payload (an owner text: the text and the section heading; a new project: its Brief as the text, the
    type's Brief `heading`, its type, modules, model, cost and reasons, and whether it binds a channel)."""
    data: Dict[str, Any] = {"slug": draft.slug, "kind": draft.kind.value, "origin": draft.origin.value,
                            "reason": draft.reason, "code": code}
    payload = draft.payload
    if isinstance(payload, OwnerTextPayload):
        data.update(text=payload.text, heading=payload.heading)
    elif isinstance(payload, NewProjectPayload):
        data.update(text=payload.brief, heading=heading, project_type=payload.project_type,
                    modules=[render_module(m) for m in payload.modules], model=render_model(payload.execution),
                    cost_class=payload.cost_class, ratio=payload.ratio, type_reason=payload.type_reason,
                    modules_reason=payload.modules_reason, model_reason=payload.model_reason,
                    channel=payload.channel is not None)
    elif isinstance(payload, BindPayload):
        data.update(text="", channel=True)
    return data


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
    header = strings(header_message).format(slug=slug, heading=str(data.get("heading") or ""))
    modules = ", ".join(str(m) for m in data.get("modules") or []) or strings(UIMessage.PROJECT_NEW_MODULES_NONE)
    ratio = data.get("ratio")
    lines: List[str] = [
        strings(UIMessage.PROJECT_NEW_TYPE_LINE).format(type=str(data.get("project_type") or ""),
                                                        reason=str(data.get("type_reason") or "")),
        strings(UIMessage.PROJECT_NEW_MODULES_LINE).format(modules=modules,
                                                           reason=str(data.get("modules_reason") or "")),
        strings(UIMessage.PROJECT_NEW_MODEL_LINE).format(
            model=str(data.get("model") or ""),
            cost=strings(_COSTS.get(str(data.get("cost_class")), UIMessage.PROJECT_COST_UNKNOWN)),
            ratio=render_ratio(float(ratio)) if isinstance(ratio, (int, float)) else "?",
            reason=str(data.get("model_reason") or "")),
    ]
    filename = _file_name(slug, "brief")
    return render_literal_notice(header, str(data.get("text") or ""), filename=filename, title=filename, lines=lines)


def _render_bind(data: Mapping[str, Any], strings: Strings) -> LiteralNotice:
    header = strings(UIMessage.PROJECT_BIND_DRAFT).format(slug=str(data.get("slug") or ""),
                                                          reason=str(data.get("reason") or ""))
    return render_literal_notice(header, "", filename="", title="")


def render(data: Mapping[str, Any], strings: Strings) -> Tuple[LiteralNotice, str]:
    """The literal notice (the file holds the text unchanged; the message the header and the reason line; a bind has
    no file: its notice's text is empty) and the command as it is posted, in backticks."""
    command = f"`{SAVE_COMMAND} {data.get('code')}`"
    if data.get("kind") == ProjectDraftKind.CREATE.value:
        return _render_create(data, strings), command
    if data.get("kind") == ProjectDraftKind.BIND.value:
        return _render_bind(data, strings), command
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


def button_label(kind: Optional[str], has_channel: bool = True) -> UIMessage:
    """The label of a draft's button: «Create project here» / «Create without a channel» for a new project, «Bind
    here» for a bind, «Save» for an owner text (and for a draft no longer found)."""
    if kind == ProjectDraftKind.CREATE.value:
        return UIMessage.PROJECT_CREATE_HERE_BUTTON if has_channel else UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON
    if kind == ProjectDraftKind.BIND.value:
        return UIMessage.PROJECT_BIND_HERE_BUTTON
    return UIMessage.PROJECT_DRAFT_SAVE_BUTTON


def draft_button_label(draft: Optional[ProjectDraft]) -> UIMessage:
    """`button_label` of a stored draft (None: «Save»)."""
    if draft is None:
        return UIMessage.PROJECT_DRAFT_SAVE_BUTTON
    payload = draft.payload
    return button_label(draft.kind.value, not isinstance(payload, NewProjectPayload) or payload.channel is not None)


def save_button_message(slug: str, code: str, label: str) -> InteractiveMessage:
    """The command message as an interactive message: the prompt is the command exactly as `render` returns it, the
    one option is the button (`label`) whose id is the code, and the binding names the project. Raises ValueError for
    a slug or a code the mechanism cannot carry."""
    return InteractiveMessage(
        prompt=f"`{SAVE_COMMAND} {code}`",
        options=(InteractiveOption(id=code, label=label),),
        binding=InteractiveBinding(kind=PROJECT_DRAFT_SAVE_KIND, id=slug),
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


def saved_reply(outcome: SaveOutcome, draft: ProjectDraft) -> ProjectReply:
    """The answer to a save that wrote, by the click and by the command alike."""
    message = UIMessage.PROJECT_TEXT_SAVED if outcome is SaveOutcome.SAVED else UIMessage.PROJECT_TEXT_SAVED_NEXT_FOLD
    return ProjectReply.of(message, slug=draft.slug, part=_part(draft))


def refusal_reply(refusal: SaveRefusal, draft: Optional[ProjectDraft]) -> ProjectReply:
    """The answer to a refused save, by the click and by the command alike (a refusal with no draft names nothing)."""
    if draft is None:
        return ProjectReply.of(_REFUSALS[refusal], slug="", part="")
    if draft.kind in (ProjectDraftKind.CREATE, ProjectDraftKind.BIND):
        message = {SaveRefusal.STALE: UIMessage.PROJECT_PROPOSAL_STALE,
                   SaveRefusal.NO_PROJECT: UIMessage.PROJECT_PROPOSAL_NO_PROJECT}.get(refusal, _REFUSALS[refusal])
        return ProjectReply.of(message, slug=draft.slug, part="")
    return ProjectReply.of(_REFUSALS[refusal], slug=draft.slug, part=_part(draft))


def saved_answer(saved: ProjectDraftSaved) -> ProjectReply:
    """The answer to any save that wrote: the kind's own reply when it carries one, else `saved_reply`."""
    if saved.reply is not None:
        return saved.reply
    return saved_reply(saved.outcome, saved.draft)


def refusal_answer(refused: ProjectDraftRefused) -> ProjectReply:
    """The answer to any refused save: the kind's own reply when the refusal carries one, else `refusal_reply`."""
    if isinstance(refused.reply, ProjectReply):
        return refused.reply
    return refusal_reply(refused.reason, refused.draft)
