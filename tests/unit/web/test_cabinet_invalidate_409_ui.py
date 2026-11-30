"""Facts S2 · T7: on a 409 the Cabinet shows a short owner-facing message and reloads the list, so a stale row (a merged or
superseded id) does not stay and answer 409 on every retry (a static check of the page source)."""
import re

from tests.unit.web.cabinet_source import cabinet_source


def _english() -> dict:
    body = re.search(r"const LANG_DICT = \{(.*?)\n      \};", cabinet_source(), re.S).group(1)
    block = re.search(r"\n        en: \{(.*?)\n        \},", body, re.S).group(1)
    return dict(re.findall(r'^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)",?$', block, re.M))


def _invalidate_fact_direct():
    page = cabinet_source()
    match = re.search(r"async function invalidateFactDirect\(\) \{.*?\n      \}\n", page, re.S)
    assert match
    return match.group(0)


def test_a_409_shows_the_server_message_closes_the_modal_and_reloads_the_list():
    body = _invalidate_fact_direct()
    branch = body[body.index("res.status === 409"):body.index("if (!res.ok) throw")]

    # The owner-facing text lives in LANG_DICT (shown in the UI language); its English is the same message.
    assert 'showToast(t("toast.fact_changed"), "error")' in branch
    assert _english()["toast.fact_changed"] == "This fact changed in the meantime; the list was reloaded."
    assert "data.error" not in branch  # the server's message is written for the model and stays in the log
    assert "closeModal()" in branch
    assert "await browseInit()" in branch
    assert "return;" in branch


def test_the_409_branch_runs_before_the_generic_error_and_the_row_removal():
    body = _invalidate_fact_direct()

    assert body.index("res.status === 409") < body.index("if (!res.ok) throw") < body.index("allFacts.splice")
    assert "allFacts.splice" not in body[body.index("res.status === 409"):body.index("if (!res.ok) throw")]
