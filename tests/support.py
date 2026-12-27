"""What the muse-pool tests share: a home folder of their own, a pool in it, and ways to run the gate and the command.

Every test runs with HOME pointing at a fresh temporary folder, and with MUSE_POOL_CONFIG unset, so that nothing it does
can reach the real settings, the real queues, the real logs or ~/.ssh. No test uses the network: opening a socket fails
the test.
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

from muse_pool import allowance, config, gate, paths, pool, runs, task  # noqa: E402

KEY_PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
# The lines around a private key, each in two pieces, so that no scanner takes a test file for a file that holds one.
PEM_HEAD = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"
PEM_TAIL = "-----END OPENSSH " + "PRIVATE KEY-----"


def fake_key(seed=1, comment="muse-2"):
    """A public key line in the right shape. Its 32 bytes are made up: the pool checks the shape, not the curve."""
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


class PoolTestCase(unittest.TestCase):
    """HOME is a temporary folder; `self.home` is its real path."""

    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="muse-pool-test-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("MUSE_POOL_CONFIG", None)
        for patcher in (mock.patch.object(socket.socket, "connect", no_socket),
                        mock.patch.object(socket, "create_connection", no_socket)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.workers = []

    # --- the pool's settings and queues

    def settings(self, *entries):
        """Write the settings file with these worker entries (dicts), or names for default workers."""
        data = {"workers": [{"name": entry} if isinstance(entry, str) else entry for entry in entries]}
        path = config.settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        self.workers = config.load_settings()
        return self.workers

    def worker(self, name):
        return next(worker for worker in config.load_settings() if worker.name == name)

    def make_queue(self, name):
        worker = self.worker(name)
        for folder in config.QUEUE_FOLDERS:
            (worker.root / folder).mkdir(parents=True, exist_ok=True)
        return worker

    def pool_of(self, *names):
        """A pool whose workers have queues, with default roots."""
        self.settings(*names)
        for name in names:
            self.make_queue(name if isinstance(name, str) else name["name"])
        return self.workers

    def alive(self, name, age=0, state="ok", at=None):
        """The worker's heartbeat, `age` seconds old (before `at`, which is now unless given)."""
        worker = self.worker(name)
        moment = (at or config.now_utc()) - timedelta(seconds=age)
        (worker.root / ".alive").write_text(f"{config.iso(moment)} {state}\n", encoding="utf-8")

    def report(self, name, age=0, at=None, **fields):
        """The worker's allowance report: a good one unless fields change it."""
        worker = self.worker(name)
        data = {"worker": name, "checked_at": config.iso((at or config.now_utc()) - timedelta(seconds=age)),
                "weekly_used_percent": 30, "weekly_resets_at": "2026-01-18T00:00:00Z", "extra_used_percent": None,
                "ok": True, "error": None}
        data.update(fields)
        (worker.root / "status.json").write_text(json.dumps(data), encoding="utf-8")

    def ready(self, name, at=None, **report_fields):
        """A worker that polled just now (at `at`, if given) and reports a good allowance."""
        self.alive(name, at=at)
        self.report(name, at=at, **report_fields)

    # --- tasks made by hand, as a producer would leave them

    def put_task(self, name, task_id="task-one", text="---\nid: task-one\n---\n\nDo it.\n", inputs=None, where="inbox"):
        """A task folder in a worker's queue, with input files {relative path: bytes}."""
        folder = self.worker(name).root / where / task_id
        (folder / "in").mkdir(parents=True)
        (folder / "task.md").write_text(text, encoding="utf-8")
        for relative, data in (inputs or {}).items():
            path = folder / "in" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    # --- running the gate and the command, in this process

    def gate(self, command, stdin=b"", worker="muse-2", stdout=None, words=None):
        """One gate call, as sshd would make it. `command` is what the worker sent (or `words` as argv)."""
        if isinstance(command, str):
            command = command.encode("utf-8")
        out, err = stdout or io.BytesIO(), io.StringIO()
        code = gate.run(worker, command, io.BytesIO(stdin) if isinstance(stdin, bytes) else stdin, out, err, words=words)
        return Run(code, out.getvalue() if hasattr(out, "getvalue") else b"", err.getvalue())

    def gate_put(self, words, data=b"", **more):
        """`put <words>` with the data and its size, as the agent is told to send a file."""
        return self.gate(f"put {words} {len(data)}", data, **more)

    def gate_finish(self, words, result=b"", **more):
        """`finish <words>` with the result and its size."""
        return self.gate(f"finish {words} {len(result)}", result, **more)

    def cli(self, *argv, stdin=""):
        """One `muse-task` call, in this process."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, "stdin", FakeStdin(stdin)):
            code = task.main(list(argv))
        return Run(code, out.getvalue().encode("utf-8"), err.getvalue())

    def instructions(self, text="Make the thing.\n", name="instructions.md"):
        path = self.home / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def file(self, relative, data=b"data"):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def gate_log(self, name="muse-2"):
        path = config.gate_log_dir() / f"{name}.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def tree(self, folder):
        """Every file and folder under a folder, as sorted relative paths: for "nothing changed" checks."""
        folder = Path(folder)
        return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))
