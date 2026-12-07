from src.domain.moment_vocabulary import INPUTS
from src.domain.ranking_result_inputs import RESULT_INPUT_VALUES, input_value_of
from src.domain.result_nature import ResultNature


def test_every_nature_is_mapped():
    assert set(RESULT_INPUT_VALUES) == set(ResultNature)


def test_mapped_values_are_input_words_or_none():
    for value in RESULT_INPUT_VALUES.values():
        assert value is None or value in INPUTS


def test_map():
    assert input_value_of(ResultNature.WEB_CONTENT) == "web-search"
    assert input_value_of(ResultNature.FILE_CONTENT) == "file-read"
    assert input_value_of(ResultNature.FINDINGS) == "specialist-answer"
    assert input_value_of(ResultNature.ACTION_DONE) is None
