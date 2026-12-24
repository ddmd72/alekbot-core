"""The code-written text of the turn that follows the owner's save of a project draft (`project_draft_event`): the
header Smart reads keyed with the turn's key, before the change lines and the reply the owner was shown (those stay
outside the key). English: the model reads it, never the owner.

The text first says what the note is and why it arrives (the owner's press was already carried out by code; until now
it reached the model only when he wrote again), then what to do with it, then its limits. What must hold beyond the
words is held by code: the run is not the owner's interactive turn, so no proposal tool is offered in it.

Public interface:
    render_event_header(kind, slug, code, result, command="", programme=False) -> str
"""
from typing import Dict

from .project_draft import ProjectDraftKind
from .project_draft_event import DraftEventResult

_WHAT: Dict[ProjectDraftKind, str] = {
    ProjectDraftKind.CREATE: "the new project you proposed",
    ProjectDraftKind.BIND: "the binding of a channel to the project you proposed",
    ProjectDraftKind.ATTACH: "the module you proposed to add",
    ProjectDraftKind.DETACH: "the module you proposed to remove",
    ProjectDraftKind.MODEL: "the model switch you proposed",
    ProjectDraftKind.BRIEF: "the new text of the project's owner-only section you drafted",
    ProjectDraftKind.RULES: "the rules text you drafted",
    ProjectDraftKind.RENAME: "the new title and aliases of the project you proposed",
    ProjectDraftKind.MODE: "the mode change you proposed",
    ProjectDraftKind.SUBPROJECT: "the subproject you proposed to open",
    ProjectDraftKind.RESTRUCTURE: "the restructuring of the project's subprojects you proposed",
    ProjectDraftKind.CLOSE_SUBPROJECT: "the closing of a subproject you proposed",
}

_HEAD = (
    "This note is about project {slug}. The owner has just saved proposal {code}, {what}, by its button or by "
    "`$project save`, and code has already carried out his choice; the lines below say what came of it and quote the "
    "reply he was shown. You receive this note because his save used to reach you only when he wrote again, so a step "
    "you had agreed with him waited for nothing. This turn exists so that you answer it once, now. ")
_HEAD_COMMAND = (
    "This note is about project {slug}. The owner has just run the command {command} in this channel, and code has "
    "already carried it out; the lines below say what came of it and quote the reply he was shown. You receive this "
    "note because a command and its reply never enter this conversation, so without it you would not know the "
    "project changed. This turn exists so that you answer it once, now. ")
_FOLLOW_UP = (
    "He has already seen code's receipt of this, the reply quoted below, within moments of {act}, so your answer "
    "arrives later as a follow-up to it, and it has to read as one: open with a short follow-up marker in the language "
    "of this conversation (the equivalent of \"Update:\"), do not repeat what the receipt said, and say only what the "
    "change means for the project's work and what it affects. ")
_DONE = (
    "{his} is in force. " + _FOLLOW_UP + "Then take the next step the two of you agreed before {act}, if there "
    "was one, or say what comes next and stop. ")
# A project led by a programme: the run after the press is not the owner's, so it is told no step of the programme
# (`KernelRunHooks`), and a first question asked here would be asked again when he writes.
_PROGRAMME = (
    "His choice is in force. He has already seen code's receipt of this, the reply quoted below, within moments of "
    "{act}. This project is led by a programme that talks with him when he writes in the project's own channel: his "
    "next message there starts the step the programme is at, and the run that answers it is given that step and its "
    "questions. This turn is given neither, so whatever you asked here he would be asked a second time, and his "
    "answer would reach nobody's records. So this turn only opens the door: one or two sentences in the language of "
    "this conversation that say what the project will do for him, without repeating the receipt, and that it goes on "
    "from his message there. Ask nothing, start no exercise and promise no content or dates. ")
_REFUSED = (
    "The save was refused and nothing changed. He has already seen code's refusal, the reply quoted below, within "
    "moments of {act}, so your answer arrives later as a follow-up to it, and it has to read as one: open with a short "
    "follow-up marker in the language of this conversation (the equivalent of \"Update:\"), do not repeat the reply; "
    "say only what the refusal means for the project's work and for the step the two of you had agreed; never "
    "present the change as made. ")
_SAVE_ACT = "his save"
_COMMAND_ACT = "the command"
_FURTHER = (
    "Any further change to the project's setup or to its owner texts goes to him as a new proposal on his own next "
    "message, the only turn where proposals can be made; do not describe such a change as made or agreed.")
_LIMIT_COMMAND = (
    "His command made this one change and nothing more. Any further change to the project's setup or to its owner "
    "texts goes to him as a new proposal on his own next message, the only turn where proposals can be made; do not "
    "describe such a change as made or agreed.")
_LIMIT = (
    "His save approved this one proposal and nothing more. " + _FURTHER)
_LIMIT_REFUSED = _FURTHER


def render_event_header(kind: ProjectDraftKind, slug: str, code: str, result: DraftEventResult,
                        command: str = "", *, programme: bool = False) -> str:
    """The keyed header of the event's turn: what the note is, what to do with it for this result, and its limits;
    with `command` the event of the owner's `$project` command (always done), which no proposal of the model's
    preceded; with `programme` a done save of a project led by a programme, whose turn only opens it. A refused save approved nothing, so its limit says only where further changes go."""
    if command:
        return (_HEAD_COMMAND.format(slug=slug, command=command)
                + _DONE.format(his="His command", act=_COMMAND_ACT) + _LIMIT_COMMAND)
    head = _HEAD.format(slug=slug, code=code, what=_WHAT.get(kind, "your proposal"))
    if result is DraftEventResult.DONE and programme:
        return head + _PROGRAMME.format(act=_SAVE_ACT) + _LIMIT
    if result is DraftEventResult.DONE:
        return head + _DONE.format(his="His choice", act=_SAVE_ACT) + _LIMIT
    return head + _REFUSED.format(act=_SAVE_ACT) + _LIMIT_REFUSED
