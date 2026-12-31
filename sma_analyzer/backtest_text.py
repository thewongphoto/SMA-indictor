"""Labels and signed figures for the equal-budget backtest."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from .policy import CALENDAR_DAYS_PER_YEAR


def backtest_span(data, report, dates):
    """'Nov 2023 – Nov 2026' for real dates; simulated data has no calendar."""
    if dates:
        start, end = (date.fromisoformat(dates[index]) for index in (report.start, report.end))
        return f"{start:%b %Y} – {end:%b %Y}"
    years = (report.end - report.start + 1)/252
    return f"{years:.1f} simulated years"


def _sign(rounded):
    """A rounded tie has no sign, including negative zero."""
    return "+" if rounded > 0 else "−" if rounded < 0 else ""


def dollars(value, *, signed=False):
    if value is None:
        return "—"
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = _sign(rounded) if signed or rounded < 0 else ""
    return f"{sign}${abs(rounded):,.2f}"


def signed_percent(value):
    if value is None:
        return "—"
    rounded = Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{_sign(rounded)}{abs(rounded):.1f}%"


def calendar_years(report, dates):
    if dates:
        return (date.fromisoformat(dates[report.end]) - date.fromisoformat(dates[report.start])).days/CALENDAR_DAYS_PER_YEAR
    return (report.end - report.start + 1)/252
