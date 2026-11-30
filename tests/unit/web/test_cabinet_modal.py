"""The shared modal (renderModal / closeModal of cabinet-sections.js) run under node on a minimal fake DOM with timers
driven by hand. A close that opens the next dialog (the passphrase dialog closing into the restore choice) used to lose
the new dialog: closeModal's delayed wipe emptied the whole container 300 ms later. The wipe now removes only the overlay
it closed. The layout rules of the dialogs are source-text checks (no pixel claims)."""
import json
import re
import shutil
import subprocess

import pytest

from tests.unit.web.cabinet_source import STATIC, cabinet_source

SECTIONS = (STATIC / "cabinet-sections.js").read_text(encoding="utf-8")
pytestmark_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

FAKE_DOM = """
const timers = []; let now = 0;
global.setTimeout = (fn, ms) => { timers.push({ fn, at: now + ms }); };
const advance = (ms) => { now += ms; for (const t of timers.filter((x) => x.at <= now)) { timers.splice(timers.indexOf(t), 1); t.fn(); } };
function overlay(id) {
  const o = { id, isConnected: true, visible: false,
    classList: { add: (c) => { if (c === "visible") o.visible = true; }, remove: (c) => { if (c === "visible") o.visible = false; } },
    remove() { o.isConnected = false; if (container.child === o) container.child = null; } };
  return o;
}
const container = { child: null, set innerHTML(html) {
  if (this.child) this.child.isConnected = false;
  const m = /id="([^"]+)-overlay"/.exec(html); this.child = m ? overlay(m[1]) : null; }, get innerHTML() { return this.child ? "<div>" : ""; } };
const document = { getElementById: () => container, addEventListener() {}, removeEventListener() {},
  querySelector: () => (container.child && container.child.isConnected ? container.child : null) };
const state = () => ({ id: container.child && container.child.id, visible: !!(container.child && container.child.visible),
                       empty: container.innerHTML === "" });
"""


def run(source: str, body: str):
    start, end = source.index("function renderModal"), source.index("function showToast")
    script = FAKE_DOM + source[start:end] + f"\nprocess.stdout.write(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytestmark_node
def test_a_dialog_rendered_while_the_old_one_closes_is_not_wiped_by_the_old_timer():
    out = run(SECTIONS, """
renderModal("a", "A", "", ""); advance(20); closeModal(); renderModal("b", "B", "", ""); advance(20); advance(500);
return state();""")
    assert out == {"id": "b", "visible": True, "empty": False}


@pytestmark_node
def test_a_close_with_nothing_rendered_after_it_empties_the_container_as_before():
    out = run(SECTIONS, """
renderModal("a", "A", "", ""); advance(20); closeModal();
const during = state(); advance(500);
return { during, after: state() };""")
    assert out["during"]["visible"] is False and out["during"]["id"] == "a"       # closing animation still runs
    assert out["after"]["empty"] is True


@pytestmark_node
def test_closing_and_reopening_the_same_id_ends_visible():
    out = run(SECTIONS, """
renderModal("pin", "A", "", ""); advance(20); closeModal(); renderModal("pin", "A", "", ""); advance(20); advance(500);
return state();""")
    assert out == {"id": "pin", "visible": True, "empty": False}


@pytestmark_node
def test_the_test_would_fail_on_the_old_wipe():
    old = SECTIONS.replace("if (overlay.isConnected) overlay.remove();", 'document.getElementById("modal-container").innerHTML = "";')
    out = run(old, """
renderModal("a", "A", "", ""); advance(20); closeModal(); renderModal("b", "B", "", ""); advance(20); advance(500);
return state();""")
    assert out["empty"] is True


# ── layout: what a source text can honestly pin ─────────────────────────────────────────────────────────────────────
_SRC = cabinet_source()
_CSS = (STATIC / "cabinet.css").read_text(encoding="utf-8")


def test_the_export_dialog_stacks_its_actions_primary_first_in_a_column():
    dialog = _SRC[_SRC.index("function askExportPassphrase"):_SRC.index("function exportPassphraseChanged")]
    footer = dialog[dialog.index('<div class="c-btns c-btns-col">'):]
    assert footer.index("c-pri") < footer.index("c-sec") < footer.index("c-lnk")
    assert re.search(r"\.c-btns-col\s*\{[^}]*flex-direction:\s*column", _CSS)


def test_the_modal_body_scrolls_inside_the_viewport_and_header_and_footer_stay():
    dialog = re.search(r"\.modal-dialog\s*\{([^}]*)\}", _CSS).group(1)
    assert "max-height" in dialog and "flex-direction: column" in dialog
    assert "overflow-y: auto" in re.search(r"\.modal-body\s*\{([^}]*)\}", _CSS).group(1)
    assert "flex: none" in re.search(r"\.modal-footer\s*\{([^}]*)\}", _CSS).group(1)


def test_the_restore_choice_rows_sit_in_the_spaced_option_list_and_the_date_follows_the_ui_language():
    choice = _SRC[_SRC.index("function restoreChoiceRow"):_SRC.index("function pickedImportParts")]
    assert '<div class="c-radios">${rows.join("")}</div>' in choice and 'class="c-radio"' in choice
    assert "toLocaleDateString(_currentLang," in choice and "toLocaleDateString()" not in choice
