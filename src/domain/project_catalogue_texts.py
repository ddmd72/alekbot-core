"""Model texts of a project's record tools (decision `project_catalogue_tool.md`): `catalogue` for the catalogues and
`learning` for Learning's review and mistakes files, their parameters, their results and the workspace tool's pointer to
them. Each explains first, then gives the rule; none carries an example. Marked for a non-author review
([review: model text]).

What a record line looks like, which id it takes, its dates and whose word it rests on are code's
(`project_catalogue_write`) and never in these texts: the model says what the thing is, code writes the line. The
texts tell the model only that it may flag a member's word (`member_word`); code decides the provenance.

Public interface:
    CATALOGUE_TOOL, LEARNING_TOOL, CATALOGUE_DESCRIPTION, LEARNING_DESCRIPTION
    CATALOGUE_PARAMS, LEARNING_PARAMS, KIND_FIELD_DESCRIPTIONS, kind_field_description(name, kinds, form)
    written(op, record_id, path, line) -> str, refused(reason) -> str
    registry_write_refused(path, tool) -> str, records_dropped(path, ids) -> str, records_not_dropped(path) -> str
    the REASON_* texts and the reason builders
"""
from typing import Dict, Final, Sequence

CATALOGUE_TOOL: Final[str] = "catalogue"
LEARNING_TOOL: Final[str] = "learning"

# [review: model text]
CATALOGUE_DESCRIPTION: Final[str] = (
    "This project's catalogues hold one record per named thing of one kind that the work keeps coming back to, so what "
    "is known about it is written once and found again by any of its names, in later sessions and in the owner's main "
    "chat. Each record is a line that the fold and the project's views read field by field. This tool is the only way "
    "to write one, and code builds the line: it gives a new record its id, dates it today, marks it active and notes "
    "whose word it rests on: the owner's on his own turn and on a run he asked for on a call, the source of any other "
    "run, and a member's when you say so. You give what only you know: which thing it is, what it is for in this "
    "work, and whether it rests on a member's word. add creates a "
    "record for a thing the catalogue does not hold yet; a record whose name or ref is already held is not written, and "
    "that record is returned for you to update. You never delete a record; code removes a material's record when its "
    "file is deleted."
)

# [review: model text]
LEARNING_DESCRIPTION: Final[str] = (
    "This tool writes this project's Learning files: review.md, the material the owner commits to memory, and "
    "mistakes.md, the mistakes he wants to stop making. Each record is a line the fold reads field by field, and code "
    "builds it: it gives a new record its id, its dates, its interval and its counts. You give the meaning. In review, "
    "add keeps a piece of material the owner wants to remember, and update with a result records how his recall of it "
    "went today. In mistakes, add records a mistake with its cause and the rule that would prevent it, and update "
    "records that he made it again or that its prevention now holds. A review item whose text is already recorded is "
    "not written, and that record is returned; a mistake is not checked, so look in mistakes.md first. Records are "
    "never deleted."
)

# [review: model text]
_OP: Final[str] = ("add for something the file does not hold yet; update for a record it holds, named by id, changing "
                   "only the fields you give.")
_ID: Final[str] = "update: the id of the record to change, as the file or an earlier result of this tool gives it."

# [review: model text]
CATALOGUE_PARAMS: Final[Dict[str, str]] = {
    "kind": "Which of this project's catalogues the record belongs to: the kind of thing it is about.",
    "op": _OP,
    "id": _ID,
    "member_word": (
        "true when what you write rests on the word of another member of this channel, not the owner's: something a "
        "member posted or said that the owner has not taken up as his own. Code then records it as a member's word, so "
        "later sessions know whose word it is; on an update it marks the whole record so. Leave it out when the owner "
        "said it or when it comes from the run's own source; on an update, leaving it out keeps the word the record "
        "already rests on."
    ),
    "name": (
        "The thing's canonical name: what the work most often calls it, worded so that it tells it apart from another "
        "thing of the same name, since code takes two equal names for one thing. Required by add; update renames."
    ),
    "aliases": "The other names the thing is really called by, one per item; update adds them to the names already held.",
    "description": "One line on what the thing is, enough to recognise it in a later session.",
    "status": (
        "update only: inactive once the thing no longer matters to the work, active when it does again. A new record "
        "starts active."
    ),
}

# [review: model text]
KIND_FIELD_DESCRIPTIONS: Final[Dict[str, str]] = {
    "ref": (
        "where the material is: a drive file by its drive: ref, a web page by its URL, a file of this project's folder "
        "by the path it is saved at. A record written right after its copy, in the same response, names the path given "
        "to the copy; a refused record is written again with the path the copy's result gives."
    ),
    "use": "what the material is for in this work, so a later session can tell which one to open.",
}

# [review: model text]
LEARNING_PARAMS: Final[Dict[str, str]] = {
    "kind": "review: a piece of material the owner commits to memory. mistakes: a kind of mistake he wants to stop making.",
    "op": _OP,
    "id": _ID,
    "item": "review: the material to recall, or where it lives in the project's files. Required by add.",
    "key_idea": "review: what must be recalled; when you ask the item, you never say it.",
    "topic": "review and mistakes: the subject the record belongs to.",
    "result": (
        "review, with update: how the owner's first answer to the item in this session went: pass when he recalled the "
        "key idea unaided, partial when the recall was incomplete or needed a hint, fail when it did not come. Only the "
        "owner's own recall is a result; code dates it today and schedules the item from it at the next fold."
    ),
    "ref": "mistakes: where the mistake happened, as the project's files or this conversation name it.",
    "cause": (
        "mistakes: why it happened, which decides how it is prevented: concept when an idea was misunderstood, method "
        "when the procedure was wrong, careless for a slip, misread when the task itself was misread, time when time "
        "ran out."
    ),
    "what": "mistakes: what went wrong. Required by add.",
    "why": "mistakes: why it went wrong.",
    "correct_approach": "mistakes: what the right way was.",
    "prevention_rule": "mistakes: one line the owner can apply next time to avoid it.",
    "status": "mistakes, with update: fixed once later work shows the prevention rule holding; a new mistake starts open.",
    "seen_again": (
        "mistakes, with update: true when the owner made this recorded mistake again, the same cause and the same "
        "failure; code raises its count and reopens it."
    ),
}


def kind_field_description(name: str, kinds: Sequence[str], form: str) -> str:
    """A catalogue kind's own field: which kinds use it, what it holds (its known meaning, else the value's form)."""
    used_by = ", ".join(kinds)
    meaning = KIND_FIELD_DESCRIPTIONS.get(name)
    return f"{used_by}: {meaning}" if meaning else f"{used_by}: the record's {name.replace('_', ' ')}, {form}."


# --- results -----------------------------------------------------------------------------------------------------------

def written(op: str, record_id: str, path: str, line: str) -> str:
    """The result of a write: what was done to which record, and the line as code wrote it."""
    done = "added" if op == "add" else "updated"
    return f"Tool note: {done} {record_id} {'to' if op == 'add' else 'in'} {path}, now: {line}"


def refused(reason: str) -> str:
    return f"Tool note: nothing was written: {reason}."


REASON_OP: Final[str] = "op is add or update"
REASON_ID_MISSING: Final[str] = "update names the record to change by its id"
REASON_NOTHING_GIVEN: Final[str] = "update names at least one field to change"
REASON_NAME_MISSING: Final[str] = "add needs the thing's name"
REASON_ITEM_MISSING: Final[str] = "add needs the item to recall"
REASON_WHAT_MISSING: Final[str] = "add needs what went wrong"
REASON_STATUS_ON_ADD: Final[str] = "a new record takes its first status from code; change a status with update"
REASON_RESULT_ON_ADD: Final[str] = "a review result is recorded with update, on the item once it is added"
REASON_SEEN_AGAIN_ON_ADD: Final[str] = "seen_again is for a recorded mistake, with update"
REASON_UNAVAILABLE: Final[str] = "the project's files could not be written right now; try once more"
REASON_NO_REGISTRY: Final[str] = "this project keeps no file this tool writes"


def reason_unknown_kind(kind: str, kinds: Sequence[str]) -> str:
    return f"this project keeps no {kind!r} here; its kinds are {', '.join(kinds)}"


def reason_not_a_field(name: str, kind: str, fields: Sequence[str]) -> str:
    return f"{name} is not a field of {kind}; its fields are {', '.join(fields)}"


def reason_unknown_id(record_id: str, path: str) -> str:
    return f"{record_id} is not a record of {path}"


def reason_unreadable(record_id: str, path: str) -> str:
    return (f"{record_id}'s line in {path} does not read as a record, so it cannot be changed field by field; the fold "
            "repairs it")


def reason_merged(record_id: str, target: str) -> str:
    return f"{record_id} was merged into {target}, which holds what is known about the thing; update {target}"


def reason_invalid(name: str, form: str) -> str:
    return f"{name} must be {form}"


def reason_alias_split(alias: str) -> str:
    return (f"the alias {alias!r} holds a comma or a semicolon, which code reads as a split between two names; give each "
            "name as an alias of its own")


def reason_merged_status(choices: Sequence[str]) -> str:
    return f"status is one of {', '.join(choices)}; a merge is the fold's"


def reason_duplicate(name: str, record_id: str, path: str, line: str) -> str:
    return (f"{name!r} is already a name of {record_id} in {path}, which reads: {line}. To add to what it holds, update "
            f"{record_id}")


def reason_duplicate_ref(ref: str, record_id: str, path: str, line: str) -> str:
    return (f"{ref} is already the ref of {record_id} in {path}, which reads: {line}. To add to what it holds, update "
            f"{record_id}")


def reason_duplicate_item(record_id: str, path: str, line: str) -> str:
    return f"this item is already {record_id} in {path}, which reads: {line}. Update {record_id} instead"


def reason_ref_missing(ref: str) -> str:
    return (f"{ref} names no file of this project's folder; give the path the workspace tool named when the file was "
            "saved or read")


def reason_not_read_back(problems: Sequence[str]) -> str:
    return "the line code built does not read back as a record (" + "; ".join(problems) + ")"


# --- the workspace tool --------------------------------------------------------------------------------------------------

# [review: model text]
def registry_write_refused(path: str, tool: str) -> str:
    """The workspace tool's refusal of a write to a registry the run's record tool writes."""
    return (f"nothing was written: {path} is a project registry whose records code writes line by line from what you "
            f"give the {tool} tool; use {tool} to add or change a record")


def tool_registry_write_refused(path: str) -> str:
    """The workspace tool's refusal of a write to a registry only a tool writes (its template's `writer: tool`)."""
    return (f"nothing was written: {path} is a project registry whose records only its project's own tool writes, "
            "line by line in code; a text write to it is refused in every run. Record the change with that tool, or "
            "leave it to a run that has it")


def records_dropped(path: str, ids: Sequence[str]) -> str:
    """A deleted file's catalogue records, removed with it."""
    return f"its record {', '.join(ids)} in {path} went with it"


def records_not_dropped(path: str) -> str:
    return (f"its record in {path} could not be removed right now and still names the deleted file; set it inactive with "
            "the catalogue tool, so the catalogue stops offering it")
