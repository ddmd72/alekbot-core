"""A project type with an execution setting of its own (`ProjectPackages.default_executions`): what a new project of the
type runs on by the command and by the specialist's proposal, what a switch of its model keeps, and what is stored; the
other types are what they were. The type is a shipped one given an invented default, so no coaching is involved."""
from dataclasses import replace

import pytest

import tests.support.project_management_world as world_module
from src.composition.project_setup import type_default_source
from src.domain.exceptions import ProjectDraftRejected
from src.domain.project import ProjectExecutionSetting
from src.domain.project_command import parse_project_command
from src.domain.project_draft_receipt import render_model
from src.domain.project_template import ProjectType
from src.domain.provider_catalogue import ProviderCatalogue
from src.domain.user import PerformanceTier
from tests.support.project_management_world import (MAIN, P1, P2, PACKAGES, SLUG, U, ManagementWorld, in_project,
                                                    new_args, primary)

PINNED = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high",
                                 model="demo-large-b")
WITH_DEFAULT = replace(PACKAGES, default_executions={ProjectType.GOAL: PINNED})


@pytest.fixture
async def world(kit_db, monkeypatch):
    monkeypatch.setattr(world_module, "PACKAGES", WITH_DEFAULT)
    w = await ManagementWorld(kit_db).start()
    w.commands._type_execution = type_default_source(WITH_DEFAULT, world_module.CATALOGUE)
    return w


async def _command(world, text, channel=P1):
    await world.commands.run(U, "slack", channel, "channel", parse_project_command(text))


async def _execution(world, slug=SLUG):
    return (await world.store.get_project(U, slug)).execution


async def test_the_command_starts_a_project_of_the_type_on_the_types_own_setting(world):
    await _command(world, f"project {SLUG} goal-dispatcher")
    assert await _execution(world) == PINNED


async def test_the_command_starts_any_other_type_on_the_general_default(world):
    await _command(world, f"project {SLUG} area-standard")
    assert await _execution(world) == MAIN


def test_a_type_whose_provider_does_not_run_here_starts_on_the_general_default():
    elsewhere = ProviderCatalogue(allowed_providers={"smart": ("claude", "openai")}, models={"openai": {"eco": "m"}})
    assert type_default_source(WITH_DEFAULT, elsewhere)("goal") is None
    assert type_default_source(WITH_DEFAULT, world_module.CATALOGUE)("goal") == PINNED
    assert type_default_source(PACKAGES, world_module.CATALOGUE)("goal") is None


@pytest.mark.parametrize("chosen, model", [
    ({"provider": "claude", "tier": "performance", "thinking_effort": "high"}, "demo-large-b"),
    ({"provider": "claude", "tier": "performance", "thinking_effort": "medium"}, "demo-large-b"),   # the effort alone
    ({"provider": "claude", "tier": "balanced", "thinking_effort": "high"}, None),
    ({"provider": "openai", "tier": "performance", "thinking_effort": "high"}, None),
])
async def test_a_proposed_project_runs_the_types_model_on_the_types_provider_and_tier(world, chosen, model):
    stored, _ = await world.service.propose_new_project(U, primary(), **new_args(**chosen))
    await world.saves.save(U, stored.code)
    execution = await _execution(world)
    assert (execution.provider, execution.tier.value, execution.thinking_effort, execution.model) == (
        *chosen.values(), model)


async def test_a_switch_of_the_effort_keeps_the_types_model_and_the_same_setting_is_no_switch(world):
    await _command(world, f"project {SLUG} goal-dispatcher", channel=P2)
    here, words = in_project(channel=P2), dict(reason="Lighter work.", trade_off="Quicker.", offer_fresh_start=False)
    stored = await world.service.propose_model(U, here, provider="claude", tier="performance",
                                               thinking_effort="medium", **words)
    assert stored.draft.payload.execution == PINNED.model_copy(update={"thinking_effort": "medium"})
    with pytest.raises(ProjectDraftRejected, match="already runs on this model"):
        await world.service.propose_model(U, here, provider="claude", tier="performance", thinking_effort="high",
                                          **words)


def test_the_specialist_reads_the_types_own_starting_point_and_only_that_types(world):
    lines = world.service.catalogue_text().splitlines()
    named = [i for i, line in enumerate(lines) if "The owner chose a model for this type" in line]
    assert len(named) == 1 and lines[named[0]].endswith(
        "a new project of it starts from provider claude, tier performance, thinking effort high.")
    owner = next(line for line in reversed(lines[:named[0]]) if line.startswith("- type "))
    assert owner.startswith("- type goal:") and "demo-large-b" not in "\n".join(lines)


def test_a_setting_without_a_pin_is_written_as_it_always_was_and_a_pin_reads_back():
    assert MAIN.model_dump(mode="json") == {"provider": "claude", "tier": "balanced", "thinking_effort": "medium"}
    assert ProjectExecutionSetting(provider="grok", tier=PerformanceTier.ECO).model_dump(mode="json") == {
        "provider": "grok", "tier": "eco", "thinking_effort": None}
    assert ProjectExecutionSetting(**PINNED.model_dump()) == PINNED


async def test_the_pin_is_stored_with_the_project_and_with_a_switch_that_waits(world):
    await world.sessions.create_project(U, SLUG, "goal", MAIN)
    assert await world.store.set_pending_execution(U, SLUG, PINNED)
    assert (await world.store.get_project(U, SLUG)).pending_execution == PINNED
    await world.store.set_execution(U, SLUG, PINNED)
    assert await _execution(world) == PINNED


def test_the_owner_is_shown_the_pinned_model():
    assert render_model(PINNED) == "claude · performance · demo-large-b · high"
    assert render_model(MAIN) == "claude · balanced · medium"
