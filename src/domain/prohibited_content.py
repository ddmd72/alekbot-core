"""What an envelope sent into the owner inbox must not contain, checked in code: a full payment card number or a full
IBAN (`find_full_number`).

Why: what the inbox holds may be shown back to the owner in a chat or in the Cabinet, and a full number there is an
accidental leak; the owner never needs more than the last four digits to recognise a card or an account. The tool's
description asks senders to mask (`inbox_intake_texts.py`); this check is what holds when a sender does not, the way the
personal-data gate checks a push. CVV/CVC codes, PINs, passwords and one-time codes cannot be told from other short
numbers or words, so the description alone covers them.

What is scanned: the envelope's `text` and every attachment of kind TEXT (plain, CSV, Markdown), decoded as the kind's
rule reads text (UTF-8, else Windows-1252, else Latin-1). PDFs, images and Excel workbooks are NOT scanned: reading them
needs a parser or recognition, which the intake does not run (the description's rule still applies to them).

- **A card number**: 13 to 19 digits, written together or in groups separated by single spaces or dashes, that pass the
  Luhn check AND start with a card network's prefix (Visa 4; Mastercard 51-55 and 2221-2720; American Express 34, 37;
  Discover 6011, 65, 644-649; JCB 3528-3589; Diners 36, 38, 300-305; UnionPay 62). About one random digit run in ten
  passes Luhn, so the prefix is what keeps a long reference or invoice number from being refused.
- **An IBAN**: two letters, two check digits and 11 to 30 letters or digits (written together or in groups of four
  separated by single spaces), valid by ISO 13616 (the number read as mod 97 equals 1).

A match is never returned or logged: the caller learns only that there is one. Pure, stdlib only.

Public interface:
    find_full_number(text) -> bool
    text_of(data) -> str
"""
import re

# A digit run of 13-19 digits, groups separated by one space or one dash; not glued to another digit.
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
# Two letters, two digits, then 11-30 letters or digits written together, or in groups (of four, the last shorter)
# separated by one space; not glued to a letter or a digit on either side.
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[A-Z0-9]{11,30}|(?: [A-Z0-9]{1,4}){3,8})(?![A-Za-z0-9])")


def _network_prefixed(digits: str) -> bool:
    two, three, four = int(digits[:2]), int(digits[:3]), int(digits[:4])
    return (digits[0] == "4"
            or 51 <= two <= 55 or 2221 <= four <= 2720                 # Mastercard
            or two in (34, 37)                                           # American Express
            or four == 6011 or two == 65 or 644 <= three <= 649          # Discover
            or 3528 <= four <= 3589                                      # JCB
            or two in (36, 38) or 300 <= three <= 305                    # Diners
            or two == 62)                                                # UnionPay


def _luhn(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _card_in(text: str) -> bool:
    """A run of digits written on its own (a longer unbroken run is a reference number, never a card) that is a card."""
    for match in _CARD.finditer(text):
        digits = match.group().replace(" ", "").replace("-", "")
        if _network_prefixed(digits) and _luhn(digits):
            return True
    return False


def _iban_valid(iban: str) -> bool:
    rearranged = iban[4:] + iban[:4]
    number = "".join(str(int(char, 36)) for char in rearranged)
    return int(number) % 97 == 1


def _iban_in(text: str) -> bool:
    """A grouped match may run on into a word after the number ("... 3333 44 EUR"), so each shorter run of its groups
    is tried too."""
    for match in _IBAN.finditer(text):
        groups = match.group().split(" ")
        for end in range(len(groups), 0, -1):
            compact = "".join(groups[:end])
            if 15 <= len(compact) <= 34 and _iban_valid(compact):
                return True
    return False


def find_full_number(text: str) -> bool:
    """Whether `text` holds a full payment card number or a full, valid IBAN."""
    return _card_in(text) or _iban_in(text)


def text_of(data: bytes) -> str:
    """The text of a TEXT attachment as its kind's rule reads it: UTF-8, else Windows-1252, else Latin-1."""
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")
