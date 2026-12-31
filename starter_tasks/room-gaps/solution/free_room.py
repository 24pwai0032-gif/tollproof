from time_span import Span


def free_times(window: Span, bookings: list[Span], minimum: int = 1) -> list[Span]:
    """Find possible meeting times during opening hours."""
    if minimum < 1:
        raise ValueError("Minimum length must be positive")

    gaps = []
    cursor = window.start
    for meeting in sorted(bookings, key=lambda span: span.start):
        if meeting.start >= window.end:
            break
        if meeting.start - cursor >= minimum:
            gaps.append(Span(cursor, meeting.start))
        cursor = max(cursor, meeting.end)

    if window.end - cursor >= minimum:
        gaps.append(Span(cursor, window.end))
    return gaps
