"""A card names a part by its plain title: no type or mode in the heading (the ranker keeps the kind elsewhere)."""
from src.domain.moment_pointer import part_name
from tests.unit.domain.test_moment_pointer import GARDEN_SHED, OAK


def test_a_part_name_is_the_plain_title_with_no_kind():
    assert part_name(OAK, None) == "the project Home at 12 Oak Street"
    assert part_name(GARDEN_SHED, "S1") == "the subproject Garden shed [S1]"
    assert part_name(GARDEN_SHED, None) == "the project Garden shed"
