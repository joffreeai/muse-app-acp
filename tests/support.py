"""What the tests share: a home folder of their own, accounts in it, and ways to run the gate, the agent and the command.

Every test runs with HOME pointing at a fresh temporary folder, so that nothing it does can reach the real accounts or
~/.ssh. No test uses the network: opening a socket fails the test.
"""
import base64
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL))

from muse_acp import agent, allowance, cli, config, conversation, gate, links, paths, prompt, report, runs, tasks  # noqa: E402

KEY_PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
# The lines around a private key, each in two pieces, so that no scanner takes a test file for a file that holds one.
PEM_HEAD = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"
PEM_TAIL = "-----END OPENSSH " + "PRIVATE KEY-----"


def fake_key(seed=1, comment="muse-2"):
    """A public key line in the right shape. Its 32 bytes are made up: only the shape is checked, not the curve."""
    blob = KEY_PREFIX + bytes((seed + number) % 256 for number in range(32))
    return "ssh-ed25519 " + base64.b64encode(blob).decode("ascii") + (f" {comment}" if comment else "") + "\n"


class Run:
    """The outcome of one call."""

    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err

    @property
    def text(self):
        return self.out.decode("utf-8", "replace")

    @property
    def lines(self):
        return self.text.splitlines()


class FakeStdin:
    """A stand-in for sys.stdin: text for `read`, bytes for `buffer`, and no file descriptor."""

    def __init__(self, text=""):
        self.buffer = io.BytesIO(text.encode("utf-8"))
        self._text = io.StringIO(text)

    def read(self, size=-1):
        return self._text.read(size)

    def fileno(self):
        raise io.UnsupportedOperation("fileno")


def no_socket(*args, **kwargs):
    raise AssertionError("a test tried to open a network connection")


class AccountTestCase(unittest.TestCase):
    """HOME is a temporary folder; `self.home` is its real path."""

    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="muse-acp-test-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        for patcher in (mock.patch.dict(os.environ, {"HOME": str(self.home)}),
                        mock.patch.object(socket.socket, "connect", no_socket),
                        mock.patch.object(socket, "create_connection", no_socket)):
            patcher.start()
            self.addCleanup(patcher.stop)

    # --- the accounts

    def set_up(self, *names):
        """Accounts with their folders. Returns the first one."""
        for name in names:
            tasks.make_folders(config.Account(name))
        return config.Account(names[0])

    def account(self, name="muse-2"):
        return config.Account(name)

    def alive(self, name="muse-2", age=0, state="ok", at=None):
        """The account's heartbeat, `age` seconds old (before `at`, which is now unless given)."""
        moment = (at or config.now_utc()) - timedelta(seconds=age)
        (self.account(name).root / ".alive").write_text(f"{config.iso(moment)} {state}\n", encoding="utf-8")

    def report(self, name="muse-2", age=0, at=None, **fields):
        """The account's allowance report: 30% used, unless fields change it."""
        now = at or config.now_utc()
        data = {"account": name, "checked_at": config.iso(now - timedelta(seconds=age)), "weekly_used_percent": 30,
                "weekly_resets_at": config.iso(now + timedelta(days=3)), "extra_used_percent": None, "ok": True, "error": None}
        data.update(fields)
        (self.account(name).root / "status.json").write_text(json.dumps(data), encoding="utf-8")

    def ready(self, name="muse-2", at=None, **fields):
        """Muse asked for work just now (at `at`, if given), and reported its allowance."""
        self.alive(name, at=at)
        self.report(name, at=at, **fields)

    # --- tasks made by hand

    def put_task(self, name, task_id="task-one", text="---\nid: task-one\n---\n\nDo it.\n", inputs=None, where="inbox"):
        """A task folder in an account's queue, with input files {relative path: bytes}."""
        folder = self.account(name).root / where / task_id
        (folder / "in").mkdir(parents=True)
        (folder / "task.md").write_text(text, encoding="utf-8")
        for relative, data in (inputs or {}).items():
            path = folder / "in" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    # --- running the gate and the command, in this process

    def gate(self, command, stdin=b"", account="muse-2", stdout=None, words=None):
        """One gate call, as sshd would make it. `command` is what Muse sent (or `words` as argv)."""
        if isinstance(command, str):
            command = command.encode("utf-8")
        out, err = stdout or io.BytesIO(), io.StringIO()
        code = gate.run(account, command, io.BytesIO(stdin) if isinstance(stdin, bytes) else stdin, out, err, words=words)
        return Run(code, out.getvalue() if hasattr(out, "getvalue") else b"", err.getvalue())

    def gate_put(self, words, data=b"", **more):
        """`put <words>` with the data and its size, as Muse is told to send a file."""
        return self.gate(f"put {words} {len(data)}", data, **more)

    def gate_finish(self, words, result=b"", **more):
        """`finish <words>` with the result and its size."""
        return self.gate(f"finish {words} {len(result)}", result, **more)

    def cli(self, *argv, stdin=""):
        """One `muse-acp` call, in this process."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, "stdin", FakeStdin(stdin)):
            code = cli.main(list(argv))
        return Run(code, out.getvalue().encode("utf-8"), err.getvalue())

    def file(self, relative, data=b"data"):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def gate_log(self, name="muse-2"):
        path = self.account(name).log
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def tree(self, folder):
        """Every file and folder under a folder, as sorted relative paths: for "nothing changed" checks."""
        folder = Path(folder)
        return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))
