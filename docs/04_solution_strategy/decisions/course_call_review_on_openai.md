# The first try of a course's call review, and of the reading before it, runs on OpenAI

**Date:** 2026-12-25
**Status:** Built. **2026-12-29:** the reading of the call too, and the setting now stands in the type's policy
(`project_type_policy.md`)
Human docs: none — which model reads a call changes nothing in what the pages tell
User guide: none — the guide does not say which model reviews a call
**Scope:** `src/skills/projects/types/learning/template.yaml` (`policy:`), `src/composition/coaching_checker_setup.py`,
`src/services/coaching_types/learning/tutor_call_review_task.py`, `src/services/user_notification_service.py`
(`notify(run_execution=)`), `src/infrastructure/task_execution_resolver.py` (`run_execution_override`),
`src/agents/core/smart_response_agent.py`, `src/domain/turn_event.py` (`TurnEvent.outside`)

## Context

A sent call of a Learning course is reviewed by one Smart run in the project's workroom. The call comes whenever the
learner holds it, unrelated to the chat, so the run is designed as one that starts cold: it cannot count on the project's
cached prefix, and a cold start is priced by the model. OpenAI's list price for this tier is the lower one. The requests
that read the whole call before the review (for its marks, and for the bricks of a call of the intake) carry no history,
so they always start cold.

## Decision

- The first run of the first try of a course's review goes on OpenAI, tier `PERFORMANCE`, thinking effort `high`. A
  redelivery, every later try, a call sent again, a review of a project that is no course, and every other run of the
  project stay on the project's own setting.
- The first try of the reading goes on the same setting, every later try on the project's own. A failed first reading
  costs the review its marks alone: the review is queued without them, and the reading tries again by itself.
- The setting is the first try of `call_review` and `call_reading` in Learning's policy. The review's travels as one
  run's own setting (`notify(run_execution=)`, `RUN_EXECUTION_KEY`). A project already on that setting is not pinned: its run is the
  project's.
- **No other provider.** The pinned run has no cross-provider fallback and no rotation. It returns the failure, and the
  task's next try runs on the project's setting and is told what the first one recorded.
- **The project's cache is left alone.** The run claims no generation prefix and leaves no request frame: the store
  keeps one prefix per project, and a claim with another model would replace it, so the next turn would write it all
  again. The review's turn is stored in the project's history as before.
- **The call's text stays outside text.** On GPT-6.2+ a turn-local part travels as `instructions`; the course's review
  marks its event `outside`, so it stays a user item and never gets the developer's role.

## Alternatives

- **Move the whole project to that model.** Its turns read a warm cache, where the saving is not the same, and the
  owner's choice of the project's model would no longer hold.
- **Every try there.** A provider that fails would fail all of them; the later tries are the way back.
- **Fall back to another provider inside the run.** The retry already exists, on the project's setting, and knows what
  was recorded.

## Consequences

- A failed first try waits for the second (minutes) where another run would have rotated at once.
- A pinned run whose account facts or skills could not be read sends what it could assemble: it has no stored prefix to
  fall back on.
