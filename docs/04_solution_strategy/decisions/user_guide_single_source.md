# The user guide is one structured text, rendered three ways

Human docs: docs/05_building_blocks/user_cabinet/README.md

**Date:** 2026-11-30 (docs centre built 2026-12-03)
**Status:** Built
**Scope:** `src/domain/user_guide.py`, `src/locales/user_guide/`, the `$guide` command, `HelpAgent` (`user_guide` intent), the Cabinet page `/cabinet/help/guide`.
## Decision

The guide "How to work with the bot" is kept once as structured content: a model with pure renderers (`render_markdown`, `guide_to_dict`) and one content module per language (`en`, `uk`, `fr`, `es`; English is the fallback). The text is approved once and never shortened per surface. The model has sections with subsections, groups, a one-line summary per section, a "Start here" block, quick answers and common commands (`docs/10_rfcs/USER_GUIDE_DOCS_CENTRE_RFC.md`). Three surfaces read it:
1. `$guide` sends `guide.md` in the user's UI language with a link to the page.
2. `HelpAgent` answers the `user_guide` intent with the capability catalog, a preface, the English guide and one page address per subsection (`?lang=<UI language>`, carried to agents as `ui_language`), so the bot links to the exact subsection that answers the question.
3. `GET /cabinet/help/guide` (static page) is a docs centre (home, sections, subsections, word search in the browser) fed by `GET /cabinet/help/guide/content?lang=` (JSON). Both are public, like `/cabinet/help/workers`; the guide holds no user data.

The capability catalog `HelpAgent` sends with the guide is a separate structured list that points into the guide and holds no "how to work" text: [capability_catalog_structured.md](capability_catalog_structured.md).

## Rejected alternatives

- **A separate text per surface:** the three copies drift apart.
- **A Markdown file per language, rendered by hand-written JS:** loses the structure the page needs (signal cards with copy buttons, place cards, the case diagram).
- **The guide in every prompt:** about 10k tokens on every turn.
- **A system skill:** a second path next to the existing help intent.

## Triggers to revisit

- A fifth language, or a surface that needs a fragment the model cannot express. (Met once: the model could not express subsections; the docs centre added them.)
- The guide grows past what one help answer can carry; then HelpAgent returns sections, not the whole.
- The page needs per-user content; it would then leave the public routes.
