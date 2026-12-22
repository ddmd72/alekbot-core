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
surface; P9b: the descriptor, the registry and the engine's rules); the store (P10), the write tool and sittings (P11),
the pages and summary (P12) and the engine (P13) follow.

## What lives where: `src/domain/coaching/` (P9a, the stored surface)

| Module | Holds |
|---|---|
| `names.py` | every stored name of the kernel, by namespace; the closed enumerations; the kernel milestones; each kernel step's exit write (`EXIT_WRITES`: an attribute or a record kind, or none) |
| `ids.py` | the id maker: `val-231`, `goal-3`, `<day>:<box>:<seq>`; every id starts with a small letter or a digit |
| `envelope.py`, `records.py` | the envelope and the record shapes of §5.2.3 (frozen dataclasses); `envelope_problem`; a sitting's `Amendment` |
| `extension/vocabulary.py` | extension point 1's shapes: attributes (with part fields), typed fields (a value set by `values_from` where the registry holds it) and `field_problems`, merge rules, standing schemes, evidence kinds, origins, break kinds, type facts |
| `kernel_vocabulary.py` | the kernel's attributes with their typed fields, sources, origins and its two break kinds, declared with the types' shapes |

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
