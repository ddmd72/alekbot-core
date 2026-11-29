"""A `LanguageServicePort` stand-in: one user setting for everybody (mirror, nothing stored, UI language English)."""
from typing import Optional, Tuple

from src.domain.language import LanguageCode
from src.ports.language_service_port import LanguageServicePort


class FixedLanguage(LanguageServicePort):
    def __init__(self, preferred: Optional[LanguageCode] = None, mirror: bool = True,
                 ui: LanguageCode = LanguageCode.EN) -> None:
        self._preference = (preferred, mirror)
        self._ui = ui

    async def resolve_ui_language(self, user_id: str) -> LanguageCode:
        return self._ui

    async def get_preference(self, user_id: str) -> Tuple[Optional[LanguageCode], bool]:
        return self._preference
