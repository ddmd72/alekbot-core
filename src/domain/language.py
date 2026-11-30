"""
Language domain types for multilingual support.

RFC: docs/10_rfcs/MULTILINGUAL_SUPPORT_RFC.md

Adding a new language touches every place keyed by LanguageCode:
  1. LanguageCode entry and its _ENGLISH_NAMES row (this module).
  2. src/locales/{code}.py (copy en.py structure) and its FileLocalizationAdapter._REGISTRY entry; an
     unregistered language silently shows the English UI.
  3. The LANG_FIXED_{CODE} token in Firestore (migration script) and its _ALL_LANG_TOKEN_IDS and _LANG_ALERTS
     entries in services/language_preference_service.py.
  4. The hand-written <option> list of the language <select> in src/web/static/cabinet.html.
  5. Every per-language table keyed by LanguageCode (grep "LanguageCode.FR", e.g. domain/voice_opening.py).
  A miss fails only for users of that language.
"""
from enum import Enum
from typing import Optional


class LanguageCode(str, Enum):
    """Supported bot interface languages."""
    UK = "uk"
    EN = "en"
    FR = "fr"
    ES = "es"

    @classmethod
    def from_str(cls, value: str, default: Optional["LanguageCode"] = None) -> "LanguageCode":
        """Safe parser — never raises, falls back to default."""
        try:
            return cls(value.lower())
        except (ValueError, AttributeError):
            return default or cls.UK

    @classmethod
    def is_supported(cls, value: str) -> bool:
        return value in {m.value for m in cls}

    @property
    def english_name(self) -> str:
        """The language's name in English, for text a model reads (an instruction names the language it wants)."""
        return _ENGLISH_NAMES[self]


_ENGLISH_NAMES = {
    LanguageCode.UK: "Ukrainian",
    LanguageCode.EN: "English",
    LanguageCode.FR: "French",
    LanguageCode.ES: "Spanish",
}


def normalize_voice_languages(raw: object) -> list[str]:
    """Normalize spoken-language codes for voice transcription.

    Deliberately NOT validated against LanguageCode: that enum is the closed set of
    translated UI languages, while a speaker may use any language the recogniser knows
    (it has no "ru", and a speaker who uses several languages is the normal case). Only the shape is
    checked — which codes actually work is the provider's business.

    Order is preserved but carries no known meaning: the provider documents these as
    *possible* languages of the audio and states no precedence. Duplicates are dropped.

    Raises:
        ValueError: input is not a list, or a code is not a two-letter ISO-639-1 code.
    """
    if not isinstance(raw, list):
        raise ValueError("voice_languages must be a list")

    codes: list[str] = []
    for item in raw:
        code = str(item).strip().lower()
        if not (len(code) == 2 and code.isalpha()):
            raise ValueError(f"Invalid ISO-639-1 code: {item}")
        if code not in codes:
            codes.append(code)
    return codes


def resolve_lang_token_id(
    preferred_language: Optional[LanguageCode],
    agent_mirror: bool,
    system_default: LanguageCode,
) -> str:
    """
    Resolve Firestore token ID from user language settings.

    Token inventory (N languages + 1):
      LANG_MIRROR
      LANG_FIXED_EN
      LANG_FIXED_UK
      LANG_FIXED_FR
      LANG_FIXED_ES
      ... (one per LanguageCode)

    Pure function — no I/O, no imports beyond stdlib.
    """
    if agent_mirror:
        return "LANG_MIRROR"
    effective = preferred_language or system_default
    return f"LANG_FIXED_{effective.value.upper()}"


def background_response_language(
    preferred_language: Optional[LanguageCode],
    agent_mirror: bool,
    ui_language: LanguageCode,
    system_default: LanguageCode,
) -> LanguageCode:
    """The language a background turn with no user words to mirror answers in.

    A fixed-language user (`agent_mirror` False): the stored language, else the deployment default - the language
    `LANG_FIXED_*` gives the chat path. A mirroring user has no message in a system-started turn, so the stored
    language stands in, and with none stored the UI language chain (`ui_language`).

    Pure function - no I/O.
    """
    if preferred_language is not None:
        return preferred_language
    return ui_language if agent_mirror else system_default
