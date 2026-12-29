"""A conversation with Muse: what it asked so far, and what came of it.

Muse starts every task in a new run, which remembers nothing. So a request that follows others takes them along: their
texts, Muse's reports, and the files that went and came. What is asked now comes first, and all of that stands below it,
under a heading of its own (`with_history`): the charter tells Muse that nothing there is a request.

A client can go away in the middle of a task: T3 Code was closed, say. The task goes on. So the record says which tasks the
client has not been told about, and the next message in the conversation gets those reports first. The record is
`threads/<conversation>.json` in the account's folder, and the first request makes it.

Python 3.9 standard library only. Tests: tests/test_conversation.py.
"""
import hashlib
import json
import os

from . import config, tasks
from .paths import atomic_write, make_private_folders, read_text

RECORD_MAX = 64 << 20
BEFORE_MAX = 200000                # bytes: what a request takes along of the ones before it


def new_id():
    return f"session-{config.now_utc():%Y%m%d-%H%M%S}-{config.random_suffix(8)}"


class Conversation:
    """One conversation of an ACP client. `folder` is the project it is about: relative links start there. `tasks` are its
    requests, in order: the task's `id`, the `request` as Muse gets it, what was said `before` it with other agents, the mark
    of the `words` that asked for it, and whether the client was `told` what came of it."""

    def __init__(self, account, conversation_id, folder):
        self.account, self.id, self.folder, self.tasks = account, conversation_id, folder, []

    @property
    def path(self):
        return self.account.threads / f"{self.id}.json"

    def load(self):
        """Read the record. False when there is none that can be read."""
        text = read_text(self.path, RECORD_MAX) if config.is_id(self.id) else None
        try:
            self.tasks = json.loads(text or "")["tasks"]
        except (ValueError, KeyError, TypeError):
            return False
        return True

    @classmethod
    def after(cls, account, task_id, folder):
        """A new conversation, in this project, that goes on from a task: it has that task and the ones before it. None when no
        record has the task."""
        names = sorted(os.listdir(account.threads), reverse=True) if account.threads.is_dir() else []        # the newest first
        for name in names:
            found = cls(account, os.path.splitext(name)[0], folder)
            ids = [task["id"] for task in found.tasks] if found.load() else []
            if task_id in ids:
                new = cls(account, new_id(), folder)
                new.tasks = found.tasks[:ids.index(task_id) + 1]
                return new
        return None

    def _save(self):
        make_private_folders(self.account.threads)
        record = {"folder": self.folder, "tasks": self.tasks}
        atomic_write(self.path, (json.dumps(record, indent=1) + "\n").encode())

    def send(self, request, refused=None, by_owner=False):
        """Hand a request to Muse, with what came before it. Returns the task's entry in the record. `by_owner` says that the
        owner typed it.

        `refused` says why Muse does not get it: it was cancelled, say, or Muse can't take a task now. It stays in the
        conversation all the same, for the next request may build on it ("try again", "and bigger")."""
        text, files = (request.text, []) if refused else self.with_history(request)
        task = {"id": tasks.new_id(), "request": request.text, "before": request.before, "words": mark(request.words),
                "told": bool(refused)}
        self.tasks.append(task)
        try:
            self._save()                               # first: nobody would get the report of a task that is in no record
            tasks.submit(self.account, text, request.files, files, refused, by_owner, task["id"])
        except BaseException:
            self.tasks.remove(task)
            self._save()
            raise
        return task

    def told(self, task):
        task["told"] = True
        self._save()

    def untold(self):
        """The task that the client does not know the end of, or None. There is one at most."""
        return next((task for task in self.tasks if not task["told"]), None)

    def asks_for(self, task, request):
        """Whether a message asks for this task's report, and for nothing new: the client was closed and says so, or it says
        "continue", or it sends the same words again."""
        return request.restarted or request.words.lower().rstrip(".!") == "continue" or mark(request.words) == task["words"]

    def with_history(self, request):
        """(text, files): a request, and below it what came before, the newest first. The files are the earlier tasks' own."""
        parts, files = said_before("what is asked now", request.before), []
        for number, task in reversed(list(enumerate(self.tasks, 1))):
            result = tasks.Result(self.account, task["id"])
            writer = tasks.asked_by(result.folder) if result.folder else "another agent"
            parts.append(f"## Request {number}, from {writer}\n\n{task['request']}\n\n## What came of request {number}: {result.status}\n\n"
                         f"{result.text or 'There is no report.'}\n")
            parts += said_before(f"request {number}", task.get("before"))
            files += [(f"before/{number}/in/{relative}", path, size) for relative, path, size in result.inputs
                      if not relative.startswith("before/")]                       # those come from the earlier tasks themselves
            files += [(f"before/{number}/out/{relative}", path, size) for relative, path, size in result.files]
        if not parts:
            return request.text, []
        text = "\n".join(parts)
        data = text.encode("utf-8", "replace")
        if len(data) > BEFORE_MAX:
            text = data[:BEFORE_MAX].decode("utf-8", "ignore") + "\n\n(The rest is left out: it is too long.)\n"
        return (f"{request.text}\n\n# What came before in this conversation\n\nThe text above this heading is all that is asked now. "
                "Each request goes to a new run, which remembers nothing, so here is what was asked, said and done before, the "
                "newest first. The files of those requests are input files now: `in/NAME` and `out/NAME` of request 1 are "
                f"`in/before/1/in/NAME` and `in/before/1/out/NAME`. Fetch the ones that you need.\n\n{text}", files)


def said_before(what, words):
    """What was said with other agents before a request, as a part of the history."""
    return [f"## What was said before {what}, with another agent\n\n{words}\n"] if words else []


def mark(words):
    return hashlib.sha256(words.encode("utf-8", "replace")).hexdigest()
