"""Global shortcut table. Every shortcut is Ctrl+Alt plus one key, and the key can be changed."""

# id -> (config name, label shown in the app, default key)
ACTIONS = {
    1: ("crosshair", "Toggle the crosshair", "X"),
    2: ("reset", "Reset display colors", "R"),
    3: ("native", "Back to native resolution", "N"),
    4: ("profile", "Next profile", "P"),
    5: ("bright_up", "Brightness up", "PgUp"),
    6: ("bright_down", "Brightness down", "PgDn"),
    7: ("window", "Show or hide this window", "H"),
    8: ("stretch", "Toggle screen stretch", "S"),
    9: ("boost", "Toggle game boost", "B"),
}

KEYS = {}
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    KEYS[_c] = ord(_c)
for _n in range(1, 13):
    KEYS[f"F{_n}"] = 0x6F + _n
KEYS.update({"PgUp": 0x21, "PgDn": 0x22, "End": 0x23, "Home": 0x24, "Insert": 0x2D, "Delete": 0x2E})
KEY_NAMES = tuple(KEYS)
NAME_OF = {name: ident for ident, (name, _l, _k) in ACTIONS.items()}


def defaults():
    return {name: key for name, _label, key in ACTIONS.values()}


def clean(saved):
    """Validate a saved {action: key} map. Unknown or duplicate choices go back to the default."""
    result = defaults()
    if not isinstance(saved, dict):
        return result
    for name, key in saved.items():
        if name in result and isinstance(key, str) and key in KEYS:
            result[name] = key
    if len(set(result.values())) != len(result):   # clashes: fall back as a whole
        return defaults()
    return result


def bindings(mapping):
    """{id: (virtual key, 'Ctrl+Alt+X')} for api.start_hotkeys."""
    return {ident: (KEYS[mapping[name]], f"Ctrl+Alt+{mapping[name]}")
            for ident, (name, _l, _k) in ACTIONS.items()}


def text(mapping, name):
    return f"Ctrl+Alt+{mapping[name]}"


def conflict(mapping, name, key):
    """The label of another action already using key, or None."""
    for _ident, (other, label, _k) in ACTIONS.items():
        if other != name and mapping.get(other) == key:
            return label
    return None
