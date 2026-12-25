"""What a language is called in each UI language, for a label on a screen (a course on the call page, its call on the
Cabinet's card). Pure.

The codes are those the voice companion knows (`voice_language_pair.LANGUAGE_NAMES`, which holds the English names). A
label starts with a capital in every UI language, since it stands alone on a button.

Public interface:
    language_label(code, ui_language) -> str     "" for a code it does not know
"""
from typing import Dict, Final, Mapping

from .language import LanguageCode
from .voice_language_pair import LANGUAGE_NAMES

_LABELS: Final[Mapping[LanguageCode, Dict[str, str]]] = {
    LanguageCode.EN: LANGUAGE_NAMES,
    LanguageCode.UK: {
        "ar": "Арабська", "bg": "Болгарська", "ca": "Каталонська", "cs": "Чеська", "da": "Данська", "de": "Німецька",
        "el": "Грецька", "en": "Англійська", "es": "Іспанська", "et": "Естонська", "fi": "Фінська", "fr": "Французька",
        "he": "Іврит", "hi": "Гінді", "hr": "Хорватська", "hu": "Угорська", "it": "Італійська", "ja": "Японська",
        "ko": "Корейська", "lt": "Литовська", "lv": "Латиська", "nl": "Нідерландська", "no": "Норвезька",
        "pl": "Польська", "pt": "Португальська", "ro": "Румунська", "ru": "Російська", "sk": "Словацька",
        "sl": "Словенська", "sr": "Сербська", "sv": "Шведська", "tr": "Турецька", "uk": "Українська", "zh": "Китайська",
    },
    LanguageCode.FR: {
        "ar": "Arabe", "bg": "Bulgare", "ca": "Catalan", "cs": "Tchèque", "da": "Danois", "de": "Allemand", "el": "Grec",
        "en": "Anglais", "es": "Espagnol", "et": "Estonien", "fi": "Finnois", "fr": "Français", "he": "Hébreu",
        "hi": "Hindi", "hr": "Croate", "hu": "Hongrois", "it": "Italien", "ja": "Japonais", "ko": "Coréen",
        "lt": "Lituanien", "lv": "Letton", "nl": "Néerlandais", "no": "Norvégien", "pl": "Polonais", "pt": "Portugais",
        "ro": "Roumain", "ru": "Russe", "sk": "Slovaque", "sl": "Slovène", "sr": "Serbe", "sv": "Suédois", "tr": "Turc",
        "uk": "Ukrainien", "zh": "Chinois",
    },
    LanguageCode.ES: {
        "ar": "Árabe", "bg": "Búlgaro", "ca": "Catalán", "cs": "Checo", "da": "Danés", "de": "Alemán", "el": "Griego",
        "en": "Inglés", "es": "Español", "et": "Estonio", "fi": "Finés", "fr": "Francés", "he": "Hebreo", "hi": "Hindi",
        "hr": "Croata", "hu": "Húngaro", "it": "Italiano", "ja": "Japonés", "ko": "Coreano", "lt": "Lituano",
        "lv": "Letón", "nl": "Neerlandés", "no": "Noruego", "pl": "Polaco", "pt": "Portugués", "ro": "Rumano",
        "ru": "Ruso", "sk": "Eslovaco", "sl": "Esloveno", "sr": "Serbio", "sv": "Sueco", "tr": "Turco",
        "uk": "Ucraniano", "zh": "Chino",
    },
}


def language_label(code: str, ui_language: LanguageCode) -> str:
    return _LABELS[ui_language].get(code) or LANGUAGE_NAMES.get(code, "")
