"""`muse-acp serve <account>`: a Muse account as an agent, for any client of the Agent Client Protocol (ACP).

The client starts this program and talks to it in JSON-RPC, one message a line, over stdin and stdout. T3 Code starts one
for each thread. What it asks (https://agentclientprotocol.com, version 1), and what happens:

    initialize          who this is, and what it can do
    session/new         a conversation. Nothing is written before its first message
    session/resume      a conversation from before: the client was closed, and is back
    session/prompt      a message. It becomes one task for Muse (`conversation.py`). The client sees one tool call, which says
                        how the task stands, and then Muse's report (`report.py`)
    session/cancel      cancel that task

When this program ends, Muse goes on with the task. The conversation gets the report when it is resumed.

When Muse can't take a task, because its allowance is used up, say, the client gets an error at once.

The client's own tools and its MCP servers are not for Muse, which works on a computer of its own: they are ignored here.

Python 3.9 standard library only. Tests: tests/test_agent.py.
"""
import json
import sys
import threading
import time
import traceback

from . import __version__, config, report, tasks
from .conversation import Conversation, new_id
from .paths import Refused, clean
from .prompt import Request

PROTOCOL = 1
UNREADABLE, WRONG_REQUEST, NO_METHOD, WRONG_PARAMS, FAILED = -32700, -32600, -32601, -32602, -32603     # JSON-RPC's codes
NO_SESSION, USED_UP = -32002, -32003                                                                   # ACP's own
LOOK_EVERY = 2                     # seconds between two looks at a task
QUIET_MAX = 150                    # Muse asks for work every minute, but not while this computer sleeps: a new task waits so long
STUCK_MAX = 900                    # a task that no run works on, for a reason that lasts so long, is taken back


class Failure(Exception):
    """An error that the client gets as the answer to its request."""

    def __init__(self, message, code=FAILED, **data):
        super().__init__(message)
        self.error = {"code": code, "message": message}
        if data:
            self.error["data"] = data


class Cancelled(Exception):
    """The client cancelled the turn."""


class Session:
    """A conversation that is open here, and its newest turn."""

    def __init__(self, conversation):
        self.conversation, self.turn = conversation, None


class Turn:
    """One message, and the thread that works on it. `closed` is set when the client cancels it, and when its answer is
    ready: from then on the next message may come."""

    def __init__(self, conversation):
        self.conversation, self.closed, self.thread = conversation, threading.Event(), None


class Agent:
    def __init__(self, account, reader, writer):
        self.account, self.reader, self.writer = account, reader, writer
        self.sessions, self.lock = {}, threading.Lock()
        self.methods = {"initialize": self.initialize, "session/new": self.new, "session/resume": self.resume,
                        "session/cancel": self.cancel}

    # --- the messages

    def serve(self):
        """Answer the client until it closes stdin. Each message has a thread of its own, so that a cancel gets through."""
        for line in self.reader:
            try:
                message = json.loads(line)
            except ValueError:
                if line.strip():
                    self.fail(None, Failure("this line is not JSON", UNREADABLE))
                continue
            if not isinstance(message, dict):
                self.fail(None, Failure("this line is not a request", WRONG_REQUEST))
            elif "id" not in message:
                self.notice(message)
            elif "result" not in message and "error" not in message:       # those answer a request, and this agent makes none
                self.take(message["id"], message)

    def write(self, message):
        try:
            with self.lock:
                self.writer.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
                self.writer.flush()
        except (OSError, ValueError):
            pass                                       # the client went away: `serve` ends when it sees the end of stdin

    def fail(self, number, error):
        self.write({"id": number, "error": error_of(error)})

    def notice(self, message):
        """A message without an id, which gets no answer. A cancel is the only one that means something here."""
        if message.get("method") == "session/cancel" and isinstance(message.get("params"), dict):
            self.cancel(message["params"])

    def take(self, number, message):
        """One request. The answer to a prompt comes when its turn is over, and all others are answered at once."""
        method, params = message.get("method"), message.get("params")
        try:
            if not isinstance(method, str):
                raise Failure("a request names its method", WRONG_REQUEST)
            if not isinstance(params, dict) and params is not None:
                raise Failure("params must be an object", WRONG_PARAMS)
            if method == "session/prompt":
                self.prompt(number, params or {})
            elif method in self.methods:
                self.write({"id": number, "result": self.methods[method](params or {})})
            else:
                raise Failure(f"this agent has no method {clean(method)}", NO_METHOD)
        except Exception as error:
            self.fail(number, error)

    def initialize(self, _params):
        return {"protocolVersion": PROTOCOL, "authMethods": [],
                "agentInfo": {"name": "muse-app-acp", "title": "Muse", "version": __version__},
                "agentCapabilities": {"loadSession": False, "sessionCapabilities": {"resume": {}},
                                      "promptCapabilities": {"image": False, "audio": False, "embeddedContext": False}}}

    def new(self, params):
        if not self.account.is_set_up():
            raise Failure(f"Muse account {self.account.name} can't be used: {tasks.look(self.account)['why']}")
        conversation = Conversation(self.account, new_id(), folder_of(params))
        self.sessions[conversation.id] = Session(conversation)
        return {"sessionId": conversation.id}

    def resume(self, params):
        conversation = Conversation(self.account, str(params.get("sessionId")), folder_of(params))
        if conversation.id not in self.sessions:
            if not conversation.load():
                raise self.unknown(params)
            self.sessions[conversation.id] = Session(conversation)
        return {}

    def cancel(self, params):
        session = self.sessions.get(str(params.get("sessionId")))
        if session and session.turn:
            session.turn.closed.set()
        return {}

    def unknown(self, params):
        return Failure("this conversation is not known here", NO_SESSION, sessionId=params.get("sessionId"))

    # --- a turn: from a message to its answer

    def prompt(self, number, params):
        session = self.sessions.get(str(params.get("sessionId")))
        if session is None:
            raise self.unknown(params)
        before, turn = session.turn, Turn(session.conversation)
        if before and not before.closed.is_set():
            raise Failure("Muse still works on the last message of this conversation", WRONG_REQUEST)
        turn.thread = threading.Thread(target=self.work, args=(number, turn, before, params.get("prompt")), daemon=True)
        session.turn = turn
        turn.thread.start()

    def work(self, number, turn, before, blocks):
        if before:
            before.thread.join()                       # one that was cancelled a moment ago still has to end, and to answer
        try:
            self.answer(turn, blocks)
            outcome = {"result": {"stopReason": "end_turn"}}
        except Cancelled:
            outcome = {"result": {"stopReason": "cancelled"}}
        except Exception as error:
            outcome = {"error": error_of(error)}
        turn.closed.set()                              # before the answer: the client's next message may follow it at once
        self.write({"id": number, **outcome})

    def answer(self, turn, blocks):
        """What the client gets: first the report that it still misses, when there is one, and then what comes of its message.
        A message that Muse does not get stays in the conversation too (`Conversation.send`)."""
        conversation = turn.conversation
        request, task = Request(blocks, conversation.folder), conversation.untold()
        if task is None and request.restarted:
            if not conversation.tasks:
                raise Failure("there is no task here to go on with: say again what Muse should do")
            task = conversation.tasks[-1]              # it was told, but the client may have missed it
        if task and conversation.asks_for(task, request):
            return self.follow(turn, task)
        if task and not request.refusal:
            try:
                self.follow(turn, task, more=True)
            except Failure:
                pass                                   # it is the old task's: the message is about something new
            except Cancelled:
                conversation.send(request, "it was cancelled")
                raise
            request = Request(blocks, conversation.folder)       # that took a while: its links may lead elsewhere now
        view = tasks.look(self.account)
        refusal = request.refusal or (self.no_muse(view) if view["problem"] not in (None, "quiet") else None)
        if not refusal:
            try:
                task = conversation.send(request)
            except Refused as error:                   # its files are too large together, say
                request.refuse(error)
                refusal = error
        if refusal:                                    # at once, so that the client can ask another agent
            conversation.send(request, str(refusal))
            raise refusal
        self.follow(turn, task, request)

    def no_muse(self, view, more=""):
        message = f"Muse account {self.account.name} can't take a task now: {view['why']}{more}"
        if view["problem"] != "used up":
            return Failure(message)
        return Failure(message, USED_UP, **({"resetsAt": view["resets_at"]} if view["resets_at"] else {}))

    def follow(self, turn, task, request=None, more=False):
        """Show how a task goes until it ends, and then what came of it. `request` is there when the task is new, and `more`
        when another task's report follows in the same answer."""
        card = Card(self, turn)
        sent = [f"Sent: {tasks.describe(request.files)}"] if request and request.files else []
        notes = request.notes if request else []
        since, patience = None, QUIET_MAX if request else STUCK_MAX      # how long Muse may be away, and no run works on it
        while True:
            state = tasks.task_state(self.account, task["id"])
            if state["state"] not in ("waiting", "claimed"):
                break
            view = tasks.look(self.account)
            if view["problem"] and not state["working"]:
                title, since = f"Waiting for Muse: {view['why']}", since or time.monotonic()
                if time.monotonic() - since > patience:
                    self.drop(turn, task)
                    card.show("Muse can't take the task", status="failed")
                    raise self.no_muse(view, ". The task was taken back")
            else:
                title, since, patience = title_of(state), None, STUCK_MAX
            here = [f"So far: {tasks.describe(state['files'])}"] if state["files"] else []
            card.show(title, sent + here + notes)
            if turn.closed.wait(LOOK_EVERY):
                self.drop(turn, task)
                card.show("Cancelled", status="failed")
                raise Cancelled
        result = tasks.Result(self.account, task["id"])
        if result.folder is None:
            turn.conversation.told(task)
            card.show("The task is gone", status="failed")
            raise Failure(f"the task {task['id']} is no longer in the folder of Muse account {self.account.name}: say again what "
                          f"Muse should do")
        failed = result.status not in config.ENDED_IN_DONE
        card.show({"done": "Muse is done", "blocked": "Muse needs something", "cancelled": "Cancelled"}.get(result.status, "Muse did not do it"),
                  sent + ([f"Made: {tasks.describe(result.files)}"] if result.files else []), "failed" if failed else "completed")
        text = report.write(result, notes) + ("\n\n" if more else "")          # clients put one report right behind the other
        self.update(turn, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}})
        turn.conversation.told(task)
        if failed:
            raise Failure("Muse did not do this task: its report says why")

    def drop(self, turn, task):
        """Cancel a task that the client no longer waits for."""
        tasks.cancel(self.account, task["id"])
        turn.conversation.told(task)

    def update(self, turn, update):
        self.write({"method": "session/update", "params": {"sessionId": turn.conversation.id, "update": update}})


class Card:
    """The tool call that shows how a task stands. It is sent when something changed."""

    def __init__(self, agent, turn):
        self.agent, self.turn = agent, turn
        self.id, self.shown = f"muse-{config.random_suffix(12)}", None

    def show(self, title, lines=(), status="in_progress"):
        fields = {"title": title, "status": status,
                  "content": [{"type": "content", "content": {"type": "text", "text": line}} for line in lines]}
        if fields != self.shown:
            first = {"sessionUpdate": "tool_call", "kind": "other"} if self.shown is None else {"sessionUpdate": "tool_call_update"}
            self.agent.update(self.turn, {**first, "toolCallId": self.id, **fields})
            self.shown = fields


def title_of(state):
    if state["state"] == "waiting":
        ahead = state["ahead"]
        return f"Waiting: Muse has {ahead} other task{'s' if ahead > 1 else ''} first" if ahead else "Waiting for Muse to take the task"
    if state["working"]:
        return "Muse is at work" + (f", run {state['run']}" if state["run"] > 1 else "")
    return "Muse is waking up" if state["run"] == 0 else "Waiting for Muse's next run"


def error_of(error):
    """What went wrong, as the client gets it. A bug leaves its traceback on stderr, which clients keep in their logs."""
    if isinstance(error, Failure):
        return error.error
    if isinstance(error, Refused):
        return {"code": FAILED, "message": str(error)}
    traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)
    return {"code": FAILED, "message": f"muse-acp failed: {error.__class__.__name__}: {error}"}


def folder_of(params):
    folder = params.get("cwd")
    if not isinstance(folder, str) or not folder.startswith("/"):
        raise Failure("cwd must be an absolute path", WRONG_PARAMS)
    return folder
