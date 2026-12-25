"""Which version of a stored pack is in force for which code (`src/domain/coaching/stored_pack.py`): the pointer is kept per
layout, so a version of a newer shape never reaches code that cannot read it."""
import pytest

from src.domain.coaching.stored_pack import PackPassport, moved


@pytest.mark.parametrize("in_force, layout, version", [
    ({1: 6}, 1, 6),
    ({1: 6}, 3, 6),                 # newer code goes on with an older layout
    ({1: 6, 3: 8}, 2, 6),           # the newer version is not seen
    ({1: 6, 3: 8}, 3, 8),
    ({2: 1}, 1, None),              # a pack only newer code reads
    ({}, 1, None),
])
def test_code_reads_the_pointer_of_the_highest_layout_it_knows(in_force, layout, version):
    assert PackPassport("tt", ("testish",), 8, in_force).version_for(layout) == version


@pytest.mark.parametrize("in_force, layout, version, after", [
    ({}, 1, 6, {1: 6}),
    ({1: 6}, 2, 8, {1: 6, 2: 8}),               # the lower pointer stays: older code cannot read version 8
    ({1: 6, 2: 8}, 1, 9, {1: 9, 2: 9}),         # newer code reads the older layout too
    ({1: 6, 2: 8}, 2, 7, {1: 6, 2: 7}),
    ({2: 1}, 1, 2, {1: 2, 2: 2}),
])
def test_a_version_in_force_moves_the_pointer_of_its_layout_and_of_the_higher_ones(in_force, layout, version, after):
    assert moved(in_force, layout, version) == after
