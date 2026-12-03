# RFC: The user guide as a docs centre — sections with subsections, a home view and search

**Status:** Implemented (2026-12-03)
**History:** a point-in-time design record; the guide's single-source decision: `decisions/user_guide_single_source.md`
Approved mockup (owner, 2026-12-03): a clickable prototype on the guide's real text; its layout, search and home view
are the spec of §5–§6. Slices and file anchors: the private delivery plan.

## 1. Problem

The guide "How to work with the bot" (`/cabinet/help/guide`) grew into a wall of text. The page is one 760px column
with all eleven sections expanded one after another; on a laptop it is a narrow strip with empty sides. The Projects
section alone is more than half of the guide (about 400 of 770 lines in `src/locales/user_guide/en.py`), and its two
dozen subheadings are bold paragraphs: the content model knows only section → blocks, so neither the contents nor the
layout can show or link a subsection.

The reader the page must serve is a newcomer who is not technical: someone who opens it, should find it pleasant to
read, find an answer to a concrete question at once and then the longer explanation. Daily users come with a concrete
question and need to find its place fast.

## 2. Goals, non-goals, anti-goals

Goals:
- A two-level structure: section → subsections (one optional group level, e.g. "Recipes"), each linkable.
- An entry for newcomers: a "Start here" path of four steps and an "I want to…" grid of short answers, each linking
  to the place that explains it.
- A short answer ("In short") at the top of every section.
- A layout that uses a wide screen (tree | one section | its outline) and stays a one-column page on a phone.
- Word search over the whole guide on the page, with a bridge to the bot when nothing is found.

Non-goals:
- A separate docs site or wiki: it would split the single source the chat file and the help agent read.
- Asking a model from the page: the bot already answers guide questions (`HelpAgent`, intent `user_guide`) from the
  same text.
- Search by meaning, per-user content, a Russian locale, splitting the other sections into subsections now (they are
  28–52 lines each; the model allows it later).

Anti-goals (a failure even if it works):
- Any approved guide text shortened or reworded on the way: text only moves into subsections
  (owner rule for user help texts; `decisions/user_guide_single_source.md`).
- The chat file or the help answer drifting from the page.
- Old links broken: `#projects` (sent by `$project help`) and every `#<section>` the help agent hands out keep working.

## 3. Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| A. One Cabinet page, docs-centre layout over a richer model | One source, one fetch, search over everything; needs a model change and a page rewrite | **Chosen** (owner) |
| B. One page per section plus a hub | Cleaner URLs, but search across the guide and continuous reading are lost; almost the same work as A | Rejected |
| C. A separate docs site (wiki, static generator) | A second deploy, sign-in and i18n; breaks the single source | Rejected |

## 4. Content model (`src/domain/user_guide.py`)

New types, in the same closed module:

- `GuideSubsection(id, title, blocks)` — `id` is ASCII, fixed in every language, unique within its section.
- `GuideGroup(title, subsections)` — an unlinked label over consecutive subsections (Projects: "How to start a project"
  over "By talking" and "By command"; "Recipes" over the five recipes). One level only; a group holds no blocks.
- `GuideSection` gains `summary: str` (the "In short" text) and `parts: tuple[GuideSubsection | GuideGroup, ...]`
  (empty for a flat section). `blocks` stays: in a flat section it is the whole body, in a split one the intro before
  the first subsection (empty in Projects today).
- `GuideLink(to, title, text)` — one "Start here" step; `QuickAnswer(to, question, answer)` — one "I want to…" card.
  `to` is `section` or `section/subsection`, checked against the guide's ids when the guide is built.
- `UserGuide` gains `start: tuple[GuideLink, ...]`, `quick_answers: tuple[QuickAnswer, ...]` and
  `common_commands: tuple[str, ...]` (the page's right column; each must be a command of the cheat sheet's
  `CommandList`, checked when the guide is built, identical in every language);
  `GuideChrome` gains the page's new labels (search, "In short", "Start here", "I want to…", "All sections",
  "On this page", "Common commands", expand/collapse, previous/next, the empty-search texts).

Projects is rewritten from bold-paragraph headings to `parts`: each `Paragraph("**Title**")` that is a heading becomes
a subsection title, the blocks under it move with it unchanged. A bold lead-in ending in a full stop ("**Next, every
time.**") is not a heading and stays a paragraph.

Subsection ids of Projects (English titles for orientation): `rule` (The main rule), `why`, `storage`, `types`,
`modules`, `before`, group (`by-talking`, `by-command`), `lead`, `brief`, `model`, `status`, `commands`, `finish`,
`people`, `phrases`, group Recipes (`recipe-shed`, `recipe-return`, `recipe-garden`, `recipe-model`, `recipe-close`).

Model checks (raise at import, like `Table` does): ids unique; every `to` resolves; a group is not empty.

## 5. The three surfaces

**Web page** (`src/web/static/user_guide.html`, rewritten after the mockup):
- Wide (≥1180px): left column — back link, search field, tree of sections (🏠 home first); centre — one section at
  a time; right — "On this page" with the subsection being read highlighted. 760–1179px: the right column goes and the
  tree expands the open section's subsections. Below 760px: one column, the tree and search in a drawer behind ☰.
- Home (`#` or `#home`): title and lead, "Start here" (four numbered cards), "I want to…" grid, all sections with
  their summaries. Right column on home and on flat sections: common commands with copy buttons.
- Section (`#<section>`): breadcrumb, title, "In short", then each subsection as a collapsed row (title + first
  phrase) that opens in place — the Cabinet's row unit (`CABINET_REDESIGN_RFC.md` §3); expand all / collapse all;
  previous / next section. The first subsection opens by default.
- Subsection (`#<section>/<subsection>`): the section with that row open and scrolled to.
- Block renderers, the case diagram, copy buttons, the language choice (query → phone → English), the Cabinet tokens
  and the no-external-resource rule stay as today. The page still builds DOM nodes only, never HTML strings.
- No language switch on the page (the mockup's UK/EN toggle was for the review only): the Cabinet already opens the
  page with its own language in `?lang=`, and the chat links carry it too.

**Chat file** (`render_markdown`, `$guide`): title; "Start here" and "I want to…" as two short lists with the target
section's name; each section `##` with its summary as the first line (`**In short:** …`), subsections `###`, a group
`###` with its subsections `####`. The page-link line stays last.

**Help agent**: the address list gains one line per subsection (`…#projects/by-talking`), so an answer links the
exact place; the summaries and quick answers reach the model as part of the Markdown guide.

## 6. Search (page only, client-side)

- Index units: each subsection; each flat section (with its summary); each quick answer (tagged "quick answer",
  ranked up). The guide JSON is already loaded whole, so nothing new is fetched.
- A query word matches the start of a word; a word of five letters or more drops its last two letters, a four-letter
  word its last one, so inflected Ukrainian, French and Spanish forms still meet ("проєкту" → "проєкт").
  Case and ё/е are folded. Every query word must match; title matches rank above body matches.
- Results replace the tree while the field has text: breadcrumb, title, a snippet with the words highlighted. A click
  opens the subsection, highlights the words in it and scrolls to the first. `/` focuses the field, Esc clears it.
- Nothing found: "Nothing found for …", one line that the bot answers by meaning, a button that copies the question
  to paste into the chat, and "try a shorter word". No model call from the page.

## 7. Texts

New texts per language: 11 summaries, 4 "Start here" steps, about 9 quick answers, the new chrome labels. They are
written in the teen-guide style of the existing guide (what a thing is for first, plain words, a phrase in quotes the
user can send). The owner approves the drafts in one language; the other three are translations that keep every
sentence. Existing texts are moved, never edited.

## 8. Tests (new behaviour, new tests; existing ones under the reviewer rule)

- Domain: subsections and groups render to `###`/`####`; summary is the section's first line; start and quick answers
  render with their targets; a duplicate id, an unresolved `to` and an empty group are refused; `guide_to_dict` carries
  `summary`, `parts`, `start`, `quick_answers`.
- Locales: every language has the same subsection ids, groups and targets as English (the structure test extends to
  `parts`); no heading-shaped bold paragraph is left in any section body (a heading must be a subsection).
- Page: a renderer for every block kind (as today); the script routes `#<section>/<subsection>`; no `innerHTML`.
- Help agent: one address per subsection, carrying `?lang=` before the anchor.

## 9. Docs

`decisions/user_guide_single_source.md` (the model now has parts and a home; the trigger "a fragment the model cannot
express" was met for subsections), `docs/05_building_blocks/user_cabinet/README.md` (one line: the guide page is a
docs centre with search).

## 10. Left to the builder

Exact breakpoints and spacing within the brand sheet; the stemming heuristic's word list of stop-words, if any; the
scroll-spy margins; how the drawer traps focus; snippet length.
