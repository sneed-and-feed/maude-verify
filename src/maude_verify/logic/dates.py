"""Date-interval lifting and sentinel date classification for MAUDE records."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

from maude_verify.config import SENTINEL_DATES

EPOCH = date(1900, 1, 1)
_RE_YYYYMMDD = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_RE_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_RE_YYYYMM = re.compile(r"^(\d{4})-?(\d{2})$")
_RE_YYYY = re.compile(r"^(\d{4})$")


def _to_days(d: date) -> int:
    return (d - EPOCH).days


@dataclass(frozen=True)
class DateInterval:
    """Closed integer day-offset interval [lo, hi] since 1900-01-01."""

    raw: str
    lo: int
    hi: int
    precision: str  # "day", "month", "year"
    start_iso: str
    end_iso: str
    is_sentinel: bool = False

    def strictly_before(self, other: DateInterval) -> bool:
        """True iff every date in self is strictly earlier than every date in other."""
        return self.hi < other.lo

    def strictly_after(self, other: DateInterval) -> bool:
        """True iff every date in self is strictly later than every date in other."""
        return self.lo > other.hi

    def min_gap_days(self, other: DateInterval) -> int:
        """Minimum positive days by which self exceeds other (self.lo - other.hi)."""
        return self.lo - other.hi


def is_sentinel_date(raw: str | None) -> bool:
    """Return True if raw string matches a known MAUDE epoch/placeholder sentinel."""
    if not raw:
        return False
    digits = re.sub(r"[^0-9]", "", raw.strip())
    if digits in SENTINEL_DATES:
        return True
    if len(digits) == 8:
        year = int(digits[:4])
        if year < 1920 or year > 2050:
            return True
    elif len(digits) == 4:
        year = int(digits)
        if year in (1900, 1901, 1970, 9999, 0) or year < 1920 or year > 2050:
            return True
    return False


def parse_date_interval(raw: str | None) -> DateInterval | None:
    """Parse YYYYMMDD, YYYY-MM-DD, YYYYMM, or YYYY into a closed DateInterval.

    Returns None if empty, unparseable, or calendar-invalid.
    Marks known epoch/placeholder dates with ``is_sentinel=True``.
    """
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None

    sentinel = is_sentinel_date(s)

    m = _RE_YYYYMMDD.match(s) or _RE_ISO.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= y <= 9999 and 1 <= mo <= 12):
            return None
        max_d = calendar.monthrange(y, mo)[1]
        if not (1 <= d <= max_d):
            return None
        dt = date(y, mo, d)
        days = _to_days(dt)
        iso = dt.isoformat()
        return DateInterval(
            raw=s,
            lo=days,
            hi=days,
            precision="day",
            start_iso=iso,
            end_iso=iso,
            is_sentinel=sentinel,
        )

    m = _RE_YYYYMM.match(s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if not (1 <= y <= 9999 and 1 <= mo <= 12):
            return None
        last_d = calendar.monthrange(y, mo)[1]
        d1 = date(y, mo, 1)
        d2 = date(y, mo, last_d)
        return DateInterval(
            raw=s,
            lo=_to_days(d1),
            hi=_to_days(d2),
            precision="month",
            start_iso=d1.isoformat(),
            end_iso=d2.isoformat(),
            is_sentinel=sentinel,
        )

    m = _RE_YYYY.match(s)
    if m:
        y = int(m.group(1))
        if not (1 <= y <= 9999):
            return None
        d1 = date(y, 1, 1)
        d2 = date(y, 12, 31)
        return DateInterval(
            raw=s,
            lo=_to_days(d1),
            hi=_to_days(d2),
            precision="year",
            start_iso=d1.isoformat(),
            end_iso=d2.isoformat(),
            is_sentinel=sentinel,
        )

    return None


def is_calendar_invalid_date(raw: str | None) -> bool:
    """Return True if raw looks like an 8-digit date string that is not a valid date."""
    if not raw:
        return False
    s = raw.strip()
    m = _RE_YYYYMMDD.match(s) or _RE_ISO.match(s)
    if not m:
        return False
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 1 or y > 9999 or mo < 1 or mo > 12:
        return True
    max_d = calendar.monthrange(y, mo)[1]
    return not (1 <= d <= max_d)
