"""How each thing of the next line stands (`domain/coaching_types/learning/line_state.py`, COACHING_PLATFORM_RFC §5.3.4): what is
said of an item from the records alone, at which length, and when in a course as it runs."""
import re
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.extension.views import LINE_STATE_MAX, PageExtra, PageSource
from src.domain.coaching.facts import RECENT_DAYS
from src.domain.coaching.names import Modality, RecordKind
from src.domain.coaching.records import EvidenceRecord, EvidenceSource
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.standing import PointsRead, Standing
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.summary import SUMMARY_MAX, render_summary
from src.domain.coaching.store_calls import CommitNames, CommitWrites
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN, COACHING_PLAN_RUN_ORIGIN, FoldMoment
from src.domain.coaching_types.learning.vocabulary import SKILLS
from src.services.coaching import kernel_hooks
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.fold_records import FoldRecordsReader
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER, env, value
from tests.support.learning_kit import DAY, facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LINES, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

LABELS, CAN_DOS = "line_values:learning:item_label", "line_values:learning:can_do"
PIECES = "line_evidence:learning:sample"
state = LEARNING.views.line_state
HEAD = "how each of these stands on record"


def _ago(days):
    return DAY - timedelta(days=days)


def _said(kind, days, words="toy words", about=(), **fields):
    return EvidenceRecord(envelope=env(f"ev-{kind}-{days}-{len(words)}-{sorted(fields.items())}", RecordKind.EVIDENCE, _ago(days)),
                          evidence_kind=f"learning:{kind}", fields=fields, source=EvidenceSource("turn_quote"),
                          answer_text=words, about=tuple(about))


def _verdict(days, mark, item_="G50", skill="writing", words="toy words"):
    return _said("verdict", days, words, item=item_, skill=skill, verdict=mark)


def _label(key, name, days, **more):
    return value(f"v-{key}", "learning:item_label", {"value": name, **more}, on=_ago(days), key=key)


def _held(*evidence, labels=(), can_dos=(), since=60, language="es", unread=(), partly=(), **over):
    kinds = {name: () for name in ("learning:verdict", "learning:error", "learning:can_do_attempt", "learning:task_step", "learning:check_task", PIECES)}
    for e in evidence:
        name = PIECES if e.evidence_kind == "learning:sample" else e.evidence_kind
        kinds[name] = (*kinds.get(name, ()), e)
    extra = PageExtra(values={LABELS: tuple(labels), CAN_DOS: tuple(can_dos)}, evidence=kinds, unread=unread, partly=partly)
    told = (value("lang", "learning:language", {"value": language}),)
    return replace(facts(*told), standing=Standing(since=_ago(14), extra=extra, points=PointsRead(_ago(since))), **over)


def _rows(held, *items, **line):
    """What is said of each id, without its name."""
    text = state(held, {"items": list(items), **line}, False)
    assert text.startswith(HEAD)
    return {row.split()[0]: row.split(" · ", 1)[1] for row in text.split("\n")[1:]}


@pytest.mark.parametrize("evidence, labels, said", [
    ((), (), "nothing on record"),
    ((_said("error", 5, "Kim quiere hablar con tú", item="G50", skill="writing"),), (),
     'writing: no mark; wrong 3 Mar "Kim quiere hablar con tú" | speaking: nothing'),
    ((_verdict(9, "right"), _verdict(4, "right"), _verdict(3, "wrong", skill="speaking", words="es para yo")), (),
     'writing: no mark; right 4 Mar, 27 Feb | speaking: no mark; wrong 5 Mar "es para yo"'),
    ((_verdict(9, "wrong", words="sin yo"), _verdict(2, "wrong", words="para tú")),
     (_label("G50:writing", "in_part", 9, check="not seen yet: conmigo"),),
     'writing: marked in_part 27 Feb, not seen yet: conmigo; wrong 6 Mar "para tú", 27 Feb | speaking: nothing'),
    ((), (_label("G50:speaking", "in_part", 9),),
     "writing: nothing | speaking: marked in_part 27 Feb, the corner not seen was not noted"),
    ((_said("error", 3, "para tú", item="G50"),), (),
     'writing: nothing | speaking: nothing | skill not noted: wrong 5 Mar "para tú"'),
    ((_verdict(3, "right", skill="listening"),), (), "writing: nothing | speaking: nothing | listening: no mark; right 5 Mar"),
    ((_said("sample", 40, skill="writing", help="alone", about=("G50",)),), (),
     "writing: no mark; in a whole piece 27 Jan | speaking: nothing"),
])
def test_an_item_shows_what_is_on_record_of_it_in_writing_and_speaking_apart(evidence, labels, said):
    assert _rows(_held(*evidence, labels=labels), "G50") == {"G50": said}


@pytest.mark.parametrize("name", ["unknown", "shaky", "in_part", "said_right", "known_paper", "known_use", "too_early", "assumed"])
def test_every_mark_is_said_as_a_mark_with_its_day(name):
    said = _rows(_held(labels=(_label("G50:speaking", name, 6, excused=True),)), "G50")["G50"]
    assert f"speaking: marked {name} 2 Mar" in said and said.endswith("excused") and "on record" not in said


def test_a_mark_with_no_value_is_none_and_an_old_day_carries_its_year():
    unset = _label("G50:writing", None, 6, excused=True)
    assert _rows(_held(labels=(unset, _label("G50:speaking", "shaky", 400))), "G50")["G50"] == (
        "writing: no mark, excused | speaking: marked shaky 1 Feb 2026")


@pytest.mark.parametrize("kind", ["error", "sample"])
def test_a_record_that_names_only_a_typical_mistake_is_of_the_item_it_belongs_to(kind):
    named = {"mistake": "XL002"} if kind == "error" else {"about": ("XL002",)}
    said = _rows(_held(_said(kind, 5, "En mi calle es un banco", skill="writing", **named)), "G30", "G50")
    assert said["G30"].startswith("writing: no mark; " + ("wrong 3 Mar" if kind == "error" else "its typical mistake noted in a whole piece 3 Mar"))
    assert said["G50"] == "nothing on record"


def test_a_can_do_and_a_check_task_say_how_they_went_in_their_own_words():
    line = {"can_dos": ["CD030", "CD010"], "check_tasks": ["CHK01"]}
    held = _held(_said("can_do_attempt", 5, "el martes a las 9", can_do="CD030", skill="writing", help="not_done"),
                 _said("task_step", 2, can_do="CD030", skill="writing", help="with_help", step="run"),
                 _said("check_task", 3, task="CHK01", skill="reading", score=4, max=5),
                 can_dos=(value("v-1", "learning:can_do", {"value": "with_help"}, on=_ago(2), key="CD030"),))
    assert _rows(held, **line) == {
        "CD030": 'marked with_help 6 Mar | writing: managed with help 6 Mar; not managed 3 Mar "el martes a las 9"',
        "CD010": "nothing on record", "CHK01": "reading: answered 5 Mar (the last 4 of 5)"}


def test_an_id_the_pack_does_not_know_stands_without_a_name_and_nothing_off_the_line_is_said():
    text = state(_held(_verdict(3, "wrong", "G30")), {"items": ["G9999"]}, False)
    assert text.split("\n")[1:] == ["  G9999 · nothing on record"] and "G30" not in text


@pytest.mark.parametrize("held", [
    _held(language="other"), _held(values={**_held().values, "bound_for": (value("b", "bound_for", {"value": "intake"}),)}),
    replace(_held(), standing=None)])
def test_nothing_is_said_without_a_pack_in_an_intake_or_with_nothing_read(held):
    assert state(held, {"items": ["G50"]}, False) == "" == state(_held(), {}, False)


@pytest.mark.parametrize("unread", ["learning:error", PIECES, LABELS, CAN_DOS])
def test_a_read_that_failed_is_never_shown_as_nothing(unread):
    said = state(_held(unread=(unread,)), {"items": ["G50"]}, False)
    assert "not computed" in said and "client/evidence/" in said and "nothing" not in said


@pytest.mark.parametrize("missing", ["learning:error", PIECES, LABELS])
def test_a_read_that_was_never_made_is_never_shown_as_nothing(missing):
    held = _held(_verdict(3, "wrong"))
    extra = held.standing.extra
    extra = replace(extra, **{name: {k: v for k, v in getattr(extra, name).items() if k != missing} for name in ("values", "evidence")})
    held = replace(held, standing=replace(held.standing, extra=extra))
    said = state(held, {"items": ["G50"]}, False)
    assert "not computed" in said and "no mark" not in said and "nothing" not in said


def test_a_mark_some_of_whose_documents_could_not_be_shown_is_not_said_to_be_none():
    held = _held(_verdict(3, "wrong"), labels=(_label("G30:speaking", "shaky", 6),), partly=(LABELS, CAN_DOS))
    assert _rows(held, "G50", "G30", "G57", can_dos=["CD030"], check_tasks=["CHK01"]) == {
        "G50": 'writing: mark not computed; wrong 5 Mar "toy words" | speaking: mark not computed',
        "G30": "writing: mark not computed | speaking: marked shaky 2 Mar",
        "G57": "writing: mark not computed | speaking: mark not computed", "CD030": "mark not computed", "CHK01": "nothing on record"}


@pytest.mark.parametrize("first, last", [("right", "wrong"), ("wrong", "right")])
def test_of_a_day_with_right_and_wrong_the_last_is_said(first, last):
    def at(e, minute):
        return replace(e, envelope=replace(e.envelope, at=e.envelope.at + timedelta(minutes=minute)))
    held = _held(at(_verdict(3, last), 9), at(_verdict(3, first), 2), _verdict(8, first))
    assert _rows(held, "G50")["G50"].split(" | ")[0].endswith(f"; last on 5 Mar: {last}")
    apart = _held(_verdict(3, last), _verdict(8, first), _verdict(3, first, skill="speaking"), _said("sample", 3, skill="writing", about=("G50",)))
    assert "last on" not in _rows(apart, "G50")["G50"]


def _placed(e, n, span, **source):
    """Noted as the `n`-th record of its instant."""
    return replace(e, envelope=replace(e.envelope, id=f"ev-{n}"), source=EvidenceSource("file_quote", span=span, **source))


@pytest.mark.parametrize("source", [{"file": "toy-call"}, {"turn_ids": ("t-1",)}])
@pytest.mark.parametrize("first, last", [("right", "wrong"), ("wrong", "right")])
def test_in_one_call_or_message_the_place_in_the_talk_says_the_last_and_not_the_records_number(first, last, source):
    noted = _placed(_verdict(3, last), 1, (90, 99), **source), _placed(_verdict(3, first), 2, (10, 19), **source)
    assert _rows(_held(*noted), "G50")["G50"].split(" | ")[0].endswith(f"; last on 5 Mar: {last}")


@pytest.mark.parametrize("one, other", [
    ({"span": None, "file": "toy-call"}, {"span": None, "file": "toy-call"}), ({"span": (1, 9), "file": "toy-call"}, {"span": None, "file": "toy-call"}),
    ({"span": (1, 9), "file": "toy-call"}, {"span": (20, 29), "file": "toy-other"}), ({"span": (1, 9)}, {"span": (20, 29)}),
    ({"span": (1, 9), "file": "toy-call"}, {"span": (1, 9), "file": "toy-call"})])
def test_where_nothing_tells_which_of_a_moment_came_last_it_is_not_said(one, other):
    text = _rows(_held(_placed(_verdict(3, "right"), 1, **one), _placed(_verdict(3, "wrong"), 2, **other)), "G50")["G50"]
    assert text.startswith('writing: no mark; right 5 Mar; wrong 5 Mar "toy words" |') and "last on" not in text


@pytest.mark.parametrize("about, help_, said", [
    (("G30",), "alone", "in a whole piece 3 Mar"), (("G30",), "with_help", "in a whole piece, with help 3 Mar"),
    (("XL002",), "with_help", "its typical mistake noted in a whole piece, with help 3 Mar"),
    (("G30", "XL002"), "alone", "its typical mistake noted in a whole piece 3 Mar")])
def test_a_whole_piece_says_its_help_and_the_mistake_it_was_noted_for_and_is_no_verdict(about, help_, said):
    held = _held(_said("sample", 5, skill="writing", help=help_, about=about))
    assert _rows(held, "G30")["G30"] == f"writing: no mark; {said} | speaking: nothing"
    assert "a whole piece only shows it, with no verdict on it" in state(held, {"items": ["G30"]}, False).split("\n")[0]


def test_an_error_whose_mistake_belongs_to_no_item_is_of_what_it_is_about():
    [pack] = [p for p in LEARNING.views.line_state.things.packs if p.code == "es"]
    loose = next(e.id for e in pack.errors if not e.item)
    held = _held(_said("error", 5, "Kim va", skill="writing", mistake=loose, about=("G50",)),
                 _said("error", 6, "Tom va", skill="writing", mistake="XL002", about=("G57",)))
    assert _rows(held, "G50", "G57")["G50"].startswith('writing: no mark; wrong 3 Mar "Kim va"')
    assert _rows(held, "G50", "G57")["G57"] == "nothing on record"


def test_what_a_course_older_than_the_look_back_did_before_is_said_to_be_out_of_sight():
    text = state(_held(since=140), {"items": ["G50"]}, False)
    assert "answers since 19 Oct alone, older ones stand in client/evidence/" in text
    assert text.endswith(" · nothing since 19 Oct, and no mark")


def test_many_days_are_shortened_to_the_newest_and_counted_and_the_whole_page_shows_them_all():
    held = _held(*(_verdict(n, "right") for n in range(1, 21)), *(_verdict(n, "wrong", words=f"toy words {n}") for n in (2, 9, 11, 15)))
    assert _rows(held, "G50")["G50"] == ('writing: no mark; right 7 Mar, 6 Mar, 5 Mar and 17 earlier days; wrong 6 Mar "toy words 2", '
                                         "27 Feb, 25 Feb and 1 earlier day | speaking: nothing")
    whole = state(held, {"items": ["G50"]}, True)
    assert "earlier day" not in whole and len(re.findall(r"\d+ (?:Feb|Mar)", whole)) == 24


# ----------------------------------------------------------------------------- its length

ITEMS = ["G01", "G02", "G03", "G05", "G30", "G50", "G57", "F05", "F10", "F16", "F92", "F94", "G07", "G08", "G09", "G10", "G11", "G12",
         "G13", "G14", "G15", "G16", "G17", "G18"]


def _full(items):
    """Every item answered both ways in both skills on ten days, with long words, and marked in part in both."""
    words = "Mañana no puedo quedar contigo porque Hanna viene de Porto y comemos todos en casa de Maria"
    evidence = [_verdict(2 * n + (mark == "wrong"), mark, i, skill, words) for i in items for skill in ("writing", "speaking")
                for mark in ("right", "wrong") for n in range(1, 11)]
    corner = "not seen yet: the forms after sin and para, and the two that are one word with con"
    return _held(*evidence, labels=tuple(_label(f"{i}:{s}", "in_part", 4, check=corner) for i in items for s in ("writing", "speaking")))


@pytest.mark.parametrize("count", [1, 3, 6, 8, 12, 24])
def test_the_whole_stays_within_its_length_and_names_every_id_of_the_line(count):
    items = ITEMS[:count]
    text = state(_full(items), {"items": items}, False)
    assert len(text) < LINE_STATE_MAX and [i for i in items if not re.search(rf"\b{i}\b", text)] == []
    assert ("not shown for want of room" in text) == (count > 5)        # everything on record at once: past any real line


@pytest.mark.parametrize("since, bare", [(60, "nothing on record"), (140, "nothing since 19 Oct, and no mark")])
def test_with_no_room_the_untouched_things_are_never_said_to_be_on_record(since, bare):
    new, old = ITEMS[12:15], ITEMS[:12]
    held = _full(old)
    held = replace(held, standing=replace(held.standing, points=PointsRead(_ago(since))))
    lines = state(held, {"items": [*new, *old]}, False).split("\n")
    left = next(line for line in lines if "not shown for want of room" in line)
    assert lines[-1] == f"  {bare}: {', '.join(new)}" and not any(i in left for i in new)
    shown = {line.split()[0] for line in lines[1:-2]}
    assert shown and shown | set(left.rsplit(": ", 1)[1].split(", ")) == set(old)


# ----------------------------------------------------------------------------- in a course as it runs


async def _course(kit_db, lines=LINES):
    world = await LessonWorld(kit_db).begin(lines)
    await world.wrote((await world.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    return world


def _state_of(note):
    """The rows of the state in a summary, by id."""
    lines = note.split("\n")
    at = next(n for n, line in enumerate(lines) if line.startswith(HEAD))
    assert lines[at - 1].startswith("next line of the unit plan in force: ")
    rows = {}
    for line in lines[at + 1:]:
        if not re.match(r"  [A-Z]+\d+ ", line):
            break
        rows[line.split()[0]] = line.split(" · ", 1)[1]
    return rows


async def test_an_answer_in_another_lines_lesson_shows_and_a_withdrawn_one_does_not(kit_db):
    """What the count under the line called "no answer yet"."""
    world = await _course(kit_db)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[
        verdict("G01"), verdict("G02"), verdict("G03"), verdict("G04", "wrong"), verdict("G05", "wrong", "Línea dos")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    wrong = next(e["id"] for e in world.evidence() if e["fields"].get("item") == "G05")
    gardener = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=world.clock.now, origin="toy", modality=Modality.TYPED,
                           turn=TurnRef("fold", 1, 0, 1), turn_text="", asked_text="", actor="role_agent:toy_keeper")
    gone = await world.kernel.write(gardener, {"step": "sitting", "records": [
        {"op": "amend", "record": wrong, "why": "toy reason", "withdraw": True}]})
    assert not gone.failed, gone.text
    world.night(1)
    note = (await world.turn()).note
    assert "in force: u1:l2" in note
    assert _state_of(note) == {"G04": 'writing: no mark; wrong 8 Mar "Línea uno" | speaking: nothing', "G05": "nothing on record"}
    assert "no answer yet" not in note and note.count("grep the id in client/programme-items/") == 1


async def test_the_count_of_a_line_begun_says_what_finishes_it_and_never_that_nothing_was_tried(kit_db):
    world = await _course(kit_db)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02", "wrong")]))
    await world.wrote(turn.coaching(
        "sitting", item("set", attribute="learning:item_label", key="G03:speaking", fields={"value": "shaky"}),
        item("set", attribute="learning:item_label", key="G09:speaking", fields={"value": "shaky"})))
    inside = (await world.turn()).note
    assert "THIS SITTING" in inside and HEAD not in inside                          # an open lesson has its own answers
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night(1)
    note = (await world.turn()).note
    assert _state_of(note)["G03"] == "writing: nothing | speaking: marked shaky 8 Mar" and "G09" not in note
    counted = "  toward finishing this line: right: G01 · missed: G02 · still to come: G03 → grep the id in "
    assert counted in note and "no answer yet" not in note
    assert ("  toward finishing this line: right today: G01 · missed today: G02 · still to come: G03 → "
            ) in inside and "no answer yet" not in inside


async def test_a_course_with_no_pack_or_in_its_intake_keeps_the_count_alone(kit_db):
    world = await LessonWorld(kit_db).begin()
    assert HEAD not in (await world.turn()).note
    await world.wrote((await world.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    assert HEAD in (await world.turn()).note
    await world.wrote((await world.turn()).coaching(
        "learning:level_change", item("set", attribute="bound_for", value="intake", why="correction: toy")))
    note = (await world.turn()).note
    assert HEAD not in note and "next line of the unit plan in force: u1:l1" in note


async def test_the_fold_is_given_no_state_and_the_now_page_a_true_one(kit_db):
    world = await _course(kit_db)
    await world.wrote((await world.turn()).coaching("sitting", item(
        "set", attribute="learning:item_label", key="G02:speaking", fields={"value": "shaky"})))
    reader = ProgrammeReader(world.store, REGISTRY, {})
    fold = await FoldRecordsReader(world.store, REGISTRY, reader.read).records(
        USER, SimpleNamespace(slug=SLUG, template="learning"), FoldMoment(world.clock.now, None, ZONE))
    assert "next line of the unit plan in force: u1:l1" in fold.text and HEAD not in fold.text
    page = await ClientPagesService(reader, world.store, clock=world.clock).read(USER, SLUG, "now.md")
    assert _state_of(page)["G02"] == "writing: nothing | speaking: marked shaky 8 Mar"


async def test_a_mark_document_this_version_cannot_show_is_not_said_to_be_no_mark(kit_db):
    world = await _course(kit_db)
    await world.wrote((await world.turn()).coaching("sitting", *(item(
        "set", attribute="learning:item_label", key=f"{i}:speaking", fields={"value": "shaky"}) for i in ("G01", "G02"))))
    doc = (world.store._base(USER, SLUG).collection("coaching_current").document("learning:item_label")
           .collection("keys").document("G01:speaking"))
    raw = (await doc.get()).to_dict()
    await doc.set({**raw, "values": [{**raw["values"][0], "kind": "toy_unknown"}]})
    rows = _state_of((await world.turn()).note)
    assert rows["G01"].endswith("speaking: mark not computed") and rows["G02"].endswith("speaking: marked shaky 8 Mar")


async def test_another_course_of_the_same_learner_never_shows_in_this_ones_line(kit_db):
    """Two courses may teach two languages whose packs give the same id to different things."""
    world = await _course(kit_db)
    other = "toy-other-course"
    await world.store.create_root(USER, other, await world.store.read_root(USER, SLUG))
    await world.store.commit(USER, other, CommitNames(), lambda _: CommitWrites(records=(
        _verdict(0, "wrong", "G01", words="toy other words"), _label("G01:writing", "shaky", 0))))
    assert (await world.store.values_of(USER, other, "learning:item_label", ("G01:writing",))).records
    world.night(1)
    note = (await world.turn()).note
    assert _state_of(note)["G01"] == "nothing on record" and "toy other words" not in note


async def test_a_failed_read_of_the_marks_is_said_and_the_checks_stand(kit_db, monkeypatch):
    world = await _course(kit_db)

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "values_of", down)
    note = (await world.turn()).note
    assert f"{HEAD}: not computed; grep the id in client/programme-items/" in note and "checks: not computed" not in note


def _without(inp):
    views = replace(inp.descriptor.views, line_state=lambda facts, line, uncut: "")
    return replace(inp, descriptor=replace(inp.descriptor, views=views))


@pytest.fixture
def seen(monkeypatch):
    """What each run's summary was made of."""
    made = []

    def spy(inp, kind, uncut=False):
        made.append(inp)
        return render_summary(inp, kind, uncut)
    monkeypatch.setattr(kernel_hooks, "render_summary", spy)
    return made


@pytest.mark.parametrize("overfull", [False, True])
async def test_nothing_else_in_the_summary_gives_way_to_the_state(kit_db, seen, overfull):
    """An ordinary evening is shown whole; of an overfull one the same is cut, at the same place, as with no state."""
    items = ["G01", "G02", "G03", "G05", "G30", "G50"] if overfull else ["G01", "G02", "G03"]
    world = await _course(kit_db, [{"what": "Toy line " + "with many words " * (12 if overfull else 1), "items": items, "can_dos": ["CD030"]},
                                   {"what": "Toy line two " * (10 if overfull else 1), "items": ["G07"]}])
    long_ = "Toy wish that the client put in many words, " * (5 if overfull else 1)
    for _ in range(4 if overfull else 1):
        turn = await world.turn()
        await world.wrote(turn.lesson("open", evidence=[
            {"kind": "learning:verdict", "quote": quote, "fields": {"item": i, "skill": "writing", "verdict": mark}}
            for i in items for mark, quote in (("right", "Línea uno de prueba"), ("wrong", "Línea dos de prueba"))]))
        for n in range(4):
            await world.wrote(world.phrase(turn, f"Toy phrase {world.turns} {n} with a few words"))
        await world.wrote(turn.lesson("close", line_ran="cut_short", homework=long_))
        world.night(2)
    turn = await world.turn()
    await world.wrote(turn.coaching(
        "start", *(item("add", attribute=name, fields={"text": f"{n} {long_}"}) for name in ("how_coached", "requests", "interests")
                   for n in range(3)),
        *(item("add", attribute="events", fields={"text": f"Toy fair {n} {long_}", "date": str(world.today() + timedelta(days=9))})
          for n in range(3))))
    note = (await world.turn()).note
    inp = seen[-1]
    said = inp.descriptor.views.line_state(inp.facts, inp.next_line[1], False)
    shown, bare = render_summary(inp, RunKind.CHAT), render_summary(_without(inp), RunKind.CHAT)
    assert list(_state_of(note)) == [*items, "CD030"] and note.count(f"\n{said}\n") == 1
    assert shown.text.replace(f"\n{said}\n", "\n") == bare.text and shown.cut == bare.cut and bool(bare.cut) == overfull
    assert len(bare.text) < SUMMARY_MAX and (len(shown.text) > SUMMARY_MAX) == overfull


async def test_the_room_the_state_brings_ends_at_its_length(kit_db, seen):
    """A type that says more than that takes the rest from the other sections, and never raises the bound further."""
    world = await _course(kit_db)
    await world.turn()
    views = replace(seen[-1].descriptor.views, line_state=lambda facts, line, uncut: "toy " * 1200)
    much = replace(seen[-1], descriptor=replace(seen[-1].descriptor, views=views))
    wishes = tuple(value(f"v-{n}", "how_coached", {"text": f"{n} " + "toy wish " * 40}, key=f"w{n}") for n in range(12))
    shown = render_summary(replace(much, facts=replace(much.facts, values={**much.facts.values, "how_coached": wishes})), RunKind.CHAT)
    assert len(shown.text) < SUMMARY_MAX + LINE_STATE_MAX and shown.cut


async def test_a_whole_piece_of_weeks_ago_is_the_states_alone_and_the_others_keep_their_two_weeks(kit_db, seen):
    world = await _course(kit_db)
    await world.wrote((await world.turn()).coaching("sitting", item(
        "observe", kind="learning:sample", quote="Línea uno", fields={"skill": "writing", "help": "alone"}, about=["G01"])))
    world.night(40)
    assert _state_of((await world.turn()).note)["G01"] == "writing: no mark; in a whole piece 8 Mar | speaking: nothing"
    evidence = seen[-1].facts.standing.extra.evidence
    assert evidence["learning:sample"] == () and len(evidence["line_evidence:learning:sample"]) == 1
    assert {r.days for r in LEARNING.views.state.reads if r.source is PageSource.EVIDENCE} == {RECENT_DAYS}


@pytest.mark.parametrize("origin, reads", [("chat", True), (COACHING_PLAN_RUN_ORIGIN, False), (COACHING_DAY_RUN_ORIGIN, False)])
async def test_only_a_run_that_shows_the_state_reads_for_it(kit_db, seen, origin, reads):
    world = await _course(kit_db)
    world.night(1)
    run = await world.turn(learner=origin == "chat", origin=origin)
    extra = seen[-1].facts.standing.extra
    asked = {name for name in (*extra.values, *extra.evidence) if name.startswith("line_")}
    assert asked == ({LABELS, PIECES} if reads else set()) and (HEAD in run.note) is reads and extra.unread == ()


def test_the_line_asks_for_the_labels_of_every_skill_and_the_can_dos_of_its_own_things_alone():
    reads = {r.name: r for r in LEARNING.views.state.reads if r.source.value == "line_values"}
    line = {"items": ["G50"], "can_dos": ["CD030"], "check_tasks": ["CHK01"]}
    assert set(reads["learning:item_label"].line_keys(line)) == {f"G50:{s}" for s in SKILLS}
    assert reads["learning:can_do"].line_keys(line) == ("CD030",) and reads["learning:can_do"].line_keys({}) == ()
