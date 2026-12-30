"""An account's tasks: how the account stands, hand it a task, see how the task goes, take it back, and what came of it.

A task is a folder in the account's queue (`config.py`): `inbox/<id>/` holds `task.md` and `in/`. What Muse makes comes
back in `out/`, next to a `result.md` and a one-word `status`, in the folder under `done/` or `failed/`. `runs.py` says when
Muse is woken for a task, and ends a task that Muse will not end.

Everything that Muse wrote is treated as untrusted: sizes are capped, strings are cleaned, and a symlink is never followed.

Python 3.9 standard library only. Tests: tests/test_tasks.py.
"""
import json
import math
import os
import shutil
import time
from datetime import timedelta

from . import config, runs, system
from .paths import (CHUNK, Refused, atomic_write, check_length, clean, files_under, make_private_folders, open_regular,
                    read_front_matter, read_text, split_relpath, task_folders)

MAX_INPUTS = 1 << 30               # all the input files of one task: 1 GiB
ALIVE_MAX = 300                    # Muse asks for work every minute. Not for 5 minutes: it is out of reach
REPORT_MAX = 600                   # an allowance report older than 10 minutes says nothing about now, unless it says "used up"
REPORT_BYTES = 4096
WEEKLY_LIMIT = 95                  # an account that has used 95% of its weekly allowance gets no more tasks
FUTURE_SLACK = 300                 # a time this far ahead of ours is a clock that is wrong, not a fresh one
DEADLINE = timedelta(hours=24)     # a task that has not ended a day after it was handed over is given up
LEFT_OVER = 86400                  # a half-built task this old was left behind when the program was killed
SCAN_MAX = 60                      # seconds that a virus scanner may take for the files of a new task: Windows moves none that it reads


def fmt_age(seconds):
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 90 * 60:
        return f"{round(seconds / 60)} minutes"
    if seconds < 48 * 3600:
        return f"{round(seconds / 3600)} hours"
    return f"{round(seconds / 86400)} days"


# --- the account

def read_heartbeat(root, now):
    """(seconds since Muse last asked for work, "ok" or "stopped") from `.alive`, or (None, None)."""
    text = read_text(root / ".alive", 200)
    parts = text.split() if text else []
    if len(parts) != 2 or parts[1] not in ("ok", "stopped"):
        return None, None
    moment = config.parse_iso(parts[0])
    if moment is None:
        return None, None
    age = int((now - moment).total_seconds())
    return (None, None) if age < -FUTURE_SLACK else (max(0, age), parts[1])


def read_allowance(root, now):
    """(percent of the weekly allowance used, when it resets) from `status.json`, or (None, None) when it says nothing sure
    about now. Use only grows until the reset: so an old report that says "used up" still holds before its reset."""
    text = read_text(root / "status.json", REPORT_BYTES)
    try:
        report = json.loads(text, parse_constant=config.reject_constant) if text else None
    except ValueError:
        return None, None
    if not isinstance(report, dict) or report.get("ok") is not True:
        return None, None
    checked, used, resets = config.parse_iso(report.get("checked_at")), report.get("weekly_used_percent"), report.get("weekly_resets_at")
    if checked is None or not (config.is_number(used) and math.isfinite(used) and 0 <= used <= 1000):
        return None, None
    moment = config.parse_iso(resets)
    age = (now - checked).total_seconds()
    if age < -FUTURE_SLACK or (moment is not None and moment <= now):
        return None, None
    if age > REPORT_MAX and not (used >= WEEKLY_LIMIT and moment is not None):
        return None, None
    return used, resets if moment else None


def ignored_wakes(account):
    """How many wakes Muse has not answered, when it is two or more, else 0. One may still be starting."""
    most = 0
    for task_id in task_folders(account.root / "claimed"):
        try:
            most = max(most, runs.Runs(account.root / "claimed" / task_id).unanswered)
        except OSError:
            continue                                   # it moved on a moment ago
    return most if most > 1 else 0


def look(account, now=None):
    """How an account stands. `problem` is None when it can take a task, else one of "not set up", "stopped", "used up",
    "quiet" and "no start", and `why` says it in words."""
    now = now or config.now_utc()
    view = {"account": account.name, "problem": None, "why": None, "heartbeat_age": None, "used_percent": None,
            "resets_at": None, "waiting": 0, "claimed": 0}

    def trouble(problem, why):
        return dict(view, problem=problem, why=why)

    if not account.is_set_up():
        setup = config.command(*config.program("muse-subagent"), "setup", account.name)
        return trouble("not set up", f"it is not set up on this computer (`{setup}`)")
    view["waiting"], view["claimed"] = (len(task_folders(account.root / place)) for place in ("inbox", "claimed"))
    view["heartbeat_age"], state = read_heartbeat(account.root, now)
    view["used_percent"], view["resets_at"] = read_allowance(account.root, now)
    age, used, resets, ignored = view["heartbeat_age"], view["used_percent"], view["resets_at"], ignored_wakes(account)
    if state == "stopped" or os.path.lexists(account.root / "STOP"):
        return trouble("stopped", "you stopped it (the file STOP is in its folder)")
    if used is not None and used >= WEEKLY_LIMIT:
        return trouble("used up", f"{used:g}% of its weekly allowance is used" + (f". It resets at {resets}" if resets else ""))
    if age is None:
        return trouble("quiet", "Muse has not asked for work yet, so its hook may not be installed")
    if age > ALIVE_MAX:
        return trouble("quiet", f"Muse last asked for work {fmt_age(age)} ago, so Muse or this computer may be out of reach")
    if ignored:
        return trouble("no start", f"Muse did not start after {ignored} wakes")
    return view


def make_folders(account):
    for name in config.QUEUE_FOLDERS:
        make_private_folders(account.root / name)


# --- a task

def find(account, task_id):
    """(place, path) of a task, or (None, None). The places are looked at in the order a task travels, so that a task that
    moves on while they are looked at is found in a later one."""
    for place in ("inbox", "claimed", "done", "failed"):
        path = account.root / place / task_id
        if config.is_real_folder(path):
            return place, path
    return None, None


def asked_by(task):
    """Who wrote a task. `submit` notes it above the task's text, where nothing in the text can change it."""
    return "your owner" if read_front_matter(task / "task.md").get("asked_by") == "owner" else "another agent"


def ended_status(place, path):
    """The status a finished task ended with, kept to what its place allows."""
    word = (read_text(path / "status", 64) or "").strip()
    if place == "done":
        return word if word in config.ENDED_IN_DONE else "done"
    return word if word in config.STATUSES and word not in config.ENDED_IN_DONE else "failed"


def task_state(account, task_id, now=None):
    """How a task stands: its `state` ("gone", "waiting", "claimed", or the status it ended with), how many tasks are
    `ahead` of it, its `run`, whether that run is `working` on it still, and the `files` that came so far. One is `held` when it
    has ended, and another program keeps it where it is (`runs.put_away`)."""
    now = (now or config.now_utc()).timestamp()
    with runs.locked(account.root):
        runs.settle(account.root, now)                 # a task may have run out of time
        place, path = find(account, task_id)
        info = {"state": "gone", "ahead": 0, "run": 0, "working": False, "files": [], "held": False}
        if place is None:
            return info
        if place in ("done", "failed"):
            return dict(info, state=ended_status(place, path))
        if runs.ended(path):
            return dict(info, state="claimed", files=files_in(path / "out"), held=True)
        if place == "inbox":
            waiting = runs.waiting(account.root)
            before = waiting.index(task_id) if task_id in waiting else 0
            return dict(info, state="waiting", ahead=before + len(task_folders(account.root / "claimed")))
        going = runs.Runs(path)
        return dict(info, state="claimed", run=going.count, working=going.working(now), files=files_in(path / "out"))


def files_in(folder):
    """The files of a task's folder. None of them when it can't be read: it moved on, or something else is in there."""
    try:
        return files_under(folder)
    except (Refused, OSError):
        return []


def copy_file(source, destination):
    """Copy a regular file, never following a symlink, to a destination that does not exist yet."""
    make_private_folders(os.path.dirname(destination))
    with open_regular(source, "an input file") as reader:
        handle = system.open_file(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        with os.fdopen(handle, "wb") as writer:
            shutil.copyfileobj(reader, writer, CHUNK)


def link_file(source, destination):
    """The same file under a second name, so that it takes no room. Copied when the disk cannot do that."""
    make_private_folders(os.path.dirname(destination))
    try:
        os.link(source, destination)
    except OSError:
        copy_file(source, destination)


def fits(files, folder):
    """The first of these (relative path, source, size) that a task may hold together, in their order. `folder` is its in/."""
    taken, total = [], 0
    for relative, source, size in files:
        try:
            split_relpath(relative)
            check_length(folder / relative)
        except Refused:
            continue                                   # too deep, or too long, once it stands below another folder
        if len(taken) < config.MAX_FILES and total + size <= MAX_INPUTS:
            taken.append((relative, source, size))
            total += size
    return taken


def newest(account, count):
    """[(id, state, the first words)] of an account's newest tasks. Their ids begin with their time."""
    found = sorted(((task_id, place) for place in ("inbox", "claimed", "done", "failed") for task_id in task_folders(account.root / place)),
                   reverse=True)[:count]
    names = {"inbox": "waiting", "claimed": "at work"}
    return [(task_id, names.get(place) or ended_status(place, account.root / place / task_id),
             first_words(account.root / place / task_id / "task.md")) for task_id, place in found]


def first_words(path):
    """The line of a task that says best what it is. T3 Code puts a line of its own before what an agent wrote."""
    text = (read_text(path, config.MAX_TEXT + 4096) or "").partition("\n---\n")[2].strip()
    line, _, rest = text.partition("\n")
    if line.startswith("[T3 Code: ") and rest.strip():
        line = rest.strip().partition("\n")[0]
    return clean(line)


def new_id(now=None):
    return f"task-{now or config.now_utc():%Y%m%d-%H%M%S}-{config.random_suffix(6)}"


def submit(account, text, files=(), earlier=(), refused=None, by_owner=False, task_id=None, now=None):
    """Hand a task to the account, and return its id. `files` are copied, and all of them must fit. `earlier` are files of
    the account's own earlier tasks: they are linked, and only those that still fit. `by_owner` says that the owner typed
    the text, and no agent wrote it: `muse-gate` tells Muse so.

    `refused` says why Muse does not get the task. It is kept all the same: it goes to done/ at once, as a cancelled one."""
    now = (now or config.now_utc()).replace(microsecond=0)
    if not account.is_set_up():
        raise Refused(f"{account.name}: {look(account)['why']}")
    task_id = task_id or new_id(now)
    longest = account.root / "claimed" / task_id / "in"                          # it gets other places, and none with a longer path
    for relative, _, _ in files:
        split_relpath(relative)
        check_length(longest / relative)
    if len(files) > config.MAX_FILES:
        raise Refused(f"these are {len(files)} files: a task takes at most {config.MAX_FILES}")
    if sum(size for _, _, size in files) > MAX_INPUTS:
        raise Refused("the files are over 1 GiB together: that is the most a task takes")
    head = {"id": task_id, "created_at": config.iso(now), "deadline": config.iso(now + DEADLINE),
            "asked_by": "owner" if by_owner else "agent"}
    data = ("---\n" + "".join(f"{key}: {value}\n" for key, value in head.items()) + f"---\n\n{text.strip()}\n").encode("utf-8", "replace")
    if len(data) > config.MAX_TEXT:
        raise Refused("the text is over 1 MiB: put the long part in a file, and link it")
    building = account.root / "tmp" / task_id
    sweep(account.root / "tmp")
    os.mkdir(building, system.PRIVATE)
    try:                                               # built in tmp/, then one rename: Muse never sees half a task
        atomic_write(building / "task.md", data)
        os.mkdir(building / "in", system.PRIVATE)
        for relative, source, _ in files:
            copy_file(source, building / "in" / relative)
        for relative, source, _ in fits(list(files) + list(earlier), longest)[len(files):]:
            try:
                link_file(source, building / "in" / relative)
            except FileNotFoundError:
                continue                               # its task moved on a moment ago
        if refused:
            runs.write_end(building, "cancelled", f"Muse did not get this task: {refused}.\n".encode("utf-8", "replace"))
        system.patiently(os.rename, building, account.root / ("done" if refused else "inbox") / task_id, seconds=SCAN_MAX)
    except BaseException:
        shutil.rmtree(building, ignore_errors=True)
        raise
    return task_id


def sweep(folder):
    """Remove what a killed program left in tmp/."""
    for name in os.listdir(folder):
        try:
            if time.time() - os.lstat(folder / name).st_mtime > LEFT_OVER:
                shutil.rmtree(folder / name, ignore_errors=True)
        except FileNotFoundError:
            continue


def cancel(account, task_id, status="cancelled", why="it was cancelled"):
    """End a task: at once when no run works on it, else at Muse's next call. One that has ended stays as it is."""
    with runs.locked(account.root):
        place, path = find(account, task_id)
        if place is None or runs.ended(path):
            return
        if place == "claimed" and runs.Runs(path).working(time.time()):
            atomic_write(path / "cancel", f"cancel requested {config.iso()}\n".encode())
        elif place in ("inbox", "claimed"):
            runs.end(account.root, place, task_id, status, why)


class Result:
    """What came of a task: its `status`, Muse's `text`, and the files that went (`inputs`) and came (`files`), as
    [(relative path, path, size)]. `folder` is None when the task is gone. A cancelled task has no text while Muse has not
    noticed yet."""

    def __init__(self, account, task_id):
        place, self.folder = find(account, task_id)
        self.status = ended_status(place, self.folder) if place in ("done", "failed") else "cancelled" if place else "gone"
        self.text = (read_text(self.folder / "result.md", config.MAX_TEXT) or "").strip() if place else ""
        self.inputs, self.files = (files_in(self.folder / name) if place else [] for name in ("in", "out"))


def describe(files):
    """`script.txt (2 KB), logo.png (34 KB) and 3 more`, for a person."""
    shown = [f"{clean(relative)} ({fmt_size(size)})" for relative, _, size in files[:8]]
    return ", ".join(shown) + (f" and {len(files) - 8} more" if len(files) > 8 else "")


def fmt_size(size):
    for unit in ("bytes", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if size >= 10 or unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"
