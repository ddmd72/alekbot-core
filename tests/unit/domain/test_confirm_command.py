"""The confirm button of a command confirmed by code (decision confirm_command_button.md): the command parsed from its
text, the binding id that carries the owner and the command and reads back, the message built the same on both sides,
and a binding the mechanism cannot carry refused at build time (the poster then sends the command alone)."""
import pytest

from src.domain.confirm_command import (
    BUTTON_LABELS, CONFIRM_BUTTON_PLATFORMS, CONFIRM_COMMAND_KIND, DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL,
    MEMORY_SAVE, SKILL_SAVE, ConfirmCommand, binding_id, confirm_button_message, parse_binding_id, parse_command,
)
from src.domain.interactive_option import InteractiveOption
from src.locales import en, es, fr, uk


@pytest.mark.parametrize("text, family, code", [
    ("$memory save ab12", MEMORY_SAVE, "ab12"),
    ("`$skill save 7f3a`", SKILL_SAVE, "7f3a"),
    ("  `$drive-notes erase AB12CD`  ", DRIVE_NOTES_ERASE, "AB12CD"),
    ("$drive-notes erase-all c0ffe0", DRIVE_NOTES_ERASE_ALL, "c0ffe0"),
])
def test_a_command_text_parses_to_its_family_and_code(text, family, code):
    command = parse_command(text)
    assert command == ConfirmCommand(family=family, code=code)
    assert command.shown == f"`${family[0]} {family[1]} {code}`"


@pytest.mark.parametrize("text", ["", "``", "memory save ab12", "$memory save", "$memory save ab12 extra", "$ save ab12"])
def test_anything_else_is_no_command(text):
    assert parse_command(text) is None


@pytest.mark.parametrize("family", [MEMORY_SAVE, SKILL_SAVE, DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL])
def test_the_binding_id_carries_the_owner_and_the_command_and_reads_back(family):
    command = ConfirmCommand(family=family, code="AB12CD")
    value = binding_id("U1", command)
    assert value == f"U1:{family[0]}:{family[1]}:AB12CD"
    assert parse_binding_id(value) == ("U1", command)


def test_a_code_with_a_colon_reads_back_whole():
    command = ConfirmCommand(family=MEMORY_SAVE, code="ab:12")
    assert parse_binding_id(binding_id("U1", command)) == ("U1", command)


@pytest.mark.parametrize("value", ["", "U1", "U1:memory:save", "U1:memory:save:", ":memory:save:ab12"])
def test_a_damaged_binding_id_is_none(value):
    assert parse_binding_id(value) is None


@pytest.mark.parametrize("owner", ["", "U:1", "U 1"])
def test_an_owner_that_would_not_read_back_is_refused(owner):
    with pytest.raises(ValueError):
        binding_id(owner, ConfirmCommand(family=MEMORY_SAVE, code="ab12"))


def test_the_message_shows_the_command_with_one_button_bound_to_the_owner():
    command = ConfirmCommand(family=SKILL_SAVE, code="7f3a")
    message = confirm_button_message("U1", command, "Save skill")
    assert message.prompt == "`$skill save 7f3a`"
    assert [o.label for o in message.options] == ["Save skill"]
    assert (message.binding.kind, message.binding.id) == (CONFIRM_COMMAND_KIND, "U1:skill:save:7f3a")
    # the click side rebuilds the same message from the binding alone
    owner, parsed = parse_binding_id(message.binding.id)
    assert confirm_button_message(owner, parsed, "Save skill") == message


def test_a_command_too_long_for_the_binding_cannot_be_built():
    with pytest.raises(ValueError):
        confirm_button_message("U1", ConfirmCommand(family=MEMORY_SAVE, code="x" * 300), "Save facts")


def test_only_slack_carries_the_button():
    assert CONFIRM_BUTTON_PLATFORMS == frozenset({"slack"})


@pytest.mark.parametrize("locale", [uk, en, fr, es], ids=["uk", "en", "fr", "es"])
def test_every_family_has_a_label_every_locale_can_put_on_a_button(locale):
    assert set(BUTTON_LABELS) == {MEMORY_SAVE, SKILL_SAVE, DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL}
    for message in BUTTON_LABELS.values():
        InteractiveOption(id="confirm", label=locale.UI_STRINGS[message.value])   # raises past the platform's limit
