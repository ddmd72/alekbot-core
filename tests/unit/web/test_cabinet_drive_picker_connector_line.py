"""The bot-scope folder picker tells what the drive connector reads (a separate, narrower set), and chips of the same
name show their parent. Runs the page's picker functions under node over the harness of test_cabinet_drive_redesign."""
import json

from tests.unit.web.test_cabinet_drive_redesign import LISTING, _HTML, _dicts, LANGS, _row, _run, node

REAL_LINE = 't = (k) => (k === "drive.pk_connector_line" ? "reads {v}" : "T:" + k);\n'


def _foot(row: dict, purpose: str = "scope", after: str = "") -> dict:
    data = {"connections": [row], "add_kinds": [], "dr_copy": None}
    script = (LISTING + REAL_LINE + "driveData = " + json.dumps(data) + f';\nawait openDrivePicker("c1", "{purpose}");\n' + after
              + "\nprocess.stdout.write(JSON.stringify({ foot: els['drive-pk-foot'].innerHTML,"
                " picker: driveUiOf('c1').picker ? driveUiOf('c1').picker.purpose : null }));")
    return _run(script)


@node
def test_scope_picker_names_the_connector_access_with_a_change_link():
    whole = _row(connector_access={"mode": "whole", "folders": []})
    nothing = _row()
    many = _row(connector_access={"mode": "folders", "folders": [{"id": "f-a", "path": "Reports"}]})
    assert "reads <strong>T:drive.connector_whole</strong>" in _foot(whole)["foot"]
    assert "reads <strong>T:drive.connector_nothing</strong>" in _foot(nothing)["foot"]
    out = _foot(many)["foot"]
    assert "reads <strong>T:drive.connector_n</strong>" in out
    assert "changeDriveConnectorFromPicker('c1')" in out


@node
def test_connector_picker_has_no_connector_line():
    assert "pk_connector_line" not in _foot(_row(), purpose="connector")["foot"]


@node
def test_change_link_closes_the_scope_picker_and_opens_the_connector_one():
    out = _foot(_row(), after='await changeDriveConnectorFromPicker("c1");')
    assert out["picker"] == "connector"


@node
def test_same_name_chips_show_their_parent_and_unique_ones_do_not():
    out = _run(
        'process.stdout.write(JSON.stringify({ labels: driveChipLabels(['
        '{ id: "1", path: "Reports/2026" }, { id: "2", path: "Archive/2026" }, { id: "3", path: "Reports" },'
        '{ id: "4", path: "" }, { id: "5", path: "2026" }]) }));')
    assert out["labels"] == ["Reports/2026", "Archive/2026", "Reports", "4", "2026"]


def test_every_language_has_the_new_strings_and_the_placeholder():
    _, dicts = _dicts()
    for lang in LANGS:
        assert "{v}" in dicts[lang]["drive.pk_connector_line"], lang
        assert dicts[lang]["drive.pk_connector_change"], lang
    assert "driveChipLabels(p.sel)" in _HTML
