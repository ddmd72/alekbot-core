"""The user guide per language (the model: `src/domain/user_guide.py`). A language joins by its module and one line in
`GUIDES`; the content tests run every registered language against English, so a new one must match its structure."""
from src.domain.user_guide import UserGuide

from . import en, es, fr, uk

_DEFAULT = "en"

GUIDES: dict[str, UserGuide] = {
    "en": en.GUIDE,
    "uk": uk.GUIDE,
    "fr": fr.GUIDE,
    "es": es.GUIDE,
}


def guide_for(language: str) -> UserGuide:
    """The guide for a 2-letter language code (case-insensitive); English for an unknown or empty code."""
    return GUIDES.get((language or "").strip().lower(), GUIDES[_DEFAULT])


def available_languages() -> tuple[str, ...]:
    """The registered language codes, English first."""
    return tuple(GUIDES)
