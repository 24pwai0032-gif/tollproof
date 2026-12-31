from copy import deepcopy

from print_presets import for_paper


def job_settings(defaults: dict, overrides: dict) -> dict:
    settings = deepcopy(defaults)
    _apply(settings, overrides)
    return settings


def _apply(settings: dict, overrides: dict) -> None:
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(settings.get(key), dict):
            _apply(settings[key], value)
        else:
            settings[key] = deepcopy(value)


def preview(size: str, overrides: dict) -> str:
    settings = job_settings(for_paper(size), overrides)
    paper = settings["paper"]
    margins = paper["margins"]
    return f"{paper['size']} with {margins['left']} and {margins['right']} mm margins"
