from print_job import job_settings, preview
from print_presets import for_paper


def test_override_one_margin():
    patch = {"paper": {"margins": {"left": 5}}}
    result = job_settings(for_paper("A4"), patch)
    assert preview("A4", patch) == "A4 with 5 and 10 mm margins"
    assert result["paper"] == {"size": "A4", "margins": {"left": 5, "right": 10}}


def test_empty_section_keeps_defaults():
    base = {"a": {"b": [1], "c": True}, "d": 2}
    assert job_settings(base, {"a": {}}) == {"a": {"b": [1], "c": True}, "d": 2}


def test_change_types_while_keeping_siblings():
    base = {"tray": {"manual": False, "mode": {"id": 2}, "label": "A", "keep": 1}}
    patch = {"tray": {"manual": {"on": True}, "mode": None, "label": False}}
    result = job_settings(base, patch)
    assert result == {"tray": {"manual": {"on": True}, "mode": None, "label": False, "keep": 1}}
    assert base["tray"] == {"manual": False, "mode": {"id": 2}, "label": "A", "keep": 1}
    assert patch == {"tray": {"manual": {"on": True}, "mode": None, "label": False}}


def test_no_shared_mutable_values():
    base = {"paper": {"sizes": ["A5"]}, "pages": [4]}
    patch = {"pages": [1], "notes": [{"text": "proof"}]}
    result = job_settings(base, patch)
    result["paper"]["sizes"].append("A3")
    result["pages"].append(3)
    result["notes"][0]["text"] = "final"
    assert base == {"paper": {"sizes": ["A5"]}, "pages": [4]}
    assert patch == {"pages": [1], "notes": [{"text": "proof"}]}
