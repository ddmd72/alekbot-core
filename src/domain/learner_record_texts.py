"""Model texts of a Learning project's record tool, `learner_record` (alek-ops `designs/learning_type_build_plan.md` §2.4,
owner decision R7: the type's own tool, never the Learning module's `learning`). Each explains first, then gives the
rule; none carries an example. They refer to the learner as "the learner" or "they", never by a gendered pronoun.

What a line looks like, its id, its dates and a word's schedule are code's (`learner_record_write`, `word_schedule`) and
never in these texts: the model says what it observed, code writes the line and computes the schedule.

Public interface:
    LEARNER_RECORD_TOOL, LEARNER_RECORD_DESCRIPTION, LEARNER_PARAMS, RECORDS_PARAM, field_description(name, kinds, form)
    OP_ADD, OP_UPDATE, OP_PARK, OP_DROP, OP_RESET, OP_DUE_TODAY, OP_TOPIC_MAP, OP_SEND_SHEET, OP_BIND_TUTOR, LEARNER_OPS,
    WORD_MEASURE_OPS, ASKED_FOR_MORE_PARAM, SCOPE_PARAM, IDS_PARAM
    due_today_text(...), topic_map_text(...), block_line(...), lesson_line(...), measure_taken(...), tutor_bound(...),
    sheet_sent(...), sheet_refused(reason), SHEET_EMPTY, SHEET_NOT_IN_CHAT, lesson_closed_prefix(...),
    lesson_closed_day(...), lesson_closed_entry(...),
    records_outcome(outcomes), the REASON_* texts and the reason builders
    the course map: OP_ITEM_STATE, OP_COURSE, course_refused(reason), item_state_written(...), course_seeded(...),
    course_seed_conflict(language), course_text(...), course_item_line(...), NO_COURSE_MAP, course_map_write_refused(path),
    targets_write_refused(path, problems)
    SPOKEN_TURN_NOTE: the turn note of a run whose owner message came as a voice note
"""
from typing import Dict, Final, Optional, Sequence, Tuple

LEARNER_RECORD_TOOL: Final[str] = "learner_record"
OP_ADD: Final[str] = "add"
OP_UPDATE: Final[str] = "update"
OP_PARK: Final[str] = "park"
OP_DROP: Final[str] = "drop"
OP_RESET: Final[str] = "reset"
OP_DUE_TODAY: Final[str] = "due_today"
OP_TOPIC_MAP: Final[str] = "topic_map"
OP_SEND_SHEET: Final[str] = "send_sheet"
OP_BIND_TUTOR: Final[str] = "bind_tutor"
OP_ITEM_STATE: Final[str] = "item_state"   # the state of an item of the project's course map (`course_map`)
OP_COURSE: Final[str] = "course"           # the course map's items with their latest states, and the targets: a read
OP_OPEN: Final[str] = "open"               # kind session: the tutor opens a session (`learning_session`)
OP_CLOSE: Final[str] = "close"             # kind session: the tutor closes the open session
SESSION_KIND: Final[str] = "session"       # the record kind of the learning session
SESSION_OPS: Final[Tuple[str, ...]] = (OP_OPEN, OP_CLOSE)
WORD_MEASURE_OPS: Final[Tuple[str, ...]] = (OP_PARK, OP_DROP, OP_RESET)   # a measure on a problem word: code's schedule
LEARNER_OPS: Final[Tuple[str, ...]] = (OP_ADD, OP_UPDATE, *WORD_MEASURE_OPS, OP_DUE_TODAY, OP_TOPIC_MAP, OP_SEND_SHEET,
                                       OP_BIND_TUTOR, OP_ITEM_STATE, OP_COURSE, *SESSION_OPS)
MAX_MEASURE_CHARS: Final[int] = 240
RECORDS_PARAM: Final[str] = "records"
ASKED_FOR_MORE_PARAM: Final[str] = "asked_for_more"
SCOPE_PARAM: Final[str] = "scope"     # send_sheet: what the sheet holds (phrase_sheet.SHEET_SCOPES)
IDS_PARAM: Final[str] = "ids"         # send_sheet with scope ids: the word ids
ITEM_PARAM: Final[str] = "item"       # item_state's item, and a target's (the targets registry's own field)
STATE_PARAM: Final[str] = "state"     # item_state: one of course_map.ITEM_STATES
REASON_PARAM: Final[str] = "reason"   # item_state: why, in a line
NEXT_CHECK_PARAM: Final[str] = "next_check"   # item_state: the day of the item's next check, optional
SESSION_KIND_PARAM: Final[str] = "session_kind"   # open: what the work is (the item's own `kind` key is the record kind)
SESSION_PLAN_PARAM: Final[str] = "session_plan"   # open: the step titles of the tutor's plan (`plan` is a block's field)
OUTCOME_PARAM: Final[str] = "outcome"             # close: how the session ended
OUTCOME_MAX_CHARS: Final[int] = 200
MAX_TARGETS: Final[int] = 3           # the learner's target slots
# The reads and the learner's own bind: calls of their own, never an item of records. send_sheet may be an item: it reads
# the files after the items before it, so a lesson's last records and its sheet go in one call.
NOT_BATCHABLE_OPS: Final[Tuple[str, ...]] = (OP_DUE_TODAY, OP_TOPIC_MAP, OP_BIND_TUTOR, OP_COURSE)

LEARNER_RECORD_DESCRIPTION: Final[str] = (
    "This project's records are what the learner's schedule and every later session stand on, and only you are there "
    "when the learner answers, so you write them here, at the moment you observe something. words.md holds each word "
    "or phrase being learned, with its schedule; journal.md holds one dated row per contact, measure or note; "
    "profile.md holds the learner's own numbers the clock reads and the modes in force for them. topics.md holds the "
    "map of each topic the learner "
    "works through, one line per block, with the block's plan; code computes each block's status from words.md, and "
    "topic_map shows the topics and their blocks with the statuses and the latest lesson. A phrase taught in a lesson is added with its "
    "block, so code knows the lesson as the phrases of one block added on one day; it refuses a fourth new phrase of a "
    "block on the same day unless asked_for_more says the learner asked. send_sheet attaches to your reply a file code "
    "makes from words.md: each phrase on its line and its meaning under it, exactly as words.md holds them. The file "
    "goes out only with a reply in this chat to the learner's own message, so code refuses send_sheet in any other "
    "run. With scope lesson code also writes the lesson's journal row and closes the open session when it is that lesson; "
    "topic_map shows the latest lesson open while the open session is that block's lesson, closed otherwise, and "
    "says it is not known when the session record could not be read. Code keeps the schedule: when you record a word's "
    "result, code computes when the word comes back, whether it needs a check the next day and which way it is asked, "
    "and it builds every line, its id and its dates. You give only what you observed and what you decided. A result is "
    "the learner's first answer to a word in a contact, recorded in the turn it came; code keeps one result per word a "
    "day and refuses a later one. due_today returns the words due now, computed at the moment you ask, each with the "
    "way it is asked. park, drop and reset move the schedule of a word named by id - one that keeps failing, and for "
    "drop also one the learner no longer wants; each carries the measure you took and the signal or the wish that "
    "called for it, which code keeps on the word's line so the next signal shows what was tried. bind_tutor connects the voice tutor's calls to this project, on the learner's own request; a learner has "
    "one such binding, so binding here releases any other project, and the result names it. A project whose language "
    "has a course pack holds that language's course map, course_map.md: the course part by part, each part's items in "
    "the order they are served, so the learner's mistakes never rebuild the course. item_state records your judgement "
    "of one item of that map - passed, another_round, too_early or assumed - with its reason, and code writes it as a "
    "dated line under the item, after the earlier ones; targets.md holds the learner's targets, at most three slots, "
    "each one item of the map. In a project with a map, where each part stands is in the turn's learning state; course "
    "shows the whole map when the learner asks to see it, and when the turn carries no learning state or names "
    "course_map.md as not read, before you choose the next item: each part of the map with its items in order, each "
    "with its latest state and reason, the learner's targets and the level the stage corrects up to; it writes nothing, and in a project with no map it says so. "
    "Code refuses a "
    "state or a target whose item is not in the project's map, a fourth slot, and both in a project with no map; "
    "you change course_map.md only through item_state, never with the workspace tool. "
    "A session is a piece of work over several of the learner's messages that you name and plan yourself, with kind "
    "session: open writes it on the project's record (its kind, why, a plan of step titles, and the item it is on), "
    "and close ends it with its outcome. Only one is open at a time, so close the open one before another opens. A "
    "lesson opens itself when its first phrase is added with its block, unless another session is open, and its "
    "sheet, sent with scope lesson, closes it; a lesson the sheet does not close is closed with op close; to give the "
    "open lesson its why and plan, open on the lesson's item, where the kind is not needed. "
    "Both operations work only on a reply to the learner's own message in this chat. Code closes a session by itself "
    "after seven days with no step of the learner's. Records are never deleted, and a journal row is never changed: "
    "a correction is a new row."
)

LEARNER_PARAMS: Final[Dict[str, str]] = {
    "kind": ("Which file the record belongs to: word, block, journal, profile or target; session for open and "
             "close. due_today, topic_map, send_sheet, bind_tutor, item_state and course take none."),
    "op": (
        "add for a word, a block or a journal row the file does not hold yet, and for the profile; update for a word "
        "named by id (its meaning, its use, its block, a measure, or with result the learner's first answer of the "
        "day), for a block named by id (its name or its plan), and for the profile. park, drop and reset act on a word "
        "named by id - one that keeps failing, and drop also one the learner no longer wants - each with its measure: "
        "park takes it out of the rounds until the day given as "
        "until, drop takes it out for good, reset puts it back on the first step, due tomorrow. due_today lists the "
        "words due now; topic_map shows the topics and their blocks only, each block with the status code computes, and "
        "the latest lesson; course shows the course map's parts, each item with its latest state, and the targets; "
        "send_sheet attaches a phrase sheet of scope lesson, block, topic or ids; bind_tutor connects the voice tutor's "
        "calls to this project; item_state records the state of an item of the course map; open starts a session and "
        "close ends the open one (kind session). A target is added with add while a slot is free, and changed with "
        "update of its slot by id."
    ),
    "until": "park only: the day the word comes back into the rounds, written YYYY-MM-DD, a day after today.",
    "id": ("update, park, drop or reset of a word, or update of a block or a target: its id, as words.md, topics.md, "
           "targets.md or an earlier result of this tool gives it."),
    ASKED_FOR_MORE_PARAM: (
        "word, with add only: true only when the learner asked in this conversation for more than three new phrases of "
        "this block today. Code holds a lesson to three new phrases of one block, because more is not recalled the "
        "next day."
    ),
    SCOPE_PARAM: (
        "send_sheet only: what the sheet holds. lesson: the phrases of the latest lesson, or of the latest lesson of the "
        "block named in block; block: every phrase of the block named in block; topic: every phrase of the blocks of the "
        "topic named in topic; ids: the words named in ids. The lesson's sheet is the one sent without a request, when "
        "the lesson closes; a block, a topic or a chosen set is sent only when the learner asked for it, because a sheet "
        "in sight at the next lesson is read instead of recalled."
    ),
    IDS_PARAM: "send_sheet with scope ids only: the word ids, as words.md gives them.",
    RECORDS_PARAM: (
        "Every record of this turn in one call. Each model round is a full call the learner waits for, and a record "
        "written in a round of its own adds one such wait, so all the records one turn observed go together here, "
        "each item one record with the same fields a single call takes: kind, op, id and the file's own fields. Code "
        "writes them in the order given and answers each one, written or refused with its reason; a refused record "
        "never stops the others, and the ones written stay written. due_today, topic_map, course and bind_tutor are "
        "calls of their own and are refused inside records; send_sheet may be an item, and it reads the files after the items "
        "before it. A call with records carries no other field."
    ),
    ITEM_PARAM: (
        "target, item_state and session open: the id of an item of course_map.md, as the map writes it: for a target, "
        "the item the slot holds; for item_state, the item whose state you record; for open, the item or topic block "
        "the session is on, which is also how open finds the open session to give its why and plan."
    ),
    SESSION_KIND_PARAM: (
        "session open only: what the work is, in a few words (a first meeting with a grammar form, a check). It is not "
        "needed, and is ignored, when item is the one the open session is on: that open only replaces the open "
        "session's why and plan, and the stored kind stays."
    ),
    SESSION_PLAN_PARAM: (
        "session open only: the step titles of your plan, in order, one to eight short titles."
    ),
    OUTCOME_PARAM: (
        f"session close only: how the session ended, in one line of at most {OUTCOME_MAX_CHARS} characters, that a "
        "session weeks later can read without this conversation. Required."
    ),
    STATE_PARAM: (
        "item_state only: your judgement of the item now. passed when its check showed it; another_round when it was "
        "practised and not yet shown; too_early when the learner is not ready for it, or its correct-from level is above "
        "their stage; assumed for an item before the learner's confirmed starting point, until a check shows otherwise."
    ),
    REASON_PARAM: (
        "item_state only: why, in one line a session weeks later can read without this conversation: what the check "
        "showed, or what the learner is missing. Required."
    ),
    NEXT_CHECK_PARAM: (
        "item_state only: the day the item is checked next, written YYYY-MM-DD, a day after today; leave it out when "
        "no check is planned."
    ),
    "result": (
        "word, with update: the learner's first answer to the word in this contact: pass when they recalled it on "
        "their own at the first try, fail otherwise. Code records it for today and computes the word's schedule from it."
    ),
}

# Meanings of the template's own fields; a field without one is described by its form.
FIELD_MEANINGS: Final[Dict[str, str]] = {
    "word": ("the word or phrase being learned, written as it is spelled in the language being learned. Required by "
             "add."),
    "meaning": "what it means, in the learner's own language.",
    "measure": ("what you did about the word and the signal that called for it, in one line; code dates the entry "
                "and keeps it after the earlier ones, so the next signal shows what was tried."),
    "use": ("say when the learner needs to produce the word themselves, recognise when they only need to understand "
            "it; code always asks a word to say from its meaning to the word."),
    "about": ("what the row records: a round, a call, a live contact, a measure taken, or a note. A lesson's row is "
              "code's: send_sheet with scope lesson writes it when the lesson closes, and the tool refuses one from "
              "you; how a lesson went, when it is worth keeping, is a note."),
    "block": ("the id of the topics.md block the phrase was taught for, when it was taught in a lesson; leave it out "
              "for a word from the learner's life or a call."),
    "topic": ("the area of everyday life the block belongs to, as the learner would name it, in the language you "
              "explain in; every block of one topic repeats that topic exactly as topic_map shows it, since the map "
              "groups blocks by it. Required by add."),
    "name": "one moment of that area, named in a few words. Required by add.",
    "plan": ("open while more of the block may be taught; complete when nothing more is needed; dropped when the "
             "learner no longer wants it. Code computes the status the learner sees; plan is the one part of it that "
             "is your decision."),
    "entry": ("what happened, in a line or two that a session weeks later can read without this conversation. "
              "Required by add."),
    "language": ("the language being learned, by its name alone, with nothing beside it: code reads the whole field as "
                 "the language's name and gives the project that language's course map when one exists for it; the "
                 "learner's own language or any note about it belongs in the journal."),
    "minutes_per_day": "the minutes a day the learner gives to words, as they said them.",
    "window_start": ("the time of day the learner's daily round of words may start, in the learner's own time zone; "
                     "the clock starts the round then."),
    "modes": ("the method's modes in force for this learner: the profile's own modes, which set the pace of the work "
              "for a stretch. They are not the project's mode in the project block, the learner's stage, which only "
              "the owner changes. They are kept as their history: each value you give is one entry, a mode coming "
              "into force or being lifted, with its reason in a few words; code dates it and keeps it after the "
              "earlier entries, so a later turn sees which modes hold now and since when, and an entry is never "
              "rewritten. You pace the work by the modes in force. The return mode comes into force when the learner "
              "comes back after a week or more of silence, on the turn they write again, and you lift it with an "
              "entry of its own after about two weeks of the learner answering again."),
    "why": ("why, in a few words. For a target: why the item is the learner's target now, the situation, the check or "
            "the stage that calls for it. For a session open: why you do this work now, in a line a later session can "
            "read."),
    "how_to_talk": ("how the learner wants to be talked to, in this chat and in calls with Lelik: which language "
                    "explains, the order of languages, the pace, how much new material one lesson may bring, "
                    "how long a question or a turn may be, how and when they want to be corrected, in the "
                    "learner's own terms. An update replaces the whole "
                    "value, so write it whole, keeping what the learner has not changed. Lelik gets it at the start "
                    "of every call and holds to it over his defaults."),
}


def field_description(name: str, kinds: Sequence[str], form: str) -> str:
    """A record field: which kinds use it, what it holds (its meaning, else the value's form)."""
    meaning = FIELD_MEANINGS.get(name)
    return f"{', '.join(kinds)}: {meaning}" if meaning else f"{', '.join(kinds)}: the record's {name.replace('_', ' ')}, {form}."


# --- the session ---------------------------------------------------------------------------------------------------------

REASON_SESSION_NOT_LEARNER_RUN: Final[str] = (
    "not on a run the learner started: a session is opened and closed only on a reply to the learner's own message in "
    "this chat, so nothing was opened or closed")
REASON_SESSION_NOT_READ: Final[str] = (
    "the session record could not be read, so nothing was opened or closed; the session may be open or not, and it is "
    "not known which")
REASON_SESSION_NOT_OPEN: Final[str] = "no session is open, so there is nothing to close"
REASON_SESSION_LESSON_KIND_NONE_OPEN: Final[str] = (
    "a lesson opens itself with its first phrase, added with its block, so kind lesson is not opened here and nothing "
    "was opened")
REASON_SESSION_KIND_ONLY: Final[str] = "open and close are for kind session"
REASON_OUTCOME: Final[str] = f"outcome: 1 to {OUTCOME_MAX_CHARS} characters"
REASON_SESSION_UNAVAILABLE: Final[str] = "the session record is not available now, so nothing was written"


def reason_session_lesson_kind_open(item: Optional[str]) -> str:
    """Kind lesson asked while a lesson is open on another item than the one named: the open lesson is named, and an
    open on its item gives it its why and plan."""
    where = f" on {item}" if item else ""
    return (f"a lesson is open{where}; a lesson opens itself with its first phrase, so kind lesson is not opened here "
            f"and nothing was opened; to give that lesson its why and plan, open on its own item{where}")


def reason_session_changed(kind: Optional[str], item: Optional[str]) -> str:
    """A conditional session write refused because the record moved since this run's read: what is open now."""
    now = (f"the session open now is {_session_words(kind, item)}" if kind is not None
           else "no session is open now")
    return (f"the session changed since this run began (another write landed), so nothing was written; {now}, so "
            "ask again against it")


def reason_another_session_open(kind: str, item: Optional[str]) -> str:
    """An open refused because another session is open: it is named, and closing it comes first."""
    return (f"another session is open ({_session_words(kind, item)}); close it first, then open the new one, so nothing "
            "was opened")


def _session_words(kind: str, item: Optional[str]) -> str:
    return f'"{kind}" on {item}' if item else f'"{kind}"'


def session_opened(kind: str, item: Optional[str]) -> str:
    return f"Tool note: the session {_session_words(kind, item)} is open."


def session_replaced(kind: str, item: Optional[str]) -> str:
    return f"Tool note: the open session {_session_words(kind, item)} now has the why and plan you gave; its kind stays."


def session_closed(kind: str, item: Optional[str], row: Optional[bool]) -> str:
    """A close done: the session cleared, and whether code wrote its journal row (None: the project has no journal)."""
    if row is None:
        tail = "; the project has no journal, so no row was written"
    elif row:
        tail = " and its journal row written"
    else:
        tail = "; its journal row could not be written"
    return f"Tool note: the session {_session_words(kind, item)} is closed{tail}."


def session_closed_entry(kind: str, item: Optional[str], outcome: str) -> str:
    """The journal entry code writes when the tutor closes a session."""
    return f"session {_session_words(kind, item)} closed: {outcome}"


def session_closed_by_code_entry(kind: str, item: Optional[str], days: int) -> str:
    """The journal entry code writes when it closes a session that had no learner step for `days` days."""
    return (f"session {_session_words(kind, item)} closed by code: no step for {days} days; the work recorded stays")


def lesson_closed_by_code_entry(block_id: str, name: str, day: str, days: int) -> str:
    """The lesson's own row when code closes a lesson session: no sheet was sent, so it is not the sheet-sent form."""
    named = f"{lesson_closed_prefix(block_id)}{name}".rstrip()
    return f"{named} on {day} closed by code: no step for {days} days"


def lesson_opened_by_code(block_id: str) -> str:
    return f"The lesson of {block_id} is now open; its sheet, sent with scope lesson, closes it."


def lesson_not_opened(block_id: str, other_kind: str, other_item: Optional[str]) -> str:
    """The phrase is recorded; no lesson opened, because another session is open."""
    return (f"The phrase is recorded, and no lesson of {block_id} was opened because another session is open "
            f"({_session_words(other_kind, other_item)}).")


# --- results -----------------------------------------------------------------------------------------------------------

def due_today_text(today: str, lines: Sequence[str], later: int) -> str:
    """The round as code computed it now: the due words' lines, most overdue first, and how many wait. No day is promised
    for them: the round may be cut, or not sent at all, while the learner is quiet (`learning_silence`)."""
    if not lines:
        return f"Tool note: no word is due on {today}."
    rest = f" {later} more are due; they wait for a later day, and code brings them back." if later else ""
    return (f"Tool note: {len(lines)} words are due on {today}, the most overdue first.{rest}\n"
            + "\n".join(lines))


def block_line(record_id: str, name: str, status: str, held: int, taught: int, plan: str) -> str:
    """One block of the topic map: its id and name, the status code computed, its phrases held of those taught, and
    its plan."""
    return f"{record_id} {name} · {status} · {held}/{taught} hold · plan {plan}"


LESSON_ANSWERED_TODAY: Final[str] = "answered today"
LESSON_DUE_TODAY: Final[str] = "due today"
LESSON_NOT_DUE: Final[str] = "not due"


LESSON_CLOSED_MARK: Final[str] = " (closed)"
LESSON_UNKNOWN_MARK: Final[str] = " (whether it is open is not known: the session record could not be read)"


def lesson_line(block_id: str, day: str, phrases: Sequence[Tuple[str, str, str]], closed: bool = False,
                known: bool = True) -> str:
    """The latest lesson: its block and day, marked closed when the session record holds no lesson open on its block,
    marked not known when the record could not be read, then each phrase (id, word, where it stands today)."""
    listed = "; ".join(f"{record_id} {word} ({state})" for record_id, word, state in phrases)
    mark = LESSON_CLOSED_MARK if closed else ""
    if not known:
        mark = LESSON_UNKNOWN_MARK
    return f"latest lesson: {block_id} on {day}{mark}: {listed}"


NO_LESSON_YET: Final[str] = "latest lesson: none yet"


def topic_map_text(topics: Sequence[Tuple[str, Sequence[str]]], lesson: str) -> str:
    """The topic map as code computed it now: each topic with its block lines, then the latest lesson's line."""
    lines = [f"Tool note: {len(topics)} topics."]
    for topic, blocks in topics:
        lines.append(f"{topic}:")
        lines.extend(blocks)
    lines.append(lesson)
    return "\n".join(lines)


def measure_taken(op: str, record_id: str, until: Optional[str], line: str) -> str:
    """A measure on a word done: what code did to its schedule, and the line as code wrote it."""
    done = {OP_PARK: f"parked {record_id} until {until}", OP_DROP: f"dropped {record_id} from the rounds",
            OP_RESET: f"put {record_id} back on the first step, due tomorrow"}[op]
    return f"Tool note: {done}, now: {line}"


def sheet_sent(title: str, count: int, closing: str = "") -> str:
    """A sheet attached: its title and how many phrases it holds; `closing`, a lesson's sheet, says what the sheet did to
    the lesson (`lesson_sheet_closed`, `lesson_sheet_left_open`, ...), built after the close was tried."""
    tail = f" {closing}" if closing else ""
    return (f'Tool note: the sheet "{title}" with {count} phrases is attached to your reply as a file. Do not list its '
            f"phrases again in the reply.{tail}")


def lesson_sheet_closed(block_id: str, day: str) -> str:
    return f"The lesson of {block_id} on {day} is closed, and code wrote its journal row."


def lesson_sheet_no_session(block_id: str, day: str) -> str:
    return (f"Code wrote the journal row of the lesson of {block_id} on {day}; no lesson session was open on it, so "
            "none was closed.")


def lesson_sheet_left_open(block_id: str, day: str, kind: str, item: Optional[str]) -> str:
    """The sheet is a lesson's, and the open session is something else: it stays open, and op close closes it."""
    return (f"Code wrote the journal row of the lesson of {block_id} on {day}, but the open session "
            f"{_session_words(kind, item)} is not that lesson, so it stays open; op close of kind session closes it.")


def lesson_sheet_not_closed(block_id: str, day: str) -> str:
    return (f"Code wrote the journal row of the lesson of {block_id} on {day}, but its session could not be closed now "
            "(the record changed or could not be read); op close of kind session closes it, and code closes it after "
            "seven days with no step.")


# Answered as written, never as refused: inside records a refused item is sent again, and an empty sheet sent again is
# empty again.
SHEET_EMPTY: Final[str] = ("Tool note: no phrase matches, so no sheet was attached; there is nothing to send again, so "
                           "tell the learner there are no phrases to send.")
SHEET_NOT_IN_CHAT: Final[str] = (
    "Tool error: no sheet was attached and no lesson was closed. A sheet is a file that goes out with a reply in this "
    "chat to the learner's own message, and this run's reply reaches the learner otherwise or not at all, so the file "
    "would be lost while the lesson counted as closed. Send the sheet in a reply to the learner's next message in this "
    "chat.")


def sheet_refused(reason: str) -> str:
    return f"Tool note: no sheet was attached: {reason}."


def lesson_closed_prefix(block_id: str) -> str:
    """The start of the journal entry code writes when a lesson of `block_id` closes."""
    return f"lesson of {block_id} "


def lesson_closed_day(day: str) -> str:
    """The part of the sheet-sent entry after the block's name that names the lesson's day."""
    return f" on {day} closed, its sheet sent: "


def lesson_closed_entry(block_id: str, name: str, day: str, phrases: Sequence[Tuple[str, str]]) -> str:
    """The journal entry code writes when a lesson's sheet is sent: the block (id and name), the lesson's day and the
    phrases sent (id and word)."""
    listed = "; ".join(f"{record_id} {word}" for record_id, word in phrases)
    named = f"{lesson_closed_prefix(block_id)}{name}".rstrip()
    return f"{named}{lesson_closed_day(day)}{listed}"


_NOTE_PREFIX: Final[str] = "Tool note: "
RECORDS_RESEND_ONLY_REFUSED: Final[str] = (
    "The records marked written are written: never send them again. Send again only the ones marked refused, fixed as "
    "their reasons say.")


def records_outcome(outcomes: Sequence[Tuple[bool, str]]) -> str:
    """A `records` call answered: one line per item in the order given, each the item's own result (`written`, its
    text), after a head line that counts them; with a refused item, a closing line saying to send again only the
    refused ones (the call is failed as a whole, and a whole batch sent again would write the written ones twice)."""
    refused = sum(1 for written, _ in outcomes if not written)
    head = (f"Tool note: {len(outcomes)} records, answered in the order given: {len(outcomes) - refused} written, "
            f"{refused} refused.")
    lines = [f"{n}. {'written' if written else 'refused'}: {text.removeprefix(_NOTE_PREFIX)}"
             for n, (written, text) in enumerate(outcomes, 1)]
    if refused:
        lines.append(RECORDS_RESEND_ONLY_REFUSED)
    return "\n".join([head, *lines])


def tutor_bound(slug: str, previous: Optional[str]) -> str:
    """The binding done, naming the project that lost it when there was one."""
    if previous is None:
        return f"Tool note: the voice tutor's calls are now bound to this project ({slug})."
    if previous == slug:
        return f"Tool note: the voice tutor's calls were already bound to this project ({slug}); nothing changed."
    return (f"Tool note: the voice tutor's calls are now bound to this project ({slug}); the project {previous} lost "
            "them, so its learner calls no longer reach it.")


REASON_OP: Final[str] = ("op is add, update, park, drop, reset, due_today, topic_map, send_sheet, bind_tutor, "
                          "item_state or course")
REASON_MEASURE_MISSING: Final[str] = ("park, drop and reset carry measure, what you did and the signal that called for it, "
                                      "so the next signal shows what was tried")
REASON_UNTIL_MISSING: Final[str] = "park carries until, the day the word comes back into the rounds"
REASON_UNTIL_NOT_PARK: Final[str] = "until belongs to park alone; leave it out of every other op"
REASON_MEASURE_ON_NOT_WORD: Final[str] = "park, drop and reset act on a word of words.md"
REASON_NO_MEASURE_FIELDS: Final[str] = ("this project's words.md has no fields for measures, so code cannot move a word's "
                                        "schedule here")
REASON_MEASURE_TOO_LONG: Final[str] = f"measure is one line of at most {MAX_MEASURE_CHARS} characters"
REASON_MODES_TOO_LONG: Final[str] = f"modes takes one entry of at most {MAX_MEASURE_CHARS} characters"
REASON_UNTIL_INVALID: Final[str] = "until is a day after today, written YYYY-MM-DD"
REASON_WORD_MISSING: Final[str] = "add needs the word"
REASON_ENTRY_MISSING: Final[str] = "add needs the entry"
REASON_JOURNAL_APPEND_ONLY: Final[str] = "a journal row is never changed; write a new row that corrects it"
REASON_RESULT_ON_ADD: Final[str] = "a result is recorded with update, on the word once it is added"
REASON_RESULT_ON_MEASURE: Final[str] = "a result is recorded with update; park, drop and reset take none"
REASON_RESULT_NOT_WORD: Final[str] = "result belongs to a word"
REASON_NO_WORDS: Final[str] = "this project keeps no words file"
REASON_NOT_IN_RECORDS: Final[str] = ("due_today, topic_map, course and bind_tutor are calls of their own, never an "
                                     "item of records")
REASON_ASKED_FOR_MORE_ADD_ONLY: Final[str] = ("asked_for_more belongs to the add of a word taught in a lesson; leave it "
                                              "out of every other op")
REASON_BLOCK_NEEDS: Final[str] = "add of a block needs its topic and its name"
REASON_RECORD_NOT_OBJECT: Final[str] = "an item of records is one record, an object of its fields"
REASON_RECORDS_NOT_LIST: Final[str] = "records is a list of records, each an object of its fields"
REASON_RECORDS_ALONE: Final[str] = ("a call with records carries no other field; put each record's kind, op and fields "
                                    "inside its item")
REASON_RESULT_SPOKEN: Final[str] = (
    "the learner's message in this turn came as a voice note, and chat speech-to-text writes what it expects to hear: "
    "it smooths grammar and can turn a half-recalled word into a similar word of another language, so the transcript "
    "shows neither what they recalled nor how they said it. A word's result is recorded from an answer the learner "
    "types, or from the voice tutor's call, which hears them speak; ask them to type a short answer, or to say the "
    "word in a call with the voice tutor"
)
REASON_TUTOR_OWNER_ONLY: Final[str] = "only the learner binds the voice tutor, in a turn of their own"
REASON_TUTOR_UNAVAILABLE: Final[str] = "the binding could not be written right now; try once more"


# The turn note of a Learning project's run whose owner message holds a voice note's transcript (`SPOKEN_TURN_KEY`):
# wrapped as the system's by Smart, turn-local, never stored.
SPOKEN_TURN_NOTE: Final[str] = (
    "The learner's message in this turn reached you as the transcript of a voice note recorded in this chat. Chat "
    "speech-to-text writes what it expects to hear rather than what was said: it smooths grammar into correct forms "
    "and can turn a half-recalled word of the language being learnt into a similar word of another language. The "
    "transcript is reliable for what the learner asks, tells or requests, and it is no evidence of their language: no "
    "mistake in it is theirs to correct or to record, and no answer in it counts as a word recalled or missed, so "
    "learner_record takes no word result in this turn. A voice tutor call's summary shown in this turn is the tutor's "
    "account of live speech, and its results are recorded as usual. When the message answers words or an exercise, "
    "say so in a sentence and ask the learner to type a short answer, or to practise it aloud in a call with the voice "
    "tutor, which hears them speak."
)


def reason_answered_today(record_id: str, word: str, result: str) -> str:
    return (f"{record_id} ({word}) already has today's result, {result}; code counts the first answer of a contact, one "
            "a word a day")


def reason_word_dropped(record_id: str, word: str) -> str:
    return f"{record_id} ({word}) was dropped from the rounds, so code takes no result or measure for it"


def reason_duplicate_word(record_id: str, line: str) -> str:
    return f"this word is already {record_id} in words.md, which reads: {line}. Update {record_id} instead"


def reason_lesson_cap(block_id: str) -> str:
    return (f"{block_id} already has three new phrases today - the lesson's three. A fourth is added only when the "
            "learner asked for more in this conversation; then send it again with asked_for_more")


def reason_unknown_block(value: str) -> str:
    return (f"{value} is not a block of topics.md; add the block first, or leave block out for a word that belongs to "
            "no lesson")


REASON_SCOPE: Final[str] = "send_sheet takes scope: lesson, block, topic or ids"
REASON_LESSON_ROW_IS_CODES: Final[str] = (
    "a journal row about lesson is code's: send_sheet with scope lesson writes it when the lesson's sheet is sent, so "
    "a row written here would say a sheet was sent that never was; how the "
    "lesson went, when it is worth keeping, goes in a row about note")
REASON_SCOPE_BLOCK: Final[str] = "scope block names the block in block, by its id"
REASON_SCOPE_TOPIC: Final[str] = "scope topic names the topic in topic, as topics.md writes it"
REASON_SCOPE_IDS: Final[str] = "scope ids names the words in ids, by their ids"


def reason_sheet_unknown_block(value: str) -> str:
    return f"{value} is not a block of topics.md; topic_map lists the blocks"


def reason_sheet_unknown_topic(value: str) -> str:
    return f"{value} is not a topic of topics.md; topic_map lists the topics"


def reason_sheet_unknown_ids(ids: Sequence[str]) -> str:
    return f"{', '.join(ids)} {'is not a word' if len(ids) == 1 else 'are not words'} of words.md"


def reason_duplicate_block(record_id: str, line: str) -> str:
    return f"this block is already {record_id} in topics.md, which reads: {line}. Update {record_id} instead"


def reason_duplicate_entry(record_id: str) -> str:
    return (f"journal.md already holds this entry for today as {record_id}, so it is not written twice; a row that "
            "adds something new says what is new")


def reason_unreadable_clock(record_id: str) -> str:
    return f"{record_id}'s schedule in words.md does not read as one, so code cannot compute its next step; the fold reports it"


# --- the course map: item states and targets ----------------------------------------------------------------------------

def course_refused(reason: str) -> str:
    """A state or a target refused: nothing written, with the reason the model can act on."""
    return f"Tool error: nothing was written: {reason}."


REASON_NO_MAP: Final[str] = (
    "this project holds no course map (course_map.md), so it keeps no item states and no targets: a map comes from the "
    "course pack of the language its profile names, when that language has one; plan the work from topics.md and the "
    "learner's situations")
REASON_ITEM_MISSING: Final[str] = "name the map's item in item, by its id as course_map.md writes it"
REASON_STATE: Final[str] = "state is one of passed, another_round, too_early, assumed"
REASON_REASON_MISSING: Final[str] = ("item_state carries reason, why the item stands so, in one line without ' · ', so a "
                                     "later session knows what the state rests on")
REASON_REASON_TOO_LONG: Final[str] = (f"reason is one line of at most {MAX_MEASURE_CHARS} characters: what the check "
                                      "showed, or what the learner is missing, shortened to that")
REASON_NEXT_CHECK_INVALID: Final[str] = "next_check is a day after today, written YYYY-MM-DD"
REASON_ITEM_STATE_ALONE: Final[str] = ("item_state takes item, state, reason and next_check only; a word, a block or a "
                                       "target is a record of its own")
REASON_MAP_UNREADABLE: Final[str] = ("course_map.md no longer reads as a course map (its parts, or an id written twice), "
                                     "so code cannot check the item; tell the learner, and leave the file to be repaired")


def reason_not_map_item(value: str) -> str:
    return (f"{value} is not an item of this project's course map; name an item by its id exactly as course_map.md "
            "writes it at the start of the item's line")


def reason_targets_full(slots: Sequence[Tuple[str, str]]) -> str:
    """Every slot taken: each slot by id with the item it holds (`slots`: (slot id, item id)), so the model can choose
    which one to change without reading targets.md."""
    held = ", ".join(f"{slot} holds {item}" if item else f"{slot} holds no item" for slot, item in slots)
    return (f"the learner already has {MAX_TARGETS} targets ({', '.join(slot for slot, _ in slots)}), the most they "
            f"keep at once: {held}; change one of them with update of its slot instead")


def reason_target_held(record_id: str, item_id: str) -> str:
    return f"{item_id} is already the target of slot {record_id}; a slot holds an item no other slot holds"


def item_state_written(item_id: str, state: str, line: str) -> str:
    """A state recorded: the item and the line code wrote under it."""
    return f"Tool note: recorded {state} on {item_id} in course_map.md, now: {line.strip()}"


ITEM_STATE_UNCHANGED: Final[str] = ("Tool note: this state, with the same reason and next check, is already today's line "
                                    "under the item, so nothing was written again.")


def course_seed_conflict(language: str) -> str:
    """The profile is written and its language has a course pack, but the seed met a write of another run twice."""
    return (f"Tool note: the profile is written, and its language has a course pack ({language}), but code could not "
            "add the course map to this project now: another write changed the project's files at the same moment. "
            "Code adds it at the next write of the profile.")


def course_seeded(language: str, blocks_added: int) -> str:
    """The profile's language has a course pack, and code seeded the project from it with this write."""
    stages = (f" and its phrase stages as {blocks_added} blocks at the end of topics.md" if blocks_added
              else ", its phrase stages already in topics.md")
    return (f"Tool note: the profile's language has a course pack ({language}), so code added its course map to this "
            f"project as course_map.md, with targets.md for the learner's targets{stages}. Where each part stands "
            "is in the turn's learning state from the next turn on; the map's first section says how it is used.")


# --- the course map: the read (`course`) and the workspace tool -----------------------------------------------------------

NO_COURSE_MAP: Final[str] = (
    "Tool note: this project holds no course map (course_map.md), so there are no item states and no targets to show. "
    "A map comes from the course pack of the language the profile names, when that language has one. topic_map shows "
    "the project's topics and blocks.")
COURSE_MAP_UNREADABLE: Final[str] = (
    "Tool note: course_map.md no longer reads as a course map (its parts, or an id written twice), so code cannot show "
    "its items and states; tell the learner, and leave the file to be repaired.")


def course_item_line(item_id: str, name: str, state: Optional[Tuple[str, str, str, Optional[str]]]) -> str:
    """One item of `course`: its id, its name (its line up to the first ' · ') and its latest state, given as (day,
    state, reason, next check or None), or that none is recorded."""
    if state is None:
        return f"- {item_id} · {name} · no state recorded"
    day, value, reason, next_check = state
    return (f"- {item_id} · {name} · {value} on {day}: {reason}"
            + (f" · next check {next_check}" if next_check else ""))


def course_text(parts: Sequence[Tuple[str, Sequence[str]]], targets: Optional[Sequence[str]],
                stage_level: Optional[str] = None) -> str:
    """`course`: the map's parts, each with its item lines in the map's order, then the target slots' lines (None when
    the project keeps no targets file)."""
    lines = [f"Tool note: the course map as course_map.md holds it now, {len(parts)} parts, each item in the order it is "
             "served with its latest state. An item's levels and its check are on its line in course_map.md."]
    if stage_level:
        lines.append(f"Stage corrects up to: {stage_level}.")
    for name, items in parts:
        lines.append(f"{name}:")
        lines.extend(items)
    if targets is not None:
        if not targets:
            lines.append(f"targets.md: no target yet; the learner keeps up to {MAX_TARGETS}.")
        elif len(targets) >= MAX_TARGETS:
            lines.append(f"targets.md: all {MAX_TARGETS} slots taken:")
        else:
            lines.append(f"targets.md: {len(targets)} of {MAX_TARGETS} slots taken:")
        lines.extend(f"- {line}" for line in targets)
    return "\n".join(lines)


# [review: model text]
def course_map_write_refused(path: str) -> str:
    """The workspace tool's refusal of any command that would create, change, move, delete or restore a Learning
    project's course map: only code writes it (the seed, and item_state's lines), so no state it holds is lost."""
    return (f"nothing was changed: {path} is the place of this project's course map, which only code writes: it copies "
            "the map there when the language the profile names has a course pack, and writes each item's state into it "
            "from learner_record's item_state, keeping the earlier ones. No workspace command creates, changes, moves, "
            "deletes or restores it. Record an item's state with learner_record op item_state; learner_record op course "
            "shows the map with each item's latest state, or says the project holds none")


# [review: model text]
def targets_write_refused(path: str, problems: Sequence[str]) -> str:
    """The workspace tool's refusal of a write to the targets registry that breaks invariant 1 (a slot names an item of
    the map, at most `MAX_TARGETS` slots), naming each problem."""
    return (f"nothing was written: {path} holds the learner's targets, and code keeps two rules on it: a target is an "
            f"item of the project's course map, and the learner keeps at most {MAX_TARGETS}. This write breaks them:\n"
            + "\n".join(f"- {problem}" for problem in problems))


def reason_targets_over_cap(count: int) -> str:
    return (f"the file would hold {count} targets; the learner keeps at most {MAX_TARGETS}, so a new target takes the "
            "place of one: change that slot's line instead of adding a line")


def reason_target_line(line: str, reason: str) -> str:
    return f"line {line!r}: {reason}"


def reason_target_spelling(value: str, item_id: str) -> str:
    return f"{value} is written {item_id} in course_map.md; write the item exactly so"
