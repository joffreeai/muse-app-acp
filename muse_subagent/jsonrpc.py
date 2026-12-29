"""JSON-RPC 2.0 over stdin and stdout, one message a line: what the ACP agent (`acp.py`) and the MCP server (`mcp.py`) share.

Python 3.9 standard library only. Tests: tests/test_acp.py and tests/test_mcp.py.
"""
import json
import sys
import threading
import traceback

from .paths import Refused, clean

UNREADABLE, WRONG_REQUEST, NO_METHOD, WRONG_PARAMS, FAILED = -32700, -32600, -32601, -32602, -32603


class Failure(Exception):
    """An error that the client gets as the answer to its request."""

    def __init__(self, message, code=FAILED, **data):
        super().__init__(message)
        self.error = {"code": code, "message": message}
        if data:
            self.error["data"] = data


class Server:
    """The side that answers. The client started this program, and closes its stdin when it goes away.

    A subclass has `methods`, {name: function of the params that returns the result}. It overrides `request` for a request
    that is answered later, from a thread of its own, and `notice` for messages that get no answer."""

    methods = {}

    def __init__(self, reader, writer):
        self.reader, self.writer, self.lock = reader, writer, threading.Lock()

    def serve(self):
        """Answer the client until it closes stdin."""
        for line in self.reader:
            try:
                message = json.loads(line)
            except (ValueError, RecursionError):       # the second is for one that is nested too deeply
                if line.strip():
                    self.fail(None, Failure("this line is not JSON", UNREADABLE))
                continue
            if not isinstance(message, dict):
                self.fail(None, Failure("this line is not a request", WRONG_REQUEST))
            elif "id" not in message:
                if isinstance(message.get("params"), dict):
                    self.notice(message.get("method"), message["params"])
            elif "result" not in message and "error" not in message:       # those answer a request, and this side makes none
                self.take(message["id"], message.get("method"), message.get("params"))

    def write(self, message):
        try:
            with self.lock:
                self.writer.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
                self.writer.flush()
        except (OSError, ValueError):
            pass                                       # the client went away: `serve` ends when it sees the end of stdin

    def fail(self, number, error):
        self.write({"id": number, "error": error_of(error)})

    def take(self, number, method, params):
        try:
            if not isinstance(method, str):
                raise Failure("a request names its method", WRONG_REQUEST)
            if not isinstance(params, dict) and params is not None:
                raise Failure("params must be an object", WRONG_PARAMS)
            self.request(number, method, params or {})
        except Exception as error:
            self.fail(number, error)

    def request(self, number, method, params):
        if method not in self.methods:
            raise Failure(f"there is no method {clean(method)}", NO_METHOD)
        self.write({"id": number, "result": self.methods[method](params)})

    def notice(self, method, params):
        """A message without an id."""


def error_of(error):
    """What went wrong, as the client gets it. A bug leaves its traceback on stderr, which clients keep in their logs."""
    if isinstance(error, Failure):
        return error.error
    if isinstance(error, Refused):
        return {"code": FAILED, "message": str(error)}
    traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)
    return {"code": FAILED, "message": f"muse-subagent failed: {error.__class__.__name__}: {error}"}
