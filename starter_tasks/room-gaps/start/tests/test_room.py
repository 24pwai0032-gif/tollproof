from free_room import free_times
from time_span import Span


def test_empty_room():
    assert free_times(Span(540, 600), []) == [Span(540, 600)]


def test_returns_gaps_in_order_without_moving_meetings():
    bookings = [Span(80, 90), Span(20, 60)]
    assert free_times(Span(10, 100), bookings) == [Span(10, 20), Span(60, 80), Span(90, 100)]
    assert bookings == [Span(80, 90), Span(20, 60)]


def test_touching_bookings_fill_window():
    assert free_times(Span(0, 30), [Span(0, 15), Span(15, 30)]) == []


def test_exact_minimum_counts():
    result = free_times(Span(0, 60), [Span(14, 45)], minimum=15)
    assert result == [Span(45, 60)]
