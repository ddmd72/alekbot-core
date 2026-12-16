"""The money box's texts a model or a sender reads (decisions/inbox_secretary.md): the seeded `money-inbox` skill names
the box's folder, its keep time from the policy and no mechanism; the box's recommended formats say how text is read
and that a long text is cut."""
from src.domain.inbox_secretary import ATTACHMENT_TEXT_MAX
from src.domain.money_inbox_skill_texts import default_money_inbox_skill
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_POLICY


def test_the_skill_names_the_folder_the_keep_time_and_the_secretary_and_no_mechanism():
    body = default_money_inbox_skill().body
    days = MONEY_TRANSACTION_POLICY.invariants.purge_after_final.days
    assert "references/inbox/money_transaction/" in body and f"more than {days} days after" in body
    assert f"received in the last {days} days" in body and "the inbox secretary" in body
    assert "recording assistant" not in body and "$memory" not in body and "simple_analytics" not in body


def test_the_recommended_formats_say_text_is_read_as_written_and_a_long_text_is_cut():
    whys = [r.why for r in MONEY_TRANSACTION_INTAKE.recommended]
    assert "the assistant reads" not in " ".join(whys)
    assert whys[0] == "it is read exactly as your source wrote it, with no recognition step"
    assert f"a text over {ATTACHMENT_TEXT_MAX:,} characters is cut" in whys[1]
