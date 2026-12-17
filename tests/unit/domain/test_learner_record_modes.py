"""The Learning profile's `modes` (the method's "active modes", P18's return mode among them): the model gives one
entry, code dates it and keeps it after the earlier ones, so the field is the modes' history and no entry is rewritten.
Over the shipped Learning template."""
from datetime import date

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.learner_record_texts import MAX_MEASURE_CHARS
from src.domain.learner_record_write import write_learner_record
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole

TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
PROFILE = TEMPLATE.ledgers_with_role(RegistryRole.PROFILE)[0]
ENTERED, LIFTED = date(2026, 12, 3), date(2026, 12, 17)


def _write(text: str, today: date, **args):
    return write_learner_record(TEMPLATE, PROFILE, text, "", args, today=today)


def _modes(text: str) -> str:
    [record] = read_registry(text, PROFILE)
    return (record.fields or {})["modes"]


def test_each_mode_entry_is_dated_by_code_and_kept_after_the_earlier_ones():
    first = _write("", ENTERED, op="add", language="the language", modes="return mode in force: a week of silence")
    assert first.written, first.message
    assert _modes(first.text) == "2026-12-03 return mode in force: a week of silence"
    second = _write(first.text, LIFTED, op="update", modes="return mode lifted: two weeks of answers")
    assert second.written, second.message
    assert _modes(second.text) == ("2026-12-03 return mode in force: a week of silence; "
                                   "2026-12-17 return mode lifted: two weeks of answers")


def test_an_update_of_another_field_keeps_the_modes_and_a_repeat_adds_nothing():
    first = _write("", ENTERED, op="add", language="the language", modes="return mode in force")
    other = _write(first.text, LIFTED, op="update", minutes_per_day="10")
    assert other.written and _modes(other.text) == "2026-12-03 return mode in force"
    again = _write(first.text, ENTERED, op="update", modes="return mode in force")
    assert _modes(again.text) == "2026-12-03 return mode in force"


def test_an_entry_over_the_cap_is_refused():
    refused = _write("", ENTERED, op="add", language="the language", modes="x" * (MAX_MEASURE_CHARS + 1))
    assert not refused.written and "modes takes one entry" in refused.message


OLD_PROFILE = "PR1 · the language · 20 · 07:30 · slowly\n"    # four fields, written before `modes` existed


def test_an_old_profile_line_without_modes_reads_with_modes_empty_and_its_next_write_is_whole():
    [record] = read_registry(OLD_PROFILE, PROFILE)
    assert record.fields is not None and record.fields["modes"] == ""
    assert (record.fields["window_start"], record.fields["how_to_talk"]) == ("07:30", "slowly")
    updated = _write(OLD_PROFILE, ENTERED, op="update", modes="return mode in force: a week of silence")
    assert updated.written, updated.message
    assert updated.line == "PR1 · the language · 20 · 07:30 · slowly · 2026-12-03 return mode in force: a week of silence"
