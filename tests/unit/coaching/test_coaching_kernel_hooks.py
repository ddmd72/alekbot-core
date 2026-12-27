"""Hooks 1 and 2's kernel part for the write tool (COACHING_PLATFORM_RFC §5.3.1, §5.7): `coaching_run_hooks` as
composition builds it, over the store kit and the toy type. Hook 2 declares `coaching` for a registered type's project
alone, from the descriptor; hook 1 binds its handler to the run (the host's serial binding applied, the turn's attempt
counted, the client's words taken on the owner's turn), runs `settle` first, and refuses every call in a project with
no programme root. With no registered type (production until the switch) both hooks give nothing."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, List

import pytest

from src.composition.coaching_setup import coaching_run_hooks
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import ProjectRun, ProjectRunHooks, ProjectView, RunStart, joined_run_hooks
from src.domain.llm import ToolCall
from src.domain.project_turn_keys import RECORD_DAY_KEY, SPOKEN_TURN_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit
from tests.unit.coaching.write_world import REGISTRY, ROOT, item

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
WORDS = "Toy answer one today."


@pytest.fixture
def kit(kit_db):
    return CoachingStoreKit(kit_db)


def _run(owner: bool = True, serial: Any = None, **context: Any) -> ProjectRun:
    ctx = {TURN_ID_CONTEXT_KEY: "slack:ev-1", "current_message_parts": [SimpleNamespace(text=WORDS)], **context}
    return ProjectRun(user_id=USER, owner_present=owner, context=ctx, zone="Europe/Berlin", run_origin="chat",
                      generation=3, serial=serial)


def _call(*records: Any, step: str = "intake") -> ToolCall:
    return ToolCall(name=texts.COACHING_TOOL, args={"step": step, "records": list(records)})


async def _handler(hooks: Any, run: ProjectRun) -> Any:
    start = await hooks.run_start(VIEW, run)
    return start.handlers[texts.COACHING_TOOL]


def test_hook_2_declares_the_tool_for_a_registered_types_project_only():
    hooks = coaching_run_hooks(REGISTRY, store=None, services={})
    [declaration] = hooks.project_tools(VIEW)
    assert declaration == build_coaching_declaration(toy.descriptor())
    assert declaration["parameters"]["required"] == ["step", "records"]
    item_schema = declaration["parameters"]["properties"]["records"]["items"]
    assert item_schema["required"] == ["op", "why"] and item_schema["properties"]["op"]["enum"] == list(texts.OPS)
    fields = item_schema["properties"]["fields"]["properties"]
    assert fields["grade"] == {"type": "number"} and fields["reps"] == {"type": "number"}
    assert fields["value"] == {"type": "string"}            # its owners disagree on the kind: code parses it
    assert hooks.project_tools(ProjectView(slug=SLUG, project_type="goal")) == ()


async def test_with_no_registered_type_both_hooks_give_nothing(kit):
    hooks = coaching_run_hooks(CoachingRegistry.build([]), kit.store)
    assert hooks.project_tools(VIEW) == ()
    start = await hooks.run_start(VIEW, _run())
    assert start.handlers == {} and start.summary == () and kit.raw("coaching_values") == {}


async def test_a_project_with_no_programme_root_answers_every_call_with_a_tool_error(kit):
    handler = await _handler(coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}), _run())
    result = await handler(_call(item("note", topic="footing", text="toy note")))
    assert result.failed and result.result_str == texts.call_refused(texts.NO_PROGRAMME)
    assert kit.raw("coaching_notes") == {}


async def test_the_handler_writes_with_the_runs_provenance_and_counts_the_turns_attempts(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    services = toy.ToyServices()
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: services})
    first = await _handler(hooks, _run())
    result = await first(_call(item("observe", kind="toy:drill", fields={"reps": 12}),
                               item("set", attribute="toy:level", fields={"grade": 2})))
    assert not result.failed, result.result_str
    assert services.mirrored == [("val-1",)]                 # after_write awaited inside the call
    retry = await _handler(hooks, _run())                    # the same turn, re-run on another provider
    again = await retry(_call(item("observe", kind="toy:drill", fields={"reps": 11}),
                              item("note", topic="footing", text="toy note")))
    evidence = kit.raw("coaching_evidence")
    assert evidence["ev-1"]["answer_text"] == WORDS and evidence["ev-1"]["source"]["modality"] == "typed"
    assert evidence["ev-1"]["turn"] == {"id": "slack:ev-1", "generation": 3, "seq": 0, "attempt": 1}
    assert texts.no_op("ev-1") in again.result_str and "ev-2" not in evidence     # HR M14: the first attempt's id
    assert kit.raw("coaching_notes")["note-1"]["turn"]["attempt"] == 2
    assert services.mirrored == [("val-1",), ("val-1",)]     # the retry's settle replayed the value in force


async def test_a_spoken_turn_is_spoken_a_background_run_has_no_client_words_and_a_record_day_dates_it(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    spoken = await _handler(hooks, _run(**{SPOKEN_TURN_KEY: True}))
    refused = await spoken(_call(item("observe", kind="toy:drill", fields={"reps": 12})))
    assert "toy:drill is not taken from spoken words" in refused.result_str
    background = await _handler(hooks, _run(owner=False, **{TURN_ID_CONTEXT_KEY: "bg-1"}))
    nothing = await background(_call(item("observe", kind="toy:drill", fields={"reps": 12})))
    assert texts.TURN_TEXT_MISSING in nothing.result_str
    review = await _handler(hooks, _run(**{TURN_ID_CONTEXT_KEY: "call-1", RECORD_DAY_KEY: "2027-03-05"}))
    await review(_call(item("note", topic="call", text="a short call")))
    assert kit.raw("coaching_notes")["note-1"]["on"] == "2027-03-05"


async def test_the_hosts_serial_binding_wraps_the_handler(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    seen: List[str] = []

    def serial(handler):
        async def wrapped(call):
            seen.append(call.name)
            return await handler(call)
        return wrapped

    handler = await _handler(coaching_run_hooks(REGISTRY, kit.store, {}), _run(serial=serial))
    await handler(_call(item("note", topic="footing", text="toy note")))
    assert seen == [texts.COACHING_TOOL] and list(kit.raw("coaching_notes")) == ["note-1"]


async def test_hook_1_settles_the_sittings_of_ended_days_before_the_run(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    from tests.support.coaching_store_kit import sitting
    await kit.open(sitting(1, on=datetime.now(timezone.utc).date() - timedelta(days=2)))   # hook 1 reads the clock
    await _handler(coaching_run_hooks(REGISTRY, kit.store, {}), _run())
    [stored] = kit.raw("coaching_sittings").values()
    assert (stored["status"], stored["closed_by"]) == ("closed", "day_end")


async def test_joined_hooks_declare_and_bind_both_parts_the_kernels_first():
    from src.domain.coaching_hooks import ProjectRunHooks, RunStart

    def part(name: str, gap: Any) -> ProjectRunHooks:
        async def start(project, run):
            return RunStart(summary=(name,), handlers={name: object(), "shared": name}, return_gap_days=gap)
        return ProjectRunHooks(run_start=start, project_tools=lambda project: ({"name": name},))

    joined = joined_run_hooks(part("kernel", None), part("type", 4))
    start = await joined.run_start(VIEW, _run())
    assert [d["name"] for d in joined.project_tools(VIEW)] == ["kernel", "type"]
    assert start.summary == ("kernel", "type") and start.handlers["shared"] == "kernel"
    assert set(start.handlers) == {"kernel", "type", "shared"} and start.return_gap_days == 4



# ----------------------------------------------------------------------------- the summary and the run line (P12)

async def _bound(hooks: Any) -> None:
    handler = await _handler(hooks, _run(**{TURN_ID_CONTEXT_KEY: "t-bind"}))
    assert not (await handler(_call(item("set", attribute="bound_for", value="intake")))).failed


async def test_a_chat_runs_summary_is_one_part_opened_by_the_anchor_line_a_reminders_is_short(kit):
    from src.domain.coaching import summary_texts
    from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    await _bound(hooks)
    chat = await hooks.run_start(VIEW, replace(_run(), skill_names=("toy-intake",)))
    [text] = chat.summary
    assert text.split("\n")[0] == summary_texts.anchor_line("intake", "toy-intake", True)
    assert summary_texts.progress_header("intake", True) in text
    reminder = await hooks.run_start(VIEW, replace(_run(owner=False), run_origin=REMINDER_RUN_ORIGIN))
    [short] = reminder.summary
    assert short.split("\n")[0] == summary_texts.SUMMARY_HEADER and "progress of" not in short


async def test_a_folded_generation_keeps_the_anchor_and_the_progress_from_the_records(kit):
    """A fold drops the history, so the skill's body is no longer shown; the summary still names the step and its
    progress, and now says to load the text."""
    from src.domain.coaching import summary_texts
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    await _bound(hooks)
    before = (await hooks.run_start(VIEW, replace(_run(), skill_names=("toy-intake",)))).summary[0]
    after = (await hooks.run_start(VIEW, replace(_run(), generation=4))).summary[0]
    assert before.split("\n")[0] == summary_texts.anchor_line("intake", "toy-intake", True)
    assert after.split("\n")[0] == summary_texts.anchor_line("intake", "toy-intake", False)
    assert before.split("\n")[1:] == after.split("\n")[1:]


async def test_the_turns_seq_from_the_hosts_history_read_is_on_every_record(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    handler = await _handler(coaching_run_hooks(REGISTRY, kit.store, {}), replace(_run(), seq=7))
    await handler(_call(item("note", topic="footing", text="toy note")))
    assert kit.raw("coaching_notes")["note-1"]["turn"]["seq"] == 7


async def test_a_later_attempt_of_the_turn_opens_with_what_the_earlier_one_recorded(kit):
    from src.domain.coaching import summary_texts
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {})
    first = await _handler(hooks, _run())
    await first(_call(item("note", topic="footing", text="toy note")))
    retry = await hooks.run_start(VIEW, _run())
    assert summary_texts.rerun_note(("note-1",)) in retry.summary[0]


async def test_a_failed_record_read_shows_the_unread_line_and_refuses_every_write(kit, monkeypatch):
    from src.domain.coaching import summary_texts
    await kit.store.create_root(USER, SLUG, ROOT)

    async def down(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("toy outage")

    monkeypatch.setattr(kit.store, "read_projection", down)
    start = await coaching_run_hooks(REGISTRY, kit.store, {}).run_start(VIEW, _run())
    assert start.summary == (summary_texts.SUMMARY_UNREAD,)
    result = await start.handlers[texts.COACHING_TOOL](_call(item("note", topic="footing", text="toy note")))
    assert result.failed and result.result_str == texts.call_refused(texts.RUN_UNREAD)
    assert kit.raw("coaching_notes") == {}


async def test_a_project_without_a_programme_root_says_so_in_its_summary(kit):
    from src.domain.coaching import summary_texts
    start = await coaching_run_hooks(REGISTRY, kit.store, {}).run_start(VIEW, _run())
    assert start.summary == (summary_texts.NO_PROGRAMME,)


async def test_the_run_line_counts_the_tools_answers_and_says_whether_the_named_text_was_loaded(kit, caplog):
    import logging
    from src.domain.coaching_hooks import RunEnd
    caplog.set_level(logging.INFO)
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    await _bound(hooks)
    start = await hooks.run_start(VIEW, _run())
    handler = start.handlers[texts.COACHING_TOOL]
    await handler(_call(item("note", topic="footing", text="toy note"),
                        item("set", attribute="toy:mood", value="toy")))
    await start.finish(RunEnd(skills_loaded=("toy-intake",)))
    [record] = [r for r in caplog.records if getattr(r, "json_fields", {}).get("event") == "coaching.run"]
    fields = record.json_fields
    assert (fields["user"], fields["package"], fields["generation"], fields["run_kind"]) == (USER[:8], toy.PACKAGE,
                                                                                            3, "chat")
    assert fields["steps_at_work"] == ["intake"] and fields["read"] is True
    assert fields["anchors"] == [{"name": "intake", "skill": "toy-intake", "shown": False, "loaded": True}]
    assert (fields["calls"], fields["written"], fields["refused"]) == (1, 1, 1)
    assert SLUG not in record.getMessage() and SLUG not in str(fields)       # no project name, no text
    assert fields["summary_chars"] == len(start.summary[0]) and fields["sections_cut"] == []


async def test_the_run_line_counts_the_references_by_name_that_resolved_to_no_record(kit, caplog):
    import logging
    from src.domain.coaching_hooks import RunEnd
    caplog.set_level(logging.INFO)
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    await _bound(hooks)
    start = await hooks.run_start(VIEW, _run())
    await start.handlers[texts.COACHING_TOOL](_call(item("note", topic="footing", text="toy note",
                                                         about=["toy:level", "sitting:today", "a toy id"])))
    await start.finish(RunEnd())
    [record] = [r for r in caplog.records if getattr(r, "json_fields", {}).get("event") == "coaching.run"]
    assert record.json_fields["unresolved"] == 2 and "unresolved=2" in record.getMessage()


def test_the_run_kind_is_chat_with_the_owner_a_review_by_its_record_day_and_any_other_background_run_a_reminders():
    """Review (P12): §5.3.4's rows by run kind; a background run that is neither a reminder nor a call review gets the
    shortest row (the reminder's), never the chat row."""
    from src.domain.coaching.summary import RunKind
    from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
    from src.services.coaching.kernel_hooks import run_kind
    assert run_kind(_run()) is RunKind.CHAT
    assert run_kind(_run(**{RECORD_DAY_KEY: "2027-03-08"})) is RunKind.CHAT           # the owner present wins
    assert run_kind(replace(_run(owner=False), run_origin=REMINDER_RUN_ORIGIN)) is RunKind.REMINDER
    assert run_kind(replace(_run(owner=False, **{RECORD_DAY_KEY: "2027-03-08"}),
                            run_origin="background:toy_review")) is RunKind.CALL_REVIEW
    assert run_kind(replace(_run(owner=False), run_origin="background:toy_other")) is RunKind.REMINDER


async def test_a_chat_run_and_a_call_review_record_the_days_inbound_contact_a_reminder_does_not(kit):
    """P13 (§5.4.5): the client's own contact writes one `contact_in` per day and origin before the facts are read."""
    from src.domain.coaching.names import RECORD_COLLECTIONS, RecordKind
    from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
    from tests.unit.coaching.write_world import Clock
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}, clock=Clock())
    await hooks.run_start(VIEW, _run())
    await hooks.run_start(VIEW, _run(**{TURN_ID_CONTEXT_KEY: "slack:ev-2"}))       # the same day: nothing more
    await hooks.run_start(VIEW, replace(_run(owner=False), run_origin=REMINDER_RUN_ORIGIN))
    await hooks.run_start(VIEW, replace(_run(owner=False, **{TURN_ID_CONTEXT_KEY: "call-1",
                                                             RECORD_DAY_KEY: "2027-03-05"}),
                                        run_origin="background:toy_review"))
    contacts = kit.raw(RECORD_COLLECTIONS[RecordKind.CONTACT_IN])
    assert sorted(contacts) == ["2027-03-05:call", "2027-03-08:chat"]
    assert contacts["2027-03-08:chat"]["turn_id"] == "slack:ev-1"


async def test_each_run_start_mirrors_the_status_through_the_passport_writer(kit):
    """P13 (§5.4.5, R4): after the read, the status of the run's day goes to the host's Passport writer."""
    from src.composition.coaching_setup import coaching_kernel
    from tests.support.coaching_store_kit import value
    from tests.unit.coaching.write_world import DAY, Clock
    written = []

    async def passport(user_id, slug, status):
        written.append((user_id, slug, status))

    await kit.store.create_root(USER, SLUG, ROOT)
    kernel = coaching_kernel(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}, clock=Clock(),
                             passport_writer=passport)
    await kernel.hooks.run_start(VIEW, _run())
    await kit.append(value("val-p1", "pauses", {"start": DAY, "practice": "none", "contact": "unsaid",
                                                 "break_kind": "toy:travel", "span_kind": "pause"},
                           DAY, key="brk-1", status="open"))
    await kernel.hooks.run_start(VIEW, _run())
    assert written == [(USER, SLUG, "active"), (USER, SLUG, "paused")]
    assert kernel.mirror is not None


async def test_a_day_message_run_has_its_own_rows_and_its_tool_writes_nothing(kit):
    """P13 (§5.4.1 step 5): the day run is code's; its summary is the day message's and every write is refused."""
    from src.domain.coaching.day_message_texts import DAY_RUN_REFUSED
    from src.domain.coaching.summary import RunKind
    from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
    from src.services.coaching.kernel_hooks import run_kind
    await kit.store.create_root(USER, SLUG, ROOT)
    day_run = replace(_run(owner=False, **{TURN_ID_CONTEXT_KEY: "bg-day"}), run_origin=COACHING_DAY_RUN_ORIGIN)
    assert run_kind(day_run) is RunKind.DAY_MESSAGE
    handler = await _handler(coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}), day_run)
    result = await handler(_call(item("note", topic="footing", text="toy note")))
    assert result.failed and result.result_str == DAY_RUN_REFUSED and kit.raw("coaching_notes") == {}


# ----------------------------------------------------------------------------- the note on an unread step (§5.3.7)


async def test_a_write_by_a_step_whose_skill_is_not_in_the_generation_is_noted_and_stands(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    loaded: List[str] = []
    run = replace(_run(), skills_loaded=lambda: tuple(loaded))
    handler = await _handler(coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()}), run)
    unread = await handler(_call(item("note", topic="footing", text="toy note one")))
    assert not unread.failed and unread.result_str.endswith(texts.skill_not_loaded("intake", "toy-intake"))
    assert texts.skill_not_loaded("intake", "toy-intake").startswith("Tool note:")
    refused = await handler(_call(item("note", topic="footing")))
    assert refused.failed and "is worked by the skill" not in refused.result_str        # nothing was written
    loaded.append("toy-intake")
    read = await handler(_call(item("note", topic="footing", text="toy note two")))
    assert not read.failed and "is worked by the skill" not in read.result_str
    assert set(kit.raw("coaching_notes")) == {"note-1", "note-2"}


async def test_the_note_comes_once_per_step_in_a_run_and_again_in_the_next_run(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    handler = await _handler(hooks, _run())
    refused = await handler(_call(item("note", topic="footing")))
    assert refused.failed                                           # nothing written: the note is still to come
    texts_of = [(await handler(_call(item("note", topic="footing", text=f"toy note {n}")))).result_str for n in range(3)]
    assert ["is worked by the skill" in t for t in texts_of] == [True, False, False]
    other = await handler(_call(item("note", topic="footing", text="toy note of the retest"), step="toy:retest_check"))
    assert other.result_str.endswith(texts.skill_not_loaded("toy:retest_check", "toy-retest"))      # its own step
    later = await _handler(hooks, _run(**{TURN_ID_CONTEXT_KEY: "slack:ev-9"}))
    assert "is worked by the skill" in (await later(_call(item("note", topic="footing", text="toy note 9")))).result_str


async def test_no_note_when_the_history_shows_the_skill_or_the_step_has_none(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {toy.PACKAGE: toy.ToyServices()})
    shown = await _handler(hooks, replace(_run(), skill_names=("toy-intake",)))
    assert "is worked by the skill" not in (await shown(_call(item("note", topic="footing", text="toy note one")))).result_str
    plain = await _handler(hooks, _run(**{TURN_ID_CONTEXT_KEY: "slack:ev-2"}))
    said = await plain(_call(item("note", topic="footing", text="toy note two"), step="start"))
    assert not said.failed and "is worked by the skill" not in said.result_str


async def test_a_run_of_a_programme_hands_the_types_own_hook_what_it_is_bound_to(kit):
    seen = []

    async def types_own(project, run):
        seen.append(run.programme)
        return RunStart()

    hooks = joined_run_hooks(coaching_run_hooks(REGISTRY, kit.store, {}), ProjectRunHooks(run_start=types_own))
    start = await hooks.run_start(VIEW, _run())
    assert seen == [None] and start.programme is None               # no programme root: nothing is bound
    await kit.store.create_root(USER, SLUG, ROOT)
    start = await hooks.run_start(VIEW, _run())
    assert seen[1] is start.programme and start.programme.run.turn.id == "slack:ev-1"
    answer = await start.programme.write({"step": "sitting", "records": [
        {"op": "observe", "kind": "toy:drill", "fields": {"reps": 3}, "why": "shown in this turn"}]})
    assert not answer.failed and len(kit.raw("coaching_evidence")) == 1


async def test_a_runs_start_says_whether_a_sitting_is_open(kit):
    from src.domain.coaching_hooks import ProjectRunHooks, RunStart
    from tests.support.coaching_store_kit import sitting
    await kit.store.create_root(USER, SLUG, ROOT)
    hooks = coaching_run_hooks(REGISTRY, kit.store, {})
    before = await hooks.run_start(VIEW, _run())
    await kit.open(sitting(1, on=datetime.now(timezone.utc).date()))
    during = await hooks.run_start(VIEW, _run())
    assert (before.sitting_open, during.sitting_open) == (False, True)

    async def type_part(project, run):
        return RunStart()
    joined = joined_run_hooks(hooks, ProjectRunHooks(run_start=type_part))
    assert (await joined.run_start(VIEW, _run())).sitting_open is True


async def test_a_runs_start_gives_the_mode_its_type_says_a_run_has_now(kit):
    await kit.store.create_root(USER, SLUG, ROOT)
    asked = []

    def mode_now(facts):
        asked.append(facts.day)
        return "toy-mode"
    typed = CoachingRegistry.build([TypeRegistration(replace(toy.descriptor(), mode_now=mode_now),
                                                     assets=TypeAssets(toy.SKILLS, toy.TEXTS))])

    async def type_part(project, run):
        return RunStart()
    hooks = joined_run_hooks(coaching_run_hooks(typed, kit.store, {}), ProjectRunHooks(run_start=type_part))
    assert (await hooks.run_start(VIEW, _run())).mode == "toy-mode" and len(asked) == 1
    assert (await coaching_run_hooks(REGISTRY, kit.store, {}).run_start(VIEW, _run())).mode is None
