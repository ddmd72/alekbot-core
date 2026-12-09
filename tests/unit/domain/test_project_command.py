"""The `$project` grammar (`src/domain/project_command.py`): the parser's table, the module parameters and the reply's
rendering."""
import pytest

from src.domain.project_command import (
    RESERVED_WORDS,
    ModuleArg,
    ProjectCommand,
    ProjectCommandError,
    ProjectCommandKind,
    ProjectReply,
    module_params,
    parse_project_command,
)
from src.domain.project_composition import ModuleParameter, ModuleSpec
from src.domain.project_template import TemplateError
from src.domain.ui_messages import UIMessage

K = ProjectCommandKind
CATALOGUE = ModuleArg("catalogue", (("kind", ("people",)), ("fields", ("role", "contact"))))


@pytest.mark.parametrize("command, expected", [
    ("project", ProjectCommand(K.STATUS)),
    ("project list", ProjectCommand(K.LIST)),
    ("project off", ProjectCommand(K.OFF)),
    ("project model", ProjectCommand(K.NOT_YET, word="model")),
    ("project model balanced high", ProjectCommand(K.NOT_YET, word="model")),
    ("project brief", ProjectCommand(K.NOT_YET, word="brief")),
    ("project brief the venue changed", ProjectCommand(K.NOT_YET, word="brief")),
    ("project rules", ProjectCommand(K.NOT_YET, word="rules")),
    ("project rules topic alpha", ProjectCommand(K.NOT_YET, word="rules")),
    ("project add learning", ProjectCommand(K.ADD, modules=(ModuleArg("learning"),))),
    ("project add catalogue:kind=people,fields=role,contact", ProjectCommand(K.ADD, modules=(CATALOGUE,))),
    ("project demo-project", ProjectCommand(K.BIND, slug="demo-project")),
    ("project garden-plan goal", ProjectCommand(K.BIND, slug="garden-plan", project_type="goal")),
    ("project garden-plan goal catalogue:kind=people,fields=role,contact learning",
     ProjectCommand(K.BIND, slug="garden-plan", project_type="goal", modules=(CATALOGUE, ModuleArg("learning")))),
    ("project demo-project area catalogue:kind=sources,fields=url,kind=people",
     ProjectCommand(K.BIND, slug="demo-project", project_type="area",
                    modules=(ModuleArg("catalogue", (("kind", ("sources", "people")), ("fields", ("url",)))),))),
    ("project demo-project goal catalogue:kind=people,fields=due:date",
     ProjectCommand(K.BIND, slug="demo-project", project_type="goal",
                    modules=(ModuleArg("catalogue", (("kind", ("people",)), ("fields", ("due:date",)))),))),
    ("  project   off  ", ProjectCommand(K.OFF)),
])
def test_every_form_parses(command, expected):
    assert parse_project_command(command) == expected


@pytest.mark.parametrize("command", [
    "agent", "project list all", "project off now", "project add", "project add learning catalogue:kind=people",
    "project demo-project catalogue:kind=people", "project demo-project kind=people",
    "project add catalogue:", "project add :kind=people", "project add catalogue:people",
    "project add catalogue:kind=people,,fields=role", "project add catalogue:kind=", "project add catalogue:Kind=people",
    "project add catalogue:1kind=people",
])
def test_every_other_shape_is_a_usage_error(command):
    with pytest.raises(ProjectCommandError) as caught:
        parse_project_command(command)
    assert caught.value.reason == "usage"


@pytest.mark.parametrize("slug", ["my_proj", "a" * 65, "-demo", "demo.project", "Demo"])
def test_a_slug_the_rule_refuses_is_a_slug_error(slug):
    with pytest.raises(ProjectCommandError) as caught:
        parse_project_command(f"project {slug} goal")
    assert (caught.value.reason, caught.value.value) == ("slug", slug)


@pytest.mark.parametrize("word", sorted(RESERVED_WORDS))
def test_a_reserved_word_never_names_a_project(word):
    try:
        parsed = parse_project_command(f"project {word} goal")
    except ProjectCommandError:
        return
    assert parsed.kind is not K.BIND


SPEC = ModuleSpec("catalogue", (ModuleParameter("kind", required=True), ModuleParameter("fields", is_list=True),
                                ModuleParameter("prefix")))


@pytest.mark.parametrize("arg, expected", [
    (ModuleArg("catalogue", (("kind", ("people",)), ("fields", ("role", "contact")))),
     {"kind": "people", "fields": ["role", "contact"]}),
    (ModuleArg("catalogue", (("kind", ("people",)), ("fields", ("role",)))), {"kind": "people", "fields": ["role"]}),
    (ModuleArg("catalogue", (("kind", ("people",)), ("prefix", ("pp",)))), {"kind": "people", "prefix": "PP"}),
    (ModuleArg("catalogue", (("kind", ("people",)), ("colour", ("red",)))), {"kind": "people", "colour": "red"}),
    (ModuleArg("catalogue"), {}),
])
def test_module_params_take_lists_single_values_and_an_upper_case_prefix(arg, expected):
    assert module_params(SPEC, arg) == expected


def test_two_values_for_a_single_parameter_are_refused():
    with pytest.raises(TemplateError, match="'kind' takes one value"):
        module_params(SPEC, ModuleArg("catalogue", (("kind", ("people", "sources")),)))


def test_a_module_renders_in_the_grammar_form():
    assert CATALOGUE.render() == "catalogue:kind=people,fields=role,contact"
    assert ModuleArg("learning").render() == "learning"


def test_a_reply_renders_nested_fields_and_joins_its_lines():
    items = ProjectReply(()).then(UIMessage.PROJECT_LIST_ITEM, slug="a", channel="<#C0PROJ1>") \
        .then(UIMessage.PROJECT_LIST_ITEM, slug="b", channel=UIMessage.PROJECT_LIST_NO_CHANNEL)
    reply = ProjectReply.of(UIMessage.PROJECT_LIST, projects=items) + ProjectReply.of(UIMessage.PROJECT_MEMBERS_NONE)

    def text(message, fields):
        return f"{message.name}({','.join(f'{k}={v}' for k, v in sorted(fields.items()))})"

    assert reply.render(text) == ("PROJECT_LIST(projects=PROJECT_LIST_ITEM(channel=<#C0PROJ1>,slug=a)\n"
                                  "PROJECT_LIST_ITEM(channel=PROJECT_LIST_NO_CHANNEL(),slug=b))\n\n"
                                  "PROJECT_MEMBERS_NONE()")
    assert reply.messages() == (UIMessage.PROJECT_LIST, UIMessage.PROJECT_MEMBERS_NONE)


@pytest.mark.parametrize("command, expected", [
    ("project save ab12", ProjectCommand(K.SAVE, code="ab12")),
    ("project save", None), ("project save ab12 cd34", None),
])
def test_save_takes_exactly_one_code(command, expected):
    if expected is None:
        with pytest.raises(ProjectCommandError) as e:
            parse_project_command(command)
        assert e.value.reason == "usage"
    else:
        assert parse_project_command(command) == expected
    assert "save" in RESERVED_WORDS


@pytest.mark.parametrize("command", ["project help", "project help me", "  project   help  "])
def test_help_parses_as_the_help_subcommand_whatever_follows(command):
    assert parse_project_command(command) == ProjectCommand(K.HELP)
    assert "help" in RESERVED_WORDS


# ------------------------------------------------------------------------------------------------ project mode

def test_project_mode_takes_exactly_one_word():
    assert parse_project_command("project mode goal-shaping") == ProjectCommand(K.MODE, mode="goal-shaping")
    for command in ("project mode", "project mode goal-shaping goal-engineer"):
        with pytest.raises(ProjectCommandError):
            parse_project_command(command)


def test_the_type_position_carries_a_mode_word_untouched_by_the_parser():
    assert parse_project_command("project garden-shed goal-shaping") == ProjectCommand(
        K.BIND, slug="garden-shed", project_type="goal-shaping")


@pytest.mark.parametrize("command, expected", [
    ("project mode s1 goal-engineer", ProjectCommand(K.MODE, mode="goal-engineer", subproject="S1")),
    ("project mode S12 goal-shaping", ProjectCommand(K.MODE, mode="goal-shaping", subproject="S12")),
    ("project mode goal-engineer", ProjectCommand(K.MODE, mode="goal-engineer")),
    ("project subprojects", ProjectCommand(K.SUBPROJECTS)),
])
def test_a_subprojects_mode_is_addressed_by_its_id_and_subprojects_lists_them_all(command, expected):
    assert parse_project_command(command) == expected


@pytest.mark.parametrize("command", [
    "project mode goal-shaping goal-engineer",      # the first word is no id
    "project mode s0 goal-engineer",
    "project mode s1 goal-engineer now",
    "project subprojects all",
])
def test_a_command_of_a_part_that_does_not_fit_the_grammar_is_a_usage_error(command):
    with pytest.raises(ProjectCommandError) as error:
        parse_project_command(command)
    assert error.value.reason == "usage"


def test_subprojects_is_a_reserved_word_no_project_can_take():
    assert "subprojects" in RESERVED_WORDS
    with pytest.raises(ProjectCommandError):
        parse_project_command("project subprojects x")
