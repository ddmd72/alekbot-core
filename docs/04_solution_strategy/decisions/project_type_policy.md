# Decision: a project type declares what runs how in its own file

**Date:** 2026-12-29
**Status:** Built
Human docs: none — which model a background work runs on changes nothing in what the pages tell
User guide: none — the guide does not say which model does a project's background work
**Scope:** `src/domain/project_policy.py`, `src/domain/project_composition.py` (`TypePack.policy`),
`src/domain/project_packages.py` (`ProjectPackages.policy`), `src/skills/projects/types/learning/template.yaml`; asked by
`src/services/coaching_types/learning/tutor_call_review_task.py`, `src/composition/coaching_checker_setup.py`,
`src/services/coaching/plan_check_task.py`, `src/composition/project_fold_setup.py`, `src/services/project_fold_passes.py`,
`src/composition/coaching_setup.py` (`_registration`)
Engineering map: `docs/05_building_blocks/project_channels/ENGINEERING.md` § 6 ("A type's policy")

## Context

A project runs on one execution setting: provider, tier, thinking effort. Some background work of a type is better tried
on another one first. Each such choice was an `if` and a constant beside the task it was for, so nobody could read in one
place what a type runs on what, and every next choice would have added an exception.

## Decision

- **The type's `template.yaml` has an optional `policy:`**, a pure domain object once parsed. Code that needs a rule asks
  the policy of the project's type and holds no setting of its own. A type that writes none has the default.
- **The first rule is what a background work runs on.** The works are an enum: the review of a sent call, the reading
  before it, the plan check. Each caller names its work and says whether this is the first try.
- **The default is the project's own setting.** A type may name another for a work's first try only. Every later try runs
  on the project's own: that is the way back when a provider fails, so it is code and cannot be configured away.
- **Learning names the review and the reading of a call** (`course_call_review_on_openai.md` says why). The plan check
  is not named: it stays on the project's model (owner's decision).
- **Chat turns and the fold are no works of the policy.** They read the project's one cached prefix, which another model
  cannot read.
- **The second rule is what the fold does beside its files** (`gardener`; owner's decision, `project_fold_passes.md`): `passes`, the ordered
  names of what else the session is read for, and `writes_records`, whether the fold writes to the type's records. It took over
  the descriptor's flag `writes_at_fold`. Which values a fold may set stays in the descriptor (`fold_sets`): that is the type's vocabulary.
  Never policy: the files are saved before the cut, a failed pass never holds the cut, all of it runs on the project's own model.
- **A policy that does not parse stops the start**, as any other error of a template: an unknown work, key, tier or
  effort, a provider that is no name. So does a pass the program does not have.

## Why in the type's file

The policy names things of the code: works, tiers, the shape of a setting. In the file it ships and rolls back with the
code that reads it, tests check the shipped one, and a change is reviewed like code.

## Alternatives

- **Firestore.** A change without a deploy, but a rollback of the code would leave a policy naming works it does not
  know, no test would see the live one, and nobody needs to change it between deploys.
- **A constant per task.** What there was: the rules of one type spread over its tasks.
- **The coaching switches** (`Switches`). They exist for coaching types alone, and the kernel would learn of providers;
  what runs on what is a question of any project type.

## Consequences

- A new background work with a rule of its own is a member of the enum and a call that asks; a new kind of rule is a new
  key of `policy:` with its own reader.
- A type's own model (`type_model`) stands only for the provider and tier the type starts on, so it never replaces the
  model of a setting the policy names elsewhere.
