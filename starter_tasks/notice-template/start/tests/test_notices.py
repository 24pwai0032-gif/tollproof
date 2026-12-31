from bulletin import Notice
from notice_text import render


def test_known_and_unknown_fields():
    message = render("Welcome {first_name} to {city}", {"first_name": "Pat"})
    assert message == "Welcome Pat to {city}"


def test_repeat_and_empty_value():
    assert render("{item}/{item}{extra}", {"item": "map", "extra": ""}) == "map/map"


def test_plain_text():
    assert render("Gates open", {}) == "Gates open"


def test_both_parts_of_notice():
    notice = Notice("Hi {name}", "Meet at {time}")
    assert notice.lines({"name": "Mo", "time": "noon"}) == ["Hi Mo", "Meet at noon"]
