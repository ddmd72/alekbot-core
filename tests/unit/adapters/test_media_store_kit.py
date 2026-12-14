"""P11 card C: the real GcsMediaAdapter behind MediaStoragePort, over the shared GCS fake (tests/support/gcs_fake.py,
installed as `google.cloud.storage.Client`, since the adapter builds a client per call). Private writes, the noindex
meta, overwrite, reads, the signing request, and P11-G4-4 (fetch of a missing key)."""
from datetime import timedelta

import google.auth
import google.auth.credentials
import google.auth.exceptions
import pytest
from google.api_core.exceptions import ServiceUnavailable

from src.adapters.gcs_media_adapter import GcsMediaAdapter
from tests.support.gcs_fake import FakeGcs
from tests.support.redelivery_world import require

BUCKET = "media-test"
KEY = "docs/u1/0f6c1a2e-FA-0137.pdf"
ROBOTS = b'<meta name="robots" content="noindex, nofollow">'


def _adapter(monkeypatch, fake: FakeGcs, service_account_email=None) -> GcsMediaAdapter:
    fake.install(monkeypatch)
    return GcsMediaAdapter(BUCKET, service_account_email=service_account_email)


@pytest.fixture
def fake(kit_gcs):
    return kit_gcs(buckets={BUCKET: "plain"})


@pytest.fixture
def store(monkeypatch, fake):
    return _adapter(monkeypatch, fake)


class _KeyCredentials(google.auth.credentials.Signing):
    """A credential that signs locally (a service-account key file)."""

    def sign_bytes(self, message):  # pragma: no cover - the fake blob never signs
        return b""

    @property
    def signer_email(self):
        return "key-sa@example.com"

    @property
    def signer(self):
        return None


class _RuntimeCredentials:
    """Cloud Run metadata credentials: cannot sign locally; refresh resolves the email (no network here)."""

    def __init__(self, email):
        self.service_account_email, self.token = email, "access-token"

    def refresh(self, request):
        pass


async def test_store_returns_the_key_and_stores_privately(fake, store):
    assert await store.store(b"%PDF invoice FA-0137", KEY, "application/pdf") == KEY
    obj = fake.live(BUCKET, KEY)
    assert (obj.data, obj.content_type) == (b"%PDF invoice FA-0137", "application/pdf")
    # The fake refuses make_public, acl and predefined_acl with AssertionError: reaching here means none was asked.
    assert fake.names(BUCKET) == [KEY]


async def test_html_gets_noindex_once(fake, store):
    page = b"<html><HEAD></HEAD><body>Lisbon trip notes</body></html>"
    await store.store(page, "html/u1/trip-notes.html", "text/html; charset=utf-8")
    stored = fake.live(BUCKET, "html/u1/trip-notes.html").data
    assert stored.count(ROBOTS) == 1
    assert stored.startswith(b"<html><HEAD>\n    " + ROBOTS + b"</HEAD>")


async def test_html_without_head_gets_noindex_after_the_html_tag_and_keeps_every_other_byte(fake, store):
    page = b"<html><body><p>x</p></body></html>"
    await store.store(page, "html/u1/page.html", "text/html; charset=utf-8")
    assert fake.live(BUCKET, "html/u1/page.html").data == b"<html>\n    " + ROBOTS + b"<body><p>x</p></body></html>"


async def test_non_html_is_never_rewritten(fake, store):
    text = b"<head></head> as text"
    await store.store(text, "docs/u1/notes.txt", "text/plain")
    assert fake.live(BUCKET, "docs/u1/notes.txt").data == text


async def test_store_overwrites_an_existing_key(fake, store):
    await store.store(b"first", KEY, "application/pdf")
    await store.store(b"second", KEY, "application/pdf")
    assert await store.fetch(KEY) == b"second"
    assert [v.data for v in fake.versions(BUCKET, KEY)] == [b"second"]


async def test_fetch_round_trip(store):
    await store.store(b"email review", "email_review/u1/5d2e-review.html", "text/plain")
    assert await store.fetch("email_review/u1/5d2e-review.html") == b"email review"


async def test_fetch_outage_propagates(fake, store):
    await store.store(b"x", KEY, "application/pdf")
    fake.fail_next("download", ServiceUnavailable("503"))
    with pytest.raises(ServiceUnavailable):
        await store.fetch(KEY)


async def test_store_outage_propagates_and_stores_nothing(fake, store):
    fake.fail_next("upload", ServiceUnavailable("503"))
    with pytest.raises(ServiceUnavailable):
        await store.store(b"x", KEY, "application/pdf")
    assert fake.names(BUCKET) == []


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
async def test_signed_url_with_a_local_signer_needs_no_object(monkeypatch, fake, store):
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_KeyCredentials(), "proj"))
    url = await store.generate_signed_url(KEY, 300)
    assert url
    [request] = fake.signed_urls
    assert (request["name"], request["version"], request["method"], request["expiration"]) == (
        KEY, "v4", "GET", timedelta(seconds=300))
    assert request["service_account_email"] is None and request["access_token"] is None
    assert fake.names(BUCKET) == []                   # the key does not exist


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
async def test_signed_url_with_runtime_credentials_signs_through_iam(monkeypatch, fake, store):
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_RuntimeCredentials("runtime-sa@example.com"), "p"))
    await store.generate_signed_url(KEY, 60)
    [request] = fake.signed_urls
    assert (request["service_account_email"], request["access_token"], request["expiration"]) == (
        "runtime-sa@example.com", "access-token", timedelta(seconds=60))


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
async def test_signed_url_without_ambient_credentials_sends_no_iam_signer(monkeypatch, fake, store):
    """Pins only the signing request. The real client then signs with what it holds, or raises (with no ambient
    credentials `storage.Client()` itself would already have raised: this branch is reachable only when the client
    was built with credentials of its own); the fake client's URL describes nothing real."""
    def no_credentials(*args, **kwargs):
        raise google.auth.exceptions.DefaultCredentialsError("none")

    monkeypatch.setattr(google.auth, "default", no_credentials)
    await store.generate_signed_url(KEY, 60)
    [request] = fake.signed_urls
    assert (request["service_account_email"], request["access_token"], request["expiration"]) == (
        None, None, timedelta(seconds=60))


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
async def test_signed_url_with_an_unknown_signer_is_a_runtime_error(monkeypatch, fake, store):
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_RuntimeCredentials("default"), "proj"))
    with pytest.raises(RuntimeError):
        await store.generate_signed_url(KEY, 60)
    assert fake.signed_urls == []


async def test_fetch_of_a_missing_key_is_file_not_found(store):
    """Delivered documents expire (email_review/ after 5 days, the rest after 30) while history keeps their keys, so
    `open_file` on last week's review takes the generic "fetch failed" branch with an ERROR instead of "expired".
    Flips when `fetch` maps NotFound to FileNotFoundError. Control: test_fetch_round_trip."""
    err = None
    try:
        await store.fetch("email_review/u1/5d2e-review.html")
    except Exception as exc:
        err = exc
    require(err is not None, "fetch of a missing key raised")
    assert isinstance(err, FileNotFoundError)


class _UnresolvedRuntimeCredentials(_RuntimeCredentials):
    """Compute credentials before their first refresh: the email is the "default" placeholder until refresh resolves it."""

    def __init__(self, resolved_email):
        super().__init__("default")
        self._resolved_email = resolved_email

    def refresh(self, request):
        self.service_account_email = self._resolved_email


def _no_ambient_credentials(*args, **kwargs):
    raise google.auth.exceptions.DefaultCredentialsError("none")


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
@pytest.mark.parametrize("default", [lambda *a, **k: (_KeyCredentials(), "proj"), _no_ambient_credentials],
                         ids=["local-signer", "no-ambient-credentials"])
async def test_signed_url_is_the_url_the_client_minted(monkeypatch, fake, store, default):
    monkeypatch.setattr(google.auth, "default", default)
    url = await store.generate_signed_url(KEY, 300)
    [request] = fake.signed_urls
    minted = FakeGcs(buckets={BUCKET: "plain"}).client().bucket(BUCKET).blob(KEY).generate_signed_url(   # deterministic
        request["expiration"], method=request["method"], version=request["version"])
    assert url == minted


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
@pytest.mark.parametrize("override", ["other-sa@example.com", "runtime-sa@example.com"])
async def test_signed_url_with_an_explicit_signer_signs_as_it(monkeypatch, fake, override):
    store = _adapter(monkeypatch, fake, service_account_email=override)
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_RuntimeCredentials("runtime-sa@example.com"), "p"))
    await store.generate_signed_url(KEY, 60)
    [request] = fake.signed_urls
    assert (request["service_account_email"], request["access_token"]) == (override, "access-token")


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
async def test_signed_url_signs_as_the_identity_the_refresh_resolves(monkeypatch, fake, store):
    monkeypatch.setattr(google.auth, "default",
                        lambda *a, **k: (_UnresolvedRuntimeCredentials("runtime-sa@example.com"), "p"))
    await store.generate_signed_url(KEY, 60)
    [request] = fake.signed_urls
    assert request["service_account_email"] == "runtime-sa@example.com"


@pytest.mark.gcs_fake_only("pins the signing request made with stand-in credentials (the fake's signed_urls); "
                           "real signing needs a real credential")
@pytest.mark.parametrize("email", [None, ""])
async def test_signed_url_with_no_runtime_email_is_a_runtime_error(monkeypatch, fake, store, email):
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_RuntimeCredentials(email), "proj"))
    with pytest.raises(RuntimeError):
        await store.generate_signed_url(KEY, 60)
    assert fake.signed_urls == []


async def _stored_html(fake, store, page: bytes) -> bytes:
    await store.store(page, "html/u1/page.html", "text/html; charset=utf-8")
    return fake.live(BUCKET, "html/u1/page.html").data


async def test_a_head_with_attributes_gets_noindex_once(fake, store):
    stored = await _stored_html(
        fake, store, b'<html lang="en"><head lang="en"><title>T</title></head><body><p>x</p></body></html>')
    assert stored.count(ROBOTS) == 1
    assert stored.startswith(b'<html lang="en"><head lang="en">\n    ' + ROBOTS + b"<title>T</title>")


async def test_a_page_without_head_gets_noindex_after_the_html_tag(fake, store):
    stored = await _stored_html(fake, store, b'<!DOCTYPE html><html lang="en"><body><p>x</p></body></html>')
    assert stored.startswith(b'<!DOCTYPE html><html lang="en">\n    ' + ROBOTS + b"<body>")
    assert stored.count(ROBOTS) == 1


async def test_a_header_element_is_not_taken_for_head(fake, store):
    stored = await _stored_html(fake, store, b"<html><body><header>T</header></body></html>")
    assert stored.startswith(b"<html>\n    " + ROBOTS)
    assert b"<header>T</header>" in stored and stored.count(ROBOTS) == 1


async def test_a_doctype_only_page_keeps_the_doctype_first(fake, store):
    stored = await _stored_html(fake, store, b"<!doctype html><p>x</p>")
    assert stored == b"<!doctype html>\n    " + ROBOTS + b"<p>x</p>"


async def test_a_fragment_gets_noindex_first(fake, store):
    stored = await _stored_html(fake, store, b"<p>x</p>")
    assert stored.startswith(ROBOTS) and stored.endswith(b"<p>x</p>")


async def test_a_non_utf8_page_is_stored_with_noindex(fake, store):
    stored = await _stored_html(fake, store, b"<html><head></head><body>caf\xe9</body></html>")
    assert ROBOTS in stored and b"caf\xe9" in stored


async def test_delete_removes_the_object(fake, store):
    await store.store(b"x", KEY, "application/octet-stream")
    await store.delete(KEY)
    assert await store.exists(KEY) is False
    assert fake.names(BUCKET) == []


async def test_delete_of_an_absent_key_succeeds(store):
    await store.delete("owner-inbox/u1/voice_note/never-stored")      # no error: cleanup is idempotent


async def test_a_delete_outage_propagates(fake, store):
    await store.store(b"x", KEY, "application/octet-stream")
    fake.fail_next("delete", ServiceUnavailable("503"))
    with pytest.raises(ServiceUnavailable):
        await store.delete(KEY)
    assert await store.exists(KEY) is True
