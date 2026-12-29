"""The allowance that a Muse account has left, read from what `subscription-status status` prints on Muse's computer.

Muse's hook sends that text each time it asks for work, and `muse-gate watch` keeps what it says in the account's
`status.json` (`parse_text`). A made-up sample, in the form the command prints:

    The user does not have a subscription.
    Usage: 25% of free weekly limit.
    Weekly limit resets Jan 18 at 10:00 AM +00
    Additional tokens: 0% used (10B tokens left)

The parser reads the usage, reset and additional-tokens lines and skips any line it does not recognise, such as the
subscription line or a line in another language. Both the usage line and the reset line must be there, none of the
three recognised lines may appear twice, the reset must be a time in the week after the reading, and there may be at most
12 non-empty lines. A text that does not parse returns None. The reset line has no year: it is the year that puts the
reset soonest after `checked_at`, so a December reading of "Jan 2" means next year.

A reset line may give its time zone by name, such as `Jan 18 at 10:00 AM CST`. A name other than UTC or GMT gives no
offset (CST is China time, +08, and also US Central time, -06), so the reading keeps the usage and the extra figure with
`weekly_resets_at` null, as long as the time could fall in the week after the reading at some offset.

Python 3.9 standard library only. Tests: tests/test_allowance.py.
"""
import math
import re
from datetime import datetime, timedelta, timezone

from . import config

PERCENT_MAX = 1000
MAX_LINES = 12                       # a longer stretch is not the command's output
PAST_SLACK = timedelta(days=1)       # a reset this far before the reading is still this week's (a reading taken late)
AHEAD_MAX = timedelta(days=8)        # a weekly reset further ahead than this is not one
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
NUMBER = r"([0-9]{1,4}(?:\.[0-9]{1,2})?)"
USAGE_RE = re.compile(r"Usage:[ \t]*" + NUMBER + r"[ \t]*%[ \t]+of[ \t]+(?:the[ \t]+)?(?:free[ \t]+)?weekly[ \t]+limit\.?",
                      re.IGNORECASE)
RESET_RE = re.compile(r"Weekly[ \t]+limit[ \t]+resets[ \t]+(?P<month>[A-Za-z]{3,9})\.?[ \t]+(?P<day>[0-9]{1,2}),?"
                      r"[ \t]+at[ \t]+(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})(?:[ \t]*(?P<half>[AaPp][Mm]))?"
                      r"[ \t]+(?P<zone>[+-][0-9]{2}(?::?[0-9]{2})?|[A-Za-z]{2,5})\.?", re.IGNORECASE)
EXTRA_RE = re.compile(r"Additional[ \t]+tokens:[ \t]*" + NUMBER + r"[ \t]*%[ \t]+used(?:[ \t]*\([^()\n]{0,80}\))?\.?",
                      re.IGNORECASE)
NAMED = "named"                      # a zone given by a name other than UTC or GMT, such as CST: no offset to be had
UNKNOWN = "unknown"                  # a sane reset line whose zone is NAMED: the reset is not known in UTC
OFFSETS_WEST, OFFSETS_EAST = timedelta(hours=12), timedelta(hours=14)     # the offsets there are: -12 to +14


def percent(text):
    value = float(text)
    if not math.isfinite(value) or not 0 <= value <= PERCENT_MAX:
        return None
    return int(value) if value == int(value) else value


def month_number(word):
    word = word.lower()
    for number, name in enumerate(MONTHS, 1):
        if len(word) >= 3 and name.startswith(word):
            return number
    return None


def zone_offset(text):
    """+00, -05, +0530 or +05:30 (or UTC, GMT) as a timezone; NAMED for another zone name; None for no offset."""
    if text.upper() in ("UTC", "GMT"):
        return timezone.utc
    if text[0] not in "+-":
        return NAMED
    hours, minutes = int(text[1:3]), int(text[3:].lstrip(":") or 0)
    if hours > 14 or minutes > 59:
        return None
    sign = -1 if text[0] == "-" else 1
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def reset_time(match, checked):
    """The reset as an aware UTC time: the year that puts it soonest after `checked`. None when it makes no sense.

    UNKNOWN when the zone is NAMED and some offset from -12 to +14 would put the time in the week after `checked`.
    """
    month, zone = month_number(match.group("month")), zone_offset(match.group("zone"))
    day, hour, minute = int(match.group("day")), int(match.group("hour")), int(match.group("minute"))
    half = (match.group("half") or "").upper()
    if month is None or zone is None or minute > 59:
        return None
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "PM" else 0)
    elif hour > 23:
        return None
    if zone is NAMED:
        earliest, latest = checked - PAST_SLACK - OFFSETS_WEST, checked + AHEAD_MAX + OFFSETS_EAST
        for year in (checked.year - 1, checked.year, checked.year + 1):
            try:
                moment = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
            except ValueError:
                continue
            if earliest <= moment <= latest:
                return UNKNOWN
        return None
    local_year = checked.astimezone(zone).year
    candidates = []
    for year in (local_year - 1, local_year, local_year + 1):
        try:
            candidates.append(datetime(year, month, day, hour, minute, tzinfo=zone))
        except ValueError:                   # the 30th of February, or the 29th in a year that has none
            continue
    later = [moment for moment in candidates if moment >= checked - PAST_SLACK]
    if not later or min(later) - checked > AHEAD_MAX:
        return None
    return min(later).astimezone(timezone.utc)


def parse_text(text, checked):
    """The reading in what `subscription-status status` printed, or None when it does not parse."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or len(lines) > MAX_LINES:
        return None
    weekly = extra = resets = None
    seen = set()
    for line in lines:
        for kind, pattern in (("usage", USAGE_RE), ("reset", RESET_RE), ("extra", EXTRA_RE)):
            match = pattern.fullmatch(line)
            if match:
                break
        else:
            continue                         # skip lines this parser does not recognise (subscription, other languages)
        if kind in seen:
            return None
        seen.add(kind)
        if kind == "usage":
            weekly = percent(match.group(1))
        elif kind == "reset":
            resets = reset_time(match, checked)
        elif kind == "extra":
            extra = percent(match.group(1))
    if weekly is None or resets is None or ("extra" in seen and extra is None):
        return None
    return {"weekly_used_percent": weekly, "weekly_resets_at": None if resets is UNKNOWN else config.iso(resets),
            "extra_used_percent": extra, "checked_at": config.iso(checked)}
