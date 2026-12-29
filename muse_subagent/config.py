"""The Muse accounts of this computer, and the names and limits that every part shares.

An account is a folder, `~/muse-tasks/<account>/`, and there is no settings file: `muse-subagent setup <account>` makes the
folder, and an account that has one is set up. The folder holds the account's tasks. A task is a folder there: `task.md`
and the input files in `in/`.

The account's SSH key can start only `muse-gate`, which works inside this folder.

Python 3.9 standard library only. POSIX only (it relies on `O_NOFOLLOW` and `rename`).
"""
import os
import re
import secrets
import stat
from datetime import datetime, timezone
from pathlib import Path

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")          # matched with fullmatch, never with $: $ lets a newline through
STATUSES = ("done", "blocked", "cancelled", "failed", "expired", "invalid")
ENDED_IN_DONE = ("done", "blocked", "cancelled")          # the other statuses end in failed/
QUEUE_FOLDERS = ("inbox", "claimed", "done", "failed", "tmp")
MAX_TEXT = 1 << 20                                        # task.md and result.md: 1 MiB
MAX_FILES = 1000                                          # files in one task's in/, and in its out/
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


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


def repository():
    return Path(__file__).resolve().parent.parent


def program(name):
    """The real, absolute path of a program in `bin/`, wherever this copy is installed."""
    return Path(os.path.realpath(repository() / "bin" / name))


# --- the accounts

def accounts_folder():
    return Path.home() / "muse-tasks"


class Account:
    """One Muse account: its name, and the folder with its tasks."""

    def __init__(self, name):
        self.name = name
        self.root = accounts_folder() / name

    @property
    def threads(self):
        """What each conversation asked of this account (`conversation.py`)."""
        return self.root / "threads"

    @property
    def log(self):
        """One line for every call of `muse-gate`."""
        return self.root / "gate.log"

    def is_set_up(self):
        """Every folder of the queue is there, as a real folder."""
        return all(is_real_folder(self.root / name) for name in QUEUE_FOLDERS)


def is_real_folder(path):
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def find_account(name):
    """The account with this name, or None when it has no folder."""
    account = Account(name) if is_id(name) else None
    return account if account and is_real_folder(account.root) else None


def all_accounts():
    """The accounts of this computer, in name order."""
    try:
        names = os.listdir(accounts_folder())
    except OSError:
        return []
    return [account for account in map(find_account, sorted(names)) if account and is_real_folder(account.root / "inbox")]
