"""`extract_structured_response`: text beside an empty terminal answer becomes the reply, unless silence is allowed."""
from src.utils.llm_response_parser import extract_structured_response

NARRATION = '{"full_response": "condition not met", "response_summary": "s", "rich_content": null, "link_list": []}'


def test_beside_text_is_promoted_by_default():
    assert extract_structured_response({"response": ""}, NARRATION)[0] == "condition not met"


def test_beside_text_is_not_promoted_when_silence_is_allowed():
    user_text, summary, rich, links = extract_structured_response({"response": ""}, NARRATION, silence_allowed=True)

    assert (user_text, rich, links) == ("", None, [])


def test_a_non_empty_answer_is_untouched_by_the_flag():
    args = {"response": '{"full_response": "Hi", "response_summary": "s", "rich_content": null, "link_list": []}'}

    assert extract_structured_response(args, "", silence_allowed=True)[0] == "Hi"
