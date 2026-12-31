from print_presets import for_paper


def job_settings(defaults: dict, overrides: dict) -> dict:
    settings = defaults.copy()
    settings.update(overrides)
    return settings


def preview(size: str, overrides: dict) -> str:
    settings = job_settings(for_paper(size), overrides)
    paper = settings["paper"]
    margins = paper["margins"]
    return f"{paper['size']} with {margins['left']} and {margins['right']} mm margins"
