"""The fold's prompt as shipped: profile `project_fold` and blueprint `project_fold_v1` render the token
`OUTPUT_FORMAT_PROJECT_FOLD` as the `output_format` section, and the fold agent, over the real prompt builder and the
snapshot files, gets its instruction from it (PROJECT_CHANNELS_RFC §5.5, §5.7)."""
import json
import re
from types import SimpleNamespace
from unittest.mock import Mock

from src.agents.project_fold_agent import create_project_fold_agent
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event_frame
from src.services.prompt_builder import PromptBuilder
from src.services.prompt_v3.context_formatter import ContextFormatter
from src.services.prompt_v3.prompt_assembly_service import PromptAssemblyService
from tests.support import prompt_render as pr
from tests.support import prompt_vocabulary as pv
from tests.unit.agents.test_project_fold_agent import Resolver
from tests.support.scripted_llm import ScriptedLLM

AGENT_TYPE = "project_fold"
TOKEN_ID = "OUTPUT_FORMAT_PROJECT_FOLD"


def test_the_profile_and_blueprint_carry_only_the_fold_token():
    profile = pv.load_profile(AGENT_TYPE)
    assert profile["blueprint_id"] == "project_fold_v1"
    assert list(profile["tokens"]) == [TOKEN_ID] and profile["tokens"][TOKEN_ID]["non_overridable"]
    blueprint = pv.load_blueprint("project_fold_v1")
    assert blueprint["outer_class"] == "ProjectFoldAgent extends Agent" and blueprint["class_order"] == ["output_format"]


def test_the_static_template_renders_the_token_in_an_output_format_block():
    static = pr.render_static(AGENT_TYPE)
    assert static.startswith("class ProjectFoldAgent extends Agent {")
    assert "    output_format {" in static
    assert pr.rendered_token_ids(AGENT_TYPE) == [TOKEN_ID]
    assert not re.search(r"\{[A-Z][A-Z_]*\}", static)   # the text names blocks, never holds a placeholder
    assert "//" not in static                            # author lines are gone


async def test_the_fold_agent_gets_a_non_empty_instruction_with_the_token_from_the_real_builder():
    bio = Mock()
    bio.format.return_value = ""
    bio.format_directives.return_value = ""
    service = PromptAssemblyService(token_repo=pr._Tokens(), blueprint_repo=pr._Blueprints(),
                                    profile_repo=pr._Profiles(), security_port=pr._AllowAll(),
                                    formatter=ContextFormatter(), bio_formatter=bio)
    builder = PromptBuilder(repo=Mock(), assembly_service=service)
    llm = ScriptedLLM([])
    agent = create_project_fold_agent(
        user_id="u1", execution_context=Resolver(llm).context_builder.resolve_for_task(
            "smart", None, SimpleNamespace(tier=None, provider_override=None)),
        prompt_builder=builder, resolver=Resolver(llm), user_config=None, sessions=None)  # type: ignore[arg-type]
    instruction = await agent._instruction()
    body = pv.ser.token_from_file(pv.token_path(TOKEN_ID).read_text(encoding="utf-8"))["content"]
    assert instruction.strip() and "output_format {" in instruction
    assert body.strip().split("\n")[0].strip() in instruction


def test_the_owners_save_press_reads_as_his_yes_to_that_proposal_and_nothing_more():
    """The turn after a draft's save (`domain.project_draft_event`) stores a system note naming the press; the fold
    token reads that note as the owner's acceptance of exactly that proposal, never of the reply that answers it."""
    static = pr.render_static(AGENT_TYPE)
    assert "a note that says the owner pressed Save on a proposal records his press" in static
    assert "his yes to exactly that proposal as he was shown it" in static
    assert "and to nothing the agent said in the turn that answers the note" in static
    assert "pressed Save on proposal" in draft_event_frame("garden-shed", "ab12", ProjectDraftKind.ATTACH,
                                                           DraftEventResult.DONE)


def test_an_inbox_note_reads_as_material_handed_to_the_agent_and_needs_a_later_owner_yes():
    """A turn that showed inbox items stores `Inbox note:` lines at the head of its model text
    (`domain.project_inbox_texts.inbox_note`, PROJECT_INBOX_RFC §4.6): the fold token names that prefix and the note's
    own words, and lets a decision drawn from an item stand only on a later owner turn that agreed once it was put
    to him, never on the turn the item came with."""
    from src.domain.project_inbox_texts import NOTE_PREFIX, inbox_note
    from tests.support.project_inbox_items import inbox_item

    static = pr.render_static(AGENT_TYPE)
    assert f"opens with {NOTE_PREFIX.strip()} lines" in static
    assert "which were handed to the agent in that turn" in static
    assert "stands only where a later owner turn, after the agent put it to him, agreed to it" in static
    assert "· handed to the agent in this turn\n" in inbox_note([inbox_item("Felt is ordered")], lambda: "ab" * 8)


def test_the_token_names_the_mode_line_as_codes():
    text = pv.token_path(TOKEN_ID).read_text(encoding="utf-8")
    assert "code writes one [mode] line for each mode change the owner confirmed" in text


def test_the_token_names_the_subprojects_key_and_its_parts_as_the_parser_reads_them():
    """The fold of a family answers with `subprojects`: one part per child, keys `sections`, `items`, `status`
    (`project_fold._parse_subprojects`); the request's block carries the same name (`FOLD_BLOCK_ORDER`). The token is
    the model's only source for that key, so it names it in the answer's key list and each part's keys."""
    from src.domain.project_fold import parse_fold_output
    from src.domain.project_fold_request import FOLD_BLOCK_ORDER

    static = pr.render_static(AGENT_TYPE)
    assert "subprojects" in FOLD_BLOCK_ORDER
    assert "subprojects — present exactly when the subprojects block is, with one entry for every part it lists" in static
    assert r"""to that part's {\"sections\", \"items\", \"status\"}""" in static   # quotes as the token escapes them
    fold = parse_fold_output(json.dumps({
        "sections": {}, "items": [], "log": [], "keep": [], "off_topic": [],
        "subprojects": {"S1": {"sections": {"Next step": "Order the felt."}, "items": [], "status": "active"}}}))
    assert fold.subprojects["S1"].status == "active"


def test_the_token_names_the_subproject_line_as_codes():
    """`[subproject]` lines are code's (`CODE_ONLY_TAGS`), written from the owner's confirmed changes of the parts; the
    token says so, so a model entry never claims one."""
    from src.domain.project_template import CODE_ONLY_TAGS, SUBPROJECT_TAG

    text = pv.token_path(TOKEN_ID).read_text(encoding="utf-8")
    assert SUBPROJECT_TAG in CODE_ONLY_TAGS
    assert (f"code writes a [{SUBPROJECT_TAG}] line for every opening, closing, rename, mode change and move of a part "
            "the owner confirmed") in text


def test_the_owners_explicit_no_is_recorded_as_a_decision_and_a_not_now_is_not():
    """Owner decision (2026-12-07): the fold records his explicit no to a proposal as a decision in force, so it is
    not proposed again; a «not now» is an answer about timing."""
    static = pr.render_static(AGENT_TYPE)
    assert "The owner's explicit no, said in his own words, to a proposal the agent put to him" in static
    assert "record it as a decision item with his words as its basis" in static
    assert "A «not now» is an answer about timing, not a no" in static


def test_the_token_says_the_moves_are_made_by_code_at_the_fold_before_the_files_are_read():
    """Owner decision (2026-12-07): the press records a move, the fold makes it in code before it builds the model's
    inputs (`subproject_moves.apply_structure`); the files the model reads already show it, so the token says so and
    never that the press moved anything."""
    static = pr.render_static(AGENT_TYPE)
    assert ("code made them at this fold, before you were given the files, so the project's state and each part's file "
            "as given here already show every item in its new place") in static
    assert "done by code at the owner's press of a proposal" not in static
