"""The pool's settings, and the names and limits that `muse-gate` and `muse-task` share.

A worker is one Muse account. Which workers a computer has, and where each one's queue folder is, is in a settings file
that belongs to the user and never to this repository:

    ~/.config/muse-pool/workers.json       or the file $MUSE_POOL_CONFIG names

`workers.example.json` beside this package shows its shape; `muse-task init <worker>` writes the entries. Each worker's
SSH key can run only `muse-gate`, which works inside the worker's own folder (its `root`, by default
`~/muse-pool/<name>/`). A task is a folder there: `task.md` and the input files in `in/`.

Python 3.9 standard library only. POSIX only (it relies on `O_NOFOLLOW` and `rename`).
"""
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")          # matched with fullmatch, never with $: $ lets a newline through
STATUSES = ("done", "blocked", "cancelled", "failed", "expired", "invalid")
ENDED_IN_DONE = ("done", "blocked", "cancelled")          # the other statuses end in failed/
QUEUE_FOLDERS = ("inbox", "claimed", "done", "failed", "tmp")
WORKER_KEYS = ("name", "root", "enabled", "note")
MAX_TEXT = 1 << 20                                        # task.md and result.md: 1 MiB
MAX_FILES = 1000                                          # files in one task's in/, and in its out/
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class SettingsError(Exception):
    """The settings file is missing, unreadable or does not describe a pool. `missing` says it is not there at all."""

    def __init__(self, message, missing=False):
        super().__init__(message)
        self.missing = missing


def is_id(text):
    return isinstance(text, str) and ID_RE.fullmatch(text) is not None


def is_number(value):
    """A JSON number: not a bool, which Python counts as an int."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def reject_constant(name):
    """For json.loads(parse_constant=...): NaN and Infinity are not JSON."""
    raise ValueError(f"{name} is not JSON")


def now_utc():
    return datetime.now(timezone.utc)


def iso(moment=None):
    """A UTC time as 2026-01-15T05:11:02Z."""
    return (moment or now_utc()).strftime(TIME_FORMAT)


def parse_iso(text):
    """A UTC time such as 2026-01-15T05:11:02Z as an aware datetime, or None when it is not one."""
    if not isinstance(text, str):
        return None
    try:
        return datetime.strptime(text, TIME_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def random_suffix(length=6):
    return secrets.token_hex(length // 2 + 1)[:length]


def settings_path():
    """The settings file: $MUSE_POOL_CONFIG, else ~/.config/muse-pool/workers.json."""
    named = os.environ.get("MUSE_POOL_CONFIG")
    if named:
        return Path(os.path.expanduser(named))
    return Path.home() / ".config" / "muse-pool" / "workers.json"


def state_root():
    return Path.home() / ".local" / "state"


def gate_log_dir():
    """Where `muse-gate` writes one line per call."""
    return state_root() / "muse-gate"


def task_state_dir():
    """What `muse-task` keeps between its runs: the worker it picked last."""
    return state_root() / "muse-task"


def skill_dir():
    return Path(__file__).resolve().parent.parent


def gate_script():
    """The real, absolute path of `bin/muse-gate`, wherever this copy of the skill is installed."""
    return Path(os.path.realpath(skill_dir() / "bin" / "muse-gate"))


def location(text, what):
    """A folder from the settings file: absolute, or starting with ~/ for the home folder."""
    if not isinstance(text, str) or not text or "\x00" in text:
        raise SettingsError(f"{what} is a path")
    if not (text.startswith("~/") or text.startswith("/")):
        raise SettingsError(f"{what} is an absolute path, or one that starts with ~/ (not {text!r})")
    return Path(os.path.normpath(os.path.expanduser(text)))


class Worker:
    """One entry of the settings file, checked."""

    def __init__(self, data):
        if not isinstance(data, dict):
            raise SettingsError("a worker is an object")
        unknown = sorted(set(data) - set(WORKER_KEYS))
        if unknown:
            raise SettingsError(f"a worker has a key that is not one of {', '.join(WORKER_KEYS)}: {unknown[0]}")
        name = data.get("name")
        if not is_id(name):
            raise SettingsError(f"a worker's name matches {ID_RE.pattern}, not {name!r}")
        self.name = name
        self.enabled = data.get("enabled", True)
        if not isinstance(self.enabled, bool):
            raise SettingsError(f"{name}: enabled is true or false")
        self.note = data.get("note")
        if self.note is not None and not isinstance(self.note, str):
            raise SettingsError(f"{name}: note is text")
        root = data.get("root")
        self.root = location(root, f"{name}: root") if root is not None else Path.home() / "muse-pool" / name


def load_settings(path=None):
    """The workers, in the order of the file (the round robin's order)."""
    path = Path(path) if path else settings_path()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise SettingsError("there is no settings file: `muse-task init <worker>` makes one (SKILL.md says how)",
                            missing=True) from None
    except (OSError, ValueError) as error:
        raise SettingsError(f"the settings file cannot be read: {error.__class__.__name__}") from None
    return workers_from(data)


def workers_from(data):
    if not isinstance(data, dict) or not isinstance(data.get("workers"), list) or not data["workers"]:
        raise SettingsError('the settings file holds no list of workers: {"workers": [...]}')
    workers = [Worker(item) for item in data["workers"]]
    names = [worker.name for worker in workers]
    if len(set(names)) != len(names):
        raise SettingsError("a worker is listed twice")
    claimed = []
    for worker in workers:
        for other_name, other in claimed:
            if worker.root == other or worker.root in other.parents or other in worker.root.parents:
                raise SettingsError(f"{worker.name} and {other_name} have folders that are the same or inside one another")
        claimed.append((worker.name, worker.root))
    return workers


def find_worker(name):
    for worker in load_settings():
        if worker.name == name:
            return worker
    return None


def read_raw(path=None):
    """The settings file's data as it stands, or an empty pool when there is no file."""
    path = Path(path) if path else settings_path()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {"workers": []}
    except (OSError, ValueError) as error:
        raise SettingsError(f"the settings file cannot be read: {error.__class__.__name__}") from None
    if not isinstance(data, dict) or not isinstance(data.get("workers"), list):
        raise SettingsError('the settings file holds no list of workers: {"workers": [...]}')
    return data
