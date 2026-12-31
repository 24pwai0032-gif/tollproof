from free_room import free_times
from time_span import Span


def test_meeting_inside_another():
    bookings = [Span(35, 40), Span(20, 70), Span(75, 90)]
    assert free_times(Span(0, 90), bookings) == [Span(0, 20), Span(70, 75)]
    assert bookings == [Span(35, 40), Span(20, 70), Span(75, 90)]


def test_ignore_bookings_outside_window():
    bookings = [Span(100, 150), Span(0, 10), Span(20, 30), Span(90, 100)]
    assert free_times(Span(30, 90), bookings) == [Span(30, 90)]


def test_overlap_chain_with_short_gap():
    bookings = [Span(60, 80), Span(20, 55), Span(0, 25), Span(35, 40), Span(70, 120)]
    assert free_times(Span(10, 100), bookings, minimum=6) == []


def test_same_start_and_duplicate_bookings():
    bookings = [Span(25, 65), Span(25, 35), Span(25, 35)]
    assert free_times(Span(20, 90), bookings) == [Span(20, 25), Span(65, 90)]
