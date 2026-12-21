# Decision: a coaching platform with Learning as its first type, and no dual mode

**Status:** Accepted (owner)
**Date:** 2026-12-21
Human docs: docs/05_building_blocks/coaching/README.md, docs/05_building_blocks/README.md
User guide: none — nothing a person can use changes; the platform is not built yet and Learning stays as it is until the gap starts

## Context

The Learning type (a language tutor) was built as a proof of concept on project channels. It defined what a tutor
needs, but its code is woven into general files: 30 files outside composition and outside Learning's own 39 modules
import Learning code, the general project record and project store carry Learning fields and methods, and the
workspace service sits at the constructor cap because of Learning parameters. The design that followed would have built
a second generation of the same machinery under Learning names, and kept the old project running beside the new one.

## Decision

The owner's decisions, binding on the design (`docs/10_rfcs/COACHING_PLATFORM_RFC.md` §2):

- **D1. Build the coaching platform now, Learning first.** A kernel does what every coaching programme does, whatever
  it teaches; a type is one kind of coaching. A fitness coach should not need a redesign.
- **D2. The old Learning code in general files is cleaned.** The kernel is general, clean and hexagonal; everything
  language-specific is added on top through declared extension points, never pulled into the kernel.
- **D3. No dual mode.** The Learning proof of concept is not kept running. The store mark, the proof of concept's
  notes file, the old lesson-session code and the two copies of each box text are not built; the old code is deleted.
  Its learnings (moment cards, texts, approaches) are inputs to the new type.
- **D4. One public RFC**, `COACHING_PLATFORM_RFC.md`, replaces the four technical designs written before the platform
  decision.
- **D5. The safety hold (the restriction) stays deferred** until a fitness project starts. Its slots are kept, so
  adding it later changes nothing already stored.
- **D6. A new Learning project starts clean; nothing is imported from the proof of concept.** No data is migrated
  from proof-of-concept Learning projects; a new project starts empty; an import script is out of scope.
- **D7. The gap.** Learning is unavailable between P5a and P18; no interim path is built.

The boundary is held by tests, not by care (RFC §7): an import wall (the kernel never imports a type; a type reaches the
kernel only through `src.domain.coaching.api` and never another type; a host file reaches the kernel only through
`src.domain.coaching_hooks`), a scan for type-certain names in the kernel, an import-cycle test whose allowlist only
shrinks, a frozen file of stored names by namespace, and the kernel's own suite on a toy type only. The first of
these land before any kernel code (P1), so the cleanup and the kernel are written against them.

## Alternatives considered

- **Build Learning first, extract the kernel later.** Every Learning-shaped stored name would then become a
  migration, and nothing would force the kernel to be general before Learning exists (the toy type does). Rejected by
  D1.
- **Build the kernel beside the old code, clean up later.** New code would land where the old mess is, and the
  cleanup would compete with features. Rejected by D2: the general files are cleaned first, in the first ten PRs.
- **A dual mode: keep the proof of concept running beside the new type.** Two copies of each box text, a store mark to
  tell old from new, and old code kept alive for a transition, for projects that can be archived. Rejected by D3.
- **Migrate the proof of concept's data into the new store.** The kernel's store is new and nothing old is converted;
  an import script would be code written and tested for a one-time move. Rejected by D6 (confirmed by the owner).
- **An interim path for Learning during the cleanup.** It would keep part of the old code alive, which D3 removes.
  Rejected by D7; the gap is accepted.
- **Build the safety hold now.** No shipped type uses it; a feature no type exercises cannot be tested through a type.
  Deferred by D5, with its slots kept.

## Why

The owner wants a second kind of coaching to be a new package, not a redesign. That holds only if the kernel never
knows a type, and a boundary that is held by review alone erodes in an AI-pair-programmed codebase. Cleaning first and
fencing with tests from the first PR costs a gap in Learning's availability; the owner accepted the gap rather than
carry two modes.

## Consequences

- Existing Learning projects are archived before P5a; from P5a until P18 a Learning project cannot be created or
  reopened.
- The general `learning` module (spaced review attachable to any project) and the memory domain of the same name are
  not the Learning type and stay untouched.
- Every coaching PR follows the build plan of RFC §13 and the test rules of RFC §6.5.
