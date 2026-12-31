from datetime import date

import pytest

from visit_plan import VisitPlan
from visits import upcoming, visit_dates


def test_includes_first_visit_and_crosses_year():
    plan = VisitPlan(date(2025, 12, 19), 3)
    assert visit_dates(plan) == [date(2025, 12, 19), date(2026, 1, 19), date(2026, 2, 19)]


def test_upcoming_includes_cutoff():
    plan = VisitPlan(date(2025, 4, 7), 3)
    assert upcoming(plan, date(2025, 5, 7)) == [date(2025, 5, 7), date(2025, 6, 7)]
    assert upcoming(plan, date(2025, 7, 1)) == []


def test_empty_and_invalid_plans():
    assert visit_dates(VisitPlan(date(2025, 1, 1), 0)) == []
    with pytest.raises(ValueError):
        VisitPlan(date(2025, 1, 1), -1)


def test_february_start_keeps_its_day():
    plan = VisitPlan(date(2025, 2, 28), 2)
    assert visit_dates(plan) == [date(2025, 2, 28), date(2025, 3, 28)]
