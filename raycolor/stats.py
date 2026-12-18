"""Small pure helpers for the training tests and the playtime tracker."""

import math

ROUNDS = 5
MAX_TRACKED = 60                    # programs kept in the playtime table
MAX_SECONDS = 10 ** 8               # about three years; guards against nonsense in a edited file


def summarize(times_ms):
    """(average, best) in whole milliseconds, or (None, None) for no attempts."""
    times = [t for t in times_ms if isinstance(t, (int, float)) and math.isfinite(t) and t >= 0]
    if not times:
        return None, None
    return round(sum(times) / len(times)), round(min(times))


def clicks_per_second(clicks, seconds):
    if not (isinstance(clicks, int) and clicks >= 0 and isinstance(seconds, (int, float)) and seconds > 0):
        return 0.0
    return round(clicks / seconds, 1)


def better_reaction(best, new):
    """Lower is better; 0 means 'no record yet'."""
    return new if (not best or new < best) else best


def better_cps(best, new):
    return new if new > best else best


def add_playtime(table, exe, seconds, allowed):
    """Add seconds to exe if it is one of the allowed programs. Returns True if the table changed."""
    if exe not in allowed or seconds <= 0:
        return False
    if exe not in table and len(table) >= MAX_TRACKED:
        return False
    table[exe] = min(MAX_SECONDS, int(table.get(exe, 0)) + int(seconds))
    return True


def format_duration(seconds):
    """'45 min', '3 h 20 min', '120 h'."""
    seconds = max(0, int(seconds))
    minutes = seconds // 60
    if minutes < 1:
        return "under 1 min"
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if hours >= 100 or not rest:
        return f"{hours} h"
    return f"{hours} h {rest} min"
