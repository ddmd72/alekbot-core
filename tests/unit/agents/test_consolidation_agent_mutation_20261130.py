"""The inbox triage and inbox final-pass calls forward the owner's identity to the prompt builder. Kills the
`consolidation_agent` kwarg-drop mutants d3d32135 / 7a259e99 (triage: user_id / account_id) and 52d7cf05 / 68054710
(final pass: user_id / account_id)."""
from tests.support.fact_kit import ACC, USER
from tests.support.tool_e2e import StubPromptBuilder
from tests.support.scripted_llm import text
from tests.unit.agents import test_consolidation_inbox_final as final_kit
from tests.unit.agents import test_consolidation_inbox_triage as triage_kit


async def test_triage_prompt_is_built_for_the_owner_and_account():
    prompts = StubPromptBuilder()
    await triage_kit.run(text("Triage done."), prompts=prompts)
    (call,) = prompts.calls
    assert (call["user_id"], call["account_id"]) == (USER, ACC)


async def test_final_prompt_is_built_for_the_owner_and_account():
    prompts = StubPromptBuilder()
    await final_kit.run(text("Done."), prompts=prompts)
    (call,) = prompts.calls
    assert (call["user_id"], call["account_id"]) == (USER, ACC)
