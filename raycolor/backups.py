"""Automatic copies of the settings file, so a bad import or reset can be undone."""
import datetime
import json
import shutil
from pathlib import Path

KEEP = 5


def backup_config(path, folder, keep=KEEP, now=None):
    """Copy the settings file into folder (once per change). Returns the new file or None."""
    path, folder = Path(path), Path(folder)
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
        data = path.read_bytes()
        json.loads(data.decode("utf-8"))          # never keep a broken file as a backup
        existing = list_backups(folder)
        if existing and existing[0].read_bytes() == data:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
        target = folder / f"settings_{stamp}.json"
        n = 1
        while target.exists():
            target = folder / f"settings_{stamp}_{n}.json"
            n += 1
        shutil.copyfile(path, target)
        for old in list_backups(folder)[keep:]:
            try:
                old.unlink()
            except OSError:
                pass
        return target
    except (OSError, ValueError):
        return None


def list_backups(folder):
    """Newest first."""
    try:
        files = [p for p in Path(folder).glob("settings_*.json") if p.is_file()]
    except OSError:
        return []
    return sorted(files, key=lambda p: p.name, reverse=True)


def label(path):
    """'2026-12-18 20:14' from a backup file name."""
    try:
        stamp = Path(path).stem.split("_", 1)[1]
        day, clock = stamp.split("_")[:2]
        return f"{day} {clock[:5].replace('-', ':')}"
    except (IndexError, ValueError):
        return Path(path).name


def keep_unreadable(path, name="ray_color_config.unreadable.json"):
    """A settings file that exists but cannot be parsed would be overwritten by the next save.
    Copy it aside first. Returns the copy's path, or None when there was nothing to keep."""
    path = Path(path)
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return None
        target = path.with_name(name)
        shutil.copyfile(path, target)
        return target
    except OSError:
        return None
