from datetime import date

from visit_plan import VisitPlan
from visits import upcoming, visit_dates


def test_returns_to_thirtieth_after_february():
    plan = VisitPlan(date(2025, 1, 30), 4)
    assert visit_dates(plan) == [
        date(2025, 1, 30),
        date(2025, 2, 28),
        date(2025, 3, 30),
        date(2025, 4, 30),
    ]


def test_leap_year_february():
    plan = VisitPlan(date(2023, 12, 31), 4)
    assert visit_dates(plan) == [
        date(2023, 12, 31),
        date(2024, 1, 31),
        date(2024, 2, 29),
        date(2024, 3, 31),
    ]


def test_repeated_short_months():
    plan = VisitPlan(date(2026, 7, 31), 6)
    assert [day.day for day in visit_dates(plan)] == [31, 31, 30, 31, 30, 31]


def test_filter_uses_restored_day():
    plan = VisitPlan(date(2024, 2, 29), 14)
    assert upcoming(plan, date(2025, 2, 28)) == [date(2025, 2, 28), date(2025, 3, 29)]
