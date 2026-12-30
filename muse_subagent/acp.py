"""`muse-subagent acp <account>`: a Muse account as an agent, for any client of the Agent Client Protocol (ACP).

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

Python 3.9 standard library only. Tests: tests/test_acp.py.
"""
import os
import threading

from . import __version__, config, follow, report, t3, tasks
from .conversation import Conversation, new_id
from .jsonrpc import FAILED, WRONG_PARAMS, WRONG_REQUEST, Failure, Server
from .paths import Refused
from .prompt import Request

PROTOCOL = 1
NO_SESSION, USED_UP = -32002, -32003                   # ACP's own error codes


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


class Agent(Server):
    def __init__(self, account, reader, writer):
        super().__init__(reader, writer)
        self.account, self.sessions = account, {}
        self.methods = {"initialize": self.initialize, "session/new": self.new, "session/resume": self.resume,
                        "session/cancel": self.cancel}

    def request(self, number, method, params):
        """The answer to a prompt comes when its turn is over, and all others are answered at once."""
        if method == "session/prompt":
            self.prompt(number, params)
        else:
            super().request(number, method, params)

    def notice(self, method, params):
        if method == "session/cancel":
            self.cancel(params)

    def initialize(self, _params):
        return {"protocolVersion": PROTOCOL, "authMethods": [],
                "agentInfo": {"name": "muse-subagent", "title": "Muse", "version": __version__},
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
            turn.closed.set()                          # before the answer: the client's next message may follow it at once
            return self.fail(number, error)
        turn.closed.set()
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
            except (Failure, Cancelled):
                pass                                   # that is about the old task, and the message is about something new
            request = Request(blocks, conversation.folder)       # that took a while: its links may lead elsewhere now
        refusal, by_owner = request.refusal, t3.typed_by_the_user(request.words)
        if turn.closed.is_set():                       # while the old task went on, or while T3 Code was asked
            conversation.send(request, "it was cancelled")
            raise Cancelled
        if not refusal:
            try:
                follow.check(self.account)
                task = conversation.send(request, by_owner=by_owner)
            except follow.NoMuse as error:
                refusal = error
            except Refused as error:                   # its files are too large together, say
                request.refuse(error)
                refusal = error
        if refusal:                                    # at once, so that the client can ask another agent
            conversation.send(request, str(refusal))
            raise as_failure(refusal)
        self.follow(turn, task, request)

    def follow(self, turn, task, request=None, more=False):
        """Show how a task goes until it ends, and then what came of it. `request` is there when the task is new, and `more`
        when another task's report follows in the same answer."""
        card = Card(self, turn)
        sent = [f"Sent: {tasks.describe(request.files)}"] if request and request.files else []
        notes = request.notes if request else []

        def show(title, files):
            card.show(title, sent + ([f"So far: {tasks.describe(files)}"] if files else []) + notes)
        try:
            result = follow.until_over(self.account, task["id"], show, turn.closed, new=request is not None)
        except follow.Stopped:
            tasks.cancel(self.account, task["id"])
            turn.conversation.told(task)
            card.show("Cancelled", status="failed")
            raise Cancelled from None
        except follow.NoMuse as error:
            turn.conversation.told(task)
            card.show("Muse can't take the task", status="failed")
            raise as_failure(error) from None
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


def as_failure(error):
    """Why Muse did not get a message, as ACP says it: a used-up allowance has a code of its own, and the time of the reset."""
    if isinstance(error, follow.NoMuse) and error.view["problem"] == "used up":
        return Failure(str(error), USED_UP, **({"resetsAt": error.view["resets_at"]} if error.view["resets_at"] else {}))
    return Failure(str(error), FAILED)


def folder_of(params):
    folder = params.get("cwd")
    if not isinstance(folder, str) or not os.path.isabs(folder):
        raise Failure("cwd must be an absolute path", WRONG_PARAMS)
    return folder
