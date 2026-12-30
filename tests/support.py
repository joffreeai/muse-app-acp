"""What the tests share: a home folder of their own, accounts in it, and ways to run the gate, the agent and the command.

Every test runs with a fresh temporary folder as the home folder, so that nothing it does can reach the real accounts or
~/.ssh. No test uses the network: opening a socket fails the test.
"""
import base64
import contextlib
import io
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL))

from muse_subagent import (acp, allowance, cli, config, connect, conversation, follow, gate, jsonrpc, links, mcp, paths,  # noqa: E402
                           prompt, report, runs, system, t3, tasks)

WINDOWS = system.WINDOWS
HOSTS = "C:/Windows/System32/drivers/etc/hosts" if WINDOWS else "/etc/hosts"      # a file that every computer has, in no project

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
    """A stand-in for sys.stdin: bytes for `buffer`, and no terminal unless a test says so."""

    def __init__(self, text="", terminal=False):
        self.buffer, self.terminal = io.BytesIO(text.encode("utf-8")), terminal

    def isatty(self):
        return self.terminal


class Client:
    """A client that starts `muse-subagent <command>` as a program of its own, and talks to it in JSON-RPC. `limits` are other
    values for `follow.py`, and `more` is code that the program runs first."""

    def __init__(self, *command, more="", cwd=None, **limits):
        code = ["import sys", f"sys.path.insert(0, {str(SKILL)!r})", "from muse_subagent import cli, conversation, follow, mcp, t3, tasks",
                *(f"follow.{name} = {value}" for name, value in {"LOOK_EVERY": 0.01, **limits}.items()), more,
                f"sys.exit(cli.main({list(command)!r}))"]
        self.program = subprocess.Popen([sys.executable, "-c", "\n".join(code)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, cwd=cwd)
        self.number, self.notes, self.answers, self.errors = 0, [], {}, b""
        self.guard = threading.Timer(60, self.program.kill)        # so that a test never waits for ever
        self.guard.start()

    def leave(self, kill=False):
        """Go away: close the program's stdin, or kill it. Returns its exit code."""
        if not self.program.stdin.closed:
            if kill:
                self.program.kill()
            self.errors += self.program.communicate(timeout=20)[1]
        self.guard.cancel()
        return self.program.returncode

    def write(self, data):
        self.program.stdin.write(data)
        self.program.stdin.flush()

    def send(self, method, params=None, notification=False):
        """Send a request, and return its number."""
        self.number += 1
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        self.write(json.dumps(message if notification else {**message, "id": self.number}).encode() + b"\n")
        return self.number

    def hear(self):
        """The next message of the program."""
        line = self.program.stdout.readline()
        assert line, "the program ended, or said nothing for a minute"
        message = json.loads(line)
        assert message["jsonrpc"] == "2.0", message
        if "method" in message:
            self.notes.append(message["params"])
        else:
            self.answers[message["id"]] = message
        return message

    def answer(self, number):
        while number not in self.answers:
            self.hear()
        return self.answers.pop(number)

    def call(self, method, params=None):
        return self.answer(self.send(method, params))


def no_socket(*args, **kwargs):
    raise AssertionError("a test tried to open a network connection")


def symlink(*args, make=os.symlink, **kwargs):
    """`os.symlink`, for Windows, where a user needs a right for it."""
    try:
        make(*args, **kwargs)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        raise unittest.SkipTest("Windows lets this user make no symlinks: turn on Developer Mode") from None


class AccountTestCase(unittest.TestCase):
    """The home folder is a temporary one; `self.home` is its real path."""

    maxDiff = None

    def setUp(self):
        where = Path.home() if WINDOWS else None                    # Windows' temporary folder is in a hidden one: no place for a project
        self.tmp = tempfile.TemporaryDirectory(prefix="muse-subagent-test-", dir=where)
        self.addCleanup(system.patiently, self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        for patcher in (mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}),
                        mock.patch.object(socket.socket, "connect", no_socket),
                        mock.patch.object(socket, "create_connection", no_socket),
                        *([mock.patch.object(os, "symlink", symlink)] if WINDOWS else [])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def bare_environment(self, **more):
        """What a program gets that sshd starts: next to nothing."""
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        if WINDOWS:
            env = {"USERPROFILE": str(self.home), "SYSTEMROOT": os.environ["SYSTEMROOT"], "PATH": os.environ["SYSTEMROOT"] + r"\System32"}
        return {**env, **more}

    def assertMode(self, path, mode):
        """Who may do what with a file. On Windows, that is not in its mode."""
        if not WINDOWS:
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), mode, path)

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

    # --- Muse's part, done with the gate

    def wake(self, name="muse-2"):
        """Muse's hook asks for work, and Muse claims the task that waits. Returns its id, and the task's text."""
        inbox, ends = self.account(name).root / "inbox", time.monotonic() + 20
        while not os.listdir(inbox) and time.monotonic() < ends:
            time.sleep(0.01)
        said = self.gate("watch", account=name).text
        self.assertTrue(said.startswith("wake: "), said)
        task_id, number = said.split()[-2:]
        self.claimed = self.gate(f"claim {task_id} {number}", account=name)
        self.assertEqual(self.claimed.code, 0, self.claimed.err)
        return task_id, self.claimed.text.split("# The task: everything below this line\n\n", 1)[1].split("---\n\n", 1)[1]

    def do(self, status="done", result="Here it is.", **outputs):
        """Muse does the task that waits."""
        task_id, text = self.wake()
        for name, data in outputs.items():
            self.assertEqual(self.gate_put(f"{task_id} out/{name.replace('__', '.')}", data).code, 0)
        self.assertEqual(self.gate_finish(f"{task_id} {status}", result.encode()).code, 0)
        return task_id, text

    def tasks_in(self, *places, name="muse-2"):
        return sorted(task_id for place in places for task_id in os.listdir(self.account(name).root / place))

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

    def cli(self, *argv, terminal=False):
        """One `muse-subagent` call, in this process."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, "stdin", FakeStdin(terminal=terminal)):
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
        return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))
