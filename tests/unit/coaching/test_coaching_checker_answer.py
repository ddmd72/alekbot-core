"""The plan checker's answer, read strictly (COACHING_PLATFORM_RFC §5.3.6 item 3; `checker_answer.py`)."""
import pytest

from src.domain.coaching.check_run import CheckFinding
from src.domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer

ONE = {"part": " unit 2 ", "criterion": "open breaks", "text": "Toy unit two falls into the toy break."}


def test_the_findings_are_read_in_order_with_their_edges_trimmed_and_none_is_an_answer():
    two = {**ONE, "part": "unit 3"}
    assert read_checker_answer({"findings": [ONE, two]}) == (
        CheckFinding("unit 2", "open breaks", ONE["text"]), CheckFinding("unit 3", "open breaks", ONE["text"]))
    assert read_checker_answer({"findings": []}) == ()


@pytest.mark.parametrize("data, named", [
    ([], "one JSON object"), ({}, "one JSON object"), ({"findings": {}}, "one JSON object"),
    ({"findings": [], "note": "x"}, "one JSON object"), ({"findings": ["toy"]}, "finding 1"),
    ({"findings": [ONE, {"part": "unit 3", "text": "toy"}]}, "finding 2"),
    ({"findings": [{**ONE, "weight": 1}]}, "finding 1"), ({"findings": [{**ONE, "text": "  "}]}, "text"),
    ({"findings": [{**ONE, "part": 2, "criterion": None}]}, "part, criterion")])
def test_any_other_shape_is_refused_whole_and_the_error_names_where(data, named):
    with pytest.raises(ValueError, match=named):
        read_checker_answer(data)


def test_the_schema_asks_for_what_the_reader_takes():
    item = RESPONSE_SCHEMA["properties"]["findings"]["items"]
    assert RESPONSE_SCHEMA["required"] == ["findings"] and item["required"] == list(item["properties"])
