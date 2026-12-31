from bulletin import Notice
from notice_text import render


def test_never_expand_inserted_fields():
    fields = {"a": "{b} and {c}", "b": "B", "c": "C"}
    for values in (fields, dict(reversed(fields.items()))):
        assert render("{a}/{b}", values) == "{b} and {c}/B"


def test_escape_without_any_fields():
    assert render("Use {{first_name}} or {{nick}}", {}) == "Use {first_name} or {nick}"


def test_literal_and_active_placeholders_side_by_side():
    assert render("{{id}}{id}{{{id}}}{extra}", {"id": "7"}) == "{id}7{7}{extra}"


def test_escapes_apply_only_to_template():
    notice = Notice("{{title}}", "{title} {code}")
    fields = {"title": "{{code}}", "code": "Q"}
    assert notice.lines(fields) == ["{title}", "{{code}} Q"]
