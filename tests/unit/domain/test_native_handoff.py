"""The native sign-in handoff's values (NATIVE_CALL_APP_RFC §5.2): PKCE S256 (RFC 7636), the accepted forms of a
challenge and a verifier, the code's lifetime and the app's https callback on the sign-in host."""
import pytest

from src.domain.native_handoff import (NATIVE_APP_CALLBACK_PATH, NATIVE_CODE_TTL_S, native_app_callback, pkce_s256,
                                       valid_pkce_challenge, valid_pkce_verifier)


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


def test_the_code_lives_a_minute():
    assert NATIVE_CODE_TTL_S == 60


@pytest.mark.parametrize("redirect_uri, callback", [
    ("https://alek.example.com/auth/callback", "https://alek.example.com/auth/native/done"),
    ("https://alek.example.com:8443/auth/callback?x=1", "https://alek.example.com:8443/auth/native/done"),
    ("http://localhost:8080/auth/callback", "https://localhost:8080/auth/native/done")])
def test_the_callback_is_https_on_the_sign_in_host(redirect_uri, callback):
    assert native_app_callback(redirect_uri) == callback and NATIVE_APP_CALLBACK_PATH == "/auth/native/done"


@pytest.mark.parametrize("redirect_uri", ["", "/auth/callback", "urn:example:callback"])
def test_a_sign_in_uri_without_a_host_has_no_callback(redirect_uri):
    with pytest.raises(ValueError):
        native_app_callback(redirect_uri)
