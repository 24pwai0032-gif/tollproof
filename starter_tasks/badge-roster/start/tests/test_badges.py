import pytest

from badges import Attendee, badge_sheet
from roster_file import read_roster


def test_prints_in_file_order(tmp_path):
    path = tmp_path / "guests.csv"
    path.write_text("name,team\n Zoe , Blue \n\nAna,Red\n", encoding="utf-8")
    guests = read_roster(path)
    assert guests == [Attendee("Zoe", "Blue"), Attendee("Ana", "Red")]
    assert badge_sheet(guests) == ["Zoe [Blue]", "Ana [Red]"]


def test_header_only(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("name,team\n", encoding="utf-8")
    assert read_roster(path) == []


def test_requires_header(tmp_path):
    path = tmp_path / "wrong.csv"
    path.write_text("team,name\nGreen,Ana\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_roster(path)


def test_requires_two_columns(tmp_path):
    path = tmp_path / "short.csv"
    for row in ("Pat", "Pat,A,B"):
        path.write_text("name,team\n" + row, encoding="utf-8")
        with pytest.raises(ValueError):
            read_roster(path)
