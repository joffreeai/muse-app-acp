"""A task on its way: how it stands, in words, until it ends. For the ACP agent and the MCP server.

Somebody waits for the task. So when Muse stays out of reach, the task is taken back, and they can do it in another way.

Python 3.9 standard library only. Tests: tests/test_acp.py and tests/test_mcp.py.
"""
import time

from . import tasks

LOOK_EVERY = 2                     # seconds between two looks at a task
QUIET_MAX = 150                    # Muse asks for work every minute, but not while this computer sleeps: a new task waits so long
STUCK_MAX = 900                    # a task that no run works on, for a reason that lasts so long, is taken back


class NoMuse(Exception):
    """Muse can't take a task now. `view` says how the account stands (`tasks.look`)."""

    def __init__(self, account, view, more=""):
        super().__init__(f"Muse account {account.name} can't take a task now: {view['why']}{more}")
        self.view = view


class Stopped(Exception):
    """Whoever waited for the task does not wait any more."""


def check(account):
    """NoMuse when a new task would only wait. A quiet Muse may be back in a minute, so that is no reason yet."""
    view = tasks.look(account)
    if view["problem"] not in (None, "quiet"):
        raise NoMuse(account, view)


def until_over(account, task_id, show, stop, new):
    """Look at a task until it ends, and return what came of it. `show` gets its title and the files that came, at each look.
    `new` says that it was handed over just now.

    Stopped when the event `stop` is set. NoMuse when the task had to be taken back."""
    since, patience = None, QUIET_MAX if new else STUCK_MAX             # how long Muse may be away, and no run works on it
    while True:
        state = tasks.task_state(account, task_id)
        if state["state"] not in ("waiting", "claimed"):
            return tasks.Result(account, task_id)
        view = tasks.look(account)
        if view["problem"] and not state["working"] and not state["held"]:
            title, since = f"Waiting for Muse: {view['why']}", since or time.monotonic()
            if time.monotonic() - since > patience:
                tasks.cancel(account, task_id, "failed", f"it was taken back, because {view['why']}")
                raise NoMuse(account, view, ". The task was taken back")
        else:
            title, since, patience = title_of(state), None, STUCK_MAX
        show(title, state["files"])
        if stop.wait(LOOK_EVERY):
            raise Stopped


def title_of(state):
    if state["state"] == "waiting":
        ahead = state["ahead"]
        return f"Waiting: Muse has {ahead} other task{'s' if ahead > 1 else ''} first" if ahead else "Waiting for Muse to take the task"
    if state["held"]:
        return "Muse is done, but another program has a file of the task open. Close it there"
    if state["working"]:
        return "Muse is at work" + (f", run {state['run']}" if state["run"] > 1 else "")
    return "Muse is waking up" if state["run"] == 0 else "Waiting for Muse's next run"
