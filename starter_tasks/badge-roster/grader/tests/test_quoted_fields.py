from badges import Attendee
from roster_file import read_roster


def test_comma_in_each_column(tmp_path):
    path = tmp_path / "names.csv"
    path.write_text('name,team\n" Díaz, Kai ","Arts, East"\n', encoding="utf-8")
    assert read_roster(path) == [Attendee("Díaz, Kai", "Arts, East")]


def test_doubled_quotes(tmp_path):
    path = tmp_path / "nicknames.csv"
    path.write_text('name,team\n"Sam ""Ace"" Hall",B\n', encoding="utf-8")
    assert read_roster(path) == [Attendee('Sam "Ace" Hall', "B")]


def test_line_breaks_within_one_record(tmp_path):
    path = tmp_path / "groups.csv"
    path.write_bytes(b'name,team\nBo,"East\n\nWest"\n\nJo,South\n')
    assert read_roster(path) == [Attendee("Bo", "East\n\nWest"), Attendee("Jo", "South")]


def test_quoted_header_and_empty_field(tmp_path):
    path = tmp_path / "teams.csv"
    path.write_bytes(b'"name","team"\r\n"Jo",""\r\n')
    assert read_roster(path) == [Attendee("Jo", "")]
