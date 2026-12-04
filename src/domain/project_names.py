"""A project's human names: its title and its aliases, beside its immutable id (the slug)
(`docs/05_building_blocks/project_channels/ENGINEERING.md` § 8, "Names").

The slug names the project's folder, its record and every link; it never changes. The owner calls a project by what
it is about, in his own language, and often by a short name: the title is that name (editable, shown first), the
aliases the short ones (optional). A title change touches no id, path or binding. A project created before titles
existed has none: it is shown and found by its slug until one is set.

One namespace per owner: the slug, the title and every alias of every project of his, closed ones included (a closed
project keeps its names, so binding it by name later reopens the right one), compared after `normalize` (NFKC,
case-folded, hyphens and underscores read as spaces, whitespace collapsed, so the slug `garden-shed` and the title
"Garden shed" are one name). A new name that equals another project's name is refused.

Finding a project by the owner's words (`match_projects`) never guesses: an exact match of a normalized name is the
project, and so is the `Title (slug)` head of its line in a list, copied whole; anything else is a list of candidates (a name that contains the words or is contained in them, or shares all
of their words), which the caller shows to the owner to choose from, or none.

A project also has a description (`Project.description`): one sentence in the owner's language saying what the project is
about, so the list of his projects reads as one line per project and he tells them apart at a glance. It is no name:
nothing finds a project by it, and two projects may share one. It is one line (a line break would split the list's
line), at most `DESCRIPTION_MAX_CHARS`, never empty, and without a backtick, `<` or `>` for the same reason as a name.
It is stored stripped (`clean_description`).

Public interface:
    TITLE_MAX_CHARS, ALIAS_MAX_CHARS, MAX_ALIASES, DESCRIPTION_MAX_CHARS
    normalize(text) -> str
    title_problem(title) -> str?, aliases_problem(aliases) -> str?
    description_problem(description) -> str?, clean_description(description) -> str
    names_of(project) -> set of normalized names
    name_clash(projects, slug, title, aliases) -> str?      the first clash with another project, as a line
    ProjectMatch, match_projects(projects, words) -> ProjectMatch
    display_name(slug, title) -> str                        "Title (`slug`)", or "`slug`" (owner-facing UI)
    model_name(project) -> str                              "Title (slug); also called …", for the model
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Final, Iterable, List, Optional, Sequence, Set, Tuple

from .project import Project

TITLE_MAX_CHARS: Final[int] = 80
ALIAS_MAX_CHARS: Final[int] = 40
MAX_ALIASES: Final[int] = 5
DESCRIPTION_MAX_CHARS: Final[int] = 160
# Characters a name never holds: a line break would split a notice; a backtick, `<` or `>` would let Slack format,
# link or ping (`<!channel>`) where the name is shown.
_FORBIDDEN = re.compile(r"[\n\r`<>]")
_SEPARATORS = re.compile(r"[-_\s]+")


def normalize(text: str) -> str:
    """The comparable form of a name: NFKC, case-folded, `-` and `_` as spaces, whitespace collapsed and trimmed."""
    return _SEPARATORS.sub(" ", unicodedata.normalize("NFKC", text).casefold()).strip()


def _name_problem(what: str, value: str, cap: int) -> Optional[str]:
    if not value.strip():
        return f"{what} is empty"
    if len(value) > cap:
        return f"{what} is {len(value)} characters, over the cap of {cap}"
    if _FORBIDDEN.search(value):
        return f"{what} holds a line break, a backtick, '<' or '>'"
    return None


def title_problem(title: str) -> Optional[str]:
    """The one-line refusal of a title, or None."""
    return _name_problem("title", title, TITLE_MAX_CHARS)


def aliases_problem(aliases: Sequence[str]) -> Optional[str]:
    """The one-line refusal of a list of aliases, or None: at most `MAX_ALIASES`, each a name, no two the same."""
    if len(aliases) > MAX_ALIASES:
        return f"{len(aliases)} aliases, over the cap of {MAX_ALIASES}"
    for i, alias in enumerate(aliases):
        problem = _name_problem(f"aliases[{i}]", alias, ALIAS_MAX_CHARS)
        if problem is not None:
            return problem
    if len({normalize(a) for a in aliases}) != len(aliases):
        return "two aliases are the same name"
    return None


def clean_description(description: str) -> str:
    """The description as it is stored and shown: without the spaces around it."""
    return description.strip()


def description_problem(description: str) -> Optional[str]:
    """The one-line refusal of a description, or None: checked as stored (`clean_description`), it says something, is
    one line of at most `DESCRIPTION_MAX_CHARS` and holds no backtick, `<` or `>`."""
    return _name_problem("description", clean_description(description), DESCRIPTION_MAX_CHARS)


def names_of(project: Project) -> Set[str]:
    """Every normalized name the project answers to: its slug, its title and its aliases."""
    return {normalize(n) for n in (project.slug, project.title or "", *project.aliases) if n.strip()}


def name_clash(projects: Iterable[Project], slug: str, title: Optional[str], aliases: Sequence[str]) -> Optional[str]:
    """The first of `slug`, `title` and `aliases` (the names of the project `slug`) that is also a name of another
    project, as a line the caller hands on; None when all are free. The project's own names never clash with
    themselves; a title and an alias that are one name are refused too."""
    wanted = [n for n in (slug, title or "", *aliases) if n.strip()]
    if normalize(title or "") in {normalize(a) for a in aliases}:
        return "an alias is the same name as the title"
    for other in projects:
        if other.slug == slug:
            continue
        taken = names_of(other)
        for name in wanted:
            if normalize(name) in taken:
                closed = " (closed; its names stay taken)" if other.archived is not None else ""
                return f"{name!r} is already a name of project {other.slug}{closed}"
    return None


@dataclass(frozen=True)
class ProjectMatch:
    """What the owner's words name: `project` when exactly one project has them as a name; else `candidates` (a list
    to ask from, possibly empty). Several exact matches cannot happen while names are unique; they are candidates."""
    project: Optional[Project] = None
    candidates: Tuple[Project, ...] = field(default_factory=tuple)


def match_projects(projects: Sequence[Project], words: str) -> ProjectMatch:
    """The project the owner's `words` name (module docstring): never a guess among near matches."""
    wanted = normalize(words)
    if not wanted:
        return ProjectMatch()
    exact = [p for p in projects if wanted in names_of(p)]
    if not exact:
        # A model that copies the head of a project's line in a list (`Title (slug)`, `model_name`) names it too.
        exact = [p for p in projects if p.title and wanted == normalize(f"{p.title} ({p.slug})")]
    if len(exact) == 1:
        return ProjectMatch(project=exact[0])
    if exact:
        return ProjectMatch(candidates=tuple(exact))
    tokens = set(wanted.split())
    near: List[Project] = []
    for project in projects:
        for name in names_of(project):
            if wanted in name or name in wanted or tokens <= set(name.split()):
                near.append(project)
                break
    return ProjectMatch(candidates=tuple(near))


def display_name(slug: str, title: Optional[str]) -> str:
    """The project as the owner reads it in a notice or a reply: its title first, then its id in backticks; only the
    id while it has no title (byte for byte what was shown before titles)."""
    return f"{title} (`{slug}`)" if title else f"`{slug}`"


def model_name(project: Project) -> str:
    """The project as the model reads it: `Title (slug)` or the slug, then its aliases."""
    head = f"{project.title} ({project.slug})" if project.title else project.slug
    return head + (f"; also called {', '.join(project.aliases)}" if project.aliases else "")
