"""muse-gate: the only thing on the owner's computer that Muse uses.

Muse's SSH key starts it, as one line in the SSH server's list of keys, `~/.ssh/authorized_keys`, that `muse-subagent allow`
writes:

    from="<Tailscale's addresses>",restrict,command="<path of bin/muse-gate> muse-2" ssh-ed25519 AAAA... muse-2-2026-01-15

So sshd starts the gate with the account's name and nothing else: no shell, no pty, no port forwarding. The gate reads
the command that Muse sent from $SSH_ORIGINAL_COMMAND, splits it the way a shell splits words (but runs no shell, and
expands nothing), and runs one verb, or refuses. A key that opens a shell can start the gate with the verb's words after
the account's name: `muse-gate muse-1 claim <id>`. Every verb stays inside the account's own folder and sees only tasks:

    watch                 the hook's question: is there work? Reads the allowance text from stdin and writes the
                          heartbeat, then waits up to 50 s for a task. Prints `wake: ` or `silent: ` and a text
    claim <id> <number>   start the run that the wake with this number asked for: print how to work, the task's files,
                          and the task
    get <id> in/<path>    stream an input file
    put <id> out/<path> <bytes>
                          read stdin into an output file: 1 GiB a file, 2 GiB and 1000 files a task
    touch <id>            say that the run still works on the task; learn whether it was cancelled
    finish <id> <status> <bytes>
                          read the result from stdin; move the task to done/ or failed/

`<bytes>` is the size of what Muse sends. A connection that breaks looks like the end of the file here, so without the
size half a file would count as a whole one. A file has one name everywhere, the one that the task gives it: `in/...` or
`out/...`.

`runs.py` decides which task `watch` wakes Muse for. Exit 0: done. Exit 2, `refused: <reason>` on stderr: the request
breaks a rule, or names nothing there is. Exit 1, `error: <reason>`: something failed on this computer, or not all of a
file came: the same command may work the next time. Each call adds one line to the account's `gate.log`: the time, the
verb, the id, the path, the bytes and the exit code. Never a file's contents.

A refusal never names a folder of this computer, so that a stolen key learns nothing about it from the messages.

Python 3.9 standard library only. Tests: tests/test_gate.py.
"""
import contextlib
import hashlib
import json
import os
import queue
import re
import shlex
import stat
import sys
import threading
import time
from datetime import datetime, timezone

from . import allowance, config, paths, runs, system, tasks
from .paths import CHUNK, Refused, check_id, clean, make_private_folders, mark_touched, real_folder, split_relpath

REFUSED = 2
ERROR = 1
MAX_FILE = 1 << 30                 # a file that Muse puts: 1 GiB
MAX_TASK = 2 << 30                 # all the files of one task's out/: 2 GiB
MAX_FILES = config.MAX_FILES       # the files of one task's out/: 1000
MAX_RESULT = config.MAX_TEXT       # the result: 1 MiB
MAX_ALLOWANCE = 4 << 10            # what `subscription-status status` prints: 4 KiB
MAX_COMMAND = 4096                 # bytes of $SSH_ORIGINAL_COMMAND
WATCH_SECONDS = 50                 # a hook run is a minute, and its SSH connection takes a few seconds to open
TOO_LATE = 90                      # the hook waits 120 s, connecting included: after this, nobody hears the answer
SILENCE_MAX = 120                  # when nothing comes for so many seconds in the middle of a file, the connection hangs
LOG_MAX = 1 << 20                  # a log over 1 MiB becomes gate.log.1, and a new log starts
EMPTY_LOG = {"verb": "-", "id": "-", "relpath": "-", "bytes": "-", "note": ""}
MUSE_STATUSES = ("done", "blocked", "failed", "cancelled")     # the others are the gate's: expired, invalid
GATE = "~/workspace/muse-subagent/gate"                             # the program on Muse's computer that reaches this one


class NotWhole(Exception):
    """Not as many bytes came as Muse said it sends: the connection broke, or the file changed on the way."""


class Incoming:
    """What Muse sends, as it comes. A connection can hang without an end, and its call would keep the room of a whole file.
    So a thread reads it, and `read` waits for that one no longer than SILENCE_MAX."""

    def __init__(self, handle):
        self.handle, self.pieces, self.piece, self.reader = handle, queue.Queue(4), None, None

    def _take_in(self):
        piece = b"-"
        while piece:
            try:
                piece = os.read(self.handle, CHUNK)
            except OSError:                             # the connection broke: that is an end too, and `receive` counts the bytes
                piece = b""
            self.pieces.put(piece)

    def read(self, size):
        """At most `size` bytes, and none at the end."""
        if self.reader is None:
            self.reader = threading.Thread(target=self._take_in, daemon=True)
            self.reader.start()
        if self.piece is None:
            try:
                self.piece = self.pieces.get(timeout=SILENCE_MAX)
            except queue.Empty:
                raise NotWhole(f"nothing came for {SILENCE_MAX} seconds, so nothing was kept: send it again") from None
        piece, rest = self.piece[:size], self.piece[size:]
        self.piece = rest or (None if piece else b"")   # after the end, there is nothing more to wait for
        return piece


class Gate:
    """One call: the account it is for, the one folder it may touch, and the line it writes to the log."""

    def __init__(self, account, stdin, stdout):
        self.account = account
        self.root = account.root
        self.stdin = stdin
        self.stdout = stdout
        self.log = dict(EMPTY_LOG)

    # --- output

    def say(self, text):
        self.stdout.write(text.encode("utf-8", "replace") + b"\n")

    def flush(self):
        self.stdout.flush()

    # --- the queue's folders

    def queue_folder(self, name):
        """One of the queue's folders: it must be there, be a folder and be no symlink."""
        try:
            return real_folder(self.root / name, "queue folder")
        except Refused:
            raise Refused("this account is not set up: a folder is missing (your owner runs `muse-subagent setup`)") from None

    def claimed(self, task_id):
        """The folder of a task that Muse has."""
        task = self.queue_folder("claimed") / task_id
        if not os.path.lexists(task) or runs.ended(real_folder(task, "claimed task")):
            raise Refused("you do not have this task: it has ended, or was taken back. End your run")
        return task

    # --- what comes on stdin

    def size_given(self, word):
        """The size of what Muse sends on stdin, in Muse's own words."""
        if not re.fullmatch(r"[0-9]{1,15}", word.strip()):
            raise Refused("the last word is the size in bytes of what you send: \"$(wc -c < 'FILE')\"")
        return int(word)

    def pieces(self, most):
        """stdin, piece by piece, until it ends or `most` bytes have come."""
        while most:
            piece = self.stdin.read(min(CHUNK, most))
            if not piece:
                return
            most -= len(piece)
            yield piece

    def receive(self, size, keep):
        """Hand stdin to `keep`, piece by piece. NotWhole unless exactly `size` bytes come."""
        total = 0
        for chunk in self.pieces(size + 1):
            total += len(chunk)
            if total > size:
                raise NotWhole(f"more than {size} bytes came, so nothing was kept: send it again, with its size now")
            keep(chunk)
        if total < size:
            raise NotWhole(f"only {total} of {size} bytes came, so nothing was kept: send it again")
        self.log["bytes"] = str(total)

    def one_id(self, args, verb):
        if len(args) != 1:
            raise Refused(f"{verb} takes one task id")
        task_id = check_id(args[0])
        self.log["id"] = task_id
        return task_id

    # --- the verbs

    def watch(self, args):
        """The hook's question. One hook at a time asks: the lock turns a second one away."""
        if args:
            raise Refused("watch takes no argument")
        self.queue_folder("inbox")
        self.queue_folder("claimed")
        asked = time.time()                              # the wall clock: it runs on while this computer sleeps
        report = b"".join(self.pieces(MAX_ALLOWANCE + 1))          # before the lock: one that hangs here must not hold it

        def too_late():
            """The connection hung, or this computer slept: a wake would be lost, and a heartbeat would be a lie."""
            return time.time() - asked > TOO_LATE

        lock = system.open_file(self.root / ".watch.lock", os.O_RDWR | os.O_CREAT)
        try:
            if not system.lock(lock, wait=False):
                return self.answer("silent", "the last check is still going")
            if too_late():
                return self.answer("silent", "the question came too slowly")
            self.keep_allowance(report)
            stopped = os.path.lexists(self.root / "STOP")
            paths.atomic_write(self.root / ".alive", f"{config.iso()} {'stopped' if stopped else 'ok'}\n".encode())
            if stopped:
                return self.answer("silent", "your owner stopped this account")
            used, _ = tasks.read_allowance(self.root, config.now_utc())
            used_up = used is not None and used >= tasks.WEEKLY_LIMIT
            ends = time.monotonic() + WATCH_SECONDS
            while not too_late():
                with runs.locked(self.root):
                    task_id, found = runs.next_run(self.root, time.time(), used_up)
                if task_id:
                    self.log["id"] = task_id
                    return self.answer("wake", f"A task is ready. Run: {GATE} claim {task_id} {found}")
                left = ends - time.monotonic()
                if left <= 0:
                    return self.answer("silent", found)
                time.sleep(min(1.0, left))
            return self.answer("silent", "nobody waits for this answer any more")
        finally:
            os.close(lock)

    def answer(self, word, text):
        self.say(f"{word}: {text}")

    def keep_allowance(self, data):
        """What the allowance command on Muse's computer printed, as the report that `muse-subagent` reads (`status.json`)."""
        checked = config.now_utc().replace(microsecond=0)
        text = data.decode("utf-8", "replace") if len(data) <= MAX_ALLOWANCE else "too long"
        reading = allowance.parse_text(text, checked)
        report = reading or {"weekly_used_percent": None, "weekly_resets_at": None, "extra_used_percent": None,
                             "checked_at": config.iso(checked)}
        report.update(account=self.account.name, ok=reading is not None,
                      error=None if reading else "the allowance text could not be read" if text.strip() else "no allowance text came")
        paths.atomic_write(self.root / "status.json", (json.dumps(report, indent=1, sort_keys=True) + "\n").encode())

    def claim(self, args):
        """Everything that Muse needs for this run. The task's own text comes last: nothing after it can be taken for ours."""
        if len(args) != 2:
            raise Refused("claim takes a task id and a number: run the command that the wake gave you, as it is")
        task_id = self.one_id(args[:1], "claim")
        with runs.locked(self.root):
            task = self.claimed(task_id)
            run, cut = runs.start(task, args[1])
            mark_touched(task)
        try:
            with paths.open_regular(task / "task.md", "task.md") as stream:
                text = stream.read(config.MAX_TEXT + 1)
            inputs, sent = self.manifest(task, "in"), self.manifest(task, "out")
            if len(text) > config.MAX_TEXT:
                raise Refused("its text is over 1 MiB")
        except (Refused, FileNotFoundError):
            with runs.locked(self.root):
                self.claimed(task_id)
                runs.end(self.root, "claimed", task_id, "invalid", "its files could not be read")
            raise Refused("the task cannot be read, and is ended: end your run") from None
        self.say(f"Task {task_id}. This is run {run} of at most {runs.MAX_RUNS}. It is {config.iso()} now, and Muse cuts "
                 f"this run off at about {config.iso(datetime.fromtimestamp(cut, timezone.utc))}.")
        self.say("")
        self.say(f"Asked by: {tasks.asked_by(task)}")
        self.say("")
        self.say(guide().replace("<id>", task_id))
        self.say_files("Input files, for `gate get`", inputs)
        self.say_files("Files your owner has already, from `gate put`", sent)
        self.say("# The task: everything below this line")
        self.say("")
        self.stdout.write(text if text.endswith(b"\n") else text + b"\n")

    def manifest(self, task, folder):
        return [(f"{folder}/{relative}", size, paths.sha256_of(path)) for relative, path, size in paths.files_under(task / folder)]

    def say_files(self, title, files):
        self.say(f"# {title}")
        self.say("")
        for relative, size, digest in files:
            self.say(f"{relative}\t{size} bytes\tsha256 {digest}")
        if not files:
            self.say("none")
        self.say("")

    def get(self, args):
        if len(args) != 2:
            raise Refused("get takes a task id and a path")
        task_id = check_id(args[0])
        self.log["id"], self.log["relpath"] = task_id, args[1]      # logged even when refused: what a key tried
        parts = below("in", args[1])
        task = self.claimed(task_id)
        path = paths.walk_to_file(task / "in", parts)
        mark_touched(task)
        total, chunk = 0, b"-"
        while chunk:                                    # not open while Muse takes a piece: on Windows, the task could not end then
            with paths.open_regular(path, "input file") as stream:
                stream.seek(total)
                chunk = stream.read(CHUNK)
            self.stdout.write(chunk)
            total += len(chunk)
        self.flush()
        self.log["bytes"] = str(total)

    def put(self, args):
        if len(args) != 3:
            raise Refused("put takes a task id, a path, and the file's size in bytes")
        task_id = check_id(args[0])
        self.log["id"], self.log["relpath"] = task_id, args[1]
        parts = below("out", args[1])
        if paths.UNSAFE_RE.search(args[1]):             # a later task may get this file, and write the name between quotes
            raise Refused("a quote, a `$` or a backslash is in the path: give this file another name")
        if system.acts_alone(parts[-1]):
            raise Refused("on your owner's computer, Windows acts on a file of this kind before anybody opens it. If your owner needs "
                          "what is in it, send that as a text")
        size = self.size_given(args[2])
        with runs.locked(self.root):                    # what could stand in the way is found before a byte is read
            temp, stream = self.make_room(self.claimed(task_id), parts, size)
        digest = hashlib.sha256()

        def keep(chunk):
            self.still_wanted(task_id, stream, size)
            digest.update(chunk)
            stream.write(chunk)
        try:
            with stream:
                self.receive(size, keep)
                with runs.locked(self.root):
                    task = self.still_wanted(task_id, stream, size)
                    stream.truncate(size)
                    stream.close()                      # Windows moves no open file
                    system.mark_as_download(temp)
                    folder = self.output_folder(task / "out", parts[:-1])
                    system.patiently(os.replace, temp, folder / parts[-1])         # the file arrives whole, or not at all
                    mark_touched(task)
        except BaseException:
            with runs.locked(self.root):                # a call that counts the files on their way never meets one that goes
                paths.remove(temp)
            raise
        self.say(f"put={args[1]} bytes={size} sha256={digest.hexdigest()} cancel={self.cancelled(task)}")

    def still_wanted(self, task_id, stream, size):
        """The task's folder, while Muse has the task and no later call sends the same file: that one empties this one's."""
        task = self.claimed(task_id)
        if os.fstat(stream.fileno()).st_size != size + 1:
            raise Refused("a later call sends this file: leave it to that one")
        return task

    def make_room(self, task, parts, size):
        """Check that a file of this size may go to out/<parts>, and open a temporary file for it that has its size already:
        so files that come at the same moment count in full. It is one byte longer, which no byte that comes makes it
        (`still_wanted`). Returns the temporary file's path and its open stream."""
        self.check_output_path(task / "out", parts)
        paths.check_length(task.joinpath("out", *parts))
        scratch = runs.on_their_way(self.root, task.name)
        make_private_folders(scratch)
        real_folder(scratch, "scratch folder")
        wanted = "/".join(parts)
        tag, sizes, earlier = tag_of(wanted), {}, []
        for relative, _, length in paths.files_under(task / "out", "the task's output files"):
            if relative != wanted and paths.one_name(relative) == paths.one_name(wanted):       # one file, on a Mac and on Windows
                raise Refused(f"out/{relative} is there already, and only capital letters tell the two apart: give this file another name")
            sizes[tag_of(relative)] = length
        for name, path, length in paths.files_under(scratch, "the files on their way"):
            coming = name[1:17]
            sizes[coming] = max(length - 1, sizes.get(coming, 0))
            if coming == tag:
                earlier.append(path)
        sizes.pop(tag, None)                            # the file takes the place of its older version
        if len(sizes) >= MAX_FILES:
            raise Refused(f"the task already has {MAX_FILES} output files")
        room = min(MAX_FILE, MAX_TASK - sum(sizes.values()))
        if room <= 0:
            raise Refused("the task's output files are already over 2 GiB")
        if size > room:
            raise Refused(f"the file is over {room} bytes ({'1 GiB a file' if room == MAX_FILE else '2 GiB a task'})")
        for path in earlier:                            # this file is sent again: the call that began it may hang for a while
            os.truncate(path, 0)                        # frees the disk at once, though that call has the file open
            with contextlib.suppress(PermissionError):  # Windows leaves an open file there: that call removes it when it ends
                os.unlink(path)
        temp = paths.temp_name(scratch, tag)
        stream = os.fdopen(system.open_file(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb")
        stream.truncate(size + 1)
        return temp, stream

    def check_output_path(self, outputs, parts):
        """Refuse a path whose folders or file would be a symlink or the wrong kind."""
        if not os.path.lexists(outputs):
            return
        real_folder(outputs, "output folder")
        current = outputs
        for number, part in enumerate(parts):
            current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                return
            if system.is_link(info):
                raise Refused(f"a symlink is in the way: {clean(part)}")
            if number == len(parts) - 1:
                if not stat.S_ISREG(info.st_mode):
                    raise Refused("a folder is where the output file would go")
            elif not stat.S_ISDIR(info.st_mode):
                raise Refused(f"a file is where a folder would go: {clean(part)}")

    def output_folder(self, outputs, parts):
        """The folder for an output file, made when it is not there. A symlink or a file in the way is refused."""
        current = outputs
        for part in [None] + list(parts):
            if part is not None:
                current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                os.mkdir(current, system.PRIVATE)
                continue
            if system.is_link(info):
                raise Refused("a symlink is in the way of an output file")
            if not stat.S_ISDIR(info.st_mode):
                raise Refused("a file is where a folder would go")
        return current

    def cancelled(self, task):
        return "yes" if os.path.lexists(task / "cancel") else "no"

    def touch(self, args):
        task = self.claimed(self.one_id(args, "touch"))
        mark_touched(task)
        self.say(f"cancel={self.cancelled(task)}")

    def finish(self, args):
        if len(args) != 3:
            raise Refused("finish takes a task id, a status, and the result's size in bytes")
        task_id = check_id(args[0])
        status = args[1]
        self.log["id"] = task_id
        if status not in MUSE_STATUSES:
            raise Refused(f"the status is one of {', '.join(MUSE_STATUSES)}, not {clean(status, 32)!r}")
        size = self.size_given(args[2])
        if size > MAX_RESULT:
            raise Refused(f"the result is over {MAX_RESULT} bytes: put the long part in a file, with `put`")
        place = runs.place_of(status)
        target = self.queue_folder(place) / task_id
        there = self.root / "claimed" / task_id
        if self.ended_with(there if os.path.lexists(there) else target, status):
            self.say(f"finished={task_id} status={status} already=yes")           # a retry after a lost answer
            return
        self.claimed(task_id)
        chunks = []
        self.receive(size, chunks.append)
        with runs.locked(self.root):
            task = self.claimed(task_id)                # it may have ended meanwhile
            if os.path.lexists(target):
                raise Refused(f"a task with this id is already in {place}/")
            runs.close(self.root, task, status, b"".join(chunks))
        self.say(f"finished={task_id} status={status}")

    def ended_with(self, folder, status):
        try:
            with paths.open_regular(folder / "status", "status") as stream:
                return stream.read(64).decode("utf-8", "replace").strip() == status
        except (Refused, OSError):
            return False


def below(folder, path):
    """The parts of a file's path below in/ or out/. A path without that folder is refused: the same file would have two
    names, and `out/notes.txt` could end up in out/out/."""
    first, _, rest = path.partition("/")
    if first != folder:
        raise Refused(f"the path starts with {folder}/, as in {folder}/notes.txt")
    return split_relpath(rest)


def tag_of(relative):
    """What the name of a temporary file begins with, after its dot: it says which output file it will be."""
    return hashlib.sha256(paths.one_name(relative).encode("utf-8", "surrogateescape")).hexdigest()[:16]


def guide():
    """How to work, as Muse is told it with every task. It is read each time, so a change needs nothing on Muse's computer."""
    return (config.repository() / "muse-side" / "how-to-work.md").read_text(encoding="utf-8")


VERBS = {
    "watch": Gate.watch,
    "claim": Gate.claim,
    "get": Gate.get,
    "put": Gate.put,
    "touch": Gate.touch,
    "finish": Gate.finish,
}


def split_command(raw):
    """Muse's command as words, split as a shell splits them. No shell ever runs them, and nothing is expanded."""
    if raw is None:
        raise Refused("no command was sent")
    if len(raw) > MAX_COMMAND:
        raise Refused(f"the command is over {MAX_COMMAND} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("the command is not UTF-8 text") from None
    if not text.strip():
        raise Refused("no command was sent")
    try:
        words = shlex.split(text, posix=True)
    except ValueError:
        raise Refused("the command does not split into words (an unclosed quote?)") from None
    if not words:
        raise Refused("no command was sent")
    return words


def field(value):
    """A value for a log line: plain when it is made of safe characters, else quoted."""
    text = clean(value, 200)
    return text if re.fullmatch(r"[A-Za-z0-9_./:@=+,-]+", text) else json.dumps(text, ensure_ascii=False)


def write_log(account, log, code):
    """One line per call. A log that cannot be written changes nothing: the verb's answer stands."""
    line = (f"{config.iso()} verb={field(log['verb'])} id={field(log['id'])} relpath={field(log['relpath'])} "
            f"bytes={field(log['bytes'])} exit={code}")
    if log["note"]:
        line += " note=" + json.dumps(clean(log["note"], 160), ensure_ascii=False)
    try:
        with runs.locked(account.root):                 # two calls that write at once would lose a line on Windows
            with contextlib.suppress(FileNotFoundError, PermissionError):          # Windows moves no log that somebody reads now
                if os.lstat(account.log).st_size >= LOG_MAX:
                    os.replace(account.log, str(account.log) + ".1")
            handle = system.open_file(account.log, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
            with os.fdopen(handle, "wb") as stream:
                stream.write((line + "\n").encode("utf-8", "replace"))
    except Exception:
        pass


def run(name, raw_command, stdin, stdout, stderr, words=None):
    """One call, with $SSH_ORIGINAL_COMMAND's bytes, or with the words themselves. Returns the gate's exit code."""
    account, log, code = config.find_account(name), dict(EMPTY_LOG), ERROR
    if account is None:
        stderr.write(f"refused: your owner's computer has no Muse account called {clean(name, 40)!r}\n")
        return REFUSED
    try:
        try:
            words = words or split_command(raw_command)
            verb, args = words[0], words[1:]
            log["verb"] = clean(verb, 20)
            if verb not in VERBS:
                raise Refused(f"unknown verb: {clean(verb, 20)}")
            gate = Gate(account, stdin, stdout)
            gate.log = log
            VERBS[verb](gate, args)
            stdout.flush()
            code = 0
        except Refused as error:
            code = REFUSED
            log["note"] = log["note"] or str(error)
            stderr.write(f"refused: {error}\n")
        except NotWhole as error:
            code = ERROR
            log["note"] = str(error)
            stderr.write(f"error: {error}\n")
        except OSError as error:
            code = ERROR
            if system.is_gone(error):
                log["note"] = "the client went away"
            else:
                log["note"] = f"{error.__class__.__name__}: {error.strerror or error}"
                stderr.write(f"error: {error.strerror or error.__class__.__name__}\n")
        except Exception as error:            # a bug: say so, and leave no traceback with paths for Muse
            code = ERROR
            log["note"] = f"internal error: {error.__class__.__name__}"
            stderr.write("error: internal error\n")
    finally:
        write_log(account, log, code)
    return code


def main(argv):
    """One call, as sshd starts it. Returns the exit code."""
    code, command = REFUSED, os.environ.get("SSH_ORIGINAL_COMMAND")
    try:
        if argv:
            code = run(argv[0], None if command is None else os.fsencode(command), Incoming(sys.stdin.fileno()), sys.stdout.buffer,
                       sys.stderr, words=argv[1:])
        else:
            sys.stderr.write("refused: the gate is started with an account's name\n")
        sys.stderr.flush()
    except OSError:                                     # nobody listens any more
        code = ERROR
    return code
