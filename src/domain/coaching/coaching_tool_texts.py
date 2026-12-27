"""The `coaching` write tool's texts: its description, its fields' descriptions, and every answer it gives
(COACHING_PLATFORM_RFC §5.3.1, §5.3.7). Pure: stdlib and domain. Code texts, shipped by deploy; every answer is a tool
result and says `Tool note:` or `Tool error:` (CLAUDE.md: code-written text never claims the system's voice).

The texts explain what a write is for before its rules: the programme's record is kept from these writes alone, so a
model that knows why writes as it goes. They hold no example (a model copies an example literally); what must hold is
enforced by code, and every refusal says what to send instead.

Public interface:
    COACHING_TOOL, COACHING_DESCRIPTION, PARAMS              the declaration's texts
    call_refused(reason), call_answer(step, lines, written, refused), item line builders, the refusal reasons
    field_forms(specs, ids_named)                    how a time, a day or ids are sent, for a refusal about them
    step_open(step, missing, untold, by, tasks, bound)     why a step of the acquaintance does not end
    modality_refusals(answer, modality) -> int      how many items of an answer were refused for how the words came
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Final, Iterable, Mapping, Optional, Sequence, Tuple

from ..code_signal import cut_at_word, signal_value
from .extension.vocabulary import FieldKind, FieldSpec
from .names import INTAKE, MAX_EVIDENCE_NOTE, TURN, TURN_QUOTE

COACHING_TOOL: Final[str] = "coaching"
OPS: Final = ("set", "add", "observe", "note", "plan")

COACHING_DESCRIPTION: Final[str] = (
    "Writes what this coaching programme learns into its record, beside your reply. The record is the programme's "
    "memory: what is in force about the client and the programme, the evidence each judgement rests on, notes and "
    "plan versions. The summary you see on every turn, the pages under client/ and every count and due are computed "
    "from it, and nothing you only say in a reply is kept once the conversation folds. So write each answer, sample or "
    "estimate in the turn it arrives. One call carries the writes of one step: `step` names it, and every item of "
    "`records` is written by it; writes of two steps are two calls. Each item is applied on its own, in the order "
    "given, and answered on its own; a refused item writes nothing and says what to send instead. Code adds the dates, "
    "ids, provenance, counts and quoted words: never write them yourself. Every item carries `why`, the reason in one "
    "sentence. The ops: set (a value of an attribute, merged onto the value in force), add (a new entry of a list "
    "attribute), observe (evidence of a registered kind from the client's words of this turn), note (a free note on a "
    "topic, never read by code), plan (a plan version, saved out of force unless `in_force`). A plan saved at a "
    "milestone (a frame's first plan, the plan after a re-intake, a setting change, the plateau's option, or a "
    "milestone of the programme's type) is checked by an independent plan check before it may come into force: code "
    "marks the check pending, the check's findings arrive as records, you answer each finding with set on the "
    "attribute finding, keyed by the finding's id, and a revision cites the findings it accepted. Until every finding "
    "is answered and the accepted ones are cited, the version stays out of force, and the answer says what is "
    "missing. A check can fail to be made; the summary says so, and nothing else asks for it again: set plan_check "
    "with the single field status retry queues it once more. Until it is made a programme plan stays out of force, "
    "and a unit plan derived from the checked version comes into force marked unchecked, a mark code takes off when "
    "the check asks nothing more of it.")

PARAMS: Final = {
    "step": ("The step every item of this call is written by: a step the programme runs. It becomes each record's "
             "provenance, and the step's due and conclusion are read from it, so name the step you are working in, "
             "not the one that comes next."),
    "records": "The writes of this call, applied one by one in the order given.",
    "op": "set, add, observe, note or plan.",
    "as": ("A label of this item, unique in the call; a later item of the same call names this item's record by the "
           "label with a leading $."),
    "attribute": "set, add: the attribute written, by its stored name.",
    "key": ("set: which value of the attribute: a part of a parted attribute, an entry id of a list (or the $label of "
            "the item that added it), or the key of a keyed attribute (a finding's id for finding); none for a single "
            "attribute."),
    "fields": ("set, add, observe: the typed fields by name, as the attribute or the evidence kind declares them; a "
               "date as yyyy-mm-dd, a time as hh:mm; on set a null clears a field and a field left out keeps its "
               "value. The words of a value or of an entry go in text, a goal's in what. A list entry stays open, and is counted and shown as such, until it is ended: set on it with "
               "status ended closes it, and that is also how an agreed move or an event is called off; a pause ends "
               "by its resumes_on, set on it by its key: today's date when the client is back today, tomorrow's on the "
               "day the pause itself began; a stopped programme is opened again this way too; and a re-plan "
               "trigger is taken up by the last_replan that names it in triggers."),
    "value": ("set: the one field of an attribute that has a single field, or the field value of one that has several, "
              "given without its name."),
    "standing": ("set: how firm a belief is, one of its declared standings; a step that does not conclude the belief "
                 "keeps it provisional. not_shown says that nothing has shown it yet and needs no fields; intake may "
                 "write it too, though it concludes no belief."),
    "why": "The reason for this write, in one sentence. Every write carries one.",
    "cites": ("set, plan: the records this one rests on: by id, by $label, by attribute or attribute:key (the value "
              "in force), or sitting:today (today's latest sitting; sitting:today:<box> names the box). A concluding "
              "write cites the evidence it read, and a plan revision the findings it accepted; code keeps the name "
              "and the record it resolved to."),
    "kind": "observe: the evidence kind. plan: programme_plan or unit_plan.",
    "about": ("observe, note: what the evidence or note is about: by id, $label, a pack id, attribute or "
              "attribute:key, or sitting:today (sitting:today:<box> names the box)."),
    "note": (f"observe: a short remark of yours on the evidence, up to {MAX_EVIDENCE_NOTE} characters; the client's "
             "words are copied by code."),
    "quote": ("observe: the client's words this evidence rests on, as they wrote them in this turn; code finds them "
              "and stores them as written. Leave it out to keep the turn's words whole. In a run that reads a file with "
              "the client's words, a call's text, always give it: the words are found in that file, not in this turn. "
              "A kind that is kept with the turn's words whole takes none: one sent with it is left out."),
    "topic": "note: one word naming what the note is about.",
    "text": "note: the note. plan: the plan's prose.",
    "for": "plan: what the plan is for: the frame value of a programme plan, the unit id of a unit plan.",
    "derived_from": ("plan: the version of this plan that this one revises, by id or $label. Its prose stays unless text is "
                     "sent, and its cites stay beside those sent, but for the cite of an entry that is ended by now."),
    "outline": ("plan: the units of a programme plan, or the lines of a unit plan, each an object, in order; code numbers "
                "them. The version is saved with the lines listed here and no others. Writing a line takes time, so one that "
                "the version in derived_from holds already is not written again: line, with the number it has there, stands "
                "for the whole of it, and a field sent beside line takes the place of that line's own, null taking it out. "
                "An entry without line is a new line, with the plan's line fields. What a line needs in your own words goes "
                "in the same object, in fields you name yourself: they are kept and shown whole with the line, so its first "
                "write holds all of it. Misses are counted over a unit's "
                "lineage: a unit of a programme plan that carries on an earlier plan's unit under another number names it in lineage; a new unit "
                "under a number an earlier unit had names a lineage of its own; left out, the lineage is the unit's "
                "own id."),
    "in_force": ("plan: true to bring this version into force when it is saved; a version under an open plan check "
                 "stays out of force until its findings are answered and the accepted ones cited. A saved programme "
                 "plan is brought into force later by set on programme_plan with its plan id."),
}


def at_most(maximum: float) -> str:
    return f"up to {maximum:g} characters"


LINE_OF_BASE: Final[str] = "the number of a line of the version in derived_from; a new line has none"


# ----------------------------------------------------------------------------- the call


def call_refused(reason: str) -> str:
    return f"Tool error: nothing was written: {reason}."


def _listed(names: Iterable[str]) -> str:
    return ", ".join(names) or "none"


def step_missing(steps: Sequence[str], bound_for: str) -> str:
    return (f"the call names no step; name the step every item of the call is written by, one of: {_listed(steps)}; "
            f"the programme is bound for {bound_for or 'no step yet'}")


def step_unknown(step: str, steps: Sequence[str], bound_for: str) -> str:
    return (f"this programme runs no step {step!r}; name one of: {_listed(steps)}; the programme is bound for "
            f"{bound_for or 'no step yet'}")


RECORDS_NOT_LIST: Final[str] = "records is a list of the call's writes, one object per write"
RECORDS_NOT_JSON: Final[str] = ("records came as text that does not read as a JSON array of the call's writes: it is "
                                "not valid JSON; send the call again")
RECORDS_EMPTY: Final[str] = "records holds no write"
RUN_UNREAD: Final[str] = ("the programme's record could not be read when this run started, so nothing is written in "
                          "this run; tell the client their words are not yet recorded, and write them in a later turn")
NO_PROGRAMME: Final[str] = "this project holds no coaching programme yet, so there is no record to write in"
STORE_FAILED: Final[str] = "the record could not be written now"


def call_answer(step: str, lines: Sequence[str], written: int, refused: int) -> str:
    """The answer of a call that ran: a head line, then one line per item, in order."""
    head = "Tool error" if refused and not written else "Tool note"
    return "\n".join([f"{head}: {written} of {len(lines)} items written by step {step}"
                      + (f"; {refused} refused, each says what to send instead." if refused else ".")] + list(lines))


# ----------------------------------------------------------------------------- one item


def item_line(index: int, op: str, text: str) -> str:
    return f"{index}. {op}: {text}"


def written_as(what: str, record_id: str) -> str:
    return f"{what} written as {record_id}"


_CLIENT_WORDS: Final[str] = "the client's words are"


def _kept_of(what: str, sent: int, kept: int) -> str:
    return f"; {what} kept to the first {kept} of {sent} characters"


def note_cut(sent: int, kept: int) -> str:
    return f"{_kept_of('its text is', sent, kept)}: write what comes after them as a second note" if sent > kept else ""


def evidence_note_cut(evidence: str, sent: int, kept: int) -> str:
    return (f"{_kept_of('your note on it is', sent, kept)}: write what comes after them as a note about {evidence}"
            if sent > kept else "")


def quote_left_out(kind: str) -> str:
    return f"; the quote is left out: {kind} is kept with the words of the whole turn"


def unlinked_tail(refused: Sequence[str], unknown: Sequence[str], again: bool) -> str:
    """References of a written item to labels that no written item has: `refused`, those of items this call refused;
    `unknown`, those no earlier item has. `again`: whether the item is one to set again with the reference."""
    if not refused and not unknown:
        return ""
    why = [f"the item labelled {', '.join(refused)} was refused"] if refused else []
    why += [f"no earlier item of this call has the label {', '.join(unknown)}"] if unknown else []
    how = ("; once that record is written, set this again naming it, its why starting with the word correction"
           if again else "")
    return f"; one of its references points at no record: {' and '.join(why)}{how}"


def day_come(field: str, day: str, settled: bool) -> str:
    """The day a value was due on, judged anew by a write that names no new day: `settled` by one that calls the thing
    known; else it stands as due, so that what still needs a look is not lost."""
    how = f"set {field}, with a why that starts with the word correction"
    if settled:
        return f"; this answers the day set for it, {day}, and no new one is set: if it is to be looked at again, {how}"
    return f"; it was due on {day} and stays due, since this does not call it known: for another day, {how}"


WRONG_NOT_READ: Final[str] = "; whether it went wrong since it was last judged is not known: a read failed"


def went_wrong(records: Sequence[Tuple[str, str, str]], first: bool, shown: int = 3, words: int = 80) -> str:
    """What the record holds against a thing just called known: (id, client day, the client's words) of each, oldest
    first; `first`: it was never judged before. The newest `shown` are named."""
    if not records:
        return ""
    named = "; ".join(f"{id} of {day}" + (f", {signal_value(cut_at_word(said, words), words)}" if said.strip() else "")
                      for id, day, said in reversed(records[-shown:]))
    count = "1 record says" if len(records) == 1 else f"{len(records)} records say"
    earlier = f"; and {len(records) - shown} before them" if len(records) > shown else ""
    return (f"; {'before this, its first judgement,' if first else 'since it was last judged'} {count} that it went wrong "
            f"({named}{earlier}). It stands as you wrote it: where that weighs more than what went right, set it again, its why "
            "starting with the word correction")


def of_nothing(fields: Sequence[str]) -> str:
    """An answer or a miss that says in none of `fields` what it is of."""
    return (f"; it names no {' and no '.join(fields)}, so nothing the course teaches is judged by it; only if the course has "
            "an id for what it is of, send it again with that id") if fields else ""


def client_words_cut(sent: int, kept: int) -> str:
    return (f"{_kept_of(_CLIENT_WORDS, sent, kept)}: if the part that matters comes after "
            f"them, observe it again with a quote of that part alone" if sent > kept else "")


def not_applied(what: str, record_id: str, reason: str) -> str:
    return f"{what} kept as {record_id} but not applied: {reason}"


def no_op(record_id: str) -> str:
    return f"already written in this turn as {record_id}; nothing more was written"


def no_op_file(record_id: str) -> str:
    return f"already written from this file as {record_id}; nothing more was written"


AMEND_WHAT: Final[str] = ("a correction names the record it corrects and gives what stands instead: into, a list of the "
                          "fields that change, one entry for each record it becomes, or withdraw")

AMEND_SAME: Final[str] = "two entries of into are the same record; each record it becomes says something of its own"


def evidence_unknown(record_id: str) -> str:
    return f"{record_id or 'the record named'} is no piece of evidence on record"


def evidence_replaced(record_id: str, by: Sequence[str]) -> str:
    """A correction of a record that no longer counts: the first one stands, and is itself the one to correct."""
    return f"{record_id} is already corrected; what stands instead is {_listed(by)}"


def corrected_as(record_id: str, ids: Sequence[str], withdrawn: bool) -> str:
    return f"{record_id} {'withdrawn by' if withdrawn else 'corrected as'} {_listed(ids)}"


def item_refused(reason: str) -> str:
    return f"not written: {reason}"


ITEM_NOT_OBJECT: Final[str] = "an item of records is an object"
OP_UNKNOWN: Final[str] = "op is one of set, add, observe, note, plan"
WHY_MISSING: Final[str] = "every write carries why, its reason in one sentence"
FIELDS_MISSING: Final[str] = "set and add give fields, or value for the only field or the one of that name"
TEXT_MISSING: Final[str] = "a note gives its text"
TOPIC_MISSING: Final[str] = "a note gives its topic, one word"
FOR_MISSING: Final[str] = "a plan names what it is for: a frame value, or a unit id"
TURN_TEXT_MISSING: Final[str] = ("this run carries no words of the client's, so there is nothing to observe; "
                                 "write a note instead")
FILE_NEEDS_QUOTE: Final[str] = ("this run reads a file with the client's words, so evidence is a quote from it: give "
                                "quote with their words as the file has them")
STANDING_NOT_PROVISIONAL: Final[str] = "this step does not conclude the belief, so its standing is kept provisional"
STANDING_WEAKER: Final[str] = "the value in force has a stronger standing in this epoch"


def label_taken(label: str) -> str:
    return f"the label {label!r} is already used in this call; give each item its own"


def attribute_unknown(attribute: str, meant: Sequence[str], near: Sequence[str]) -> str:
    """`meant`: the attributes declared under that name with their package before it; `near`: the closest names."""
    named = (f"name it as it is stored: {' or '.join(meant)}" if meant else
             f"the closest the programme declares are {_listed(near)}, and client/index.md names every one")
    return f"no attribute {attribute!r}; {named}"


def attribute_by_code(attribute: str) -> str:
    return f"{attribute} is written by code, never by a write"


def attribute_by_plan(attribute: str) -> str:
    return f"{attribute} comes into force through a plan saved with in_force, never by set"


# ----------------------------------------------------------------------------- plans and I7 (§5.3.6)

PLAN_ID_MISSING: Final[str] = ("set programme_plan names the saved version to bring into force by its id (fields plan, "
                               "or value); code fills its version")
CHECK_CHANGED: Final[str] = ("the plan check changed while this write was made; send the write again, and it is "
                             "checked against the check as it is now")


def plan_unknown(plan: str) -> str:
    return f"no saved programme plan {plan!r}; name a saved version by its id, or save the version first"


def finding_unknown(finding: str, findings: Sequence[str]) -> str:
    return (f"no finding {finding!r} of an open plan check; the open checks' findings are {_listed(findings)}; "
            f"answer each by its id")


def i7_no_findings(checked: str, version: object, plan: str) -> str:
    under = f"{checked} version {version}" if checked else "a plan"
    return (f"the plan check of {under} is open and its findings are not in for {plan} or the version it derives "
            f"from; the version is kept out of force until they are, and are answered")


def i7_failed(checked: str, version: object, failures: int, plan: str) -> str:
    return (f"the plan check of {checked} version {version} was not made: the checker failed {failures} times; ask "
            f"for it again with set on plan_check, status retry, and {plan} is kept out of force until its findings "
            f"are in and answered; a unit plan derived from {checked} may come into force unchecked meanwhile")


CHECK_RETRY_ONLY: Final[str] = ("plan_check is written by code, all but one write: set plan_check with the single "
                                "field status retry, no key, asks for a check that failed once more")
CHECK_NOT_FAILED: Final[str] = ("no plan check asks to be made again: none failed, and one queued today is still "
                                "under way; its findings arrive on their own")


def check_retry(plan: str, version: object, record_id: str) -> str:
    return (f"the plan check of {plan} version {version} is queued again ({record_id}); its findings arrive as "
            f"records")


def i7_unanswered(findings: Sequence[str]) -> str:
    return (f"findings not answered yet: {_listed(findings)}; answer each with set on finding, keyed by its id, "
            f"status accepted or rejected, then bring the version into force")


def i7_uncited(findings: Sequence[str]) -> str:
    return (f"accepted findings not cited by this version: {_listed(findings)}; save a revision of this "
            f"version that takes them in and cites them, naming by number the lines that stay, and bring that one into force")


def unit_part_missing(result: str) -> str:
    what = "the part the gate was not met on" if result == "not_met" else "the part that was not run"
    return f"a unit_result of {result} names in part {what}; the next unit plan carries it"


def second_unit(running: str) -> str:
    return (f"the programme plan's first check is still open and unit {running} runs under it; no second unit comes "
            f"into force until the programme plan does")


def not_a_list(attribute: str) -> str:
    return f"add takes a list attribute and {attribute} is not one; use set"


def key_needed(attribute: str) -> str:
    return f"{attribute} takes a key: name which value of it is written"


def entry_needed(attribute: str) -> str:
    return f"{attribute} is a list: add a new entry with op add, or name by its id, as key, the entry this changes"


def part_unknown(attribute: str, parts: Sequence[str]) -> str:
    return f"{attribute} has the parts {_listed(parts)}"


def entry_unknown(attribute: str, key: str) -> str:
    return f"{attribute} has no open entry {key!r}; add a new entry, or name one by its id"


def let_go_not_planned(thing: str) -> str:
    return f"no unit plan names {thing!r}, so there is nothing to let go; name an open point by its id"


def let_go_ahead(thing: str, line: str) -> str:
    return (f"{thing} is still planned: line {line} of the unit plan in force names it, so letting it go would leave the plan "
            "saying the opposite; take it out of the plan first, or leave it")


def let_go_needed(thing: str, line: str) -> str:
    return (f"{thing} is still needed: what line {line} of the unit plan in force works on uses it, so that line would run "
            "without it; change that line first, or give it a place before it")


def entry_closed(attribute: str, key: str, status: str) -> str:
    return f"the entry {key} of {attribute} is {status} already; add a new entry, or name an open one"


def entry_status(attribute: str) -> str:
    taken = (" (a re-plan trigger is marked taken by code, by the last_replan that names it in triggers)"
             if attribute == "replan_trigger" else "")
    return f"an entry of {attribute} takes the status ended, and no other{taken}"


PAUSE_ENDS_BY_DAY: Final[str] = ("a pause has no status to set: it ends on its first active day, so set its resumes_on "
                                 "by its key to that day, today's when the client is back today (tomorrow's on the day "
                                 "the pause itself began); a stopped programme is opened again this way too")
ENTRY_ENDED: Final[str] = "; the entry is ended"
PLAN_CHANGED: Final[str] = "the unit plan in force changed while this was written; send it again"
SITTING_CHANGED: Final[str] = ("a sitting opened while this pause was written; send the pause again, and it closes "
                               "that sitting with what it holds")


def triggers_taken(entries: Sequence[str]) -> str:
    return f"; re-plan triggers taken: {_listed(entries)}" if entries else ""


def takes_no_key(attribute: str) -> str:
    return f"{attribute} has one value and takes no key"


def span_overlaps(other: str) -> str:
    return f"the span shares days with the span {other}; change that one, or give this one other days"


def frame_unknown(frames: Sequence[str]) -> str:
    return f"a programme plan is for a frame value: one of {_listed(frames)}"


def key_invalid(key: str) -> str:
    return f"the key {key!r} holds a slash or is empty"


def fields_refused(problems: Sequence[str]) -> str:
    return "; ".join(problems)


def fields_taken(name: str, fields: Sequence[str]) -> str:
    """What `name`, an attribute or an evidence kind, may be sent with."""
    return f"{name} takes the {'field' if len(fields) == 1 else 'fields'} {_listed(fields)}"


def field_forms(specs: Sequence[FieldSpec], ids_named: bool) -> Tuple[str, ...]:
    """How the fields a refusal is about are sent, those whose kind alone does not say it: a sentence sent for a time or
    for weekdays is what a model tries next when it is told the field's name only. `ids_named`: the refusal lists the ids
    a field takes already."""
    said = []
    for spec in specs:
        ids = spec.kind is FieldKind.IDS and spec.values
        form = ("a time alone, as hh:mm" if spec.kind is FieldKind.TIME else
                "a day alone, as yyyy-mm-dd" if spec.kind is FieldKind.DATE else
                "the ids alone, separated by commas" + ("" if ids_named else f", out of {', '.join(spec.values)}")
                if ids else "")
        said += [f"send {spec.name} as {form}"] if form else []
    return tuple(said)


def span_lacks(form: str, kinds: Sequence[str], missing: Sequence[str]) -> str:
    return f"{form}; break_kind is one of {_listed(kinds)}; start is a day; not given: {_listed(missing)}"


def one_of(values: Sequence[str]) -> str:
    return f"one of: {', '.join(values)}"


def field_by_code(field_name: str) -> str:
    return f"the field {field_name} is written by code, never by a write"


def standing_unknown(attribute: str, standings: Sequence[str]) -> str:
    return f"{attribute} takes a standing of {_listed(standings)}"


def same_day(step: str, attribute: str, record_id: str) -> str:
    return (f"step {step} already wrote {attribute} on this client day ({record_id}); a second value by the same step "
            f"on the same day is refused unless it corrects the first, written with a why that starts with the word "
            f"correction")


def intake_open(unplaced: Sequence[str]) -> str:
    return (f"intake does not conclude yet: these placed beliefs have neither a value nor not_shown in this intake: "
            f"{_listed(unplaced)}; write each, then conclude")


def tasks_open(step: str, tasks: Mapping[str, str], bound: bool) -> str:
    """`tasks`: what is short of its count, each as it stands, and the belief that closes it."""
    stays = "Until they are in, `bound_for` is left as it is. " if bound else ""
    beliefs = " or ".join(f"`{name}`" for name in dict.fromkeys(tasks.values()))
    return (f"{step} does not conclude yet: these tasks are not on record: {'; '.join(tasks)}. They are held with the "
            "learner, in this meeting or the next; a record of what did not happen would aim the whole course wrong. "
            f"{stays}When they cannot or will not do more, a skill short of its tasks is closed by its "
            f"{beliefs}, from what is on record, or `not_shown` with nothing on record; it counts when written on "
            "a later day than the last task")


def step_open(step: str, missing: Sequence[str], untold: Sequence[Tuple[str, str]], by: str = "",
              tasks: Mapping[str, str] = MappingProxyType({}), bound: bool = False) -> str:
    """Why a step of the acquaintance does not end: what its record lacks, what only the client can say (each by its
    attribute and in words), and what they have not done yet (`tasks`, by how each stands, with its belief); `by`: the step that wrote,
    told what to do when it is another one. `bound`: whether the course is bound for the step already; then nothing asks to
    bind it again, since that write by the step itself would begin its window anew."""
    said = []
    if missing:
        said.append(intake_open(missing) if step == INTAKE else
                    f"{step} does not conclude yet: not in force: {_listed(missing)}; write each, then conclude")
    if untold:
        named = "; ".join(f"{words} (`{name}`)" for name, words in untold)
        said.append(f"{step} does not conclude yet: only the client can say these, and nothing of them is written: {named}. "
                    "The step goes on until each is there; that they would rather not say is an answer too, written in its "
                    "place as they said it")
    if tasks:
        said.append(tasks_open(step, tasks, bound))
    if by and by != step:
        until = "leave `bound_for` as it is" if bound else f"bind the course for {step}"
        said.append(f"The course has not left {step}: write what is missing by a call with step {step}, and until then {until}")
    return ". ".join(said)


def evidence_kind_unknown(kind: str, kinds: Sequence[str]) -> str:
    return f"no evidence kind {kind!r}; the programme registers {_listed(kinds)}"


def _with_quote(source: str, allowed: Sequence[str]) -> str:
    """What to send for a kind that wants the client's exact words, when the turn's were sent whole."""
    return "; send it with a quote of their words" if source == TURN and TURN_QUOTE in allowed else ""


def source_refused(kind: str, source: str, allowed: Sequence[str]) -> str:
    return f"{kind} is not taken from a {source} source; it takes {_listed(allowed)}{_with_quote(source, allowed)}"


def source_by_refused(kind: str, field_name: str, value: Optional[str], source: str, allowed: Sequence[str]) -> str:
    """A record whose field narrows where it may come from (`evidence_sources.py`)."""
    if value is None:
        return f"{kind} names its {field_name}: where it may come from depends on it"
    return (f"{kind} with {field_name} {value} is not taken from a {source} source; it takes {_listed(allowed)}"
            f"{_with_quote(source, allowed)}")


def _not_from(modality: str) -> str:
    return f" is not taken from {modality} words; it takes "


def modality_refused(kind: str, modality: str, allowed: Sequence[str]) -> str:
    return f"{kind}{_not_from(modality)}{_listed(allowed)}"


def modality_refusals(answer: str, modality: str) -> int:
    """How many items the call's answer refuses because of how the client's words came: sending them again changes
    nothing, while any other refusal says what to send instead."""
    return answer.count(_not_from(modality))


def plan_kind_unknown(kinds: Sequence[str]) -> str:
    return f"a plan's kind is one of {_listed(kinds)}"


# ----------------------------------------------------------------------------- what a written item says


def set_what(attribute: str, key: str = "") -> str:
    return f"{attribute}{':' + key if key else ''}"


def entry_what(attribute: str, entry: str) -> str:
    return f"{attribute} entry {entry}"


def plan_what(kind: str, for_: str, version: int) -> str:
    return f"{kind} for {for_}, version {version},"


OUTLINE_NOT_LIST: Final[str] = "the whole outline, since it is no list of lines"
LINE_NOT_OBJECT: Final[str] = "it is no object, so the lines after it move up by one"
IN_FORCE_NOT_FLAG: Final[str] = "; saved out of force: in_force takes true or false, and what was sent is neither"


def outline_line_dropped(line: int, reason: str) -> str:
    return f"line {line}: {reason}"


def line_field_gone(name: str) -> str:
    return f"{name}: a line no longer takes this field"


def ids_dropped(name: str, entries: Sequence[str]) -> str:
    return (f"{', '.join(entries)} in field '{name}': an entry is one bare id, or one name of your own with no space "
            f"in it, and what you say about it goes in another field")


def outline_line_cut(line: int, name: str, kept: int, sent: int) -> str:
    return f"line {line}: of the {sent} characters of {name} the first {kept} fit"


def outline_told(plan: str, dropped: Sequence[str], cut: Sequence[str], lines: int, in_force: bool) -> str:
    """What of a plan's outline was not saved as sent (§5.3.1: such a plan is answered as done), and
    how to mend it: `lines`, how many the saved version has, `in_force`, whether it came into force."""
    if not dropped and not cut:
        return ""
    said = [f"saved without these parts of the outline (lines counted as sent): {'; '.join(dropped)}"] if dropped else []
    said += [f"saved with these texts cut to their field's greatest length (lines counted as sent): {'; '.join(cut)}"] if cut else []
    keep = ", with in_force true," if in_force else ""
    how = (f"save a revision derived from {plan}{keep} whose outline names each of its lines by its number there, in line, "
           "and beside it gives only the fields to mend" if lines else
           f"save a revision derived from {plan}{keep} with the whole outline")
    lost = any(LINE_NOT_OBJECT in part for part in dropped)
    whole = "; a line left out whole is sent anew in its place, without line" if lost and lines else ""
    needed = "Where what was cut off matters, or for the rest" if cut and dropped else (
        "Where what was cut off matters" if cut else "To mend it")
    return f"; {'; '.join(said)}. {needed}, {how}{whole}"


def units_moved(plan: str, moved: Sequence[Tuple[int, int, str]], in_force: bool) -> str:
    """Units taken over under another number with no lineage named: `moved`, each its number, the one it had, its lineage."""
    if not moved:
        return ""
    named = "; ".join(f"u{now} was u{was}: lineage {lineage}" for now, was, lineage in moved)
    keep = ", with in_force true," if in_force else ""
    return ("; saved, with units under another number than they had and no lineage named, so that their misses would be "
            f"counted as those of the unit that had the number before: {named}. Save a revision derived from {plan}{keep} "
            "whose outline names each of its units by its number there, in line, and beside line gives these their lineage")


def _send_base(newest: str) -> str:
    return (f"the newest version of this plan is {newest}: send derived_from {newest}, and the numbers its lines have there"
            if newest else "no version of this plan is saved yet: send every line whole, without line")


def outline_base_missing(named: str, newest: str) -> str:
    """A pointing entry with no version to point into: `named`, what derived_from was sent as, if anything."""
    why = f"derived_from names {signal_value(named)}, under which no plan is saved" if named else "derived_from is not given"
    return (f"an entry of the outline with line stands for a line of the version in derived_from, and {why}; "
            f"{_send_base(newest)}")


def outline_base_other(plan: str, of: Tuple[str, str], this: Tuple[str, str], newest: str) -> str:
    return (f"{plan} is a {of[0]} for {of[1]} and this is a {this[0]} for {this[1]}: an entry with line takes over a line of "
            f"the same plan alone; {_send_base(newest)}")


def outline_lines_unknown(entries: Sequence[Tuple[int, str]], plan: str, lines: int) -> str:
    """Entries, each by its place in the outline, that point at a line the version has not."""
    named = ", ".join(f"line {signal_value(line)} (entry {n})" for n, line in entries)
    has = "no lines" if not lines else "one line, 1" if lines == 1 else f"the lines 1 to {lines}"
    return (f"{plan} has {has}, and the outline names {named}: send the number a line has in {plan}, or, for a new line, the "
            "line whole, without line")


def outline_base_older(plan: str, newest: str) -> str:
    return (f"{newest} is a newer version made from {plan}, and a change of {plan} would lose what {newest} changed: send the "
            f"change again with derived_from {newest}, and the numbers the lines have there")


PLAN_NOT_COUNTED: Final[str] = "; what this version leaves out was not counted: a read failed"


def plan_counted(count: str) -> str:
    """What the type counts of a programme plan (`PackSpec.plan_count`), `count` in its own words."""
    return f"; counted by code: {count}" if count else ""


def label_unknown_tail(name: str, label: str) -> str:
    return f"; saved without {name}: no earlier item of this call has the label {label}"


def source_unknown_tail(name: str) -> str:
    """`derived_from` names no saved plan version (`name` quoted): kept, and read as no revision."""
    return (f"; derived_from names {name}, and no plan is saved under that id, so this version counts as a revision of "
            f"none. If it revises one, save it again with that plan's id in "
            "derived_from: a line that stands in that plan as it does here is then named by its number there")


def in_force_tail(unit: str = "", attempt: int = 0, line: str = "", under_check: int = 0,
                  unchecked: bool = False, goes_on: bool = False) -> str:
    """What a version coming into force changed. `goes_on`: a unit plan of the attempt already running, a revision,
    whose lines are offered from its first again: the pointer does not know which of them an earlier version ran."""
    tail = "; in force"
    if unchecked:
        tail += (" marked unchecked: its plan check failed and is still owed; ask for it with set on plan_check, "
                 "status retry")
    if under_check:
        tail += f" under the check of the programme plan's version {under_check}"
    if unit:
        tail += f"; unit {unit} opened, attempt {attempt}" + (f", next line {line}" if line else "")
    if unit and goes_on:
        tail += ("; the attempt goes on under this version, whose lines are offered in order from its first, so a line "
                 "listed here that an earlier version already ran is offered again")
    return tail


def not_in_force_tail(reason: str) -> str:
    return f"; kept out of force: {reason}"


def check_pending_tail(milestone: str) -> str:
    return (f"; saved at the milestone {milestone}, so its plan check is pending: its findings arrive as records, and "
            f"it comes into force once each is answered and the accepted ones are cited")


def set_kept(attribute: str, plan: str, reason: str) -> str:
    return f"{attribute}: {plan} is kept, not in force: {reason}"


BOUND_MEANWHILE: Final[str] = (
    "the client wrote while this run was planning, and the programme was bound anew in that talk, which stands. Leave it, "
    "write the rest and end; what it asks for is made after this")


def replan_trigger_text(plan: str, checked: str) -> str:
    return (f"the programme plan {plan} came into force in place of {checked}, the version the unit in force was "
            f"planned under, so the unit is planned again against {plan}")


def replan_tail(entry: str) -> str:
    return f"; a re-plan trigger is open ({entry}): the unit was planned under another version"


def mark_ended_tail(unit_plan: str) -> str:
    return f"; the unit plan in force ({unit_plan}) runs under it now, no longer under check"


UNCHECKED_ENDED: Final[str] = ("; every finding of its plan check is answered and none was accepted, so the unit plan "
                               "in force is no longer marked unchecked")


def unit_end_tail(result: str, part: str, unit: str, misses: int, unscored: int = 0) -> str:
    """What follows a unit's result (kernel concept 3.8, PP-28)."""
    if unscored == 1:
        return (f"; the gate of unit {unit} was not scored on {part}, which counts as no miss: run it once more, the "
                f"unit planned again with only what that part needs; if it is missing because a call was never sent, "
                f"do not run it again: carry it into the next unit")
    if unscored > 1:
        return (f"; the gate of unit {unit} was again not scored, now on {part}: do not run it again. A part "
                f"that is missing because a call was never sent stays unscored: carry it into the next unit. For any "
                f"other part, decide on the evidence there is: set unit_result to met or not_met, its why starting "
                f"with the word correction")
    if misses == 1:
        return f"; unit {unit} missed its gate on {part}: plan the unit again, carrying that part"
    if misses == 2:
        return (f"; unit {unit} missed its gate a second time in a row, now on {part}: this goes to review before the "
                f"unit is planned again")
    if misses > 2:
        return (f"; unit {unit} missed its gate {misses} times in a row, now on {part}: the plan it stands in is what "
                f"to change, so add a replan_trigger naming the unit and the part")
    return ""


def uncited_tail(windows: Sequence[str]) -> str:
    return (f"; kept, flagged uncited_conclusion: it cites none of the evidence of {_listed(windows)} on the gate "
            f"pages; a conclusion cites the evidence it read")


def sittings_closed(keys: Sequence[str]) -> str:
    return f"; the day's open sittings closed partial: {_listed(keys)}" if keys else ""


def skill_not_loaded(step: str, skill: str) -> str:
    """The write-time note (§5.3.7): a step written in a conversation that does not hold its text."""
    return (f"Tool note: the step {step} is worked by the skill {skill}, and its text is not in this conversation, so "
            f"what was written rests on no reading of it; load {skill} with use_skill, check this write against it, "
            f"and set right what it asks for otherwise.")
