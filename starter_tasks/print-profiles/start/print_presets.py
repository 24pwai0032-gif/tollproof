def for_paper(size: str) -> dict:
    """Standard options shared by all jobs on this paper size."""
    return {
        "paper": {
            "size": size,
            "margins": {"left": 10, "right": 10},
        },
        "pages": [],
        "duplex": False,
        "copies": 1,
    }
