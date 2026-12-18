"""Mouse sensitivity maths: how far you move the mouse for a full turn, and the equivalent
sensitivity in other games.

A game turns each mouse count into `yaw` degrees at sensitivity 1, so
    degrees per count = yaw * sensitivity
    counts per 360 degrees = 360 / (yaw * sensitivity)
    inches per 360 degrees = counts / DPI
The yaw values are the ones the community publishes for these games. Games can change them in
patches, so check one result in-game before you rely on it; the yaw box can be edited.
"""

import math

# game: degrees turned per mouse count at sensitivity 1
GAMES = {
    "Counter-Strike 2 / CS:GO": 0.022,
    "Valorant": 0.07,
    "Apex Legends": 0.022,
    "Overwatch 2": 0.0066,
    "Call of Duty (MW / Warzone)": 0.0066,
}
DEFAULT_GAME = "Counter-Strike 2 / CS:GO"
DPI_RANGE = (100, 32000)
SENS_RANGE = (0.0001, 1000.0)
YAW_RANGE = (0.0001, 1.0)
CM_PER_INCH = 2.54


def _positive(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) \
        and low <= value <= high


def cm_per_360(dpi, sens, yaw):
    """Centimetres of mouse travel for a full turn, or None for impossible input."""
    if not (_positive(dpi, *DPI_RANGE) and _positive(sens, *SENS_RANGE) and _positive(yaw, *YAW_RANGE)):
        return None
    return 360.0 / (yaw * sens * dpi) * CM_PER_INCH


def sens_for(cm360, dpi, yaw):
    """The sensitivity that gives the same turn distance in a game with this yaw."""
    if not (_positive(dpi, *DPI_RANGE) and _positive(yaw, *YAW_RANGE) and _positive(cm360, 0.01, 1e6)):
        return None
    return 360.0 * CM_PER_INCH / (cm360 * dpi * yaw)


def convert(dpi, sens, yaw):
    """[(game, equivalent sensitivity)] for every game, keeping the same DPI and turn distance."""
    cm = cm_per_360(dpi, sens, yaw)
    if cm is None:
        return []
    return [(name, sens_for(cm, dpi, y)) for name, y in GAMES.items()]


def format_sens(value):
    """Four significant digits, no trailing noise: 0.3143, 1.0, 12.5."""
    if value is None:
        return "-"
    text = f"{value:.4g}"
    return text


def parse_number(text):
    """A number typed by the user ('800', '1,5', ' 0.35 '), or None."""
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) else None
