"""test_roster.py - Behaviour of the roster grid and its API errors."""

import inspect
from datetime import date
from unittest.mock import MagicMock

from dashboard.roster_grid import (
    BLANK, CELL_CLASSES, coming_on, grid_rows, order_grids, plain)
from dashboard import roster, roster_dialogs
from dashboard.roster_api import error_message

# Who set an answer, as every entry carries it.
BY = {"updatedBy": "1", "updatedByName": "Joe Bloggs",
      "updatedAt": "2026-09-01T10:00:00Z"}

# A month as API 1.1 returns it: a full day, a half day, a leaver and a blank.
GRID = {
    "month": "2026-11",
    "dates": ["2026-11-07", "2026-11-08"],
    "freezeAt": "2026-10-18",
    "frozen": True,
    "frozenDates": ["2026-11-07", "2026-11-08"],
    "days": {"2026-11-07": {"event": "QVS", "updatedByName": "Sam Reid",
                            "updatedAt": "2026-10-02T19:00:00Z"}},
    "rows": [
        {
            "personId": "1",
            "name": "Joe Bloggs",
            "instructCat": "G1",
            "entries": {
                "2026-11-07": {"status": "Y", "comment": "Late in", **BY},
                "2026-11-08": {"status": "Y", "part": "PM", **BY},
            },
            "pending": {"2026-11-08": {"changeId": "c-1", "toStatus": "N",
                                       "toPart": None, "reason": "Work"}},
        },
        {"personId": "2", "name": "Ann Smith", "instructCat": None,
         "entries": {"2026-11-07": {"status": "C", "comment": "SYE", **BY}}},
        {"personId": "3", "name": "Chris Doyle", "isActive": False,
         "entries": {}, "pending": {}},
    ],
}


def _by_name(rows: list[dict]) -> dict:
    """Index the grid's rows by the name drawn down the side."""
    return {row["name"]: row for row in rows}


def test_coming_counts_every_y_including_half_days():
    """The headcount is what the exec plans the day around."""
    _, _, (coming,) = grid_rows(GRID)
    assert coming["name"] == "Coming"
    # Joe's Y counts on the 7th; Ann's course does not.
    assert coming["2026-11-07"] == "1"
    # Joe's afternoon is still a Y.
    assert coming["2026-11-08"] == "1"


def test_cells_show_the_answer_and_mark_comments_and_waiting_changes():
    """Half days read AM or PM, blanks a dash, and a waiting change is marked."""
    rows = _by_name(grid_rows(GRID)[0])
    joe, ann = rows["Joe Bloggs"], rows["Ann Smith"]

    assert joe["2026-11-07"] == "Y"
    assert "has-comment" in joe["2026-11-07|cls"]
    assert "Late in" in joe["2026-11-07|tip"]

    # The cell keeps today's answer and flags the one asked for.
    assert joe["2026-11-08"] == "PM"
    assert "has-pending to-N" in joe["2026-11-08|cls"]
    assert "Waiting for approval: N" in joe["2026-11-08|tip"]

    assert ann["2026-11-07|cls"].split()[:2] == ["ans", "s-c"]
    assert ann["2026-11-08"] == BLANK
    # A member's comment shows as words, never as a link or outside image.
    assert plain("![x](http://a.b/p.png)") == r"!\[x](http://a.b/p.png)"


def test_changes_after_the_freeze_are_marked_until_acknowledged():
    """The bar and hover name what is still to see, then who saw it and when."""
    seen = {"acknowledgedByName": "Sam Reid", "acknowledgedAt": "2026-12-05T13:20:00Z"}
    entries = {"2026-11-07": {"status": "Y", "afterFreeze": True, **BY},
               "2026-11-08": {"status": "N", "afterFreeze": True, **BY, **seen}}
    grid = {**GRID, "rows": [{"personId": "1", "name": "Joe", "entries": entries}]}
    joe = grid_rows(grid)[0][0]

    assert "unseen" in joe["2026-11-07|cls"]
    assert set(joe["2026-11-07|cls"].split()) <= set(CELL_CLASSES)
    assert "not yet acknowledged" in joe["2026-11-07|tip"]
    assert "unseen" not in joe["2026-11-08|cls"]
    assert "Acknowledged by Sam Reid, 5 Dec 13:20" in joe["2026-11-08|tip"]


def test_admins_acknowledge_the_answer_they_saw(monkeypatch):
    """Acknowledge posts the cell's updatedAt; members get no button."""
    entries = {"2026-11-07": {"status": "Y", "afterFreeze": True, **BY}}
    grid = {**GRID, "rows": [{"personId": "1", "name": "Joe", "entries": entries}]}
    fake_st, save = MagicMock(), MagicMock()
    fake_st.button.return_value = True
    monkeypatch.setattr(roster_dialogs, "st", fake_st)
    monkeypatch.setattr(roster_dialogs, "save", save)
    monkeypatch.setattr(roster_dialogs, "can_edit", lambda _: False)
    monkeypatch.setattr(roster_dialogs, "signed_in", lambda: True)
    dialog = inspect.unwrap(roster_dialogs.answer_dialog)

    monkeypatch.setattr(roster_dialogs, "is_admin", lambda: False)
    dialog("sq", grid, "1", "2026-11-07")
    save.assert_not_called()

    monkeypatch.setattr(roster_dialogs, "is_admin", lambda: True)
    dialog("sq", grid, "1", "2026-11-07")
    save.assert_called_once_with(
        "sq", "POST", "/roster/people/1/days/2026-11-07/acknowledge",
        {"updatedAt": BY["updatedAt"]}, "Acknowledged")


def test_answers_send_a_check_by_date_only_when_given(monkeypatch):
    """A picked or cleared date goes up; otherwise the API keeps the saved one."""
    write = MagicMock(return_value={"applied": True})
    monkeypatch.setattr(roster_dialogs, "write", write)

    roster_dialogs.put_answer("sq", "1", "2026-11-07", "TBC", "")
    roster_dialogs.put_answer("sq", "1", "2026-11-07", "TBC", "", date(2026, 11, 1))
    roster_dialogs.put_answer("sq", "1", "2026-11-07", "TBC", "", None)

    bodies = [c.args[3] for c in write.call_args_list]
    assert "checkBy" not in bodies[0]
    assert bodies[1]["checkBy"] == "2026-11-01"
    assert bodies[2]["checkBy"] is None


def test_the_dialog_sends_a_tbc_date_only_when_it_changed(monkeypatch):
    """Saving with the saved date untouched leaves it out, so it cannot undo another."""
    entries = {"2026-11-07": {"status": "TBC", "checkBy": "2026-11-01", **BY}}
    grid = {**GRID, "frozenDates": [],
            "rows": [{"personId": "1", "name": "Joe", "entries": entries}]}
    fake_st, put = MagicMock(), MagicMock(return_value="Saved")
    fake_st.segmented_control.return_value = "TBC"
    fake_st.text_input.return_value = ""
    fake_st.button.return_value = True
    monkeypatch.setattr(roster_dialogs, "st", fake_st)
    monkeypatch.setattr(roster_dialogs, "put_answer", put)
    monkeypatch.setattr(roster_dialogs, "flash", MagicMock())
    monkeypatch.setattr(roster_dialogs, "can_edit", lambda _: True)
    monkeypatch.setattr(roster_dialogs, "is_admin", lambda: False)
    dialog = inspect.unwrap(roster_dialogs.answer_dialog)

    for picked in (date(2026, 11, 1), date(2026, 11, 3)):
        monkeypatch.setattr(roster_dialogs, "check_by_box", lambda *_, p=picked: p)
        dialog("sq", grid, "1", "2026-11-07")

    assert [c.args[-1] for c in put.call_args_list] == [..., date(2026, 11, 3)]


def test_your_dates_sends_a_tbc_date_only_when_the_box_changed(monkeypatch):
    """A comment edit keeps the saved date, a pick sends it, other rows get no box."""
    entries = {"2026-11-07": {"status": "TBC", "checkBy": "2026-11-01", **BY},
               "2026-11-08": {"status": "Y", **BY}}
    grid = {**GRID, "frozenDates": [],
            "rows": [{"personId": "1", "name": "Joe", "entries": entries}]}
    fake_st, put = MagicMock(), MagicMock(return_value="Saved")
    monkeypatch.setattr(roster, "st", fake_st)
    monkeypatch.setattr(roster, "put_answer", put)
    monkeypatch.setattr(roster, "flash", MagicMock())
    monkeypatch.setattr(roster, "is_admin", lambda: False)

    def tap(day, new_check_by=False, **fields):
        fake_st.session_state = {"roster_me": {"personId": "1"}} | {
            f"yd_{name}_{day}": value for name, value in fields.items()}
        roster._tap("sq", grid, day, new_check_by)
        return fake_st.session_state

    first = tap("2026-11-07", status="TBC", comment="Ask work")
    tap("2026-11-07", True, status="TBC", comment="", check=date(2026, 11, 3))
    # A date left over from when this row was TBC
    last = tap("2026-11-08", status="N", comment="", check=date(2026, 11, 1))

    assert [c.args[-1] for c in put.call_args_list] == [..., date(2026, 11, 3), ...]
    assert first["yd_check_2026-11-07"] == date(2026, 11, 1)
    assert "yd_check_2026-11-08" not in last


def test_picking_a_day_keeps_only_y_and_tbc():
    """Y, half days and TBC stay for the day picked; C and blanks go."""
    maybe = {
        "personId": "4",
        "name": "Pat Lee",
        "entries": {"2026-11-08": {"status": "TBC", **BY}},
    }
    grid = {**GRID, "rows": GRID["rows"] + [maybe]}
    assert [p["name"] for p in coming_on(grid, "2026-11-07")["rows"]] == ["Joe Bloggs"]
    on_8th = coming_on(grid, "2026-11-08")
    assert [p["name"] for p in on_8th["rows"]] == ["Joe Bloggs", "Pat Lee"]
    assert on_8th["dates"] == GRID["dates"]


def test_note_rows_sit_on_top_and_leavers_are_tagged():
    """The three note boxes head the grid, and a leaver still draws, tagged."""
    rows, top, _ = grid_rows(GRID)
    assert [r["name"] for r in top] == [
        "Visiting / event", "Accommodation", "GS Attending"]
    assert top[0]["2026-11-07"] == "QVS"
    assert _by_name(rows)["Chris Doyle"]["name|cls"] == "left"
    # A note can never reach AgGrid as code it would run.
    split = "::JSC::JSCODE::ODE::"
    sly = {**GRID, "days": {"2026-11-07": {"event": f"{split}alert(1){split}"}}}
    note = grid_rows(sly)[1][0]
    assert "::JSCODE::" not in note["2026-11-07"] + note["2026-11-07|tip"]


def test_every_cell_class_has_a_rule():
    """Every colour and mark a cell can have shows, and goes again when it should."""
    rows, top, bottom = grid_rows(GRID)
    used = {cls for row in rows + top + bottom
            for field, value in row.items() if field.endswith("|cls")
            for cls in value.split()}
    assert used <= set(CELL_CLASSES)


def test_grid_without_newer_fields_still_draws():
    """A backend without note rows or change requests still gives a grid."""
    old = {**GRID, "rows": [{"personId": "1", "name": "Joe Bloggs",
                             "entries": {}}]}
    del old["days"]
    rows, top, _ = grid_rows(old)
    assert rows[0]["2026-11-07"] == BLANK
    assert top[0]["2026-11-07"] == ""


def test_grids_run_in_date_order_and_open_on_the_current_one():
    """A course across a month end sits between months, and old ones stay."""
    course = {"courseId": "k1", "title": "Summer Course 1",
              "firstDate": "2026-07-27", "lastDate": "2026-08-05"}
    grids, start = order_grids(["2026-08", "2026-06", "2026-07"], [course],
                               today=date(2026, 7, 30))
    assert [g["title"] for g in grids] == [
        "June 2026", "July 2026", "Summer Course 1", "August 2026"]
    # July is still running on the 30th, so the page opens there.
    assert grids[start]["title"] == "July 2026"


def test_api_errors_read_as_plain_words():
    """A missing backend route or a validation list never reaches the page raw."""
    assert error_message("Not Found", 404) == "Not available yet."
    assert error_message("Method Not Allowed", 405) == "Not available yet."
    assert error_message("No such month", 404) == "No such month"
    assert error_message([{"msg": "C needs a comment"}], 422) == "C needs a comment"
