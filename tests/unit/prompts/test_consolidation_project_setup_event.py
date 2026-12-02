"""The consolidator's rule for the pair the turn after a project draft's save leaves in a conversation
(`Domain_Scope.project_setup_event` in `CONSOLIDATION_POLICIES`, on the rendered `consolidation` profile): it quotes the
frame exactly as the domain renders it (`draft_event_frame`, placeholders in the values' place), says neither part is
the owner's words, discards both, and leaves the owner's own reply to the ordinary rules."""
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult, draft_event_frame
from tests.support import prompt_vocabulary as pv
from tests.support.prompt_render import render_static

RENDERED = render_static("consolidation")
POLICIES = pv.ser.token_from_file(pv.token_path("CONSOLIDATION_POLICIES").read_text(encoding="utf-8"))["content"]
KEY = "project_setup_event"


def _rule() -> str:
    line = next(line for line in POLICIES.split("\n") if line.strip().startswith(f"{KEY}:"))
    return line.split(":", 1)[1].strip().strip('"')


def _domain_scope() -> str:
    start = POLICIES.index("rule Domain_Scope()")
    return POLICIES[start:POLICIES.index("\n}", start)]


def test_the_rule_sits_in_domain_scope_once_and_reaches_the_rendered_prompt():
    assert f"\n    {KEY}: " in _domain_scope()
    assert sum(line.strip().startswith(f"{KEY}:") for line in RENDERED.split("\n")) == 1


def test_the_rule_quotes_the_frame_the_code_writes():
    frame = draft_event_frame("slug0", "code0", ProjectDraftKind.ATTACH, DraftEventResult.DONE)
    shape = frame.replace("slug0", "<slug>").replace("code0", "<code>").replace("(attach)", "(<kind>)").replace(
        ": done]", ": <result>]")
    assert f"the USER part {shape}, which the system wrote and the owner never typed" in _rule()


def test_neither_part_is_a_fact_and_the_owners_reply_follows_the_ordinary_rules():
    rule = _rule()
    assert "neither part yields a fact or a directive: DISCARD both." in rule
    assert "The owner's own reply that follows is his words and goes through the ordinary rules." in rule
