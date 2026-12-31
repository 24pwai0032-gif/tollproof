from calendar import monthrange
from datetime import date

from visit_plan import VisitPlan


def _next_month(current: date, day: int) -> date:
    year = current.year
    month = current.month + 1
    if month > 12:
        year += 1
        month = 1
    last_day = monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def visit_dates(plan: VisitPlan) -> list[date]:
    dates = []
    for index in range(plan.count):
        if index == 0:
            dates.append(plan.first)
        else:
            dates.append(_next_month(dates[-1], plan.first.day))
    return dates


def upcoming(plan: VisitPlan, cutoff: date) -> list[date]:
    return [day for day in visit_dates(plan) if day >= cutoff]
