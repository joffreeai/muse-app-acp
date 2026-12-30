"""A task the whole way, over this computer's own SSH server: from an MCP client to Muse's scripts, and the result back.

    python tests/over_ssh.py

It lets a key in at this computer, and works in the user's real home folder, so it runs only on a machine of GitHub Actions.

Real are the SSH server, both programs with `setup`, `allow` and `message`, the clipboard, and all that Muse has on its
computer: `connect.sh`, `gate`, `hook.sh`, and the command with which it notes the host key. Stand-ins are Muse itself,
Tailscale's program, and Muse's way into the tailnet, which is a small proxy here. Muse's computer runs Linux, so its scripts
don't run on Windows: there, plain SSH calls do what they do.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("this runs only on a machine of GitHub Actions: it lets a key in at the computer that it runs on")

WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
HERE = Path.home() / "my work 工作"                                  # a space and other letters, as many people's folders have
PROGRAM = HERE / "muse-subagent"
shutil.rmtree(HERE, ignore_errors=True)
shutil.copytree(Path(__file__).resolve().parent.parent, PROGRAM, ignore=shutil.ignore_patterns(".git", "__pycache__"))
sys.path.insert(0, str(PROGRAM))

from muse_subagent import config, connect, keys, system, tasks  # noqa: E402

ACCOUNT = config.Account("muse-1")
PROXY_PORT, LOGIN = 3130, "muse:made-up"
LOOPBACK = "127.0.0.0/8,::1/128"                                    # where the test's connections come from
# What Muse's computer gives its hook, and what `subscription-status status` says there.
RUNTIME = """silent() { printf 'silent\\t%s\\n' "$1" > "$HOME/event"; }
wake() { printf 'wake\\t%s\\n' "$1" > "$HOME/event"; }
"""
ALLOWANCE = f"Usage: 25% of free weekly limit.\nWeekly limit resets {datetime.now(timezone.utc) + timedelta(days=3):%b %d} at 10:00 AM +00\n"


def say(text):
    print(text, flush=True)


def check(what, found, wanted=True):
    if found != wanted:
        sys.exit(f"FAILED: {what}\n  found:  {found!r}\n  wanted: {wanted!r}")
    say(f"ok: {what}")


# --- Muse's computer

class Proxy(threading.Thread):
    """Muse's way into the tailnet: a proxy that takes CONNECT, and asks for a login."""

    def __init__(self):
        super().__init__(daemon=True)
        self.server = socket.create_server(("127.0.0.1", PROXY_PORT))

    def run(self):
        while True:
            threading.Thread(target=self.serve, args=(self.server.accept()[0],), daemon=True).start()

    def serve(self, client):
        head = b""
        while b"\r\n\r\n" not in head:
            head += client.recv(1)
        if base64.b64encode(LOGIN.encode()) not in head:
            return client.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n")
        host, port = re.match(rb"CONNECT (\S+):(\d+) ", head).groups()
        server = socket.create_connection((host.decode(), int(port)))
        client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        threading.Thread(target=self.relay, args=(client, server), daemon=True).start()
        self.relay(server, client)

    def relay(self, one, other):
        try:
            while True:
                data = one.recv(1 << 16)
                if not data:
                    return other.shutdown(socket.SHUT_WR)
                other.sendall(data)
        except OSError:
            other.close()


class Muse:
    """Muse's computer, with its key, and the scripts that the messages give it."""

    def __init__(self):
        self.home = Path.home() / "muse-computer"
        shutil.rmtree(self.home, ignore_errors=True)
        self.folder, self.key = self.home / "workspace" / "muse-subagent", self.home / ".ssh" / "id_ed25519"
        for folder in (self.folder, self.key.parent, self.home / "bin"):
            folder.mkdir(parents=True)
        self.env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "HTTPS_PROXY": f"http://{LOGIN}@127.0.0.1:1", "HATCH_HOOK_RUNTIME": str(self.home / "runtime")}
        self.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key), "-C", "muse-1-2026-01-15"])

    def run(self, words, data=b""):
        return subprocess.run(words, input=data, capture_output=True, env=self.env, timeout=300)

    def write(self, path, text):
        path.write_bytes(text.encode("utf-8"))
        path.chmod(0o755)

    def install(self, message, user, address):
        """Steps 4 and 5 of the first message. Returns the host key's fingerprint, and whether the key is let in."""
        for name in ("proxy_connect.py", "connect.sh", "gate", "hook.sh"):
            text = (PROGRAM / "muse-side" / name).read_text(encoding="utf-8")
            text = text.replace("REPLACE-WITH-THE-USER-NAME-ON-THE-OWNERS-COMPUTER", user)
            self.write(self.folder / name, text.replace("REPLACE-WITH-THE-OWNERS-TAILNET-ADDRESS", address))
        self.write(self.home / "runtime", RUNTIME)
        self.write(self.home / "bin" / "subscription-status", f"#!/bin/sh\nprintf '%s' '{ALLOWANCE}'\n")
        if MAC:                                                     # it has no `timeout`
            self.write(self.home / "bin" / "timeout", '#!/bin/sh\nshift\nexec "$@"\n')
        command = re.search(r"## Step 5: .*?```sh\n(.*?)```", message, re.S).group(1)
        done = self.run(["sh", "-c", command.replace("USER@ADDRESS", f"{user}@{address}")])
        return re.search(r"SHA256:\S+", done.stdout.decode()).group(), b"Permission denied" not in done.stderr

    def words(self, script, *words):
        """What starts one of the two scripts that reach the owner's computer."""
        return [str(self.folder / script), *words]

    def gate(self, *words, data=b""):
        done = self.run(self.words("gate", *words), data)
        say(f"$ gate {shlex.join(words)}: {done.returncode} {done.stderr.decode()}".rstrip())
        return done

    def is_refused(self):
        """Whether the SSH server refuses the key. New ones refuse all from here for a while when that happens a few times."""
        done = self.run(self.words("connect.sh", "check"))
        return (done.returncode, b"Permission denied" in done.stderr) == (255, True)

    def hook(self):
        """What Muse does every minute. Returns (silent or wake, what it says)."""
        self.run(["bash", str(self.folder / "hook.sh")])
        return tuple((self.home / "event").read_text(encoding="utf-8").rstrip("\n").split("\t"))

    def next_task(self):
        """Wait for a task, and claim it. Returns its id, and what the claim says."""
        what = "silent"
        while what == "silent":
            what, text = self.hook()
        task_id, number = re.search(r"/gate claim (\S+) (\d+)$", text).groups()
        claimed = self.gate("claim", task_id, number)
        check(f"Muse claims {task_id}", claimed.returncode, 0)
        return task_id, claimed.stdout.decode()

    def begin_to_put(self, task_id, path, data):
        """Send half of a file. Then the connection breaks."""
        call = subprocess.Popen(self.words("gate", "put", task_id, path, str(len(data))), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=self.env)
        call.stdin.write(data[:len(data) // 2])
        call.stdin.flush()
        time.sleep(3)
        call.kill()


class PlainMuse(Muse):
    """The same without Muse's scripts."""

    def install(self, message, user, address):
        self.login = f"{user}@{address}"
        first = self.run(self.words("connect.sh", "check", known="accept-new"))
        shown = self.run(["ssh-keygen", "-lf", str(self.folder / "known_hosts")]).stdout.decode()
        return re.search(r"SHA256:\S+", shown).group(), b"Permission denied" not in first.stderr

    def words(self, script, *words, known="yes"):
        options = {"StrictHostKeyChecking": known, "UserKnownHostsFile": f'"{(self.folder / "known_hosts").as_posix()}"',
                   "HostKeyAlgorithms": "ssh-ed25519", "IdentitiesOnly": "yes", "BatchMode": "yes"}
        return ["ssh", *(f"-o{name}={value}" for name, value in options.items()), "-i", str(self.key), self.login,
                *([shlex.join(words)] if script == "gate" else words)]

    def hook(self):
        return tuple(self.gate("watch", data=ALLOWANCE.encode()).stdout.decode().rstrip("\n").split(": ", 1))


# --- the owner's side

def muse_subagent(*words):
    """Run the command, as an agent does."""
    done = subprocess.run([*config.program("muse-subagent"), *words], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8")
    say(f"$ muse-subagent {' '.join(words)}: {done.returncode} {done.stderr}".rstrip())
    return done


def allow():
    """`muse-subagent allow`, and somebody who types yes. The program wants a terminal, and there is none here."""
    with mock.patch.object(system, "is_terminal", return_value=True):
        connect.allow(ACCOUNT, answer=lambda question: "yes")


def tailscale_that_says(address):
    """A stand-in for Tailscale's program, in front of all else in the PATH."""
    folder = HERE / "stand-ins"
    folder.mkdir()
    for name, data in (("status", {"BackendState": "Running", "Self": {"TailscaleIPs": [address]}}), ("debug", {"RunSSH": False})):
        (folder / name).write_text(json.dumps(data), encoding="utf-8")
    program = folder / ("tailscale.cmd" if WINDOWS else "tailscale")
    program.write_text('@type "%~dp0%1"\n' if WINDOWS else '#!/bin/sh\ncat "$(dirname "$0")/$1"\n', encoding="utf-8")
    program.chmod(0o755)
    os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"


@contextlib.contextmanager
def a_shell_that_greets():
    """What some people have: their shell prints something whenever it starts."""
    if WINDOWS:
        key = [r"HKCU\Software\Microsoft\Command Processor", "/v", "AutoRun", "/f"]
        # The stand-in for Tailscale is a batch file. The real one is not, and greets nobody.
        subprocess.run(["reg", "add", *key, "/d", "if not defined TAILSCALE_BE_CLI echo Welcome back"], check=True, stdout=subprocess.DEVNULL)
        yield
        subprocess.run(["reg", "delete", *key], check=True, stdout=subprocess.DEVNULL)
        return
    import pwd
    start_up = Path.home() / (".zshenv" if pwd.getpwuid(os.getuid()).pw_shell.endswith("zsh") else ".bashrc")
    old = start_up.read_bytes() if start_up.exists() else b""
    start_up.write_bytes(b"echo Welcome back\n" + old)
    yield
    start_up.write_bytes(old)


def clipboard():
    words = (["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-Clipboard -Raw"] if WINDOWS else
             ["pbpaste"] if MAC else ["xclip", "-o", "-selection", "clipboard"])
    text = subprocess.run(words, stdout=subprocess.PIPE, env={**os.environ, "LC_ALL": "en_US.UTF-8"}).stdout.decode("utf-8")
    return text.replace("\r\n", "\n").rstrip("\n") + "\n"


class Client:
    """An MCP client with the server that `setup` names."""

    def __init__(self, project):
        self.program = subprocess.Popen([*config.program("muse-subagent"), "mcp", ACCOUNT.name, "--wait", "600"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, cwd=project)
        self.number, self.answers = 0, {}
        self.answer(self.send("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "over_ssh", "version": "1"}))

    def send(self, method, **params):
        self.number += 1
        self.program.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params}).encode() + b"\n")
        self.program.stdin.flush()
        return self.number

    def answer(self, number):
        while number not in self.answers:
            message = json.loads(self.program.stdout.readline())
            self.answers[message.get("id")] = message.get("result")
        return self.answers.pop(number)

    def use(self, tool, **arguments):
        return self.send("tools/call", name=tool, arguments=arguments)

    def told(self, number):
        """What a call of a tool gave: its text, and whether that is an error."""
        result = self.answer(number)
        return result["content"][0]["text"], result.get("isError", False)


def connect_them(muse):
    """Part 1 of docs/setup.md."""
    check("`setup` makes the folder", (muse_subagent("setup", ACCOUNT.name).returncode, ACCOUNT.is_set_up()), (0, True))
    message = muse_subagent("message", ACCOUNT.name, "setup")
    if "is on the clipboard" in message.stderr:
        message.stdout = clipboard()
    check("the first message comes whole", message.stdout, connect.message(ACCOUNT, "setup"))
    key = Path(f"{muse.key}.pub").read_text(encoding="utf-8")
    (ACCOUNT.root / "key.pub").write_text(key, encoding="utf-8")
    check("an agent can't let the key in", "only the user lets Muse in" in muse_subagent("allow", ACCOUNT.name).stderr)

    tailscale_that_says("127.0.0.1")
    user, address, fingerprint = re.findall(r"(?m)^- [^:]+: (.+)$", muse_subagent("message", ACCOUNT.name, "address", "--print").stdout)
    check("the host key has the fingerprint in the second message, and nobody let the key in", muse.install(message.stdout, user, address),
          (fingerprint, False))
    allow()
    check("a key that is let in comes from Tailscale only", muse.is_refused())
    with mock.patch.object(keys, "TAILSCALE", LOOPBACK):
        allow()
        allow()
    listed = connect.keys_file()[0].read_text(encoding="utf-8")
    check("the list of keys has the last line alone", (listed.count(key.split()[1]), LOOPBACK in listed), (1, True))
    with a_shell_that_greets():
        check("a shell that greets comes before each answer", muse.gate("touch", "task-none").stdout.split(), [b"Welcome", b"back"])
        check("`message` finds it", "your shell prints something" in muse_subagent("message", ACCOUNT.name, "address").stderr)
    check("the hook hears that no task waits", muse.hook(), ("silent", "no task is waiting"))
    view, = json.loads(muse_subagent("status", "--json").stdout)
    check("`status` says that Muse can take a task", (view["problem"], view["used_percent"]), (None, 25))
    for command in ("whoami", "sh -c id", "get task-one ../../../.ssh/id_ed25519", "get task-one 'in/..\\..\\..\\.ssh\\id_ed25519'", ""):
        done = muse.run(muse.words("connect.sh", *filter(None, [command])))
        check(f"the key starts nothing else: {command!r}", (done.returncode, done.stdout, done.stderr.splitlines()[-1][:9]), (2, b"", b"refused: "))


def one_task(muse, client, project):
    """A task with a file, and an answer with a large one that has to be sent again."""
    picture, film = secrets.token_bytes(3 << 20), secrets.token_bytes(40 << 20)
    (project / "logo 標誌 (1).png").write_bytes(picture)
    number = client.use("muse_delegate", task="Make a film of [the logo](<logo 標誌 (1).png>).\n\nWith “quotes”.")
    task_id, said = muse.next_task()
    check("the task's text comes whole", said.split("# The task: everything below this line\n\n")[1].split("---\n\n", 1)[1],
          "Make a film of [the logo](<in/logo 標誌 (1).png>).\n\nWith “quotes”.\n")
    check("the input file comes whole", muse.gate("get", task_id, "in/logo 標誌 (1).png").stdout == picture)
    muse.begin_to_put(task_id, "out/影片 (final).mp4", film)
    sent = muse.gate("put", task_id, "out/影片 (final).mp4", str(len(film)), data=film)
    check("the output file comes whole when it is sent again", sent.stdout.decode(),
          f"put=out/影片 (final).mp4 bytes={len(film)} sha256={hashlib.sha256(film).hexdigest()} cancel=no\n")
    muse.begin_to_put(task_id, "out/second.mp4", film)
    result = "Here is [影片 (final).mp4](<out/影片 (final).mp4>), 請看。\n".encode()
    check("the task ends", muse.gate("finish", task_id, "done", str(len(result)), data=result).stdout.decode(), f"finished={task_id} status=done\n")
    text, error = client.told(number)
    say(text)
    check("the agent gets the answer, with a link that opens the film",
          (error, "請看" in text, Path(re.search(r"\]\(<(.+?)>\)", text).group(1)).read_bytes() == film), (False, True, True))


def a_cancelled_one(muse, client):
    number = client.use("muse_delegate", task="Count to a million.")
    task_id, _ = muse.next_task()
    client.told(client.use("muse_cancel", id=task_id))
    check("Muse hears that the task is cancelled", muse.gate("touch", task_id).stdout, b"cancel=yes\n")
    muse.gate("finish", task_id, "cancelled", "0")
    check("the agent hears it too", "cancelled" in client.told(number)[0])


def main():
    system.write_plainly()
    say(f"Python {sys.version} on {sys.platform}, in {Path.home()}")
    Proxy().start()
    muse, project = PlainMuse() if WINDOWS else Muse(), HERE / "site 網站"
    project.mkdir()
    connect_them(muse)
    client = Client(project)
    one_task(muse, client, project)
    a_cancelled_one(muse, client)
    client.program.stdin.close()
    check("the server ends with its client", client.program.wait(timeout=30), 0)
    ends = time.monotonic() + 60
    while (left := list((ACCOUNT.root / "tmp").rglob("*.tmp"))) and time.monotonic() < ends:
        time.sleep(0.5)
    check("nothing is left of the files that broke off", left, [])
    verbs = set(re.findall(r" verb=(\S+)", ACCOUNT.log.read_text(encoding="utf-8")))
    check("each call is in the log", verbs >= {"watch", "claim", "get", "put", "touch", "finish", "whoami"})
    view = tasks.look(ACCOUNT)
    check("no task is left", (view["waiting"], view["claimed"]), (0, 0))
    say("All of it works.")


main()
