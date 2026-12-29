"""Learning's declarations (COACHING_PLATFORM_RFC §5.6.1; `src/domain/coaching_types/learning/descriptor.py`): what the
golden file of stored names does not show (key kinds, merge, standing, who concludes, sources, the boxes' flags), the
step texts it is run by, and that it registers with all of them and not with one missing. Built as at startup: the
shipped package's own data and the shipped system skills. Learning is not registered (`COACHING_TYPES` is empty), so nothing here runs live."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.composition import coaching_setup
from src.composition.coaching_setup import TypeEntry, build_coaching_kernel
from src.domain.coaching.api import FieldKind, Held, KeyKind, Layer, MergeRule, TypeData
from src.domain.coaching.evidence_sources import modality_taken, sources_for
from src.domain.coaching.names import KERNEL_STEPS
from src.domain.coaching.switches import Switches
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching_types.learning import boxes, steps, vocabulary
from src.domain.coaching_types.learning.descriptor import PACK_PARTS, descriptor
from src.domain.moment_vocabulary import MODES, PROJECT_MODES, ContourType
from src.domain.project_policy import ProjectPolicy
from src.domain.project_template import ProjectType, TemplateError
from tests.support.invented_pack import replaced, under
from tests.support.shipped_coaching_types import stored_name_lines

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
ENTRY = TypeEntry("learning", descriptor)
DATA = coaching_setup._type_data(PACKAGES, "learning")
LEARNING = descriptor(DATA)
V = LEARNING.vocabulary
SERVED = coaching_setup._host_assets(PACKAGES, [ENTRY])["learning"]

# The step texts, with the steps that name each.
STEP_TEXTS = {
    "coach-intake": ("start", "intake", "goals", "learning:early_check"),
    "coach-unit-map": ("plan",),
    "coach-plan-check": ("plan_check",),
    "coach-unit-plan": ("unit_plan", "learning:homework_load"),
    "coach-unit-end": ("unit_end",),
    "coach-block-check": ("learning:skill_check", "learning:level_check", "learning:level_change", "plateau"),
    "coach-review": ("review", "finish"),
    "coach-pause-return": ("return_entry", "return_end"),
}


def _without(text):
    return TypeAssets(SERVED.skills - {text}, SERVED.texts - {text})


def test_the_shipped_step_texts_leave_no_problem_and_learning_registers_with_them():
    assert descriptor_problems(LEARNING, SERVED) == ()
    entry = build_coaching_kernel(PACKAGES, [ENTRY]).entry("learning")
    assert entry.descriptor == LEARNING and entry.switches == Switches()      # no switch of the kernel is overridden


@pytest.mark.parametrize("text", sorted(STEP_TEXTS))
def test_a_missing_step_text_is_a_problem_of_each_step_that_names_it_and_refuses_startup(monkeypatch, text):
    named_by = STEP_TEXTS[text]
    missing = {f"step {step}: skill {text!r} is not in the catalog for learning" for step in named_by}
    missing |= {f"step {step}: text {text!r} does not exist" for step in named_by if step.startswith("learning:")}
    problems = descriptor_problems(LEARNING, _without(text))
    assert set(problems) == missing and len(problems) == len(missing)
    monkeypatch.setattr(coaching_setup, "type_assets", lambda *args: _without(text))
    with pytest.raises(TemplateError) as refused:
        build_coaching_kernel(PACKAGES, [ENTRY])
    assert all(f"learning: {problem}" in str(refused.value) for problem in missing)


def test_every_step_a_course_runs_says_which_text_it_is_run_by():
    assert {use.step for use in LEARNING.steps.uses} == set(KERNEL_STEPS) | {t.id for t in LEARNING.steps.type_steps}
    assert len(LEARNING.steps.uses) == len({use.step for use in LEARNING.steps.uses})
    common = {use.step for use in LEARNING.steps.uses if use.skill == "common"}
    assert common == {"sitting", "check", "client_message", "pause"}
    texts = {t.id: t.text for t in LEARNING.steps.type_steps}
    assert all(LEARNING.steps.use(step).skill == text for step, text in texts.items())


# ------------------------------------------------------------------------------------------------ the vocabulary

SINGLE, PARTS, KEYED = KeyKind.SINGLE, KeyKind.PARTS, KeyKind.KEYED_OPEN
ATTRIBUTES = {
    "learning:level": (Layer.BELIEF, PARTS, MergeRule.STANDING),
    "learning:level_certified": (Layer.BELIEF, SINGLE, MergeRule.REPLACE),
    "learning:stage": (Layer.PROCESS, SINGLE, MergeRule.REPLACE),
    "learning:item_label": (Layer.BELIEF, KEYED, MergeRule.REPLACE),
    "learning:can_do": (Layer.BELIEF, KEYED, MergeRule.REPLACE),
    "learning:homework": (Layer.PROCESS, PARTS, MergeRule.REPLACE),
    "learning:return_pace": (Layer.PROCESS, SINGLE, MergeRule.REPLACE),
    "learning:language": (Layer.GIVEN, SINGLE, MergeRule.REPLACE),
    "learning:first_language": (Layer.GIVEN, SINGLE, MergeRule.REPLACE),
    "learning:lesson_length": (Layer.GIVEN, SINGLE, MergeRule.REPLACE),
    "learning:gap_answer": (Layer.PROCESS, KEYED, MergeRule.REPLACE),
}


def test_the_attributes_and_how_each_is_kept():
    assert {a.key: (a.layer, a.key_kind, a.merge) for a in V.attributes} == ATTRIBUTES


def test_a_level_is_concluded_by_the_early_check_the_skill_check_and_the_level_change_alone():
    level = V.attribute("learning:level")
    assert level.parts == vocabulary.SKILLS == ("listening", "reading", "speaking", "writing")
    assert level.standing.levels == ("confirmed", "measured") and level.standing.epoch_steps == ("intake",)
    assert level.standing.override_steps == ("learning:level_change",)
    assert level.concluders == ("learning:early_check", "learning:skill_check", "learning:level_change")
    assert not set(level.concluders) & {"intake", "learning:level_check"}


def test_the_stage_is_one_of_the_modes_a_learning_project_is_kept_in_and_never_one_of_the_run_alone():
    kept = {name for name, mode in PROJECT_MODES.items() if mode.type is ContourType.LEARNING}
    stages = set(V.attribute("learning:stage").fields[0].values)
    assert stages == kept
    assert {name for name, mode in MODES.items() if mode.type is ContourType.LEARNING} - stages == {"learning-assessment"}


def test_a_lesson_is_between_ten_minutes_and_four_hours_long():
    minutes = V.attribute("learning:lesson_length").fields[0]
    assert (minutes.name, minutes.minimum, minutes.maximum) == ("minutes", 10, 240)


EVIDENCE_SOURCES = {
    "learning:sample": ("turn", "file_quote"), "learning:verdict": ("turn_quote", "file_quote"),
    "learning:can_do_attempt": ("turn", "file_quote"), "learning:task_step": ("turn", "file_quote"),
    "learning:check_task": ("turn", "file_quote"), "learning:error": ("turn_quote", "file_quote"),
    "learning:homework_done": ("turn",), "learning:call_result": ("file_quote",),
    "learning:call_task": ("file_quote",), "learning:call_pace": ("file_quote",), "learning:call_unread": ("file_quote",),
    "learning:not_followed": ("file_quote",),
}


def test_the_evidence_kinds_and_where_each_may_come_from():
    assert {e.id: e.sources for e in V.evidence_kinds} == EVIDENCE_SOURCES
    skills = {tuple(f.values) for e in V.evidence_kinds for f in e.fields if f.name == "skill"}
    assert skills == {vocabulary.SKILLS}


BY_SKILL = tuple(k for k in EVIDENCE_SOURCES if k not in ("learning:homework_done", "learning:call_result",
                                                                 "learning:call_task", "learning:call_pace", "learning:call_unread",
                                                                 "learning:not_followed"))


@pytest.mark.parametrize("kind_id", BY_SKILL)
def test_speaking_comes_from_a_calls_text_and_writing_from_what_was_typed(kind_id):
    """`sources_by` (COACHING_PLATFORM_RFC §5.5.2): words typed in the chat are no speech, and a spoken chat turn is a
    request, whatever it is said to show."""
    kind = V.evidence_kind(kind_id)
    [typed] = [s for s in kind.sources if s != "file_quote"]
    taken = {skill: sources_for(kind, {"skill": skill}) for skill in vocabulary.SKILLS}
    assert taken == {"listening": kind.sources, "reading": kind.sources, "speaking": ("file_quote",),
                     "writing": (typed,)}
    assert sources_for(kind, {}) == ()                                   # the skill must be named
    assert modality_taken(kind, typed, "typed") and not modality_taken(kind, typed, "spoken")
    assert modality_taken(kind, "file_quote", None)


def test_every_kind_with_a_skill_and_no_other_says_which_source_each_skill_takes():
    assert {e.id for e in V.evidence_kinds if e.sources_by} == set(BY_SKILL)
    assert {e.id for e in V.evidence_kinds if any(f.name == "skill" for f in e.fields)} == set(BY_SKILL)
    assert modality_taken(V.evidence_kind("learning:homework_done"), "turn", "spoken")   # "I did it" may be spoken


# How each field is stored, which the golden file of names does not show: a kind changed after the switch would misread
# what is stored. Enumerations and plain texts are left out: a value of the one is a golden line, the other is the rest.
KINDS = {
    "learning:item_label.next_check": "date", "learning:item_label.excused": "flag", "learning:can_do.excused": "flag",
    "learning:lesson_length.minutes": "integer", "learning:verdict.pack_version": "integer",
    "learning:can_do_attempt.pack_version": "integer", "learning:task_step.pack_version": "integer",
    "learning:check_task.score": "number", "learning:check_task.max": "number",
    "learning:check_task.pack_version": "integer", "learning:call_unread.until": "date", "learning:not_followed.answer": "integer",
    "line.items": "ids", "line.can_dos": "ids", "line.check_tasks": "ids",
    "learning:lesson.items": "ids", "learning:lesson.can_dos": "ids", "learning:lesson.words": "ids",
    "learning:lesson.check_tasks": "ids",
    "fact.content_due": "flag", "fact.words_due": "number", "fact.word_ids_due": "ids", "fact.words_stuck": "ids",
    "fact.intake_complete": "flag",
}


def _fields():
    owners = [(a.key, a.fields) for a in V.attributes] + [(e.id, e.fields) for e in V.evidence_kinds]
    owners += [("line", V.plan_fields.line_fields)] + [(b.id, b.record_fields) for b in LEARNING.boxes]
    return {f"{owner}.{spec.name}": spec for owner, specs in owners for spec in specs}


def test_each_typed_field_keeps_its_kind_and_only_these_have_bounds():
    assert not any(a.part_fields for a in V.attributes)
    kinds = {name: spec.kind for name, spec in _fields().items()} | {f"fact.{f.name}": f.kind for f in V.type_facts}
    plain = (FieldKind.TEXT, FieldKind.ENUM)
    assert {name: kind.value for name, kind in kinds.items() if kind not in plain} == KINDS
    bounds = {name: (spec.minimum, spec.maximum) for name, spec in _fields().items()}
    assert {name: pair for name, pair in bounds.items() if pair != (None, None)} == {
        "learning:lesson_length.minutes": (10, 240), "line.call": (None, 2000), "line.call_gives": (None, 300),
        "line.practice": (None, 2000), "line.talk": (None, 300), "line.to_understand": (None, 600),
        "line.ask_once": (None, 600), "learning:not_followed.answer": (1, None), "learning:not_followed.asked": (None, 300)}
    assert {name: spec.parted for name, spec in _fields().items() if spec.parted} == {"line.to_understand": ";"}


def test_what_the_anchors_keep_and_that_only_the_level_has_a_standing():
    assert {a.key: a.anchor_values for a in V.attributes if a.anchor_values} == {
        "learning:level_certified": (("status", "done"),)}
    assert {a.key for a in V.attributes if a.standing or a.concluders} == {"learning:level"}


def test_the_names_the_code_refers_to_are_the_datas():
    named = {getattr(vocabulary, n) for n in dir(vocabulary) if n.isupper()}
    named = {n for n in named if isinstance(n, str) and n.startswith("learning:")}
    declared = {a.key for a in V.attributes} | {e.id for e in V.evidence_kinds} | {o.id for o in V.origins}
    assert named <= declared


def _data(**changes):
    return replace(DATA, **changes)


def test_a_package_without_its_vocabulary_is_refused():
    with pytest.raises(ValueError, match="coaching/vocabulary.yaml: missing"):
        descriptor(_data(coaching={}))


@pytest.mark.parametrize("packs", [{}, {"pt/pack.yaml": "language: Portuguese"}])
def test_a_language_the_vocabulary_declares_and_no_pack_holds_is_refused(packs):
    with pytest.raises(ValueError, match="learning:language takes \\['es'\\], the packs are .*: no pack for es"):
        descriptor(_data(packs=packs))


def test_the_languages_a_course_may_name_are_those_declared_and_those_of_the_packs_held():
    held = under(replaced("pack.yaml", "code: tt", "code: pt"), "pt")
    language = descriptor(_data(packs={**DATA.packs, **held})).vocabulary.attribute("learning:language")
    assert [spec.values for spec in language.fields if spec.name == "value"] == [("es", "pt", "other")]


def test_a_vocabulary_with_no_language_is_refused():
    with pytest.raises(ValueError, match="learning:language takes \\[\\], the packs are \\['es'\\]"):
        descriptor(TypeData({"vocabulary.yaml": "attributes: []"}, DATA.packs, load_yaml_text))


# ------------------------------------------------------------------------------------------------ steps and boxes

def test_what_each_check_and_decision_may_conclude():
    assert {t.id: t.concludes for t in LEARNING.steps.type_steps} == {
        "learning:early_check": ("learning:level",),
        "learning:skill_check": ("learning:level", "learning:can_do"),
        "learning:level_check": (),
        "learning:level_change": ("learning:level", "learning:level_certified", "learning:stage", "learning:can_do",
                                  "frame", "bound_for"),
        "learning:homework_load": ("learning:homework",),
    }
    assert {t.id for t in LEARNING.steps.type_steps if t.takes_phase} == {
        "learning:skill_check", "learning:level_check", "learning:level_change"}
    assert {t.id: (t.kind.value, t.within) for t in LEARNING.steps.type_steps} == {
        "learning:early_check": ("check", None), "learning:skill_check": ("check", None),
        "learning:level_check": ("check", None), "learning:level_change": ("decision", None),
        "learning:homework_load": ("sub_step", "unit_plan")}


def test_only_a_skill_check_can_be_a_gain_or_the_lack_of_one():
    progress = {t.id: {k: v.value for k, v in t.progress.items()} for t in LEARNING.steps.type_steps if t.progress}
    assert set(progress) == {"learning:early_check", "learning:skill_check", "learning:level_check"}
    assert progress["learning:skill_check"] == {"most": "gained", "some": "gained", "none": "no_gain",
                                                "not_shown": "not_counted", "too_early": "not_counted",
                                                "beyond": "not_counted"}
    for check in ("learning:early_check", "learning:level_check"):
        assert set(progress[check].values()) == {"not_counted"}


def _checklist(step):
    return [(item.kind.value, item.name, item.key) for item in LEARNING.steps.use(step).checklist]


def test_the_start_asks_the_week_the_length_and_the_language_and_the_intake_what_only_they_say_and_each_skill():
    assert _checklist("start") == [
        ("attribute", "rhythm", None), ("attribute", "availability", "sittings"), ("attribute", "availability", "window"),
        ("attribute", "learning:lesson_length", None), ("attribute", "learning:language", None)]
    skills = ("listening", "reading", "speaking", "writing")
    assert _checklist("intake") == [("told", name, None) for name in ("goals", "situations", "self_view", "interests")] + [
        ("entries", "learning:item_label", None)] + [
        ("attribute", "learning:level", s) for s in skills] + [
        ("attribute", "learning:first_language", None)] + [
        ("evidence", "learning:sample", s) for s in skills if s != "listening"] + [              # left for later (§5.6.1)
        ("evidence", "learning:can_do_attempt", "reading"), ("evidence", "learning:can_do_attempt", "writing"),
        ("evidence", "learning:call_result", None)]
    # What the learner has to have done before the intake ends, and the belief that closes a skill short of it.
    assert [(item.name, item.key, item.count, item.held) for item in LEARNING.steps.use("intake").checklist if item.held] == [
        ("learning:can_do_attempt", "reading", 5, Held("learning:level", "reading")),
        ("learning:can_do_attempt", "writing", 3, Held("learning:level", "writing")),
        ("learning:call_result", None, 3, Held("learning:level", "speaking"))]
    assert {use.step for use in LEARNING.steps.uses if use.checklist} == {"start", "intake"}


def test_a_course_waits_for_a_sample_at_the_intake_and_for_a_call_at_a_level_change():
    assert {(w.step, w.evidence_kind) for w in LEARNING.steps.client_waits} == {
        ("intake", "learning:sample"), ("learning:level_change", "learning:call_result")}


def test_only_the_lesson_makes_sitting_records_and_only_it_is_the_learners_presence():
    flags = {b.id: (b.activity, b.presence, b.held, b.makes_sittings) for b in LEARNING.boxes}
    assert flags == {"learning:lesson": (True, True, True, True), "learning:sent_call": (True, False, False, False),
                     "learning:practice": (True, False, False, False)}
    lesson = LEARNING.box(boxes.LESSON)
    assert lesson.origins == ("chat", "intake", "fallback", "learning:sent_call")
    assert lesson.closers == ("sheet", "tutor", "fold")
    origin = next(o for o in V.origins if o.id == "learning:sent_call")
    assert (origin.activity, origin.presence) == (None, False)


def test_what_each_box_may_record():
    learnt = {"learning:sample", "learning:verdict", "learning:can_do_attempt", "learning:task_step",
              "learning:check_task", "learning:error"}
    assert {b.id: set(b.evidence_kinds) for b in LEARNING.boxes} == {
        "learning:lesson": learnt | {"learning:homework_done"}, "learning:sent_call": learnt | {"learning:call_result", "learning:call_task"},
        "learning:practice": set()}


def test_the_parts_a_pack_is_copied_in():
    assert LEARNING.pack.parts == PACK_PARTS == (
        "grammar-<half>", "sounds", "phrases", "cando-<half>", "errors-<layer>-<half>", "checks", "lists-<half>",
        "registers", "order-<half>")


# A repeat in two namespaces is one meaning, never a chance: a call sent to the course is both the box that takes it and
# the origin of a lesson held as that call. A new repeat is a review question.
ONE_MEANING_REPEATS = {"learning:sent_call": {"box", "origin"}}


def test_a_name_in_two_namespaces_has_one_meaning():
    by_name = {}
    lines = stored_name_lines(LEARNING) | {f"attribute {a.key}" for a in V.attributes}
    lines |= {f"evidence_kind {e.id}" for e in V.evidence_kinds}
    for namespace, name in (line.split(" ", 1) for line in lines):
        if ":" not in namespace:                                 # not a field's or an enumeration's owner
            by_name.setdefault(name, set()).add(namespace)
    assert {name: spaces for name, spaces in by_name.items() if len(spaces) > 1} == ONE_MEANING_REPEATS


def test_the_milestones_and_what_each_checks():
    assert {m.id: m.checks for m in LEARNING.steps.milestones} == {
        steps.NEXT_LEVEL: "programme_plan", steps.RE_AIM: "unit_plan"}
    assert LEARNING.steps.milestones_off == ()
    # One meeting of several held is a fact the course still keeps, and no exit of the intake.
    assert LEARNING.steps.intake_complete is None and steps.INTAKE_COMPLETE in {f.name for f in V.type_facts}


def test_its_runs_are_a_room_of_their_own_from_the_declaration_to_the_run():
    """`own_room` reaches Smart (hooks 1 and 2's pair), built as composition builds it; the toy type declares nothing."""
    from src.composition.coaching_setup import coaching_run_hooks
    from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
    from src.domain.coaching_hooks import ProjectRunHooks, joined_run_hooks
    from tests.fixtures.coaching_types import toy
    assert LEARNING.own_room and not toy.descriptor().own_room
    assert build_coaching_kernel(PACKAGES, [ENTRY]).own_room() == {"learning"}
    own = CoachingRegistry.build([TypeRegistration(replace(toy.descriptor(), own_room=True),
                                                   assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    pair = coaching_run_hooks(own, store=None, services={})
    assert pair.own_room == own.own_room() == {toy.PACKAGE}
    assert joined_run_hooks(pair, ProjectRunHooks(own_room=frozenset({"other"}))).own_room == {toy.PACKAGE, "other"}


async def test_its_hints_stay_in_the_talk_from_the_declaration_to_the_run_and_to_the_history():
    """`hints_stay` reaches Smart (hooks 1 and 2's pair) and the session service, each built as composition builds it;
    the toy type declares nothing and keeps nothing."""
    from src.composition.coaching_setup import coaching_run_hooks
    from src.composition.project_setup import build_project_basis, build_projects
    from src.config.environment import EnvironmentConfig
    from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
    from src.domain.project import ProjectExecutionSetting
    from src.domain.user import PerformanceTier
    from tests.fixtures.coaching_types import toy
    from tests.support.firestore_eval import EvalDb
    assert LEARNING.hints_stay and not toy.descriptor().hints_stay
    registry = build_coaching_kernel(PACKAGES, [ENTRY])
    assert registry.hints_stay() == {"learning"}
    kept = CoachingRegistry.build([TypeRegistration(replace(toy.descriptor(), hints_stay=True),
                                                    assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    assert coaching_run_hooks(kept, store=None, services={}).hints_stay == kept.hints_stay() == {toy.PACKAGE}

    db, config = EvalDb(), EnvironmentConfig()
    basis = replace(build_project_basis(db, config), coaching_registry=registry)
    sessions = build_projects(db, config, session_store=object(), basis=basis).sessions
    setting = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
    for slug, template, shown in (("vokabeln", "learning", 1), ("shed", "goal", 0)):
        await sessions.create_project("u1", slug, template, setting)
        await sessions.append_background_turn("u1", slug, turn_id="b1", text="a reminder", tool_activity="",
                                              answer="Done.", prompt_tokens=None, hints="### hint one")
        history = await sessions.load_history(f"project:u1:{slug}")
        assert sum("### hint one" in (p.text or "") for m in history for p in m.parts) == shown


def test_the_types_text_says_to_which_message_a_hint_belongs_since_earlier_ones_stay():
    """The hints of past turns stand in the talk beside those for now, so the text says that each belongs to the message it
    stands under, and the headings code writes tell the two apart."""
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    from src.domain.moment_pointer import CURRENT_HEADING, KEPT_HEADING
    text = " ".join((PROJECT_PACKAGES_ROOT / "types" / "learning" / "SKILL.md").read_text(encoding="utf-8").split())
    assert LEARNING.hints_stay
    assert "one placed under an earlier message belongs to that message" in text
    assert "for the current turn" in CURRENT_HEADING
    assert "current turn" not in KEPT_HEADING and "came with the turn above" in KEPT_HEADING


def test_the_fold_writes_to_the_records_of_a_type_whose_policy_says_so():
    assert build_coaching_kernel(PACKAGES, [ENTRY]).writes_at_fold() == {"learning"}
    package = PACKAGES.types[ProjectType.LEARNING]
    files_alone = replace(PACKAGES, types={**PACKAGES.types, ProjectType.LEARNING: replace(
        package, pack=replace(package.pack, policy=ProjectPolicy()))})
    assert build_coaching_kernel(files_alone, [ENTRY]).writes_at_fold() == frozenset()
