"""Versioned consents (decisions/consent_records_and_legal_pages.md): which texts exist, which connector needs which
consent, and when a stored record still counts."""
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.domain.consent import CURRENT_VERSIONS, LEGAL_PAGE_DIGESTS, ConsentKind, ConsentRecord, is_current
from src.domain.user import UserProfile

WHEN = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)


def test_every_kind_has_a_current_version():
    assert set(CURRENT_VERSIONS) == set(ConsentKind)
    assert dict(CURRENT_VERSIONS) == {ConsentKind.TERMS: "2026-12-02", ConsentKind.MAIL: "2026-12-01",
                                      ConsentKind.DRIVE: "2026-12-01"}


@pytest.mark.parametrize("kind", list(ConsentKind))
def test_a_record_counts_only_at_the_current_version_of_its_kind(kind):
    assert is_current(kind, ConsentRecord(CURRENT_VERSIONS[kind], WHEN))
    assert not is_current(kind, ConsentRecord("2026-11-01", WHEN))
    assert not is_current(kind, None)


def test_no_consent_value_is_a_connector_kind():
    assert {kind.value for kind in ConsentKind} == {"terms", "mail", "drive"}


def test_a_profile_round_trips_its_consents_through_a_dump():
    user = UserProfile(user_id="usr-1", consents={"mail": ConsentRecord("2026-12-01", WHEN)})
    again = UserProfile(**user.model_dump())
    assert again.consents == {"mail": ConsentRecord("2026-12-01", WHEN)}
    assert UserProfile(user_id="usr-2").consents == {}


# -- the guard: any change of a legal page is a new consent round (decisions/consent_records_and_legal_pages.md) --------

STATIC = Path(__file__).resolve().parents[3] / "src" / "web" / "static"
FIX = ("Changing a legal page changes what users accepted, so it must open a consent round: in src/domain/consent.py "
       "set CURRENT_VERSIONS[{kind}] to a new id that sorts after the previous one, add that version to LEGAL_PAGE_DIGESTS[{kind}] with the "
       "sha256 of each page ({digests}), show 'Version <date>' on every page of the kind, and never edit the row of a "
       "published version.")


def page_digest(page: str) -> str:
    return hashlib.sha256((STATIC / page).read_bytes()).hexdigest()


def how_to_fix(kind: ConsentKind) -> str:
    pages = sorted(next(iter(LEGAL_PAGE_DIGESTS[kind].values())))
    return FIX.format(kind=kind.name, digests=", ".join(f"{p}: {page_digest(p)}" for p in pages))


@pytest.mark.parametrize("kind", list(LEGAL_PAGE_DIGESTS))
def test_the_legal_pages_are_byte_equal_to_the_row_of_the_current_version(kind):
    versions = LEGAL_PAGE_DIGESTS[kind]
    current = CURRENT_VERSIONS[kind]
    assert max(versions) == current, how_to_fix(kind)
    for page, recorded in versions[current].items():
        assert page_digest(page) == recorded, (f"{page} changed without a new {kind.value} consent version. "
                                               + how_to_fix(kind))


@pytest.mark.parametrize("kind", list(LEGAL_PAGE_DIGESTS))
def test_every_legal_page_shows_the_current_version_of_its_consent(kind):
    current = CURRENT_VERSIONS[kind]
    for page in LEGAL_PAGE_DIGESTS[kind][current]:
        shown = re.findall(r'<p class="meta">Version (\d{4}-\d{2}-\d{2}) ', (STATIC / page).read_text(encoding="utf-8"))
        assert shown == [current], f"{page} shows {shown}; the {kind.value} consent is at {current}. " + how_to_fix(kind)


@pytest.mark.parametrize("kind", list(LEGAL_PAGE_DIGESTS))
def test_every_version_records_the_same_pages_and_a_page_never_has_the_same_bytes_at_two_versions(kind):
    versions = LEGAL_PAGE_DIGESTS[kind]
    assert len({frozenset(row) for row in versions.values()}) == 1
    for page in next(iter(versions.values())):
        digests = [row[page] for row in versions.values()]
        assert len(set(digests)) == len(digests), f"{page}: a version row repeats another's bytes"


def test_the_terms_consent_is_the_privacy_policy_and_the_terms_of_use():
    assert set(LEGAL_PAGE_DIGESTS) == {ConsentKind.TERMS}
    assert set(LEGAL_PAGE_DIGESTS[ConsentKind.TERMS][CURRENT_VERSIONS[ConsentKind.TERMS]]) == {"privacy.html",
                                                                                              "terms.html"}


# The rows of published versions, copied here so that rewriting one in src/domain/consent.py (a page edited and its
# current row's digest replaced, with no new version) fails: a published row is never edited. A version is added to
# this table once it is published; at most one version (the newest, not yet published) may be missing from it.
PUBLISHED = {
    ConsentKind.TERMS: {
        "2026-12-01": {"privacy.html": "01e89bc4877089c6ac084fad1e8b42480d08c70ccdca82a404cbd944a3f517fe",
                       "terms.html": "9c1c33902ad14e2076abefc8869b5522a733a5114ae480b392b0537c00b01473"},
        "2026-12-02": {"privacy.html": "3f0bff9fdccf6cac06927e6bda3c255027c5b01b30233b64eb606ce45089ec90",
                       "terms.html": "10136cb1bea3e033f13ebf00143156dddd7b171d4b50c0bf0dcca3ad47d9b27a"},
    },
}


@pytest.mark.parametrize("kind", list(LEGAL_PAGE_DIGESTS))
def test_a_published_version_row_is_never_rewritten(kind):
    rows, published = LEGAL_PAGE_DIGESTS[kind], PUBLISHED[kind]
    for version, digests in published.items():
        assert dict(rows.get(version, {})) == digests, (
            f"the {kind.value} row of the published version {version} was edited or removed. " + how_to_fix(kind))
    unpublished = set(rows) - set(published)
    assert len(unpublished) <= 1 and all(v > max(published) for v in unpublished), (
        f"{sorted(unpublished)}: add each published {kind.value} version's row to PUBLISHED in this file")
