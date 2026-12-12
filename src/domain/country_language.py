"""The main language of a country, for the interpreter call's default pair (decisions/lelik_voice_modes.md).

`COUNTRY_LANGUAGE` maps an ISO 3166 alpha-2 country code to a code of `voice_language_pair.LANGUAGE_NAMES`: the language
spoken to the caller where they are. Only countries whose main language is in that list appear; a country with several
official languages has one pick (CH de, BE fr, CA en, LU fr, IN en). A country not listed has no default language.
"""
from typing import Dict, Optional

COUNTRY_LANGUAGE: Dict[str, str] = {
    # Arabic
    "AE": "ar", "BH": "ar", "DZ": "ar", "EG": "ar", "IQ": "ar", "JO": "ar", "KW": "ar", "LB": "ar", "LY": "ar",
    "MA": "ar", "OM": "ar", "PS": "ar", "QA": "ar", "SA": "ar", "SD": "ar", "SY": "ar", "TN": "ar", "YE": "ar",
    # Europe
    "AD": "ca", "AT": "de", "BA": "sr", "BE": "fr", "BG": "bg", "BY": "ru", "CH": "de", "CY": "el",
    "CZ": "cs", "DE": "de", "DK": "da", "EE": "et", "ES": "es", "FI": "fi", "FR": "fr", "GB": "en", "GR": "el",
    "HR": "hr", "HU": "hu", "IE": "en", "IT": "it", "LI": "de", "LT": "lt", "LU": "fr", "LV": "lv",
    "MC": "fr", "MD": "ro", "ME": "sr", "NL": "nl", "NO": "no", "PL": "pl", "PT": "pt", "RO": "ro", "RS": "sr",
    "RU": "ru", "SE": "sv", "SI": "sl", "SK": "sk", "SM": "it", "UA": "uk", "VA": "it",
    # Americas
    "AR": "es", "BO": "es", "BR": "pt", "CA": "en", "CL": "es", "CO": "es", "CR": "es", "CU": "es", "DO": "es",
    "EC": "es", "GT": "es", "HN": "es", "MX": "es", "NI": "es", "PA": "es", "PE": "es", "PR": "es", "PY": "es",
    "SV": "es", "US": "en", "UY": "es", "VE": "es",
    # Asia, Africa, Oceania
    "AO": "pt", "AU": "en", "CN": "zh", "HK": "zh", "IL": "he", "IN": "en", "JP": "ja", "KR": "ko", "MO": "zh",
    "MZ": "pt", "NZ": "en", "SG": "en", "TR": "tr", "TW": "zh", "ZA": "en",
}


def country_language(code: Optional[str]) -> Optional[str]:
    """The main language of the country `code` (ISO 3166 alpha-2, any case); None when unknown."""
    if not isinstance(code, str):
        return None
    return COUNTRY_LANGUAGE.get(code.strip().upper())
