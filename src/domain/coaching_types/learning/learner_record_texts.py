"""Model texts of a Learning project's record tool, `learner_record` (alek-ops `designs/learning_type_build_plan.md` §2.4,
owner decision R7: the type's own tool, never the Learning module's `learning`). Each explains first, then gives the
rule; none carries an example. They refer to the learner as "the learner" or "they", never by a gendered pronoun.

What a line looks like, its id, its dates and a word's schedule are code's (`learner_record_write`, `word_schedule`) and
never in these texts: the model says what it observed, code writes the line and computes the schedule.

Public interface:
    LEARNER_RECORD_TOOL, LEARNER_RECORD_DESCRIPTION, LEARNER_PARAMS, RECORDS_PARAM, field_description(name, kinds, form)
    OP_ADD, OP_UPDATE, OP_PARK, OP_DROP, OP_RESET, OP_DUE_TODAY, OP_TOPIC_MAP, OP_SEND_SHEET, OP_BIND_TUTOR, LEARNER_OPS,
    WORD_MEASURE_OPS, ASKED_FOR_MORE_PARAM, CORRECTION_PARAM, SCOPE_PARAM, IDS_PARAM
    due_today_text(...), topic_map_text(...), block_line(...), lesson_line(...), measure_taken(...), tutor_bound(...), tutor_binding_line(bound),
    sheet_sent(...), sheet_refused(reason), SHEET_EMPTY, SHEET_NOT_IN_CHAT,
    records_outcome(outcomes), argument_not_json(name), the REASON_* texts and the reason builders
    PASS_SAID_IN_CALL, MISS_TAKES_PLACE: what follows a written line when a call's answer came beside the day's pass
    SPOKEN_TURN_NOTE: the turn note of a run whose owner message came as a voice note, and its two halves
        (SPOKEN_TURN_FACTS, SPOKEN_TURN_ASK)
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
WORD_MEASURE_OPS: Final[Tuple[str, ...]] = (OP_PARK, OP_DROP, OP_RESET)   # a measure on a problem word: code's schedule
LEARNER_OPS: Final[Tuple[str, ...]] = (OP_ADD, OP_UPDATE, *WORD_MEASURE_OPS, OP_DUE_TODAY, OP_TOPIC_MAP, OP_SEND_SHEET,
                                       OP_BIND_TUTOR)
MAX_MEASURE_CHARS: Final[int] = 240
RECORDS_PARAM: Final[str] = "records"
ASKED_FOR_MORE_PARAM: Final[str] = "asked_for_more"
CORRECTION_PARAM: Final[str] = "is_correction"
SCOPE_PARAM: Final[str] = "scope"     # send_sheet: what the sheet holds (phrase_sheet.SHEET_SCOPES)
IDS_PARAM: Final[str] = "ids"         # send_sheet with scope ids: the word ids
# The reads and the learner's own bind: calls of their own, never an item of records. send_sheet may be an item: it reads
# the files after the items before it, so a lesson's last records and its sheet go in one call.
NOT_BATCHABLE_OPS: Final[Tuple[str, ...]] = (OP_DUE_TODAY, OP_TOPIC_MAP, OP_BIND_TUTOR)

_DESCRIPTION_TO_CAP: Final[str] = (
    "This project's records are what the learner's schedule and every later session stand on, and only you are there "
    "when the learner answers, so you write them here, at the moment you observe something. words.md holds each word "
    "or phrase being learned, with its schedule. topics.md holds the "
    "map of each topic the learner "
    "works through, one line per block, with the block's plan; code computes each block's status from words.md, and "
    "topic_map shows the topics and their blocks with the statuses and the latest lesson. A phrase taught in a lesson is added with its "
    "block, so code knows the lesson as the phrases of one block added on one day"
)
_DESCRIPTION_CAP: Final[str] = (
    "; it refuses a fourth new phrase of a block on the same day unless asked_for_more says the learner asked"
)
_DESCRIPTION_AFTER_CAP: Final[str] = (
    ". send_sheet attaches to your reply a file code "
    "makes from words.md: each phrase on its line and its meaning under it, exactly as words.md holds them. The file "
    "goes out only with a reply in this chat to the learner's own message, so code refuses send_sheet in any other "
    "run. Code keeps the schedule: when you record a word's "
    "result, code computes when the word comes back, whether it needs a check the next day and which way it is asked, "
    "and it builds every line, its id and its dates. You give only what you observed and what you decided. A result is "
    "the learner's first answer to a word in a contact, recorded in the turn it came; code keeps one result per word a "
    "day and refuses a later one. In a call's review two answers count beside a pass of that day: another pass is kept as "
    "the day the word was said right in a call and moves no schedule, and a miss takes the pass's place, because a word "
    "missed where it was needed is not known yet. due_today returns the words due now, computed at the moment you ask, each with the "
    "way it is asked. park, drop and reset move the schedule of a word named by id - one that keeps failing, and for "
    "drop also one the learner no longer wants; each carries the measure you took and the signal or the wish that "
    "called for it, which code keeps on the word's line so the next signal shows what was tried. bind_tutor connects the voice tutor's calls to this project, on the learner's own request; a learner has "
    "one such binding, so binding here releases any other project, and the result names it. Records are never "
    "deleted."
)
LEARNER_RECORD_DESCRIPTION: Final[str] = _DESCRIPTION_TO_CAP + _DESCRIPTION_CAP + _DESCRIPTION_AFTER_CAP
# In a project whose type is a registered coaching type the lesson's plan says how many new phrases it brings.
LEARNER_RECORD_UNCAPPED: Final[str] = _DESCRIPTION_TO_CAP + _DESCRIPTION_AFTER_CAP

LEARNER_PARAMS: Final[Dict[str, str]] = {
    "kind": ("Which file the record belongs to: word or block. due_today, topic_map, send_sheet and bind_tutor take "
             "none."),
    "op": (
        "add for a word or a block the file does not hold yet; update for a word "
        "named by id (its meaning, its use, its block, a measure, or with result the learner's first answer of the "
        "day), and for a block named by id (its name or its plan). park, drop and reset act on a word "
        "named by id - one that keeps failing, and drop also one the learner no longer wants - each with its measure: "
        "park takes it out of the rounds until the day given as "
        "until, drop takes it out for good, reset puts it back on the first step, due tomorrow. due_today lists the "
        "words due now; topic_map shows the topics and their blocks only, each block with the status code computes, and "
        "the latest lesson; send_sheet attaches a phrase sheet of scope lesson, block, topic or ids; bind_tutor "
        "connects the voice tutor's calls to this project."
    ),
    "until": "park only: the day the word comes back into the rounds, written YYYY-MM-DD, a day after today.",
    "id": ("update, park, drop or reset of a word, or update of a block: its id, as words.md, topics.md or an earlier "
           "result of this tool gives it."),
    ASKED_FOR_MORE_PARAM: (
        "word, with add only: true only when the learner asked in this conversation for more than three new phrases of "
        "this block today. Code holds a lesson to three new phrases of one block, because more is not recalled the "
        "next day."
    ),
    CORRECTION_PARAM: (
        "word, with add or update: true when the phrase is the right form of something the learner said or wrote "
        "wrongly themselves, and you gave it to them now. An old mistake comes back in free speech long after its right "
        "form is recalled in a round, so code keeps asking a corrected phrase every few weeks until the learner says it "
        "right in a call; without the mark it is spaced out like any other phrase. A phrase that is simply new, or one "
        "missed in a round, is no correction."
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
        "never stops the others, and the ones written stay written. due_today, topic_map and bind_tutor are "
        "calls of their own and are refused inside records; send_sheet may be an item, and it reads the files after the items "
        "before it. A call with records carries no other field."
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
    "block": ("the id of the topics.md block the phrase was taught for, when it was taught in a lesson; leave it out "
              "for a word from the learner's life or a call."),
    "topic": ("the area of everyday life the block belongs to, as the learner would name it, in the language you "
              "explain in; every block of one topic repeats that topic exactly as topic_map shows it, since the map "
              "groups blocks by it. Required by add."),
    "name": "one moment of that area, named in a few words. Required by add.",
    "plan": ("open while more of the block may be taught; complete when nothing more is needed; dropped when the "
             "learner no longer wants it. Code computes the status the learner sees; plan is the one part of it that "
             "is your decision."),
}


def field_description(name: str, kinds: Sequence[str], form: str) -> str:
    """A record field: which kinds use it, what it holds (its meaning, else the value's form)."""
    meaning = FIELD_MEANINGS.get(name)
    return f"{', '.join(kinds)}: {meaning}" if meaning else f"{', '.join(kinds)}: the record's {name.replace('_', ' ')}, {form}."


# --- results -----------------------------------------------------------------------------------------------------------

def due_today_text(today: str, lines: Sequence[str], later: int) -> str:
    """The round as code computed it now: the due words' lines, most overdue first, and how many wait. No day is promised
    for them: the round may be cut, or not sent at all, while the learner is quiet (the kernel's silence ladder)."""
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


def lesson_line(block_id: str, day: str, phrases: Sequence[Tuple[str, str, str]], closed: bool = False) -> str:
    """The latest lesson: its block and day, marked closed when `closed`, then each phrase (id, word, where it stands
    today)."""
    listed = "; ".join(f"{record_id} {word} ({state})" for record_id, word, state in phrases)
    mark = LESSON_CLOSED_MARK if closed else ""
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
    the lesson (`lesson_sheet_closed`)."""
    tail = f" {closing}" if closing else ""
    return (f'Tool note: the sheet "{title}" with {count} phrases is attached to your reply as a file. Do not list its '
            f"phrases again in the reply.{tail}")


def lesson_sheet_closed(block_id: str, day: str) -> str:
    return f"The lesson of {block_id} on {day} is closed."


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


_NOTE_PREFIX: Final[str] = "Tool note: "
RECORDS_RESEND_ONLY_REFUSED: Final[str] = (
    "The records marked written are written: never send them again. Send again only the ones marked refused, fixed as "
    "their reasons say.")


def argument_not_json(name: str) -> str:
    return (f"Tool error: `{name}` came as text that is not valid JSON, so nothing in it was written; send `{name}` "
            "again as valid JSON.")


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


def tutor_binding_line(bound: bool, *known: str) -> str:
    """The summary's line of a course: whether the voice tutor's calls reach it, and what is known beside that
    (`strands.voice_tutor`)."""
    where = "bound to this project" if bound else ("not bound to this project; a call still comes here when this is their "
                                                   "only open course or they pick it on the call screen")
    return "; ".join([f"Lelik, the voice tutor: {where}", *known])


def tutor_bound(slug: str, previous: Optional[str]) -> str:
    """The binding done, naming the project it moved from when there was one. A call names its course when several are
    open (NATIVE_CALL_APP_RFC §5.8), so an open course that is no longer bound keeps its calls."""
    if previous is None:
        return f"Tool note: the voice tutor's calls are now bound to this project ({slug})."
    if previous == slug:
        return f"Tool note: the voice tutor's calls were already bound to this project ({slug}); nothing changed."
    return (f"Tool note: the voice tutor's calls are now bound to this project ({slug}); before, they were bound to "
            f"{previous}. An open course loses no calls by this: with several courses open the learner picks the course on "
            "the call screen, and the call goes to the one picked. Nothing has to be bound again to call for another "
            "course.")


REASON_OP: Final[str] = "op is add, update, park, drop, reset, due_today, topic_map, send_sheet or bind_tutor"
REASON_MEASURE_MISSING: Final[str] = ("park, drop and reset carry measure, what you did and the signal that called for it, "
                                      "so the next signal shows what was tried")
REASON_UNTIL_MISSING: Final[str] = "park carries until, the day the word comes back into the rounds"
REASON_UNTIL_NOT_PARK: Final[str] = "until belongs to park alone; leave it out of every other op"
REASON_MEASURE_ON_NOT_WORD: Final[str] = "park, drop and reset act on a word of words.md"
REASON_NO_MEASURE_FIELDS: Final[str] = ("this project's words.md has no fields for measures, so code cannot move a word's "
                                        "schedule here")
REASON_MEASURE_TOO_LONG: Final[str] = f"measure is one line of at most {MAX_MEASURE_CHARS} characters"
REASON_UNTIL_INVALID: Final[str] = "until is a day after today, written YYYY-MM-DD"
REASON_WORD_MISSING: Final[str] = "add needs the word"
REASON_RESULT_ON_ADD: Final[str] = "a result is recorded with update, on the word once it is added"
REASON_RESULT_ON_MEASURE: Final[str] = "a result is recorded with update; park, drop and reset take none"
REASON_RESULT_NOT_WORD: Final[str] = "result belongs to a word"
REASON_NO_WORDS: Final[str] = "this project keeps no words file"
REASON_NOT_IN_RECORDS: Final[str] = "due_today, topic_map and bind_tutor are calls of their own, never an item of records"
REASON_ASKED_FOR_MORE_ADD_ONLY: Final[str] = ("asked_for_more belongs to the add of a word taught in a lesson; leave it "
                                              "out of every other op")
REASON_CORRECTION_ON_MEASURE: Final[str] = "is_correction belongs to the add or the update of a word"
REASON_BLOCK_NEEDS: Final[str] = "add of a block needs its topic and its name"
REASON_RECORD_NOT_OBJECT: Final[str] = "an item of records is one record, an object of its fields"
REASON_RECORDS_NOT_LIST: Final[str] = "records is a list of records, each an object of its fields"
REASON_RECORDS_NOT_JSON: Final[str] = ("records came as text that does not read as a JSON array of records: it is not "
                                      "valid JSON; send the call again")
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
# `SPOKEN_TURN_ASK` is said only without a lesson: a course's own note (`SPOKEN_LESSON_NOTE`) says what to do instead.
SPOKEN_TURN_FACTS: Final[str] = (
    "The learner's message in this turn reached you as the transcript of a voice note recorded in this chat. Chat "
    "speech-to-text writes what it expects to hear rather than what was said: it smooths grammar into correct forms "
    "and can turn a half-recalled word of the language being learnt into a similar word of another language. The "
    "transcript is reliable for what the learner asks, tells or requests, and it is no evidence of their language: no "
    "mistake in it is theirs to correct or to record, and no answer in it counts as a word recalled or missed, so "
    "learner_record takes no word result in this turn. A voice tutor call's summary shown in this turn is the tutor's "
    "account of live speech, and its results are recorded as usual."
)
SPOKEN_TURN_ASK: Final[str] = (
    " When the message answers words or an exercise, say so in a sentence and ask the learner to type a short answer, or "
    "to practise it aloud in a call with the voice tutor, which hears them speak."
)
SPOKEN_TURN_NOTE: Final[str] = SPOKEN_TURN_FACTS + SPOKEN_TURN_ASK


# What is said after the line when a call's answer came beside a pass of the same day.
PASS_SAID_IN_CALL: Final[str] = (
    ". The word had its pass of the day already; it is kept that it was also said right in a call, and its schedule did "
    "not move.")
MISS_TAKES_PLACE: Final[str] = (
    ". The word was answered right earlier that day and missed in the call, where it was needed: the miss takes the pass's "
    "place, and the word is asked again the next day.")


def reason_answered_today(record_id: str, word: str, result: str) -> str:
    return (f"{record_id} ({word}) already has today's result, {result}; code counts the first answer of a contact, one "
            "a word a day")


def reason_word_dropped(record_id: str, word: str) -> str:
    return f"{record_id} ({word}) was dropped from the rounds, so code takes no result, correction or measure for it"


def reason_duplicate_word(record_id: str, line: str) -> str:
    return f"this word is already {record_id} in words.md, which reads: {line}. Update {record_id} instead"


def reason_lesson_cap(block_id: str) -> str:
    return (f"{block_id} already has three new phrases today - the lesson's three. A fourth is added only when the "
            "learner asked for more in this conversation; then send it again with asked_for_more")


def reason_unknown_block(value: str) -> str:
    return (f"{value} is not a block of topics.md; add the block first, or leave block out for a word that belongs to "
            "no lesson")


REASON_SCOPE: Final[str] = "send_sheet takes scope: lesson, block, topic or ids"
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


def reason_unreadable_clock(record_id: str) -> str:
    return f"{record_id}'s schedule in words.md does not read as one, so code cannot compute its next step; the fold reports it"
