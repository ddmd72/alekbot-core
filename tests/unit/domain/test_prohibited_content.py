"""`find_full_number` finds a full payment card number (network prefix AND Luhn) or a full IBAN (ISO 13616 mod 97) in a
text, and nothing else: a masked number, a Luhn-valid reference without a network prefix, an IBAN whose check digits
fail.

No full number is written in this file (the repository's personal-data gate scans every push): each is built at run
time from a synthetic body. The IBAN is the invented universe's `ZZ07` fragment, assembled here from its groups, its
check digits recomputed so that mod 97 holds; the masked card is `**** 0000`.
"""
import pytest

from src.domain.prohibited_content import find_full_number, text_of
from src.domain.prohibited_content import mask_full_numbers, mask_text_file


def _luhn_complete(body: str) -> str:
    """`body` with the Luhn check digit appended."""
    for check in "0123456789":
        digits = body + check
        total = 0
        for position, char in enumerate(reversed(digits)):
            value = int(char) * (2 if position % 2 else 1)
            total += value - 9 if value > 9 else value
        if total % 10 == 0:
            return digits
    raise AssertionError("unreachable")


def _luhn_broken(body: str) -> str:
    good = _luhn_complete(body)
    return good[:-1] + str((int(good[-1]) + 1) % 10)


def _grouped(digits: str, sep: str) -> str:
    return sep.join(digits[i:i + 4] for i in range(0, len(digits), 4))


def _iban(country: str, bban: str) -> str:
    """An IBAN of `country` over `bban` with its check digits computed (ISO 13616)."""
    number = int("".join(str(int(ch, 36)) for ch in bban + country + "00"))
    return f"{country}{98 - number % 97:02d}{bban}"


VISA = _luhn_complete("4" + "0" * 3 + "1111" + "2222" + "333")                # 16 digits, prefix 4
AMEX = _luhn_complete("37" + "0" * 4 + "1111" + "2222")                       # 15 digits
MASTERCARD_2 = _luhn_complete("2221" + "0000" + "1111" + "222")               # the 2221-2720 range
NO_NETWORK = _luhn_complete("9" + "0" * 3 + "1111" + "2222" + "333")          # Luhn-valid, prefix 9: a reference
BBAN = "0000" + "1111" + "2222" + "3333" + "44"                               # the universe's fragment after ZZ07
IBAN = _iban("ZZ", BBAN)


def test_the_synthetic_values_are_what_the_test_needs():
    assert len(VISA) == 16 and VISA != _luhn_broken(VISA[:-1])
    assert IBAN[:2] == "ZZ" and IBAN[4:] == BBAN


@pytest.mark.parametrize("text", [
    f"card {VISA}",
    f"card {_grouped(VISA, ' ')} charged 249,00 EUR",
    f"card {_grouped(VISA, '-')}",
    f"Amex {AMEX[:4]} {AMEX[4:10]} {AMEX[10:]}",
    f"{MASTERCARD_2};Ferreteria El Tornillo Feliz;249,00",
    f"IBAN {IBAN}",
    f"IBAN {_grouped(IBAN, ' ')} EUR",
    f"to {_grouped(IBAN, ' ')}",
])
def test_a_full_card_number_or_a_valid_iban_is_found(text):
    assert find_full_number(text) is True


@pytest.mark.parametrize("text", [
    "card **** 0000, 249,00 EUR",
    f"card **** {VISA[-4:]}",
    f"reference {NO_NETWORK}",                                    # Luhn-valid without a network prefix
    f"card {_luhn_broken(VISA[:-1])}",                            # a network prefix, Luhn fails
    f"run {VISA}{VISA}",                                          # one unbroken run of 32 digits is no card
    f"IBAN {IBAN[:2]}{(int(IBAN[2:4]) + 1) % 100:02d}{BBAN}",    # check digits wrong
    "IBAN ZZ07 " + _grouped(BBAN, " "),                           # the universe's own fragment: its digits fail
    "invoice FA-0137 of 15/09/2026, 249,00 EUR",
    "",
])
def test_anything_else_passes(text):
    assert find_full_number(text) is False


def test_a_text_file_is_read_as_its_kind_rule_reads_it():
    assert text_of("Ferretería".encode("utf-8")) == "Ferretería"
    assert text_of("Ferretería".encode("cp1252")) == "Ferretería"
    assert text_of(b"\x81") == "\x81"                              # not Windows-1252: Latin-1


# ------------------------------------------------------------------------------------------------ masking (owner, 2026-12-15)


def _masked_like(number: str, mask: str = "•") -> str:
    """What masking makes of `number`: every letter and digit but the last four is `mask`, separators kept."""
    total = sum(ch.isalnum() for ch in number)
    seen, out = 0, []
    for ch in number:
        if ch.isalnum():
            seen += 1
            out.append(ch if seen > total - 4 else mask)
        else:
            out.append(ch)
    return "".join(out)


@pytest.mark.parametrize("number", [
    VISA, _grouped(VISA, " "), _grouped(VISA, "-"), f"{AMEX[:4]} {AMEX[4:10]} {AMEX[10:]}", MASTERCARD_2,
    IBAN, _grouped(IBAN, " "),
])
def test_a_full_number_is_masked_in_place_to_its_last_four_and_the_text_keeps_its_shape(number):
    text = f"Ferreteria El Tornillo Feliz, FA-0137, 249,00 EUR, paid from {number} on 15/09/2026"
    masked, count = mask_full_numbers(text)
    assert count == 1 and len(masked) == len(text)
    assert masked == text.replace(number, _masked_like(number))
    kept = "".join(ch for ch in number if ch.isalnum())[-4:]
    assert "".join(ch for ch in _masked_like(number) if ch.isalnum()) == kept
    assert find_full_number(masked) is False


def test_a_grouped_iban_followed_by_a_word_is_masked_without_the_word():
    text = f"to {_grouped(IBAN, ' ')} EUR 249,00"
    masked, count = mask_full_numbers(text)
    assert count == 1 and masked.endswith(" EUR 249,00") and masked.startswith("to ••••")


def test_every_number_of_a_text_is_masked_and_counted_and_nothing_else_changes():
    text = f"card {VISA}; IBAN {IBAN}; card **** 0000; invoice FA-0137; reference {NO_NETWORK}"
    masked, count = mask_full_numbers(text)
    assert count == 2
    assert masked == text.replace(VISA, _masked_like(VISA)).replace(IBAN, _masked_like(IBAN))


def test_a_text_without_a_full_number_is_returned_unchanged():
    text = f"card **** 0000, reference {NO_NETWORK}, FA-0137, 249,00 EUR"
    assert mask_full_numbers(text) == (text, 0)


@pytest.mark.parametrize("encoding, mask", [("utf-8", "•"), ("cp1252", "•")])
def test_a_text_file_is_masked_and_encoded_again_as_it_was_read(encoding, mask):
    text = f"fecha;tienda;importe;tarjeta\n2026-09-15;Ferretería El Tornillo Feliz;249,00;{VISA}\n"
    data, count = mask_text_file(text.encode(encoding))
    assert count == 1 and data == text.replace(VISA, _masked_like(VISA, mask)).encode(encoding)


def test_a_latin1_text_file_is_masked_with_a_star():
    data = b"\x81 " + f"IBAN {IBAN}".encode("latin-1")             # \x81 is not Windows-1252: read as Latin-1
    masked, count = mask_text_file(data)
    assert count == 1 and masked == b"\x81 " + f"IBAN {_masked_like(IBAN, '*')}".encode("latin-1")


def test_a_text_file_without_a_full_number_is_the_same_bytes():
    data = "Ferretería El Tornillo Feliz;249,00;**** 0000\n".encode("cp1252")
    assert mask_text_file(data) == (data, 0)
