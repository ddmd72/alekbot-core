<!-- living-doc
covers:
  src/domain/coaching/
-->
# Coaching kernel (engineering map)

The human page is [README.md](README.md); the design is
[`COACHING_PLATFORM_RFC.md`](../../10_rfcs/COACHING_PLATFORM_RFC.md) (§4.1 where every piece lives, §5 the design,
§7 the enforcement tests, §13 the build plan). Learning's own map is
[`coaching_learning/ENGINEERING.md`](../coaching_learning/ENGINEERING.md). This page maps the kernel's code as built.

## Purpose

The kernel is what every coaching programme does, whatever it teaches. A type plugs in only through one descriptor of
eight extension points, and the kernel never names a type. The kernel is built dark (P9–P17): nothing in production
calls it until the switch (P18) registers Learning. Its pure part is in `src/domain/coaching/` (P9a: the stored
surface; P9b: the descriptor, the registry and the engine's rules); composition builds the registry at startup and
refuses to start on any problem; the store (P10), the write tool and sittings (P11), the pages and summary (P12) and
the engine (P13) follow.

## What lives where: `src/domain/coaching/` (P9a, the stored surface)

| Module | Holds |
|---|---|
| `names.py` | every stored name of the kernel, by namespace; the closed enumerations; the kernel milestones; each kernel step's exit write (`EXIT_WRITES`: an attribute or a record kind, or none) |
| `ids.py` | the id maker: `val-231`, `goal-3`, `<day>:<box>:<seq>`; every id starts with a small letter or a digit |
| `envelope.py`, `records.py` | the envelope and the record shapes of §5.2.3 (frozen dataclasses); `envelope_problem`; a sitting's `Amendment` |
| `extension/vocabulary.py` | extension point 1's shapes: attributes (with part fields), typed fields (a value set by `values_from` where the registry holds it) and `field_problems`, merge rules, standing schemes, evidence kinds, origins, break kinds, type facts |
| `kernel_vocabulary.py` | the kernel's attributes with their typed fields, sources, origins and its two break kinds, declared with the types' shapes |

## What lives where: `src/domain/coaching/` (P9b, the rules)

| Module | Holds |
|---|---|
| `api.py` | the types' one door (wall rules 2 and 5): a literal `__all__` of the shapes a type builds its descriptor from, and `parse_vocabulary` |
| `extension/` | the other seven points' shapes: `steps` (per-step skill, exit write, checklist), `dues`, `boxes` (`held`, record fields), `views`, `pack`, `services` (the fact provider and `after_write` protocol); `policies` is a mapping on the descriptor |
| `vocabulary_parse.py` | `parse_vocabulary`: a type's `coaching/vocabulary.yaml`, read by the caller, into its `Vocabulary` |
| `descriptor.py` | `TypeDescriptor`, with `predicates`: the functions data names (a milestone's `when`) |
| `registry.py`, `validation.py` | `CoachingRegistry.build`: descriptor, data and resolved switches per package id, and every problem of §5.5.10 |
| `switches.py` | the frozen `Switches` (id and reader per field); a type's overrides by `dataclasses.replace` |
| `merge.py`, `anchors.py` | field merge and M3; the anchors projection updated per write; `exit_anchor`, the one anchor that ends a step's due |
| `breaks.py`, `status.py` | pause spans parsed and refused; the computed status |
| `ladder.py`, `day_plan.py` | the silence ladder (Learning's PoC ladder moved here); the day plan's one row |
| `sittings.py` | the sitting rule applied: sequence numbers, feed, close, settle, a pause's close, a late report, an amendment, the pointer |
| `client_day.py` | the one function every `on` comes from |
| `facts.py` | the frozen `Facts` a run reads, `TypeFacts`, and the provider's runtime check |

Composition (`src/composition/coaching_setup.py`): `COACHING_TYPES` (empty until the switch, P18) and
`build_coaching_kernel`, which joins each descriptor with its package's `coaching/` data, validates it and refuses
startup on any problem. `project_setup.build_project_basis` calls it at startup, beside Learning's pack parse;
`tests/unit/composition/test_coaching_setup_refuses.py` runs the toy and every negative fixture through it.

Not built in P9, by the RFC's plan: the store and its port (P10); the write tool, the sitting interface and `settle`'s
service (P11); pages, the summary, the step at work and the anchor lines (P12); the fixed reader, the day tick and
task, the inbound contact, `sitting_day` and the gate (P13); the agenda and the kernel's due-kind evaluators (P19, the
return's P21, the review cadence's P22): P9 builds the due-kind protocol, which the toy's due kind exercises.

## The toy type and the kernel suite

`tests/fixtures/coaching_types/toy/` is a type registered only in tests (§7.4); its vocabulary is data
(`coaching/vocabulary.yaml`), parsed as a shipped type's will be. The kernel suite `tests/unit/coaching/` runs on it
alone and reaches it only through its descriptor, so a Learning change never fails a kernel test.
`test_coaching_descriptors_validate.py` holds the toy clean and one negative fixture per refusal;
`test_coaching_toy_type.py` runs a toy day through the kernel's rules.

## Open questions

- **The ladder's timing.** The RFC reads both "smaller after two silent days" and, from the welcome, "smaller on day
  2" (§5.4.5). Until the owner rules, the PoC's timing holds: smaller after two full silent days, the welcome day
  itself silent (`ladder_step`).

## Names

A stored field has the type the code reading it needs, since no code reads `text` (§5.2.1): where the RFC names a
reader, the type follows from it (a step id, a vocabulary value, a plan's id and version, weekdays, a time, a count).
Where the RFC is silent, the names follow the kernel concept the RFC follows (its step contracts and state model): the
milestones, the other typed fields, the exit writes. A reason is never a field: every coach write carries `why` in its
envelope. A value set the registry holds (`values_from`: steps, frame and setting values, unit and break kinds) is
checked by the write tool (P11), not by `field_problems`.

## Stored names

`tests/unit/coaching/stored_names.golden` lists every stored name by namespace, generated from `names.py`, the records
and the shipped vocabularies (the kernel's until Learning's lands in P16). Its test fails on a removed or changed line
and on a name without its line (`UPDATE_PINS=1` adds lines, never removes). It is frozen at the switch (P18); before
it a change is a design correction.
