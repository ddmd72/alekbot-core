"""A message without the marks of italics, bold, a strike and code (`domain/emphasis.py`): the marks go, the words, the gaps and
the signs stay. The words are markers."""
import pytest

from src.domain.emphasis import as_read


@pytest.mark.parametrize("written, read", [
    ("_¿Toy uno, por favor?_", "¿Toy uno, por favor?"), ("*Toy uno.*", "Toy uno."), ("**Toy uno**, dos", "Toy uno, dos"),
    ("~toy~ `uno`", "toy uno"), ("**_Toy uno_**", "Toy uno"), ("«_Toy_»", "«Toy»"), ("__toy__ uno", "toy uno"),
    ("com**o** toy", "como toy"), ("**c**omo", "como"),
    ("por favor?_", "por favor?"), ("_¿Toy", "¿Toy")])                       # half of a pair: a quote cut between them
def test_the_marks_go(written, read):
    assert as_read(written) == read


@pytest.mark.parametrize("text", ["uno_dos", "2*3*4", "5 * 3", "Toy ___ uno", "Toy ___, uno", "- toy uno", "toy\n* uno"])
def test_a_name_a_gap_and_a_sign_stay(text):
    assert as_read(text) == text
