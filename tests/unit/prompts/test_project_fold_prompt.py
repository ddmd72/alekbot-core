"""The fold's prompt as shipped: profile `project_fold` and blueprint `project_fold_v1` render the token
`OUTPUT_FORMAT_PROJECT_FOLD` as the `output_format` section, and the fold agent, over the real prompt builder and the
snapshot files, gets its instruction from it (PROJECT_CHANNELS_RFC §5.5, §5.7)."""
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
