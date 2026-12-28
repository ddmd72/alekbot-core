"""Model texts of `learner_record`'s op `lesson` and of what a lesson does to the tool's other answers
(COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain. Each explains first, then says what to send; none carries an example.
They are part of the tool only for a project whose type is a registered coaching type: the declaration of every other
project stays as `learner_record_texts` has it. What the review of a sent call is answered with is `call_desk_texts.py`'s.

Two things hold in every answer. What was written is said to be written, before anything that was refused, so no answer
the learner gave is asked for a second time. And a refusal names the call that does what was meant.

Public interface:
    LESSON_DESCRIPTION, LESSON_PARAMS, KIND_WITH_LESSON, OP_WITH_LESSON, RECORDS_ITEM_WITH_LESSON     the declaration's texts
    SPOKEN_LESSON_NOTE                                      the note of a course's spoken turn, after `SPOKEN_TURN_FACTS`
    close_owes(...), sheet_owes(...)                        the end's duties
    SHEET_KEPT, SHEET_NOT_OWED, sheet_refused(...), ...     what became of the sheet of the lesson's call
    STEPS_KEPT, STEPS_NOT_HERE, steps_refused(...), ...     what became of the task of an intake's call
    REASON_*, EVIDENCE_WHY, REPORT_WHY, WORDS_WHY, the answers' builders
"""
import json
from typing import Any, Dict, Final, Mapping, Optional, Sequence

from ...coaching.api import MAX_EVIDENCE_NOTE
from .call_steps import STEPS_MAX
from .call_task_texts import CALL_TASK_SAYS

LESSON_DESCRIPTION: Final[str] = (
    " The op lesson keeps the lesson itself. A lesson runs one line of the unit's plan, and its record is what the "
    "next evening starts from: what you meant to do and how far it came, whether the line was taught to its end, on "
    "which answers that rests, why it stopped, what the learner was given to do. A lesson has two parts: the chat, and "
    "a call with Lelik, the voice partner, which is its homework, for what is said aloud to somebody who answers back "
    "shows what typing cannot. So open the lesson with your plan for it and the call_sheet of its call when you start "
    "teaching a line, record what the learner did as it happens, and close it when it ends; a lesson told of later is "
    "reported for its day. How the open lesson stands, its plan, its line and what has no answer yet, is shown under "
    "the learner's messages, so the answer of this op says only what the call changed. Code holds the record to what "
    "was observed: a line counts as taught when you say it was run and everything it names, its items, can-dos and "
    "check tasks, has an answer of the learner's, in this lesson or an earlier one of the same line, right or wrong, "
    "and the lesson's own call is in: held, sent by the learner and read. The learner's word that they rang does not "
    "bring it in. Until then the lesson is partial, which is no failure, and the line stays the next one, unless the "
    "close names another in next_line, and the close says what is still without an answer. An item answered wrongly is "
    "taught, not learnt, and comes back by its own check. The phrase sheet of tonight's lesson closes the lesson too, "
    "and says nothing of how its line went. An open lesson is closed by code when the day ends or a pause begins, with "
    "what it holds kept."
)

LESSON_PARAMS: Final[Dict[str, str]] = {
    "action": (
        "lesson only: open starts today's lesson, with lesson_plan and call_sheet; record writes answers into it, and "
        "when today's lesson is closed already, code judges it again with them; close ends it, with line_ran, what "
        "stopped it when it was cut short, homework and a new call_sheet, written from what was really met; it comes "
        "back once when one of these or an answer to what was worked on is left out; report is for a lesson that was "
        "never recorded, or not wholly, on the day given as day."
    ),
    "lesson_plan": (
        "lesson with open; with a record or a close it changes the plan. How much a lesson holds, new phrases too, is "
        "yours to decide here, by what the last lessons held in fact, which the summary shows: each scene, each thing "
        "mended and each extra costs the learner messages, and what stands last is lost when they stop early. The call "
        "takes its part of the evening too, so the plan is smaller by it. A one-time question that waits has a place "
        "in the middle of the plan. Its parts may work on what the course teaches beside the line, what an earlier "
        "unit left open included, and on the learner's words, by their ids in words.md. "
    ),
    "call_sheet": (
        "lesson with open, and written anew with close; with a record it takes the place of the one before, or comes to a "
        "lesson that has none yet. A meeting of the intake takes none: the task of its call goes in call_steps. "
    ),
    "call_steps": (
        "lesson, with any action, of a meeting of the intake alone: the task of the call with Lelik that follows it, one text in "
        "steps, as the skill coach-call-brief has it. Lelik knows nothing of the meeting, and the level of speaking rests on "
        "what comes in that call, so the text has him ask for what the meeting left open. Send it when you offer the call, "
        "before the last task of the meeting, since they may ring at once. It is played in every call of this intake until a "
        f"newer one is there, and the learner is told nothing of what is in it. At most {STEPS_MAX} characters: a longer one is not "
        "taken, and nothing of it is cut. A lesson of the unit's plan has its call_sheet instead."
    ),
    "line": (
        "lesson: the line of the unit's plan the lesson runs, by its id. Left out, open takes the next line of the plan. "
        "During the intake there is no plan yet: it opens a meeting of the intake, which is written trial, finds out what "
        "they can do and teaches nothing. The other actions take the day's latest lesson. Named, a report is of that line "
        "alone, beside whatever else was held that day."
    ),
    "evidence": (
        "lesson, with any action: what the learner did in this turn, one item per answer, written as the coaching "
        "tool's observe writes it, so an answer sent here is not sent there again. It goes in the call that opens or "
        "closes the lesson as well, so an evening needs no call of its own for it. Each item is written on its own, "
        "whatever becomes of the rest of the call. The line's end rests on what was tried, so record a wrong answer as "
        "you record a right one. In a lesson a miss on something never taught is not recorded, since it says nothing yet of "
        "what was learnt; in a meeting of the intake it is, since what they cannot do yet is what the meeting is to find."
    ),
    "evidence.kind": "The evidence kind, by its stored name.",
    "evidence.fields": (
        "The kind's typed fields. Name the item, can_do or task the answer belongs to, by its id in the course. help "
        "says how an attempt went: alone, managed unaided beyond what the can-do itself allows; with_help, managed "
        "with help; not_done, tried and not managed, even with help. A task the learner tried and could not do is an "
        "attempt with not_done, and counts for its line; one that never came up has no record. mistake, of an error: "
        "the id of the typical mistake of `client/typical-mistakes.md` it is a case of, so that one that comes back "
        "can be followed over the months; an error that is none of them has no mistake. An error that names an item "
        "counts as a miss of it; one that names neither item nor mistake counts against nothing."
    ),
    "evidence.quote": "The learner's own words this rests on, as they wrote them in this turn. Left out, the turn is kept whole.",
    "evidence.note": (f"A short remark of yours, up to {MAX_EVIDENCE_NOTE} characters, such as whether the learner used "
                      "it unprompted."),
    "line_ran": (
        "lesson with close or report: yes when the line was gone through to its end, whatever the learner got right; "
        "cut_short when the lesson ended before it. Only your yes moves the course to the next line."
    ),
    "stopped": (
        "lesson with close or report, when the lesson ended before its line did: why it stopped, which the next lesson is "
        "planned by. too_much, the line held more than one evening can, so it may be split; stuck, the learner did not get "
        "further with it, so it wants another way; outside, something that has nothing to do with the line."
    ),
    "stopped_words": (
        "lesson with close or report: why the lesson stopped, in a few words, beside stopped, or alone when none of its "
        "values fits."
    ),
    "homework": (
        "lesson with record, close or report: what the learner has been given to do, as you told it to them, whole. "
        "For a lesson of the unit's plan it is the task of its call with Lelik, and your goodbye gives it, since they "
        f"may ring at once. {CALL_TASK_SAYS}. It agrees "
        "with the sheet of the same close in every fact, and says nothing of whether the lesson counts with the call: that is "
        "judged as it closes, so the answer to your close says it, and your goodbye promises that and no more. A meeting of the intake has "
        "no sheet: its homework is to ring Lelik so that he hears how they speak on their own, with how to ring and to send "
        "and no word of what he will ask, or none when they want no calls."
    ),
    "asked_once": (
        "lesson, with any action, and also with no lesson today: the one-time question of a plan's line, ask_once, "
        "which you asked in this turn, or which no longer needs asking since they said it already. A question kept for "
        "later is lost with an evening that ends early, so the state of the course shows it as not asked yet, in the "
        "next lesson too, until this mark; unmarked, it is asked twice. Give the name the state calls it by, the id of "
        "its line."
    ),
    "next_line": (
        "lesson with close or report: the line to take next, by its id. Left out, the course goes on to the line that "
        "follows once this one is done, and until then this one is taken again; if this one was taken ahead of another, "
        "the course returns to that one. Send it to take another line, and also, with the line that follows, to go on "
        "although this line still lacks an answer: what was not reached then stands among the open points and holds "
        "nothing up."
    ),
    "day": "lesson with report only: the day the lesson was held, written YYYY-MM-DD; left out, today.",
    "why": "lesson with report only: how you know of the lesson, in one sentence.",
}

KIND_WITH_LESSON: Final[str] = " lesson takes none either."
OP_WITH_LESSON: Final[str] = (
    " lesson opens, records, closes or reports the lesson, by its action. An add of a word says its use as well: what "
    "the other side of a scene, a notice or a letter says to them, and they answer in words of their own, is to "
    "recognise; kept as one to say, it is asked the harder way and takes that practice from what they have to say "
    "themselves. An update of a block takes its topic too: topic and name are the heading of every phrase sheet of the "
    "block, so when its lessons turn to another theme, or its goal was let go, write both anew before the next sheet "
    "goes out."
)

RECORDS_ITEM_WITH_LESSON: Final[str] = (
    "One record, or one lesson call. Its fields are this tool's own top-level parameters, by the same names and with the "
    "same meaning: what each is for and when it is sent is described there, once, and holds here word for word."
)

SPOKEN_LESSON_NOTE: Final[str] = (
    " In this course the same holds for the lesson: an answer spoken here, to a listening or a reading task too, is not "
    "stored as evidence, and learner_record says so for each one. What is stored from this message is what does not "
    "rest on how it was said: a request or a wish, a fact about the learner, whether the homework was done, a phrase "
    "added. Words answered aloud stay due and come back by themselves. Take the answer as heard, go on with the "
    "lesson, and do not ask for the same answer again: let a later "
    "task be answered in writing, or in a call with the voice tutor, and record that one."
)

EVIDENCE_WHY: Final[str] = "answered in the lesson"
REPORT_WHY: Final[str] = "the lesson was told of or completed after its close"
WORDS_WHY: Final[str] = "a phrase of the lesson was added after its close"

# ----------------------------------------------------------------------------- refusals

REASON_ACTION: Final[str] = "lesson takes action: open, record, close or report"
REASON_LINE_RAN: Final[str] = "line_ran is yes or cut_short"
REASON_STOPPED: Final[str] = ("stopped is too_much, stuck or outside; when none of them fits, say the reason in stopped_words "
                              "alone")
REASON_DAY: Final[str] = ("day is the day a lesson was held, today or before it, written YYYY-MM-DD, and goes with action "
                          "report alone")
REASON_NO_COURSE: Final[str] = ("this run holds no course whose lessons could be recorded, or its record could not be "
                                "read when the run started")
REASON_LEARNER_AWAY: Final[str] = ("a lesson is opened, closed and reported in a run that answers the learner's own "
                                   "message")
REASON_NO_EVIDENCE: Final[str] = ("record carries evidence, one item per answer, or a change of the lesson's plan or of its "
                                  "call's sheet")
REASON_NO_PLAN: Final[str] = ("there is no unit plan in force yet, and a lesson runs a line of one. When the "
                              "state says that a run of yours makes the plan, none opens before that; else write the unit's "
                              "plan first, then open the lesson")
REASON_NO_LINE: Final[str] = ("every line of the unit's plan has been taught: the unit's end comes next, written by step "
                              "`unit_end`. To go over a line again first, name it in line")
REASON_NO_TRIAL: Final[str] = "a meeting without a line belongs to the intake; leave line out for the next line of the plan"
REASON_IN_INTAKE: Final[str] = "the course is in its intake, and a meeting of the intake opens by `lesson`, action open, alone"
REASON_SAY_LINE_RAN: Final[str] = "say line_ran, whether the line was run to its end that day"
REASON_STORE: Final[str] = ("the lesson's record could not be written right now; send the same call once more, without its "
                            "evidence")


def reason_opens_with_plan(reason: str) -> str:
    """The kernel's own refusal of an opening that brought no plan, with the parameter that takes one."""
    return f"{reason}. The call that opens a lesson carries its plan in lesson_plan, beside action"


def reason_opens_with(plan: Optional[Mapping[str, Any]], sheet: str) -> str:
    """The refusal of an opening on a plan's line that brought no sheet for its call that holds: `sheet` is what is wrong
    with the one it brought, "" when it brought none; `plan`: the plan it brought, None for none."""
    lacks = "lesson_plan is missing, and " if plan is None else "" if plan.get("parts") else "lesson_plan has no parts, and "
    said = f"the call_sheet does not hold: {sheet}" if sheet else "call_sheet is missing"
    return ("a lesson opens with its plan and with the sheet of its call, so that the learner can ring from tonight on, "
            f"however the evening ends; {lacks}{said}. Send the open again in this "
            "same reply with both, beside action")


def reason_not_active(status: str) -> str:
    """Why no lesson opens in a break, and the one write that ends it, as the summary says it (`steps_wait_line`): a
    `resumes_on` opens a stopped course again too, and a break ends on the day after its start at the earliest."""
    return (f"the course is {status} today, and a lesson opens only while it is active. Only if the learner wants to go on "
            "with the course, set resumes_on of the entry of pauses the summary names, with coaching, as step `pause`; a "
            "lesson opens from that day on. A lesson held today all the same is kept with report")


def reason_other_open(line: str, wanted: str) -> str:
    return (f"today's lesson on {line} is still open, and one lesson runs at a time. Close it first, with line_ran, then "
            f"open {wanted}: what was answered for {wanted} today counts there")


def reason_line_is_open(line: str, wanted: str) -> str:
    """A record or a close of another line than the open lesson's: its evidence alone was written."""
    return (f"the call names {wanted}, and the lesson open today is on {line}; an answer counts for the line that names its "
            f"item, whichever was open. If {line} has ended, close it by its own line, with line_ran; if the learner went "
            f"on to {wanted}, open {wanted} after that")


def reason_which_line(day: str, lines: Sequence[str]) -> str:
    return (f"name in line the line that lesson ran: a later lesson or a new plan may have moved the course since {day}, "
            f"so its line cannot be told from the next one. Send the report again with it in this same reply; the lines "
            f"are {', '.join(lines)}")


def reason_unknown_line(line: str, lines: Sequence[str]) -> str:
    return f"{line} is not a line of the unit's plan in force; its lines are {', '.join(lines) or 'none'}"


def reason_none_open(last: str, line: str = "") -> str:
    """`last`: the latest lesson named, "" when none is in the last weeks; `line`: the line the call named."""
    known = f"; if you mean {last}, send report with its day" if last else ""
    return f"no lesson{' on ' + line if line else ''} was opened today. If one was held today, send report with line_ran, and it is written whole{known}"

REASON_NOTHING_MARKED: Final[str] = "no lesson of the last weeks is there to hold the mark; send it once one is open"
REASON_MARK_UNWRITTEN: Final[str] = "it could not be written right now; send asked_once again with action record"


def reason_homework_of_no_lesson(last: str) -> str:
    """`last`: the latest lesson named, "" when none is in the last weeks."""
    known = f"; if it is that of {last}, send report with its day and the homework" if last else ""
    return ("homework goes on the record of the lesson it was set in, and no lesson was opened today. If one is being held, "
            f"open it, then record the homework{known}")


# ----------------------------------------------------------------------------- answers

_NOTE: Final[str] = "Tool note: "


def not_done(reason: str, evidence_written: bool, plan: str = "", plan_changed: bool = False) -> str:
    """The lesson part of a call refused; `plan`: what became of the plan sent with it, which is put on the lesson first."""
    kept = (" What was written above stays written: do not ask the learner again, and send an answer again only "
            "where its own line above asks for it."
            if evidence_written else "")
    if plan_changed:
        return (f"{plan.lstrip()} The rest of the call was not done: {reason}. The change of the plan is kept, so send the "
                f"rest without lesson_plan.{kept}")
    return f"{f'{plan.lstrip()} ' if plan else ''}The lesson's record was not changed: {reason}.{kept}"


def answer(evidence: str, lesson: str) -> str:
    """The op's answer: what became of its evidence, then what became of the lesson."""
    return (_NOTE + evidence + lesson).rstrip()


def evidence_written(text: str, spoken: bool) -> str:
    """The write's own answer (`text`: its counts and a line per item) as this op says it; `spoken`: some of it was
    refused in a turn that came as a voice note."""
    said = f"Evidence: {text.partition(': ')[2]}\n"
    if spoken:
        said += ("What was refused as spoken words is not stored: chat speech-to-text shows no language. Do not ask for it "
                 "again; go on, and let a later task be answered in writing or in a call.\n")
    return said


def lesson_named(line: str, day: str) -> str:
    return f"{'the meeting of the intake' if line == 'trial' else 'the lesson on ' + line} of {day}"


def beside_line(ids: Sequence[str], elsewhere: Mapping[str, str]) -> str:
    """What the call's evidence answers that the lesson's line does not name (`ids`); `elsewhere`: the line of the plan
    that names it, when one does."""
    if not ids:
        return ""
    known = "".join(f" {i} is on {elsewhere[i]}: it counts there once a lesson of today on that line is opened or "
                    "reported." for i in ids if i in elsewhere)
    unknown = [i for i in ids if i not in elsewhere]
    return (f" Not on this line: {', '.join(ids)}; the answer is kept, and counts for nothing this line names.{known}" + (
        f" No line of the plan names {', '.join(unknown)}: if the id was mistyped, send that answer again with the right "
        "one in this same reply." if unknown else ""))


def still_open(line: str) -> str:
    return (f" Today's lesson on {line} is still open: if it has ended, close it in this same reply, with line {line} and "
            "line_ran.")


def taught_already(line: str, day: str) -> str:
    """The next line in the plan was run to its end on `day`, before the ones in front of it."""
    return (f" {line} was taught to its end on {day} already: open the line after it by its name, unless it is to be gone "
            "over again.")


def close_owes(reason: bool, unanswered: Sequence[str], task: bool = False, sheet: bool = False,
               steps: bool = False) -> str:
    """The close that comes back once: what its end is still owed, and why each is wanted. `task`, `sheet`: the call's task
    and its sheet written anew; `steps`: the task of an intake's call."""
    parts = []
    if reason:
        parts.append("why the line was not gone through to its end is not said: send line_ran, and with cut_short stopped or "
                     "stopped_words, since the next lesson is planned by the reason, and a line too long wants another "
                     "remedy than one they did not get on with")
    if unanswered:
        parts.append(f"no answer is on record for {', '.join(unanswered)}: record as evidence what the learner answered to "
                     "them, right or wrong, since without it they count as not reached; what they were not asked stays without")
    if task:
        parts.append("the task of the call is not on record: give it in the goodbye of this reply and send it as homework, "
                     "since without it they do not know whom to ring and why")
    if sheet:
        parts.append("the sheet of the call was not written anew: send call_sheet from what was really met, since Lelik plays "
                     "the one the lesson was opened with until then, with what was not reached in it")
    if steps:
        parts.append("what Lelik is to ask in the call of this meeting is not written: send call_steps, as coach-call-brief has it, "
                     "from what the meeting left open, since until then he plays the last one written in this intake, or, with none, "
                     "a general task that knows nothing of what you found; when they want no calls, homework says none instead")
    return ("the end is said in one call, and this one leaves something out: " + "; ".join(parts) + ". Send the close again "
            "in this same reply with all it had, but the evidence that is written, and what you can add; it is taken then as "
            "it comes, so nothing is made up to fill it, and the learner is asked nothing more")


CLOSE_STILL_OWED: Final[str] = (
    "The lesson is not closed: your close came back, and the lesson ends with the one you send again.")

HOMEWORK_IS_IN: Final[str] = (" The homework was not kept: the lesson's call was its homework, and that is in, so nothing more is set "
                              "for it.")
HOMEWORK_KEPT: Final[str] = " The homework is on the lesson's record."
NO_HOMEWORK_KEPT: Final[str] = " That none is set is on the lesson's record."
QUESTION_MARKED: Final[str] = "The one-time question is marked asked, and is not shown again as waiting.\n"


def no_such_question(sent: str, names: Sequence[str]) -> str:
    """`asked_once` that names no question of a line; `names`: those that wait, as the state names them."""
    known = f"those that wait are {', '.join(names)}" if names else "none waits to be asked"
    return f"No one-time question goes by {json.dumps(sent, ensure_ascii=False)}, so nothing was marked: {known}.\n"


def question_unmarked(reason: str) -> str:
    return f"The one-time question was not marked asked: {reason}.\n"


def opened(line: str, again: bool, parts: Sequence[str] = ()) -> str:
    """The lesson opened, or open already (`again`). `parts`: the ids of its plan's, which the reply that opens it says
    how they stand by, before any message has shown the plan."""
    named = "The meeting of the intake" if line == "trial" else f"The lesson on {line}"
    shown = f" Its parts: {', '.join(parts)}." if parts else ""
    return f"{named} is {'open already' if again else 'open'}.{shown}"


NO_PLAN_YET: Final[str] = " It has no plan yet: send lesson_plan with action record, with what you mean to do in it."
PLAN_STAYS: Final[str] = (" It has its plan, which stays as it is; to change it, send lesson_plan with action record: the parts "
                          "to add, the numbers of those to leave out, and why.")
PLAN_NEEDS_OPEN: Final[str] = (" The lesson_plan was not kept: a plan is of a lesson that is open, and comes with its "
                               "opening.")


SHEET_WHY: Final[str] = "the sheet of the lesson's call was written anew after its close"
SHEET_KEPT: Final[str] = " The sheet of its call is on the lesson's record: Lelik plays it from the next call on."
SHEET_FOR_PRACTICE: Final[str] = (" The call_sheet is on the lesson's record, but its call is in already: Lelik plays it as practice, and "
                                  "no lesson waits for it.")
SHEET_NEEDS_LESSON: Final[str] = (" The call_sheet was not kept: it is of a lesson, and none was opened today; it comes with "
                                  "the opening, or with a report of the lesson it is of.")
SHEET_NOT_OWED: Final[str] = (" The call_sheet was not kept: a meeting of the intake has none, and the task of its call goes "
                                "in call_steps.")
NO_SHEET_YET: Final[str] = (" Its call has no sheet yet, so Lelik knows nothing of it: send call_sheet with action record.")
REASON_SHEET_UNWRITTEN: Final[str] = "it could not be written right now"


def sheet_refused(reason: str) -> str:
    return (f" The call_sheet was not kept: {reason}. The rest stands as it is said here; send the sheet alone, put right, by the "
            "same action in this same reply. Until then Lelik plays the one the lesson has, if it has any.")


STEPS_WHY: Final[str] = "the task of the meeting's call was written after its close"
STEPS_KEPT: Final[str] = (" The call_steps is on the meeting's record: Lelik plays it from the next call on, in each call of this intake "
                          "until a newer one is there.")
STEPS_ON_OPEN: Final[str] = (" The call_steps is on the record of the meeting that is open now, in place of the one it had, since the one "
                             "written last is played: Lelik plays it from the next call on, in each call of this intake until a newer "
                             "one is there.")
STEPS_NEED_MEETING: Final[str] = (" The call_steps was not kept: it is of a meeting of the intake, and none was opened today; it comes "
                                  "with the opening, or with a report of the meeting it is of.")
STEPS_NOT_HERE: Final[str] = (" The call_steps was left out: it is the task of an intake's call, and only a meeting of an intake that is going "
                              "on takes one.")
REASON_STEPS_UNWRITTEN: Final[str] = "it could not be written right now"


def steps_wait(status: str) -> str:
    return (f" The call_steps is on record. The course is {status}, and until it goes on a call has no task of the intake; "
            "from then on Lelik plays it, in each call of this intake until a newer one is there.")


def reason_steps_long(length: int) -> str:
    return f"it has {length} characters and may have {STEPS_MAX}, and nothing of it is cut"


def steps_refused(reason: str) -> str:
    return (f" The call_steps was not kept: {reason}. The rest stands as it is said here; send it alone, put right, by the same "
            "action in this same reply. Until then Lelik plays the last one written in this intake, or, with none, a general task.")


def plan_now(parts: Sequence[str], first: bool, same: bool) -> str:
    """The lesson's plan after a call that sent one, by the numbers of the parts that stand; `first`: it had none;
    `same`: the call brought nothing that was not in it."""
    said = "The lesson has its plan now" if first else "The lesson's plan is as it was" if same else (
        "The lesson's plan is changed")
    return f" {said}; its parts: {', '.join(parts)}."


def plan_refused(reason: str) -> str:
    return f" The lesson's plan was not changed: {reason}."


def recorded(line: str, counts: bool) -> str:
    """`counts`: something of what was written is work on the open lesson's line."""
    named = "the meeting of the intake" if line == "trial" else f"the lesson on {line}"
    return f"It counts for {named}, which is open." if counts else f"{named[0].upper()}{named[1:]} is open."


RECORDED_ALONE: Final[str] = (
    "No lesson it belongs to was opened today, so it counts for none yet. If a lesson is being held, open it; if one "
    "was held today, report it: the lesson then takes the day's answers, this one too. A lesson of another day is "
    "reported in this same "
    "reply, and takes what this turn wrote.")


def closed(named: str, outcome: str, *, amended: bool, ran: Optional[str], missing: Sequence[str], nothing_tonight: bool,
           spoken: bool, pointer: str, call: str = "", call_alone: bool = False) -> str:
    """A lesson closed, or judged again (`amended`): its outcome, why it is no `done`, and the line that comes next.
    `spoken`: the turn came as a voice note, whose answers are not stored, so none is asked to be recorded.
    `call`: how its own call stands on its record, "owed", "in" or "" for a lesson that has none; `call_alone`: that call is
    all it lacks."""
    head = f"{named[0].upper()}{named[1:]} is {'judged again' if amended else 'closed'}: {outcome}."
    beside = _CALL_TOO if call == "owed" else _CALL_IN if call == "in" else ""
    if outcome == "done":
        why = ""
    elif call_alone:
        why = _CALL_ALONE
    elif ran == "yes" and (missing or nothing_tonight):
        lacks = (f"no answer is on record for {', '.join(missing)}" if missing
                 else "no answer of this lesson itself is on record")
        why = (f" The line was run, but {lacks}. " + (
            "An answer spoken here is not stored, so there is nothing to send again: the line goes on from there next time."
            if spoken else
            "If the learner answered in this message, record it with action record, and the lesson is judged again with "
            "it; an answer written with coaching counts after a report of this lesson in the same reply. If it was not "
            "reached, the line goes on from there next time, until it has its answer or a close names another line in "
            "next_line."))
    elif ran is None and outcome == "partial":
        why = " Whether the line was run to its end was not said; if it was, send close with line_ran yes."
    else:
        why = f" Of its line, no answer yet: {', '.join(missing)}." if missing else ""
    return f"{head}{why}{beside if outcome == 'partial' and not call_alone else ''} {pointer}"


_CALL_ALONE: Final[str] = (
    " That is no failure: the line was run and everything it names has its answer. What is still to come is the "
    "lesson's own call with Lelik, its homework. Once the learner has sent it and it is read, the lesson counts, and "
    "the course goes on from this "
    "line by itself. Your goodbye may promise that.")
_CALL_TOO: Final[str] = (" Its own call with Lelik is still to come as well: that is the homework they have now, and no "
                         "failure. But the call alone does not make this lesson count, so your goodbye does not promise it: it "
                         "says what the call brings them, and that the rest follows in the next lesson.")
_CALL_IN: Final[str] = " Its own call is in already."


def _about(what: str) -> str:
    """The next line's `what`, whole: the close tells the learner what the next lesson is about."""
    return f" Its `what`: {json.dumps(' '.join(what.split()), ensure_ascii=False)}." if what.strip() else ""


def pointer_moved(line: Optional[str], what: str = "") -> str:
    return (f"The next line is {line}.{_about(what)}" if line else
            "It was the last line of the unit's plan: the unit's end comes next, written by step `unit_end`.")


def pointer_stays(line: Optional[str], what: str = "") -> str:
    return f"The next line is still {line}.{_about(what)}" if line else "The next line did not change."


def line_by_hand(line: str) -> str:
    return f" The lesson was closed before, so this moves nothing: to take {line} next, open that lesson with its line."


NOTHING_TO_ADD: Final[str] = "Today's lesson was closed already and nothing new was given, so nothing changed."

# ----------------------------------------------------------------------------- a phrase or a sheet beside the lesson


def phrase_opened(line: str) -> str:
    return (f"No lesson was open today, so code opened {'a meeting of the intake' if line == 'trial' else 'one on ' + line} with "
            "this phrase; close it when it ends." + NO_PLAN_YET + ("" if line == "trial" else NO_SHEET_YET))


PHRASE_LATE: Final[str] = "Today's lesson was closed already; the phrase was added to its record."


def phrase_alone(reason: str) -> str:
    return f"The phrase is kept, on no lesson's record: {reason}."


def sheet_alone(reason: str) -> str:
    return f"The sheet closed no lesson: {reason}."


SHEET_HOMEWORK: Final[str] = " If homework was set, send close with homework."
SHEET_CLOSED_ALREADY: Final[str] = "Today's lesson was closed before, so the sheet changed nothing in its record."
SHEET_OF_ANOTHER_DAY: Final[str] = ("It holds the phrases of an earlier lesson, so it closed none; close today's with "
                                    "lesson, action close.")
LESSON_NOT_KEPT: Final[str] = "The lesson's record could not be written right now; close it with lesson, action close."


def sheet_owes(task: bool) -> str:
    """What a lesson that owes its call still lacks when the phrase sheet closed it; `task`: the call's task too."""
    return (" The lesson owes its call with Lelik: send close with "
            + ("homework, the task of the call as your goodbye gives it, and " if task else "")
            + "call_sheet, written anew from what was really met.")
