"""`$project` status names what the reading of a project's sittings cost, beside its plan checks, in every language,
and only when something was paid for it."""
import pytest

from src.domain.project_spend import ProjectSpendKind
from src.domain.ui_messages import UIMessage as M
from tests.unit.services.test_project_command_service import (SPEND_TODAY, _created, _render, _spend, date,
                                                              world)  # noqa: F401

LABELS = {"en": ("reading of sittings", "plan checks"), "uk": ("читання занять", "перевірки плану"),
          "fr": ("lecture des séances", "vérifications de plan"),
          "es": ("lectura de las sesiones", "revisiones del plan")}


@pytest.mark.parametrize("checked", [False, True])
@pytest.mark.parametrize("lang", sorted(LABELS))
async def test_the_status_line_names_the_readings_and_the_checks_that_were_paid_for(world, lang, checked):  # noqa: F811
    await _created(world)
    world.service._clock = lambda: SPEND_TODAY
    await _spend(world, ProjectSpendKind.TURN, 2.0, date(2026, 12, 9))
    await _spend(world, ProjectSpendKind.TALK_READ, 0.75, date(2026, 12, 9))
    if checked:
        await _spend(world, ProjectSpendKind.PLAN_CHECK, 0.25, date(2026, 12, 9))
    reply = await world.run("project")
    assert reply.messages() == (M.PROJECT_STATUS, M.PROJECT_SPEND_CHECKS_READS if checked else M.PROJECT_SPEND_READS)
    line = _render(reply, lang).split("\n\n")[1]
    reads, checks = LABELS[lang]
    assert f"{reads} $0.75)" in line and "{" not in line
    assert (f"{checks} $0.25" in line) is checked and (checks in line) is checked
