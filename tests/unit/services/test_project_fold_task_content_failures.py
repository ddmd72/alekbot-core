"""`ProjectFoldTask`: a fold answer refused for its content never asks Cloud Tasks for another delivery (a redelivery
pays the whole fold again, blind to what was wrong); only a provider error or a timeout does. Each delivery is one
`project_fold.delivery` span, ERROR when it ends `failed`; the log names the failed checks, never their text.

The world is `test_project_fold_task.World`: the real `FirestoreProjectStore` on `kit_db`, the in-memory workspace
under the real `WorkspaceService`, the shipped packages and a scripted fold call."""
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

import src.utils.telemetry as telem
from tests.unit.services.test_project_fold_task import LOG, REVIEW, STATE, U, SLUG, _failure, _fold, _world


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telem, "_tracer", provider.get_tracer("test"))
    return exporter


def _deliveries(exporter):
    return [s for s in exporter.get_finished_spans() if s.name == "project_fold.delivery"]


async def test_an_answer_refused_twice_by_its_checks_fails_with_200_on_the_first_delivery(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(status="won"), _fold(status="won")]
    assert await world.deliver(retry=0) == ({"status": "failed"}, 200)
    assert len(world.calls) == 2 and await world.store.get_pending_fold(U, SLUG) is None
    assert all(world.fold_versions(p) == [] for p in (STATE, LOG, REVIEW))


async def test_an_answer_that_is_no_fold_object_fails_with_200_on_the_first_delivery(kit_db):
    world = await _world(kit_db)
    world.answers = [_failure("fold_invalid_output")]
    assert await world.deliver(retry=0) == ({"status": "failed"}, 200)
    assert len(world.calls) == 1 and await world.store.get_pending_fold(U, SLUG) is None


async def test_a_check_retry_with_no_budget_left_fails_with_200(kit_db):
    world = await _world(kit_db)
    world.call_seconds = 500       # 1800 - 500 - 120 leaves less than one call's 1320 s for the retry
    world.answers = [_fold(sections={})]
    assert await world.deliver(retry=0) == ({"status": "failed"}, 200)
    assert len(world.calls) == 1


async def test_no_budget_before_the_first_call_still_asks_for_another_delivery(kit_db):
    world = await _world(kit_db)
    reads = iter([0.0] + [500.0] * 20)     # the delivery starts at 0 and spent 500 s before its call: nothing paid
    world.task._monotonic = lambda: next(reads)
    assert await world.deliver(retry=0) == ({"status": "retry"}, 503)
    assert world.calls == []


@pytest.mark.parametrize("retry, expected", [(0, ({"status": "retry"}, 503)), (2, ({"status": "failed"}, 200))])
async def test_a_provider_error_still_asks_for_another_delivery_within_the_cap(kit_db, retry, expected):
    world = await _world(kit_db)
    world.answers = [RuntimeError("provider down")]
    assert await world.deliver(retry=retry) == expected


async def test_a_provider_error_on_the_check_retry_asks_for_another_delivery(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(status="won"), RuntimeError("provider down")]
    assert await world.deliver(retry=0) == ({"status": "retry"}, 503)


async def test_the_failed_checks_are_logged_by_code_without_their_text(kit_db, caplog):
    world = await _world(kit_db)
    quote = 'the shed roof · 2026-11-02 · "words nobody wrote in any turn"'
    world.answers = [_fold(items=[{"op": "add", "id": "D1", "text": quote}]),
                     _fold(items=[{"op": "add", "id": "D1", "text": quote}])]
    assert (await world.deliver())[0]["status"] == "failed"
    lines = [r.getMessage() for r in caplog.records if "[ProjectFold]" in r.getMessage() and "checks" in r.getMessage()]
    assert len(lines) == 2 and all("decision_quote_not_owners" in line for line in lines)
    assert not any("words nobody wrote" in line for line in lines)
    assert {r.levelname for r in caplog.records if "second answer failed" in r.getMessage()} == {"ERROR"}


async def test_a_failed_delivery_is_an_error_span_and_a_folded_one_is_not(kit_db, spans):
    world = await _world(kit_db)
    world.answers = [_fold(status="won"), _fold(status="won")]
    await world.deliver()
    [failed] = _deliveries(spans)
    assert failed.status.status_code is StatusCode.ERROR
    assert dict(failed.attributes) == {"project.slug": SLUG, "fold.trigger": "idle", "fold.generation": 0,
                                       "fold.retry_count": 0, "fold.status": "failed", "fold.calls": 2}

    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    folded = _deliveries(spans)[-1]
    assert folded.status.status_code is not StatusCode.ERROR and folded.attributes["fold.status"] == "folded"


async def test_the_fold_call_runs_inside_the_delivery_span(kit_db, spans):
    world = await _world(kit_db)

    async def run_fold(*args, **kwargs):
        with telem.start_span("llm.call"):     # as BaseAgent opens one around the model call
            pass
        return await scripted(*args, **kwargs)

    scripted = world._run_fold
    world.task._run_fold = run_fold
    world.answers = [_fold()]
    await world.deliver()
    [delivery] = _deliveries(spans)
    [call] = [s for s in spans.get_finished_spans() if s.name == "llm.call"]
    assert call.parent is not None and call.parent.span_id == delivery.context.span_id
