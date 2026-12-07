"""Model texts of the project's awaiting-answers list (the `awaiting_answers` tool, the run's turn-local part, the check reminder, the tool
results). Each explains first, then gives the rule; none carries an example. Marked for a non-author review.

The instruction to record async calls lives only here: in the tool's own description, in the turn-local part rendered on
every project run, and (outside this module) in the standing-rules paragraph. No shared tool description carries it.
"""
from datetime import date
from typing import Dict, Final

from .project_awaiting_answers import AskEntry

AWAITING_ANSWERS_TOOL: Final[str] = "awaiting_answers"

AWAITING_ANSWERS_DESCRIPTION: Final[str] = (
    "This is your short-term memory, kept between turns, of what you asked and are waiting on: a question you put to the "
    "owner, or an async call or worker task whose result comes back later. Each entry holds whom you asked and what "
    "you will do with the answer, so a later turn knows why it is waiting. Everything the project itself tracks "
    "(steps of the plan, what people have promised to deliver, the project's deadlines, the decisions the owner has "
    "taken) lives in the project's own records and never here. The fold writes those records from what the conversation says plainly, so saying it once "
    "in your reply is how it gets there; an entry here is swept and never reaches them.\n\n"
    "Every run in this project, this one included, lists the open entries under \"What you asked and are waiting "
    "on\"; this tool only adds one. The project's fold removes each entry once the conversation shows it answered or "
    "no longer needed; you never remove one.\n\n"
    "Record an entry in the same turn you ask:\n"
    "- when your reply puts a question to the owner whose answer you will wait on;\n"
    "- when you start a call whose result arrives after this turn, such as a task handed to a worker, a deep "
    "research, a video, or any other call that answers later.\n\n"
    "Record one entry per thing asked. Do not record again an entry that is already listed, even when you ask again: the listed entry already carries the why, and the fold sweeps it once. "
    "Something answered within this turn needs no entry.\n\n"
    "With a check date, code also sets a reminder in this project for that morning. It brings the project back to its "
    "workroom, so you can see whether the answer came. The entry is your own working note: when you tell the owner "
    "about the thing, name it by what it is, never by its id."
)

PARAM_DESCRIPTIONS: Final[Dict[str, str]] = {
    "asked": (
        "Whom you asked. owner: a question you put to the owner in this channel. async-call: any tool or specialist you "
        "called in async mode whose result comes back in a later run — a delegated specialist working in the "
        "background, deep research, video, a worker task."
    ),
    "question": (
        "One line, at most 200 characters: what you asked or handed over, worded so that a later run recognises it. "
        "For async-call, name the call or the task."
    ),
    "why": (
        "One line, at most 200 characters: what you will do with the answer when it comes, that is, the step it lets "
        "you take. A later run and the fold read it to judge whether the entry still matters."
    ),
    "check_on": (
        "The day from which the answer should be chased, as YYYY-MM-DD in the owner's calendar, later than today. "
        "Code sets a reminder in this project for that morning, and cancels it once the entry is swept. Leave it out "
        "when nothing is due on a day."
    ),
}

AWAITING_ANSWERS_TITLE: Final[str] = "What you asked and are waiting on"
AWAITING_ANSWERS_NONE_OPEN: Final[str] = "Nothing is open now."

RECORD_FIRST_SENTENCE: Final[str] = (
    "A later run starts without your memory of this one and learns why it is waiting only from this "
    "list, so before you put a question to the owner that you will wait on, or start an async call or a worker task whose result comes back "
    "after this turn, record it with awaiting_answers together with what you will do with the answer."
)

_EXPLAINED_HEAD: Final[str] = (
    "The list below holds the questions you put to the owner in this channel, and the calls and worker tasks you "
    "started whose results come back in a later run. Each is listed as {how}: whom you asked, "
    "what you asked, and what you meant to do with the answer.\n\n"
)
_EXPLAINED_BODY: Final[str] = (
    "This is your own short-term memory between runs, kept so that you know why you are waiting. It is not the "
    "project's record: what the project tracks (its plan, what people have promised to deliver, the project's deadlines, "
    "the decisions the owner has taken) is in its files, which the fold writes from what the conversation says plainly, so saying it once in "
    "your reply is how it gets there; an entry here is swept and never reaches them.\n\n"
    "An entry leaves this list only when the project's fold sweeps it. The fold runs when the conversation "
    "pauses long enough for the project's cache to lapse, usually within a few hours. So an entry may already be "
    "answered in the conversation since it was recorded. Before you treat an entry as still open, or chase it, look "
    "at the conversation from its day on. When the answer is there, that entry needs nothing more from you; it stays "
    "listed until the fold sweeps it. Nobody removes an entry by a call, you included.\n\n"
    "When you tell the owner about one of these things, name it by what it is, never by its id."
)
AWAITING_ANSWERS_EXPLAINED: Final[str] = _EXPLAINED_HEAD.format(how="you recorded it with awaiting_answers") + _EXPLAINED_BODY
_EXPLAINED_NO_TOOL: Final[str] = _EXPLAINED_HEAD.format(how="it was recorded") + _EXPLAINED_BODY

AWAITING_ANSWERS_UNREADABLE: Final[str] = (
    "The list could not be read in this run, so it may hold entries that are not shown here; what you asked earlier "
    "is still in the conversation."
)

# Reasons the service passes to `refused` (besides those of `draft_from_args`) and to `check_not_set`.
REASON_LOG_FULL: Final[str] = (
    "the awaiting-answers list already holds 20 open entries; the fold sweeps it when the conversation pauses")
REASON_NOT_WRITTEN: Final[str] = "the awaiting-answers list could not be written; try once more"
CHECK_REASON_NOTE_LIMIT: Final[str] = "the owner's reminders are at their limit"
CHECK_REASON_NOTE_STORE: Final[str] = "the reminder store failed"

_REMINDER_PREFIX: Final[str] = "Check whether an answer came:"
_REMINDER_MAX_WORDS: Final[int] = 25     # MAX_WORDS_PER_NOTE of firestore_agent_note_adapter.py


def awaiting_answers_part_text(has_entries: bool, *, can_record: bool = True, readable: bool = True) -> str:
    """The keyed text of the turn-local part; the entry lines follow it, outside the key. `can_record`: the tool is
    declared in this run (a generation whose stored prefix predates it has none, so the instruction to record is left
    out). `readable` False: the read failed; the part says so and does not invite recording again."""
    if not readable:
        return f"{AWAITING_ANSWERS_TITLE}: {AWAITING_ANSWERS_UNREADABLE}"
    record = f"\n{RECORD_FIRST_SENTENCE}" if can_record else ""
    if not has_entries:
        return f"{AWAITING_ANSWERS_TITLE}: {AWAITING_ANSWERS_NONE_OPEN}{record}"
    return f"{AWAITING_ANSWERS_TITLE}{record}\n{AWAITING_ANSWERS_EXPLAINED if can_record else _EXPLAINED_NO_TOOL}"


def reminder_text(entry: AskEntry) -> str:
    """The note text: no id (reminder lists can reach the owner); the question is cut by words to fit the note cap."""
    room = _REMINDER_MAX_WORDS - len(_REMINDER_PREFIX.split())
    return f"{_REMINDER_PREFIX} {' '.join(entry.question.split()[:room])}"


def reminder_instruction(entry: AskEntry) -> str:
    return (
        f"Code set this check when you recorded {entry.entry_id} in this project's awaiting-answers list on "
        f"{entry.since.isoformat()}: you asked {entry.asked.value}: {entry.question}. What you meant to do with it: {entry.why}. "
        "Today is the day you chose to check on it.\n\n"
        "This run's list of what you asked and are waiting on shows the entries still open. An entry leaves that list "
        "only when the project's fold sweeps it, so an entry listed there may already be answered in the "
        "conversation. Look there first. When the answer came, or the work moved on and no longer needs it, there is "
        "nothing to chase. When it is still owed and still needed, chase it now in the way that fits whom you asked: "
        "put the question to the owner again, briefly, saying why it matters now; or check the task or the call."
    )


def recorded_result(entry: AskEntry, check_set: bool = True) -> str:
    text = (f"Tool note: recorded as {entry.entry_id} in your awaiting-answers list. Later runs in this project list it until the "
            "fold sees it answered or no longer needed.")
    if entry.check_on and check_set:
        text += f" A check is set for the morning of {entry.check_on.isoformat()}."
    return text


def check_not_set(check_on: date, reason: str) -> str:
    """Appended to `recorded_result` when the check reminder could not be created."""
    text = (f" The check for {check_on.isoformat()} could not be set ({reason}), so nothing brings it back on that "
            "day.")
    if reason == CHECK_REASON_NOTE_STORE:
        text += " If the day matters, set a project reminder for it."
    return text


def refused(reason: str) -> str:
    return f"Tool error: nothing was recorded: {reason}"
