"""The consolidator's rule for the pair a project's close leaves in the primary session
(`Domain_Scope.closed_project_reminders` in `CONSOLIDATION_POLICIES`, on the rendered `consolidation` profile): it
quotes the frame exactly as the domain builder renders it (`close_reminders_frame`, `<slug>` in the name's place), says
neither part is the owner's words, discards both, and leaves the owner's own reply to the ordinary rules."""
from src.domain.project_close_reminders import close_reminders_frame
from tests.support import prompt_vocabulary as pv
from tests.support.prompt_render import render_static

RENDERED = render_static("consolidation")
POLICIES = pv.ser.token_from_file(pv.token_path("CONSOLIDATION_POLICIES").read_text(encoding="utf-8"))["content"]
KEY = "closed_project_reminders"
PLACEHOLDER = "slug0"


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
    frame = close_reminders_frame(PLACEHOLDER).replace(PLACEHOLDER, "<slug>")
    assert f"the USER part {frame}, which the system wrote and the owner never typed" in _rule()


def test_neither_part_is_a_fact_and_the_owners_reply_follows_the_ordinary_rules():
    rule = _rule()
    assert "neither part yields a fact or a directive: DISCARD both." in rule
    assert "The owner's own reply that follows is his words and goes through the ordinary rules." in rule
