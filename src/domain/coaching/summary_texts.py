"""The coaching summary's and the `client/` pages' texts (COACHING_PLATFORM_RFC §5.3.3, §5.3.4, §5.3.7). Pure: stdlib
and the kernel's step names. Code texts, shipped by deploy.

The summary is code's text in the system's voice (Smart keys it, turn-local, never stored); a page is a workspace
result. Both are data computed from the programme's records: the texts here explain what each part is for, so the
coach reads it as the record's state and not as a request, and the rules that must hold are kept by code (the write
tool refuses what breaks them). They hold no example. The anchor lines' wording is the RFC's (§5.3.7 item 4).

Public interface:
    the summary's lines and section headers, the progress words, the page headers and the client/ root's answers
"""
from __future__ import annotations

from typing import Final, Iterable, Sequence, Tuple

from .names import PAUSE, RETURN_ENTRY

# ----------------------------------------------------------------------------- the anchor lines (§5.3.7 item 4)


def anchor_line(step: str, skill: str, shown: bool) -> str:
    if shown:
        return f"step at work: `{step}`. Its text, `{skill}`, is shown above: act by it."
    return f"step at work: `{step}`. Its text, `{skill}`, is NOT in this conversation: call `use_skill {skill}` before you answer."


def sitting_anchor_line(box: str, skill: str, shown: bool) -> str:
    if shown:
        return f"open sitting of `{box}`. Its text, `{skill}`, is shown above: act by it."
    return f"open sitting of `{box}`. Its text, `{skill}`, is NOT in this conversation: call `use_skill {skill}` before you answer."


def steps_wait_line(status: str, span: str, start: str, ends: str, resume: str, skill: str, shown: bool) -> str:
    """In place of the steps' lines while a break or an end covers the day: the state, its entry, the step that meets
    a long absence with where its text is (`skill` empty: none of its own), and the one write that ends the span
    (`ends` empty: no day is set)."""
    until = f"it ends by itself on {ends}" if ends else "no day is set for its end"
    text = ""
    if skill:
        text = (f" Its text, `{skill}`, is shown above: act by it then." if shown else
                f" Its text, `{skill}`, is NOT in this conversation: call `use_skill {skill}` before that answer.")
    return (f"the programme is {status} since {start} (entry `{span}` of pauses), and {until}: its steps wait. Answer "
            f"what the client writes; when they are back after a long absence, that first answer is step "
            f"`{RETURN_ENTRY}`.{text} Only if they want to go on with the programme, set resumes_on of `{span}` to "
            f"{resume}, as step `{PAUSE}`; its steps go on from that day.")


PLAN_AHEAD: Final[str] = (
    "the programme's next plan is being made right now by another run of yours, which reads these records, posts nothing and "
    "takes a few minutes. So plan nothing in this reply and answer no finding of the "
    "check: two plans of one thing would stand side by side, and the client would wait for the second. Until the plan is "
    "in force there is no line to run, so no sitting opens. The client need not wait for that: recall with them what they "
    "learned, or talk, and write down what they say as always. Nothing of this is told to them; if they want to begin, "
    "begin with recall and talk.")
PLAN_HELD: Final[str] = (
    "the programme's next plan is due and waits: it rests on what the client's own words in the last sitting show, and these "
    "are read once the talk they were said in has gone quiet. Another run of yours makes the plan after that, as a rule today or "
    "tomorrow, and posts nothing. So plan nothing in this reply and answer no finding of the check. A sitting that is open goes "
    "on to its end as always; open no new one until the plan is made. With none open the client need not wait: recall with them "
    "what they learned, or talk, and write down what they say as always. Do not bring this up; if they ask when the sittings go "
    "on, say plainly that their last one is gone through first and that the plan should follow by tomorrow.")
PLAN_AHEAD_IN_UNIT: Final[str] = (
    "a plan of the programme is being made right now by another run of yours, which reads these records, posts nothing and "
    "takes a few minutes. So plan nothing in this reply and answer no finding of the check. The "
    "unit in progress goes on with its next line as always, and nothing of this is told to the client.")
PLAN_AFTER_SITTING: Final[str] = (
    "work on the plan is due (the findings of its check, or a review that a trigger asks for) and is not done in this sitting "
    "nor in the reply that ends it: a run of yours does it after that reply, or a later chat if that run does not come. So "
    "answer the client and leave it, whatever an earlier note of yours says; nothing of this is told to them.")
PLAN_AHEAD_LINES_MOVE: Final[str] = (
    "the lines still to run of the unit in progress are being redrawn right now by another run of yours, which reads these "
    "records, posts nothing and takes a few minutes: something they rested on is gone or has moved. So plan nothing in this "
    "reply. The next line below is still the old one, and a sitting opened on it would be of what no longer counts, and "
    "would hold the new lines back until it ends: none opens before they are there. The client need not wait for that: "
    "recall with them what they learned, or talk, and write down what they say as always. Nothing of this is told to them; "
    "if they want to begin, begin with recall and talk.")


# ----------------------------------------------------------------------------- the summary

SUMMARY_HEADER: Final[str] = (
    "What the records show, counted by code just now: facts that hint at how to make your next move, not tasks. Quoted "
    "words are the client's or yours.")
SUMMARY_UNREAD: Final[str] = (
    "coaching summary: the programme's records could not be read at the start of this turn, so nothing about them is "
    "shown and the coaching tool writes nothing in this turn. Work from the project's files, and say so if the "
    "client asks what the record holds.")
NO_PROGRAMME: Final[str] = (
    "coaching summary: this project has no programme record yet, so there is nothing to show and the coaching tool "
    "writes nothing.")


def rerun_note(written: Iterable[str]) -> str:
    ids = ", ".join(written) or "nothing"
    return (f"this turn was already answered once, on another model, and that answer recorded: {ids}. Those records "
            "stand: an identical write answers with its first id, so write only what is still missing.")


def plan_check_failed(plan: str, version: object, failures: int) -> str:
    return (f"plan check failed ×{failures}: {plan} version {version} is not checked, and nothing asks for the check "
            "again on its own: set plan_check with status retry queues it once more.")


def plan_check_lost(plan: str, version: object) -> str:
    return (f"plan check without a result: the check of {plan} version {version} was queued on an earlier day and "
            "nothing came back: set plan_check with status retry queues it once more.")


NONE: Final[str] = "none"
NEXT_LINE: Final[str] = "next line of the unit plan in force:"
NO_NEXT_LINE: Final[str] = "next line: none left in the unit plan in force."


def sitting_text_line(skill: str, shown: bool) -> str:
    """The line after `NEXT_LINE` while no sitting is open: where the text of a sitting is, before one opens."""
    if shown:
        return f"The text to run it by, `{skill}`, is shown above."
    return (f"The text to run it by, `{skill}`, is NOT in this conversation: call `use_skill {skill}` before you open "
            "the sitting.")


def unit_end_next(step: str, skill: str, shown: bool) -> str:
    """The line after `NO_NEXT_LINE`: the unit's end, and where that step's text is (`skill` empty: none of its own)."""
    if not skill:
        text = ""
    elif shown:
        text = f" Its text, `{skill}`, is shown above: act by it."
    else:
        text = (f" Its text, `{skill}`, is NOT in this conversation: call `use_skill {skill}` before you conclude the "
                "unit.")
    return f"the unit's end comes next, written by step `{step}`.{text}"


def way_to_tell(since: str) -> str:
    """The programme plan came into force and no sitting opened since."""
    return (f"  the programme plan is in force since {since}: how long the way is and what they will be able to do by when, "
            "where that is new to them")


def unit_to_tell(unit: str, since: str) -> str:
    """The plan of a unit came into force and no sitting of the unit opened yet."""
    return (f"  the plan of the unit {unit} is in force since {since}, and none of its lines was run yet: where the unit "
            "leads, what they will be able to do at its end and about when")


def change_to_tell(since: str, changed: str) -> str:
    """The plan was redrawn after a review and no sitting opened since; `changed`: the coach's own words of it."""
    return (f"  re-planned on {since}, in your own words of then: {changed}. What of it they will notice; nothing, where "
            "those words say that nothing changed")


STILL_TO_TELL: Final[str] = (
    "not told in a sitting yet, since none was opened after it. It was decided while the client was away, and they hear it "
    "once: a sentence or two at the start of the next sitting, in their own terms. What the talk since then has already told "
    "them is not said again:")


def open_triggers(entries: Sequence[str]) -> str:
    return (f"open re-plan triggers: {', '.join(entries)}. Each is a reason to change the plan; the next review weighs "
            "them, and the last_replan it writes names in triggers those it took up:")


REASON_GONE: Final[str] = (
    "If one of these says that a reason of the plan is gone, a line ahead that was made for it alone is of what no longer "
    "counts, and no sitting opens on it. What takes its place and by when is asked before one opens, if it was not asked "
    "yet. A line that holds without that reason can be run meanwhile. With the answer, or when the question stayed without "
    "one and no such line is left, `bound_for` is set to review: the lines ahead are redrawn once your reply is out, "
    "without an answer for what still stands.")
REASON_GONE_DAY: Final[str] = (
    "If one of these says that a reason of the plan is gone, the next line may have been made for it: then the message "
    "invites without naming that line, and what takes the reason's place is talked over when they come.")


PROGRAMME: Final[str] = "PROGRAMME"
OPEN_SITTING: Final[str] = "THIS SITTING"


def project_closed(closed_on: str, opened_on: str) -> str:
    """The days alone: what the coach makes of them is no matter of the summary."""
    return f"the project was closed on {closed_on} and opened again on {opened_on}"


def sitting_plan_header(word: str, line: str, at: str) -> str:
    """Over the plan of the open sitting; `word` is the type's for a sitting."""
    return (f"THE PLAN OF THIS {word.upper()}, {line}, as you made it at {at}: what you meant to reach. The order is "
            "free, and what the client brings can open any part.")


def sitting_unplanned(word: str, line: str) -> str:
    """In place of the plan of an open sitting that has none, of a type that keeps one."""
    return (f"THIS {word.upper()}, {line}, HAS NO PLAN: it was opened without one, so nothing here says what you mean to "
            f"reach in it or how that stands. Give it one now, in the tool that opens a {word}.")


def sitting_state_header(word: str, at: str, missed: str, unread: Sequence[str]) -> str:
    """Over how the parts of the plan stand: `at`, when that was said ("": never); `missed`, when a later reply left it
    out ("": none did); `unread`, the parts that did not read in it."""
    title = f"WHERE THIS {word.upper()} STANDS"
    if missed:
        since = f"what follows stands as of {at}" if at else "nothing was said of its parts before it either"
        return f"{title}: your last reply, at {missed}, carried no sitting_state that reads; {since}"
    if not at:
        return f"{title}: nothing was said of its parts yet"
    left = f"; not read there, so shown as it stood before: {', '.join(unread)}" if unread else ""
    return f"{title}, as you said it at {at}{left}"


# Each mark with its `finished`: listed after one, they read as words that stand by themselves.
_STATES_READ: Final[str] = "not reached; in work; finished alone; finished with_help; finished not_done"


def sitting_state_due(numbers: Sequence[str], unread: bool) -> str:
    """The last line under it: the key and the parts due; `unread`, the last value did not read, or not whole: then the
    words that do."""
    gapless = [f"p{n}" for n in range(int(numbers[0][1:]), int(numbers[0][1:]) + len(numbers))] == list(numbers)
    due = f"{numbers[0]} to {numbers[-1]}" if gapless and len(numbers) > 2 else ", ".join(numbers)
    return (f"`sitting_state` in your answer: {due}, {'each ' if len(numbers) > 1 else ''}as it stands after this reply"
            f"{f'. The words that read: {_STATES_READ}' if unread else ''}")


OPEN_POINTS_NOTE: Final[str] = "planned and not reached: a hint for the next plan, not a debt, and not for the client"


def open_points_header(counts: str) -> str:
    return f"OPEN POINTS → client/open-points.md · {OPEN_POINTS_NOTE}{f' · {counts}' if counts else ''}"


def open_points_inside(word: str) -> str:
    """Over the open points a part of the open sitting's plan works on."""
    return f"OPEN POINTS this {word} takes up, left by earlier plans → client/open-points.md"


OPEN_POINTS_UNREAD: Final[str] = "OPEN POINTS: not computed"


def open_points_left_out(count: int, day: str) -> str:
    return f"not read whole, begun before {day}: {count} unit{'s' if count > 1 else ''}, told only of what a line ahead needs"


def open_points_this_unit(day: str, page: str, some: bool) -> str:
    """The unit in progress was not read whole; `some`: a line ahead needs things of it, which are listed."""
    listed = "of what it left open only what a line ahead needs is listed" if some else "what it left open is not listed"
    return f"this unit began before {day}: {listed}, look in its plan → {page}"


def open_points_long(planned: str, passed_by: str, needed: str) -> str:
    """What stands open on the third day or later: `planned` by a sitting's plan, or in the line alone (`passed_by`); and
    the `needed` ones among them, which are not let go."""
    found = [*([f"three days or more without success: {planned}"] if planned else []),
             *([f"three days or more in the line but in no sitting's plan: {passed_by}"] if passed_by else [])]
    kept = f" (not {needed}: a line ahead needs it)" if needed else ""
    return f"{'; '.join(found)}. For the next plan: another way, the unit's closing line, or `let_go` with the reason{kept}"


DAY_SITTING: Final[str] = "THE SITTING OF THE CALL'S DAY"
DAY_ANSWERS_UNREAD: Final[str] = (
    "the day's answers were not read here, so no finished part below was checked against them")
LAST_SITTING: Final[str] = "THE LAST {word}"
LAST_SITTINGS: Final[str] = "the last sittings, the latest first:"
ANSWERED_LOOSE: Final[str] = (
    "answered today outside this line's sittings, counts only once a sitting of it is opened today")
ANSWERED_ELSEWHERE: Final[str] = "answered outside this line's sittings, so not counted"

# How the things of a line were answered toward it: of its own sittings alone, whatever is on record elsewhere.
TOWARD_LINE: Final[str] = "toward finishing this line: "
STILL_TO_COME: Final[str] = "still to come"


def answered_left_behind(days: Sequence[str]) -> str:
    """Under the answers of a line: what a report would still bring to it; `days`: the ids of each day, with the day."""
    return (f"in no sitting: {'; '.join(days)}. If a sitting of this line was held that day, report it for that day "
            "and name this line, and the answers count; if none was, only a new answer does")


COMING_UP: Final[str] = "LIFE → client/about.md"
WITH_CLIENT: Final[str] = "HOW"
ASKED_FOR: Final[str] = "ASKED FOR → client/about.md"


def on_the_page(ids: Sequence[str]) -> str:
    """The entries of a line that opens with the page holding them, which do not fit it whole."""
    return f"{', '.join(ids)}: too long to show here, whole on that page"


IDS: Final[str] = "ids in force:"
POLICIES: Final[str] = (
    "policies in force: the current values of the policies the texts name by id; act by these values, never by a "
    "number remembered from a text:")
STATUS_LINE: Final[str] = "status: {status}"




def no_recent_sitting(days: int, day: str) -> str:
    return (f"the last sittings: none in the last {days} days; the latest one was on {day}, and "
            f"client/sittings/{day[:7]}.md holds it")


AGREED_DAY, NO_AGREED_DAY = ", an agreed day", ", no agreed day"


def today_line(day: str, weekday: str, status: str, sittings: str, agreed: str = "") -> str:
    return f"today: {day} ({weekday}{agreed}) · status {status} · sittings today: {sittings}"


def direction_line(words: str) -> str:
    return f"direction: {words}"


def skipped_line(count: int) -> str:
    return f"{count} records this version cannot show."


def section_cut(section: str, budget: int, unit: str = "bytes") -> str:
    return f"section `{section}` was cut at its budget of {budget} {unit}; client/now.md holds it whole."


# ----------------------------------------------------------------------------- the progress section (§5.3.7 item 5)


def progress_header(step: str, intake: bool) -> str:
    window = " in this epoch" if intake else ""
    return (f"progress of `{step}`, counted by code from the records since its last exit{window}. An item is done once its "
            "write is recorded:")


def progress_exit_beliefs(done: bool) -> str:
    return f"- exit: every placed belief has a value or not_shown: {'yes' if done else 'no'}"


def progress_exit_findings(answered: int, findings: int) -> str:
    return f"- exit: every finding of the plan check answered: {answered} of {findings}"


def progress_exit_findings_not_in() -> str:
    return "- exit: every finding of the plan check answered: its findings are not in yet"


def progress_exit_fact(fact: str, state: str) -> str:
    return f"- exit: `{fact}`: {state}"


def progress_counted(items: Sequence[str]) -> str:
    """What the client has to have done before the step ends, each with how many of it are on record."""
    return f"- exit: done by them and on record: {'; '.join(items)}"


def progress_untold(items: Sequence[Tuple[str, str]]) -> str:
    """What only the client can say and has not been written: each by its attribute and in words."""
    return f"- exit: only they can say, not written yet: {'; '.join(f'{words} (`{name}`)' for name, words in items)}"


def progress_done(name: str, value: str) -> str:
    return f"- {name}: done ({value})" if value else f"- {name}: done"


def progress_not_shown(name: str) -> str:
    return f"- {name}: not shown"


def progress_none_yet(name: str) -> str:
    return f"- {name}: none yet"


def progress_open(name: str, gathered: str, until: str = "") -> str:
    return f"- {name}: open{f' until {until}' if until else ''}{f', {gathered}' if gathered else ''}"


def progress_shown(name: str, evidence: str) -> str:
    """A belief still open whose `evidence` (a checklist item's name, `kind:key`) is there."""
    return f"- {name}: open, though the {evidence.split(':')[-2]} is in"


def gathered(count: str) -> str:
    return f"{count} gathered" if count else ""


YES, NO, NOT_COMPUTED = "yes", "no", "not computed"

# ----------------------------------------------------------------------------- the pages (§5.3.3)



def page_header(path: str, what: str) -> str:
    return (f"[client/{path} · read-only, generated from the programme's records on this read · {what} Every line "
            "starts with its record's id and kind.]")


def window_header(k: int, m: int) -> str:
    return f"window {k} of {m}"


PAGE_WHAT: Final = {
    "index.md": "what each page holds.",
    "now.md": "the turn summary, uncut.",
    "for-client.md": "in plain words, what the record holds about the client: for when they ask what is known about them.",
    "about.md": "the client's givens and direction.",
    "programme.md": "phase, binding, plans and unit in force, results, triggers, breaks and return marks, "
                     "the project's close and its opening again.",
    "notes.md": "the notes, newest last, by month.",
    "open-points.md": (
        "what the unit plans named and no sitting reached, for whoever plans the next one: a hint, not a debt to work off, "
        "and nothing to show the client. The mark says what it still needs: never taught, it is to be taught; never "
        "tried, it wants an occasion; tried without success, or missed since its last success, another way; answered "
        "outside a sitting only, a sitting that asks it. Carried is the number of days a sitting took it on and ended "
        "without its success; one that was in the line and never in a sitting's plan had no try yet. From the third day on "
        "it is worth a decision: a part of its own in the next plan, a place in the unit's closing line, or letting go. A "
        "point leaves the page by a success, by a place in a line ahead, by a coming day set for its check once it was "
        "taught, or let go (add let_go with its id, and why); what a line ahead needs stays here through both, and what a "
        "line ahead names or needs is not let go."),
    "sittings": "the sittings of one month.",
    "evidence": "the evidence of one month.",
    "gate": "the evidence a unit's gate judges, from the fields the gate reads; a window of the unit's attempt.",
    "plan": ("one plan version: its record, whether it is in force, its prose, its outline line by line, and the "
             "findings of its plan check with the answer to each."),
    "type": "a page of the programme's type.",
}
INDEX_INTRO: Final[str] = (
    "The pages under client/ are generated from the programme's records on every read: view and grep read them, "
    "nothing writes them (the coaching tool writes the records). history <page> pattern=<text> lists how the values "
    "a page shows changed, newest first. A grep of the project's folder never searches them.")
INDEX_FORMS: Final[str] = (
    "grep forms: a record by its id (val-3, ev-12, a sitting's <day>:<box>:<seq>), an attribute by its stored name, "
    "a list entry by its id.")


def index_attribute(name: str, page: str, form: str) -> str:
    return f"- {name} · on {page} · {form}"


NO_OPEN_POINTS: Final[str] = "none: every thing the units read whole were given or their plans named was settled, is planned ahead, or was let go."
OPEN_POINTS_NOT_READ: Final[str] = "not computed: what they rest on could not be read; try the page again later."


def open_points_unit(unit: str, running: bool, day: str) -> str:
    return f"## unit {unit}, {'the one in progress' if running else 'an earlier one'} (read back to {day})"


OPEN_POINTS_LET_GO: Final[str] = "## let go"


def open_points_not_whole(day: str) -> str:
    return f"## begun before {day}, so not read whole and told only of what a line ahead needs; each with its plan"


def not_a_page(path: str) -> str:
    return f"{path} is not a page of this programme; view client/ lists them"


NO_CLIENT_ROOT: Final[str] = "client/ holds a coaching programme's pages; this run's project has none"
READ_ONLY: Final[str] = "client/ is generated from the programme's records: view, grep and history read it; nothing changes it"
PAGES_UNREAD: Final[str] = "the programme's records could not be read; try the page again later"
HISTORY_NEEDS_PAGE: Final[str] = "history of client/ names one page: history client/<page> pattern=<text>"


def history_group(attribute: str, key: str) -> str:
    return f"## {attribute}:{key}" if key else f"## {attribute}"


def page_cut(names: Sequence[str], limit: int) -> str:
    return f"[page cut: it holds the first {limit} of {', '.join(names)}, and there are more]"


def history_cut(limit: int) -> str:
    return f"[history cut at {limit} bytes: name a narrower pattern]"
