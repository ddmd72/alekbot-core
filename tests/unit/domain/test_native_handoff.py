"""The native sign-in handoff's values (NATIVE_CALL_APP_RFC §5.2): PKCE S256 (RFC 7636), the accepted forms of a
challenge and a verifier, the code's lifetime and the app's callback."""
import pytest

from src.domain.native_handoff import (NATIVE_APP_CALLBACK, NATIVE_CODE_TTL_S, pkce_s256, valid_pkce_challenge,
                                       valid_pkce_verifier)


def test_s256_matches_the_rfc_7636_appendix_b_vector():
    assert pkce_s256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.mark.parametrize("value, ok", [("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", True), ("A" * 42, False),
                                       ("A" * 44, False), ("A" * 42 + "=", False), (None, False)])
def test_a_challenge_is_43_base64url_characters(value, ok):
    assert valid_pkce_challenge(value) is ok


@pytest.mark.parametrize("value, ok", [("a" * 43, True), ("a" * 128, True), ("a" * 42, False), ("a" * 129, False),
                                       ("a" * 42 + " ", False), ("a.b_c~d-" * 6, True), (b"a" * 43, False)])
def test_a_verifier_is_43_to_128_unreserved_characters(value, ok):
    assert valid_pkce_verifier(value) is ok


def test_the_code_lives_a_minute_and_the_callback_is_a_custom_scheme():
    assert NATIVE_CODE_TTL_S == 60 and NATIVE_APP_CALLBACK.split("://")[0] not in ("http", "https")
