from print_job import job_settings, preview
from print_presets import for_paper


def test_simple_overrides_and_new_keys():
    base = {"copies": 2, "color": True}
    assert job_settings(base, {"copies": 4, "duplex": True}) == {
        "copies": 4,
        "color": True,
        "duplex": True,
    }
    assert base == {"copies": 2, "color": True}


def test_lists_are_replaced():
    assert job_settings({"pages": [1, 2]}, {"pages": [4]}) == {"pages": [4]}


def test_explicit_empty_values_win():
    assert job_settings({"a": True, "b": 8}, {"a": False, "b": None}) == {"a": False, "b": None}


def test_paper_profile():
    base = for_paper("A4")
    assert job_settings(base, {}) == base
    assert preview("A4", {}) == "A4 with 10 and 10 mm margins"
    assert job_settings({}, {}) == {}
