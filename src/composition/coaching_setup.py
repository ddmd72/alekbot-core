"""The coaching types' wiring (COACHING_PLATFORM_RFC §4.1, §6.2): what a type package brings to the host, built here,
the one place outside the types that imports them. Learning is the only type; it is not registered as a coaching
programme in this build (`project_setup.REGISTERED_COACHING_TYPES`), so its projects are refused at creation and at
reopen, and what is wired here serves the projects that still exist.

`learning_packs` parses Learning's language course packs from the plain text the host's loader carries
(`TypePackage.pack_files`) and refuses startup on one that does not parse (§6.2 rows 1, 10 and 24): the host reads the
files, the type parses them.
"""
from typing import Tuple

from ..adapters.filesystem_project_template_loader import load_yaml_text
from ..domain.coaching_types.learning.course_pack import CoursePack, parse_packs
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import ProjectType


def learning_packs(packages: ProjectPackages) -> Tuple[CoursePack, ...]:
    """Learning's course packs, parsed from its package's `packs/` text; none when no Learning package is loaded.
    TemplateError (startup refused) when a pack does not parse or two claim one name."""
    package = packages.types.get(ProjectType.LEARNING)
    return parse_packs(package.pack_files, load_yaml_text) if package is not None else ()
