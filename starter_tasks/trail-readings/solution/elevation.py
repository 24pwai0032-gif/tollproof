Reading = float | None


def fill_gaps(samples: list[Reading], limit: int = 2) -> list[Reading]:
    """Prepare the elevation profile for plotting."""
    if limit < 0:
        raise ValueError("Gap limit cannot be negative")

    result = samples.copy()
    previous = None
    for index, height in enumerate(samples):
        if height is None:
            continue
        if previous is not None:
            gap = index - previous - 1
            if 0 < gap <= limit:
                start = samples[previous]
                step = (height - start) / (gap + 1)
                for pos in range(previous + 1, index):
                    result[pos] = start + step * (pos - previous)
        previous = index
    return result
