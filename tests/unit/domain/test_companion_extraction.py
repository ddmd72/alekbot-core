from src.domain.companion_extraction import EXTRACTION_TASK


def test_extraction_task_constant_is_stable_string():
    assert EXTRACTION_TASK == "extract_companion_batch"
