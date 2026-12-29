"""T3 Code, asked by the agent that it started: did the user type the request that goes to Muse?

Muse may do more for its owner than for another agent (`muse-side/charter.md`). What an agent sent is not marked in every
case, and a prompt holds more than the message: T3 Code's own instructions, or what other agents said before. So the
prompt's text proves nothing. T3 Code gives each agent that it starts the address of its own MCP server, which can read the
agent's thread, with the writer of each message. The request must be, word for word, a message that the user wrote in the
thread's present run, and no agent may have written into that run.

When there is any doubt, the answer is no: when a new version of T3 Code writes its prompts in another way, say.

Python 3.9 standard library only. Tests: tests/test_t3.py.
"""
import json
import os
import re
import urllib.request

from . import __version__
from .prompt import ATTACHED_RE

THREAD, ENDPOINT, AUTHORIZATION = "T3CODE_THREAD_ID", "T3_ACP_MCP_ENDPOINT", "T3_ACP_MCP_AUTHORIZATION"
VERSION = "2026-07-28"             # of MCP: from this one on, a single request is enough, and no session stays behind
TIMEOUT = 10                       # seconds
ANSWER_MAX = 8 << 20
NEWEST, TEXT_MAX = 10, 20000       # how many messages are read, and how much of each: the most that T3 Code gives at once
# What a message has with it, such as a file: a link in the thread, but `[File: logo.png; ref=file_1]` in the prompt, with a
# block below the text that says what it is.
IN_THREAD_RE = re.compile(r"!?\[[^\[\]\n]{0,512}\]\(t3-context://[^\s)]{1,200}\)")
IN_PROMPT_RE = re.compile(r"\[[A-Z][^\[\]:;\n]*: [^\[\];\n]*; ref=[^\[\]\s]+\]")
BLOCK, BLOCK_END = "<t3_context version=", "</t3_context>"


def typed_by_the_user(words):
    """Whether these words are a message of the user's that the thread's present run answers."""
    if not (os.environ.get(THREAD) and os.environ.get(ENDPOINT)):
        return False
    try:
        found = ask("t3_thread_read", threadId=os.environ[THREAD], limit=NEWEST, maxCharsPerItem=TEXT_MAX)
        run = found["thread"]["activeRunId"]
        messages = [item for item in found["items"] if item["type"] == "user_message" and item["runId"] == run]
        by_user = all(item["createdBy"] == "user" for item in messages)
        texts = [IN_THREAD_RE.sub("", item["text"]).split() for item in messages if not item["textTruncated"]]
    except Exception:              # whatever it is: T3 Code did not say so
        return False
    return bool(run) and by_user and as_typed(words).split() in texts


def as_typed(words):
    """A request without what T3 Code writes into it for the things that the message has with it."""
    words = ATTACHED_RE.sub("", words)
    start = words.rfind(BLOCK)
    end = words.find(BLOCK_END, start)
    if 0 <= start < end:
        words = words[:start] + words[end + len(BLOCK_END):]
    return IN_PROMPT_RE.sub("", words)


def ask(tool, **arguments):
    """What a tool of T3 Code's MCP server returns."""
    about = {"protocolVersion": VERSION, "clientCapabilities": {}, "clientInfo": {"name": "muse-subagent", "version": __version__}}
    answer = post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": tool, "arguments": arguments, "_meta": {f"io.modelcontextprotocol/{key}": value for key, value in about.items()}}})
    return answer["result"]["structuredContent"]


def post(message):
    """Send one request to T3 Code, and return the answer."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "Authorization": os.environ.get(AUTHORIZATION, ""), "MCP-Protocol-Version": VERSION,
               "Mcp-Method": message["method"], "Mcp-Name": message["params"]["name"]}
    request = urllib.request.Request(os.environ[ENDPOINT], json.dumps(message).encode(), headers)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=TIMEOUT) as response:
        return answer_in(response.read(ANSWER_MAX).decode())


def answer_in(text):
    """The answer in a response's body: JSON, or a stream of events that hold JSON."""
    if text.lstrip().startswith("{"):
        return json.loads(text)
    for line in text.splitlines():
        if line.startswith("data:") and line[5:].strip():
            message = json.loads(line[5:])
            if "id" in message:
                return message
    return None
