from src.domain.bound_channel_history_turn import foreign_bot_text, other_member_text, plain_label
from src.domain.project_member_turn import member_prompt_text


def test_another_member_reads_exactly_as_a_project_member_does():
    assert other_member_text("Robin", "hello", "abcd1234") == member_prompt_text("Robin", "hello", "abcd1234")


def test_a_label_is_one_plain_line_and_never_empty():
    assert plain_label("Kim`<b>\n x", "Member") == "Kim b x"
    assert plain_label("  ", "Member") == "Member"
    assert len(plain_label("k" * 500, "Member")) == 80


def test_a_foreign_bot_keeps_the_wrapper_under_its_own_ref():
    text = foreign_bot_text("Promo", "buy", "abcd1234")
    assert text == ('Promo: <external_content nonce="abcd1234" ref="channel:bot" name="Promo">\nbuy\n'
                    '</external_content nonce="abcd1234">')
