"""What an envelope sent into the owner inbox must not contain, found and masked in code: a full payment card number or
a full IBAN (`mask_full_numbers`, `mask_text_file`; `find_full_number` only tells whether there is one).

Why: what the inbox holds may be shown back to the owner in a chat or in the Cabinet, and a full number there is an
accidental leak; the owner never needs more than the last four digits to recognise a card or an account. The tool's
description asks senders to mask (`inbox_intake_texts.py`); this is what holds when a sender does not, the way the
personal-data gate checks a push. CVV/CVC codes, PINs, passwords and one-time codes cannot be told from other short
numbers or words, so the description alone covers them.

Masked, not refused (owner, 2026-12-15): many senders fire and forget and never read the answer, so a refusal would lose
the envelope silently. A full number found is masked in place: every letter and digit of it but the last four becomes
`MASK`, separators stay, so the text keeps its length and stays readable ("•••• •••• •••• 1234").

What is scanned: the envelope's `text` and every attachment of kind TEXT (plain, CSV, Markdown), decoded as the kind's
rule reads text (UTF-8, else Windows-1252, else Latin-1) and, when masked, encoded again in the same encoding (Latin-1
has no `•`: there the mask is `*`). PDFs, images and Excel workbooks are NOT scanned: reading them needs a parser or
recognition, which the intake does not run (the description's rule still applies to them).

- **A card number**: 13 to 19 digits, written together or in groups separated by single spaces or dashes, that pass the
  Luhn check AND start with a card network's prefix (Visa 4; Mastercard 51-55 and 2221-2720; American Express 34, 37;
  Discover 6011, 65, 644-649; JCB 3528-3589; Diners 36, 38, 300-305; UnionPay 62). About one random digit run in ten
  passes Luhn, so the prefix is what keeps a long reference or invoice number from being masked.
- **An IBAN**: two letters, two check digits and 11 to 30 letters or digits (written together or in groups of four
  separated by single spaces), valid by ISO 13616 (the number read as mod 97 equals 1).

A match is never returned or logged: the caller learns only how many were masked. Pure, stdlib only.

Public interface:
    MASK
    find_full_number(text) -> bool
    mask_full_numbers(text, mask=MASK) -> (str, int)
    mask_text_file(data) -> (bytes, int)
    text_of(data) -> str
"""
import re
from typing import List, Sequence, Tuple

MASK = "•"
_LATIN1_MASK = "*"
_KEPT = 4

# A digit run of 13-19 digits, groups separated by one space or one dash; not glued to another digit.
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
# Two letters, two digits, then 11-30 letters or digits written together, or in groups (of four, the last shorter)
# separated by one space; not glued to a letter or a digit on either side.
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[A-Z0-9]{11,30}|(?: [A-Z0-9]{1,4}){3,8})(?![A-Za-z0-9])")

_Span = Tuple[int, int]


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


def _card_spans(text: str) -> List[_Span]:
    """Runs of digits written on their own (a longer unbroken run is a reference number, never a card) that are cards."""
    spans = []
    for match in _CARD.finditer(text):
        digits = match.group().replace(" ", "").replace("-", "")
        if _network_prefixed(digits) and _luhn(digits):
            spans.append(match.span())
    return spans


def _iban_valid(iban: str) -> bool:
    rearranged = iban[4:] + iban[:4]
    number = "".join(str(int(char, 36)) for char in rearranged)
    return int(number) % 97 == 1


def _iban_spans(text: str) -> List[_Span]:
    """Valid IBANs. A grouped match may run on into a word after the number ("... 3333 44 EUR"), so each shorter run of
    its groups is tried too, longest first; the span is the valid run's."""
    spans = []
    for match in _IBAN.finditer(text):
        groups = match.group().split(" ")
        for end in range(len(groups), 0, -1):
            compact = "".join(groups[:end])
            if 15 <= len(compact) <= 34 and _iban_valid(compact):
                spans.append((match.start(), match.start() + len(" ".join(groups[:end]))))
                break
    return spans


def _masked(number: str, mask: str) -> str:
    """Every letter and digit of `number` but the last four as `mask`; separators kept."""
    total = sum(1 for char in number if char.isalnum())
    out, seen = [], 0
    for char in number:
        if char.isalnum():
            seen += 1
            out.append(char if seen > total - _KEPT else mask)
        else:
            out.append(char)
    return "".join(out)


def _mask_spans(text: str, spans: Sequence[_Span], mask: str) -> str:
    for start, end in reversed(spans):
        text = text[:start] + _masked(text[start:end], mask) + text[end:]
    return text


def find_full_number(text: str) -> bool:
    """Whether `text` holds a full payment card number or a full, valid IBAN."""
    return bool(_card_spans(text) or _iban_spans(text))


def mask_full_numbers(text: str, mask: str = MASK) -> Tuple[str, int]:
    """`text` with every full card number and valid IBAN masked to its last four characters, and how many were. The
    IBANs first: a card is then looked for in what is left, so no number is masked twice."""
    ibans = _iban_spans(text)
    text = _mask_spans(text, ibans, mask)
    cards = _card_spans(text)
    return _mask_spans(text, cards, mask), len(ibans) + len(cards)


def _decoded(data: bytes) -> Tuple[str, str]:
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


def text_of(data: bytes) -> str:
    """The text of a TEXT attachment as its kind's rule reads it: UTF-8, else Windows-1252, else Latin-1."""
    return _decoded(data)[0]


def mask_text_file(data: bytes) -> Tuple[bytes, int]:
    """A TEXT attachment's bytes with its full numbers masked, encoded again as it was read, and how many were; the
    very same bytes when there is none."""
    text, encoding = _decoded(data)
    masked, count = mask_full_numbers(text, _LATIN1_MASK if encoding == "latin-1" else MASK)
    return (masked.encode(encoding), count) if count else (data, 0)
