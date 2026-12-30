"""The runs of a task: which task Muse works on next, and when a run is over.

Muse stops a run 10 minutes after it starts, and says nothing. So a task that has not ended gets a new run when its last
one is over, and Muse goes on from its own notes and from the files it has sent. All of that is decided here, on the
owner's computer. Muse's hook only asks (`muse-gate watch`), and wakes Muse when it is told to.

A task in claimed/ has a file `runs`: a line `<time> woken` for each wake, and a line `<time> started <number>` when a run
answers one with `muse-gate claim`. The number says which wake it answers.

The gate and several `muse-subagent` can be at work on one queue. So whoever reads how a task stands and then changes it, does
both while it holds the queue's lock (`locked`).

Python 3.9 standard library only. Tests: tests/test_runs.py.
"""
import contextlib
import math
import os
import shutil
from pathlib import Path

from . import config, paths, system
from .paths import Refused, atomic_write, task_folders

RUN_LIMIT = 600                    # Muse stops a run this many seconds after it starts
RUN_OVER = 660                     # so a run is over this long after its claim, even when a script it left behind still calls
START_LIMIT = 300                  # a wake that is not answered in this time gets another one. Each next one waits twice as long
MAX_WAKES = 4                      # a task that no run starts on after so many wakes in a row is given up: 75 minutes after the first
MAX_RUNS = 6                       # a task that has not ended after its sixth run is given up
CLOCK_SLACK = 300                  # a time this far ahead of now was written while the clock was wrong
RECORD_MAX = 1 << 16


@contextlib.contextmanager
def locked(root):
    """Hold the queue's lock. Nobody waits for Muse while they hold it, and it is never taken twice."""
    handle = system.open_file(Path(root) / ".lock", os.O_RDWR | os.O_CREAT)
    try:
        system.lock(handle)
        yield
    finally:
        os.close(handle)


def since(moment, now):
    """The seconds from a time in `runs` until now. One that is well ahead of now counts as long past: it holds nothing up."""
    passed = now - moment
    return passed if passed > -CLOCK_SLACK else math.inf


class Runs:
    """What is known of a task's runs: `wakes` and `count` (the runs that started), `unanswered` (the wakes since the
    last start), `open_to` (the numbers of the wakes that may claim the task) and `last` (the time of the last wake or
    start)."""

    def __init__(self, task):
        self.wakes = self.count = self.unanswered = 0
        self.open_to, self.last = [], 0.0
        for line in (paths.read_text(Path(task) / "runs", RECORD_MAX) or "").splitlines():
            stamp, word, number = (line.split(" ") + ["", ""])[:3]
            moment = config.parse_iso(stamp)
            if moment is None or word not in ("woken", "started"):
                continue
            self.last = moment.timestamp()
            if word == "woken":
                self.wakes, self.unanswered = self.wakes + 1, self.unanswered + 1
                self.open_to = [str(wake) for wake in range(self.wakes - self.unanswered + 1, self.wakes + 1)]
            else:
                self.count, self.unanswered = self.count + 1, 0
                self.open_to = [number or str(self.wakes)]

    def working(self, now):
        """A run has started on the task, and may still be going."""
        return self.count > 0 and not self.unanswered and since(self.last, now) < RUN_OVER

    def starting(self, now):
        """Muse was woken for the task a moment ago."""
        return self.unanswered > 0 and since(self.last, now) < START_LIMIT

    def resting(self, now):
        """The last wakes were not answered, and it is too early for the next one."""
        return self.unanswered > 0 and since(self.last, now) < START_LIMIT * 2 ** (self.unanswered - 1)


def note(task, word):
    """Add a line to the task's file `runs`."""
    handle = system.open_file(Path(task) / "runs", os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    with os.fdopen(handle, "wb") as stream:
        stream.write(f"{config.iso()} {word}\n".encode())


def past_deadline(task, now):
    due = config.parse_iso(paths.read_front_matter(Path(task) / "task.md").get("deadline"))
    return due is not None and due.timestamp() <= now


def why_over(task, now):
    """(status, reason) when a claimed task that no run works on gets no other one, or None when it does."""
    runs = Runs(task)
    if runs.working(now) or runs.starting(now):
        return None
    if os.path.lexists(Path(task) / "cancel"):
        return "cancelled", "it was cancelled"
    if runs.count >= MAX_RUNS:
        return "failed", f"its {MAX_RUNS} runs were over before it was finished"
    if runs.unanswered >= MAX_WAKES and not runs.resting(now):
        return "failed", f"no run started after its last {runs.unanswered} wakes"
    if past_deadline(task, now):
        return "failed", "its deadline passed before it was finished"
    return None


def place_of(status):
    """The folder that a task goes to when it ends with this status."""
    return "done" if status in config.ENDED_IN_DONE else "failed"


def ended(task):
    """The status of a task that has ended, but is not in done/ or failed/ yet (`put_away`). Else ''."""
    word = (paths.read_text(Path(task) / "status", 64) or "").strip()
    return word if word in config.STATUSES else ""


def on_their_way(root, task_id):
    """The folder for a task's output files while they come. It is not in the task's own folder: on Windows, a file that a
    broken connection still has open would keep that one from being moved."""
    return Path(root) / "tmp" / f"{task_id}.out"


def write_end(task, status, result):
    """Write how a task ended. With its status there, it has ended, wherever it is."""
    atomic_write(task / "result.md", result)
    atomic_write(task / "status", (status + "\n").encode())


def close(root, task, status, result):
    """End a task: write how, drop what only the queue needed, and move it to done/ or failed/."""
    write_end(task, status, result)
    paths.remove(task / "cancel")
    shutil.rmtree(on_their_way(root, task.name), ignore_errors=True)
    put_away(root, task)


def put_away(root, task, seconds=None):
    """Move a task that has ended to done/ or failed/. On Windows, that can't be while another program has a file of it open,
    such as a virus scanner or the user's own viewer. Then the task stays where it is, and each `settle` tries again."""
    try:
        system.patiently(os.rename, task, Path(root) / place_of(ended(task)) / task.name, seconds=seconds)
    except PermissionError:
        if not system.WINDOWS:
            raise


def end(root, place, task_id, status, reason):
    """End a task that Muse did not end: say why in result.md, and move it. What Muse sent stays in out/."""
    task = Path(root) / place / task_id
    runs = Runs(task)
    close(root, task, status, f"Muse did not finish this task: {reason}. Muse was woken {runs.wakes} times and started "
                              f"{runs.count} runs.\n".encode("utf-8", "replace"))


def settle(root, now):
    """End every task whose time is over, so that nobody waits for a run that will not come."""
    root = Path(root)
    for place in ("claimed", "inbox"):
        for task_id in task_folders(root / place):
            task = root / place / task_id
            try:
                if ended(task):
                    put_away(root, task, seconds=0)
                    continue
                if place == "claimed":
                    over = why_over(task, now)
                else:
                    over = ("expired", "its deadline passed before Muse could start it") if past_deadline(task, now) else None
                if over:
                    end(root, place, task_id, *over)
            except (Refused, OSError):
                continue                       # it cannot be ended now: the next look tries again


def waiting(root):
    """The tasks in inbox/, oldest first: by the time their task.md was written, then by id."""
    folder = Path(root) / "inbox"
    found = []
    for task_id in task_folders(folder):
        if ended(folder / task_id):
            continue
        try:
            found.append((os.lstat(folder / task_id / "task.md").st_mtime, task_id))
        except OSError:
            continue                           # a folder with no task.md is no task
    return [task_id for _, task_id in sorted(found)]


def next_run(root, now, used_up=False):
    """The task to wake Muse for, with the wake's number, or (None, why there is none). One task at a time. When the weekly
    allowance is `used_up`, no other task begins, and the one that has begun goes on."""
    root = Path(root)
    settle(root, now)
    for task_id in task_folders(root / "claimed"):
        if ended(root / "claimed" / task_id):
            continue
        runs = Runs(root / "claimed" / task_id)
        if runs.working(now) or runs.starting(now):
            return None, "a task is being worked on"
        if runs.resting(now):
            return None, f"the last {runs.unanswered} wakes were not answered: the next one waits"
        break
    else:
        ids = waiting(root)
        if not ids:
            return None, "no task is waiting"
        if used_up:
            return None, "the weekly allowance is used up, so the next task waits"
        task_id = ids[0]
        system.patiently(os.rename, root / "inbox" / task_id, root / "claimed" / task_id)
    note(root / "claimed" / task_id, "woken")
    return task_id, Runs(root / "claimed" / task_id).wakes


def start(task, number):
    """A run answers its wake. Returns (the run's number, the time at which Muse may stop it): it may have been going for
    a minute before it asked.

    `number` is the wake's own. Muse can take minutes to start a run, and a second one may have been woken by then. So the
    first of them to ask gets the task, and any other is refused. The same one may ask again, for an answer that was lost.
    """
    runs = Runs(task)
    if number not in runs.open_to:
        raise Refused("another run has this task: end yours")
    if runs.unanswered:
        note(task, f"started {number}")
        runs = Runs(task)
    return runs.count, runs.last + RUN_LIMIT - 60
