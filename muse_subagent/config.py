"""The Muse accounts of this computer, and the names and limits that every part shares.

An account is a folder, `~/muse-tasks/<account>/`, and there is no settings file: `muse-subagent setup <account>` makes the
folder, and an account that has one is set up. The folder holds the account's tasks. A task is a folder there: `task.md`
and the input files in `in/`.

The account's SSH key can start only `muse-gate`, which works inside this folder.

Python 3.9 standard library only.
"""
import functools
import os
import re
import secrets
import shlex
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import system

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")          # matched with fullmatch, never with $: $ lets a newline through
STATUSES = ("done", "blocked", "cancelled", "failed", "expired", "invalid")
ENDED_IN_DONE = ("done", "blocked", "cancelled")          # the other statuses end in failed/
QUEUE_FOLDERS = ("inbox", "claimed", "done", "failed", "tmp")
MAX_TEXT = 1 << 20                                        # task.md and result.md: 1 MiB
MAX_FILES = 1000                                          # files in one task's in/, and in its out/
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SHEBANG = "/usr/bin/python3"                              # what the first line of both programs in bin/ names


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
    """The words that start a program in `bin/`, wherever this copy is installed: its path alone, or with a Python before it
    when the one that the program names itself is not here, as on Windows."""
    script = os.path.realpath(repository() / "bin" / name)
    if not system.WINDOWS and is_new_enough(SHEBANG):
        return [script]
    return [getattr(sys, "_base_executable", None) or sys.executable, script]          # not a virtual environment's, which may go


@functools.lru_cache(maxsize=None)
def is_new_enough(python):
    """Whether this Python is there, and can run the programs."""
    try:
        return subprocess.run([python, "-c", "import sys; sys.exit(sys.version_info < (3, 9))"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def quoted(*words):
    """Words for a line that a shell reads: on Windows PowerShell and Git's Bash alike."""
    return " ".join(map(for_windows, words)) if system.WINDOWS else shlex.join(words)


def for_windows(word):
    word = word.replace("\\", "/")
    if re.fullmatch(r"[\w.:/~+-]+", word):
        return word
    if not re.search("['\u2018-\u201b]", word):            # PowerShell takes the curly ones for straight ones
        return f"'{word}'"
    if not re.search('["$`!\u201c-\u201e]', word):
        return f'"{word}"'
    return "'" + re.sub("(['\u2018-\u201b])", r"\1\1", word) + "'"                # for PowerShell only: Bash reads this in another way


def command(*words):
    """Words as a line that starts a program."""
    line = quoted(*words)
    return f"& {line}" if system.WINDOWS and line[:1] in ("'", '"') else line          # else PowerShell takes it for a text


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
    """Whether this is a folder, and not a link to one."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not system.is_link(info)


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
