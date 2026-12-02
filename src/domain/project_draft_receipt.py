"""What the owner is shown for a project draft (`domain.project_draft`; decision `project_owner_texts_by_draft.md`).

Shared by every kind: the delivery item type, the Save button (`PROJECT_DRAFT_SAVE_KIND`, one binding for every
kind), the command and the answers of a save. Kind-specific: the notice `render` builds, today for the owner-text kinds
(`brief`, `rules`) only.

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
    save_button_message(slug, code, label) -> InteractiveMessage the command message with the button
    saved_reply(outcome, draft) -> ProjectReply                  the answer of a save that wrote
    refusal_reply(refusal, draft) -> ProjectReply                the answer of a refused save
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Final, FrozenSet, Mapping, Optional, Tuple

from .interactive_binding import InteractiveBinding
from .interactive_message import InteractiveMessage
from .interactive_option import InteractiveOption
from .literal_notice import LiteralNotice, render_literal_notice
from .project_command import ProjectReply
from .project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, SaveOutcome, SaveRefusal
from .ui_messages import UIMessage

PROJECT_DRAFT_DELIVERY: Final[str] = "project_draft"
PROJECT_DRAFT_SAVE_KIND: Final[str] = "project_draft_save"
SAVE_BUTTON_PLATFORMS: Final[FrozenSet[str]] = frozenset({"slack"})
SAVE_COMMAND: Final[str] = "$project save"

Strings = Callable[[UIMessage], str]


def draft_data(draft: ProjectDraft, code: str) -> Dict[str, Any]:
    """The data the notice and the command are built from: the project, the kind, who drafted it, the reason, the code
    and the kind's payload (for an owner text: the text and the section heading)."""
    return {"slug": draft.slug, "kind": draft.kind.value, "origin": draft.origin.value, "reason": draft.reason,
            "code": code, "text": draft.payload.text, "heading": draft.payload.heading}


def part_label(data: Mapping[str, Any], strings: Strings) -> str:
    """The part a draft replaces, as the owner reads it."""
    if data.get("kind") == ProjectDraftKind.RULES.value:
        return strings(UIMessage.PROJECT_TEXT_PART_RULES)
    return strings(UIMessage.PROJECT_TEXT_PART_BRIEF).format(heading=data.get("heading") or "")


def render(data: Mapping[str, Any], strings: Strings) -> Tuple[LiteralNotice, str]:
    """The literal notice (the file holds the text unchanged; the message the header and the reason line) and the
    command as it is posted, in backticks."""
    slug = str(data.get("slug") or "")
    header_message = (UIMessage.PROJECT_TEXT_DRAFT_FOLD if data.get("origin") == DraftOrigin.FOLD.value
                      else UIMessage.PROJECT_TEXT_DRAFT_TURN)
    part = part_label(data, strings)
    header = strings(header_message).format(slug=slug, part=part)
    reason = strings(UIMessage.PROJECT_TEXT_REASON_LINE).format(reason=str(data.get("reason") or ""))
    name = "rules" if data.get("kind") == ProjectDraftKind.RULES.value else "brief"
    filename = f"{re.sub(r'[^a-z0-9-]', '', slug) or 'project'}-{name}.md"
    notice = render_literal_notice(header, str(data.get("text") or ""), filename=filename, title=filename,
                                   lines=[reason])
    return notice, f"`{SAVE_COMMAND} {data.get('code')}`"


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
    return ProjectReply.of(UIMessage.PROJECT_TEXT_PART_BRIEF, heading=draft.payload.heading)


def saved_reply(outcome: SaveOutcome, draft: ProjectDraft) -> ProjectReply:
    """The answer to a save that wrote, by the click and by the command alike."""
    message = UIMessage.PROJECT_TEXT_SAVED if outcome is SaveOutcome.SAVED else UIMessage.PROJECT_TEXT_SAVED_NEXT_FOLD
    return ProjectReply.of(message, slug=draft.slug, part=_part(draft))


def refusal_reply(refusal: SaveRefusal, draft: Optional[ProjectDraft]) -> ProjectReply:
    """The answer to a refused save, by the click and by the command alike (a refusal with no draft names nothing)."""
    if draft is None:
        return ProjectReply.of(_REFUSALS[refusal], slug="", part="")
    return ProjectReply.of(_REFUSALS[refusal], slug=draft.slug, part=_part(draft))
