from elevation import Reading, fill_gaps


def profile_points(samples: list[Reading]) -> list[tuple[int, float]]:
    """Place a marker at each available height along the trail."""
    points = []
    for distance, height in enumerate(fill_gaps(samples)):
        if height is not None:
            points.append((distance, height))
    return points
