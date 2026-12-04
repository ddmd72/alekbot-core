"""The capability catalog as the help agent sends it: what the system can do for the end user.

Returned by the user_guide intent (HelpAgent), followed by the user guide; SmartAgent re-presents it in the user's
language. The catalog is structured content (`src/domain/capability_catalog.py`, the English content in
`src/locales/capability_catalog_en.py`): edit the content there when adding an agent or a Cabinet feature; the "how to
work with it" text belongs in the user guide (`src/locales/user_guide/`), which the catalog points to.
"""
from ..domain.capability_catalog import render_markdown
from ..domain.ui_messages import UIMessage
from ..locales.capability_catalog_en import CATALOG
from ..locales.en import UI_STRINGS as _EN_UI_STRINGS
from ..locales.user_guide import guide_for

# The rendered catalog; its guide references resolve against the English guide, the one the help answer carries.
_GUIDE = render_markdown(CATALOG, guide_for("en"))

_COMMANDS_HELP_EN = _EN_UI_STRINGS[UIMessage.COMMANDS_HELP.value]
CAPABILITIES_TEXT = _GUIDE + "\n---\n\n" + _COMMANDS_HELP_EN
