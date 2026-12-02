import dataclasses

import pytest

from src.domain.channel_binding import ChannelBinding


def test_frozen():
    binding = ChannelBinding(
        channel_id="C123", agent_type="doc_generator", intent="create_document", created_by="user1",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        binding.channel_id = "C456"


def test_a_project_binding_is_a_project_only_with_its_kind_and_a_slug():
    from src.domain.channel_binding import BINDING_KIND_PROJECT

    base = dict(channel_id="C1", agent_type="project", intent="project", created_by="u1")
    assert ChannelBinding(**base).is_project is False
    assert ChannelBinding(**base, kind=BINDING_KIND_PROJECT).is_project is False
    assert ChannelBinding(**base, kind=BINDING_KIND_PROJECT, project_slug="demo-project").is_project is True
    assert ChannelBinding(**base, project_slug="demo-project").is_project is False
