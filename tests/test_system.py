"""The tests of what differs between Windows and the other systems.

    python3 -m unittest discover -s tests -v

What Windows itself does (its open files, its links, its paths) is tested there alone. The rules on names are the same code
everywhere, so they are tested on every system, with the switch turned.
"""
import errno
import ntpath
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from support import SKILL, WINDOWS, AccountTestCase, config, follow, gate, links, paths, prompt, runs, system, tasks

on_windows = unittest.skipUnless(WINDOWS, "only Windows does this")
as_on_windows = mock.patch.object(system, "WINDOWS", True)


def junction(target, path):
    """A link to a folder that needs no right."""
    subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True, stdout=subprocess.DEVNULL)


class LockTests(AccountTestCase):
    def test_one_holds_it_and_the_next_waits_or_is_told(self):
        path = self.home / "lock"
        first, second = (os.open(path, os.O_RDWR | os.O_CREAT) for _ in range(2))
        self.addCleanup(os.close, second)
        self.assertTrue(system.lock(first))
        self.assertFalse(system.lock(second, wait=False))
        timer = threading.Timer(0.2, os.close, (first,))
        begun = time.monotonic()
        timer.start()
        self.assertTrue(system.lock(second))
        self.assertGreater(time.monotonic() - begun, 0.1)

    def test_another_error_is_not_taken_for_a_lock(self):
        handle = os.open(self.home / "lock", os.O_RDWR | os.O_CREAT)
        os.close(handle)
        with self.assertRaises(OSError):
            system.lock(handle, wait=False)


class OpenFileTests(AccountTestCase):
    @on_windows
    def test_a_file_that_another_program_has_open_is_moved_when_it_lets_go(self):
        one, folder = self.file("task/one.txt"), self.home / "task"
        stream = open(one, "rb")
        threading.Timer(0.3, stream.close).start()
        system.patiently(os.rename, folder, self.home / "moved")
        self.assertTrue((self.home / "moved" / "one.txt").exists())

    @on_windows
    def test_it_is_given_up_after_a_while(self):
        with open(self.file("one.txt"), "rb"), mock.patch.object(system, "PATIENCE", 0.1), self.assertRaises(PermissionError):
            system.patiently(os.unlink, self.home / "one.txt")

    @unittest.skipIf(WINDOWS, "there it may be a program that has the file open")
    def test_elsewhere_a_refusal_is_final(self):
        with self.assertRaises(PermissionError):
            system.patiently(mock.Mock(side_effect=[PermissionError, None]))

    def test_a_link_and_a_folder_are_not_opened(self):
        os.symlink(self.file("one.txt"), self.home / "link")
        with self.assertRaises(OSError) as caught:
            system.open_file(self.home / "link", os.O_RDONLY)
        self.assertEqual(caught.exception.errno, errno.ELOOP)
        os.symlink(self.home / "none", self.home / "broken")
        with self.assertRaises(OSError):
            system.open_file(self.home / "broken", os.O_WRONLY | os.O_CREAT)
        self.assertFalse((self.home / "none").exists(), "nothing is made where a link leads")
        if WINDOWS:
            with self.assertRaises(IsADirectoryError):
                system.open_file(self.home, os.O_RDONLY)

    def test_bytes_stay_as_they_are(self):
        data = bytes(range(256)) + b"\r\n\n\x1a\n"
        path = self.home / "bytes"
        with os.fdopen(system.open_file(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as stream:
            stream.write(data)
        with os.fdopen(system.open_file(path, os.O_RDONLY), "rb") as stream:
            self.assertEqual(stream.read(), data)


@on_windows
class JunctionTests(AccountTestCase):
    """A second kind of link to a folder, which looks like a folder and needs no right to be made."""

    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.secret = self.file("private/secret.txt", b"secret").parent

    def test_no_file_goes_out_through_one(self):
        task = self.put_task("muse-2", where="claimed")
        junction(self.secret, task / "in" / "door")
        run = self.gate("get task-one in/door/secret.txt")
        self.assertEqual((run.code, run.out), (2, b""), run.err)
        self.assertIn("symlink", run.err)
        with self.assertRaisesRegex(paths.Refused, "symlink"):
            paths.files_under(task / "in")

    def test_no_file_comes_in_through_one(self):
        task = self.put_task("muse-2", where="claimed")
        (task / "out").mkdir()
        junction(self.secret, task / "out" / "door")
        run = self.gate_put("task-one out/door/planted.txt", b"x")
        self.assertEqual(run.code, 2, run.err)
        self.assertEqual(os.listdir(self.secret), ["secret.txt"])

    def test_none_is_an_account_or_a_task(self):
        junction(self.muse.root, self.home / "muse-tasks" / "muse-9")
        self.assertIsNone(config.find_account("muse-9"))
        junction(self.secret, self.muse.root / "inbox" / "task-one")
        self.assertEqual(paths.task_folders(self.muse.root / "inbox"), [])

    def test_a_linked_folder_goes_without_what_is_behind_one(self):
        project = self.file("site/pictures/a.png").parent.parent
        junction(self.secret, project / "pictures" / "door")
        request = prompt.Request([{"type": "text", "text": "Use [them](pictures)."}], str(project))
        self.assertRegex(str(request.refusal), "symlink or a special file")


class HiddenTests(AccountTestCase):
    def test_a_dot_hides_a_file_everywhere(self):
        self.assertTrue(system.is_hidden(self.file(".env")))
        self.assertFalse(system.is_hidden(self.file("env")))
        self.assertFalse(system.is_hidden("C:\\" if WINDOWS else "/"), "a drive is not hidden, though Windows marks it")

    @on_windows
    def test_windows_own_mark(self):
        path = self.file("site/keys.txt")
        subprocess.run(["attrib", "+h", str(path)], check=True)
        self.assertTrue(system.is_hidden(path))
        request = prompt.Request([{"type": "text", "text": "Read [this](keys.txt)."}], str(path.parent))
        self.assertRegex(str(request.refusal), "is hidden, or in a hidden folder")
        self.assertTrue(system.is_hidden(self.home / "none"), "in doubt it is")


class NameTests(unittest.TestCase):
    """The names that a file can't have on Windows, or that mean something else there."""
    BAD = ("a:b", "a:stream", "C:x", "a?b", "a*", "<a>", "a|b", 'a"b', "a\\b", "..\\x", "\\\\server", "x.", "x ", "...", "nul", "NUL", "con", "aux.txt",
           "Com1", "lpt9.tar.gz", "com¹", "conin$", "nul .txt", "prn ", "a\x01b")
    GOOD = ("a", ".hidden", "a b", "講稿.txt", "null", "console", "com10", "com", "a.nul", "x.y.z", "it's", "a;b&c")

    def test_which_ones(self):
        with as_on_windows:
            for name in self.BAD:
                with self.subTest(name=name):
                    self.assertFalse(system.is_name(name))
                    self.assertTrue(system.is_name(system.as_name(name)), system.as_name(name))
            for name in self.GOOD:
                with self.subTest(name=name):
                    self.assertEqual((system.is_name(name), system.as_name(name)), (True, name))
            self.assertEqual([system.as_name(name) for name in ("a:b?.txt", "nul", "x. .", "COM1.txt")], ["a_b_.txt", "_nul", "x___", "_COM1.txt"])

    def test_muse_can_not_use_one(self):
        """`in/..\\..\\x` and `D:x` lead out of the task there, and `a:b` hides in another file."""
        with as_on_windows:
            for name in self.BAD:
                for path in (name, f"dir/{name}", f"{name}/x"):
                    with self.subTest(path=path), self.assertRaises(paths.Refused):
                        paths.split_relpath(path)
            self.assertEqual(paths.split_relpath("dir/a b.txt"), ["dir", "a b.txt"])

    @unittest.skipIf(WINDOWS, "the other systems")
    def test_other_systems_take_them_all(self):
        for name in self.BAD:
            self.assertEqual((system.is_name(name), system.as_name(name)), (True, name))

    def test_a_path_that_is_too_long(self):
        with mock.patch.object(system, "PATH_MAX", None):               # a Mac and Linux have limits for other lengths
            paths.check_length("/" + "a" * 400)
        with mock.patch.object(system, "PATH_MAX", 259):
            paths.check_length("/folder/" + "a" * 251)
            for path in ("/folder/" + "a" * 252, "/" + "a" * 250 + "/b"):
                with self.subTest(length=len(path)), self.assertRaisesRegex(paths.Refused, "give it a shorter name"):
                    paths.check_length(path)


class ElsewhereTests(AccountTestCase):
    """Only to ask whether a file is on another computer sends it a hash of the user's password."""
    AWAY = (r"\\server\share\x.txt", "//server/share/x.txt", r"\\?\C:\x.txt", r"\\.\pipe\x", r"\\?\UNC\server\share\x", r"\\server@80\share\x")

    def test_which_paths(self):
        with as_on_windows, mock.patch.object(system.os, "path", ntpath):
            for path in self.AWAY:
                self.assertTrue(system.is_elsewhere(path, r"C:\site"), path)
            for path in (r"C:\site\x.txt", "c:/site/x.txt", r"D:\x.txt", r"C:\\server\share"):
                self.assertFalse(system.is_elsewhere(path, r"C:\site"), path)
            self.assertFalse(system.is_elsewhere(r"\\nas\home\site\x.txt", r"\\nas\home\site"), "the project itself is there")
            self.assertTrue(system.is_elsewhere(r"\\other\home\x.txt", r"\\nas\home\site"))

    @on_windows
    def test_a_link_in_the_project_that_leads_to_another_computer(self):
        """A copied project can hold one."""
        site, away = self.file("site/art/logo.png").parent.parent, r"\\server.invalid\share"
        os.symlink(away, site / "docs", target_is_directory=True)
        os.symlink("docs", site / "again", target_is_directory=True)
        os.symlink(away + r"\a.md", site / "a.md")
        os.symlink(site / "art", site / "pictures", target_is_directory=True)
        junction(site / "art", site / "door")
        os.symlink("round", site / "round")

        own = {way(one) for one in (site, self.home) for way in (str, os.path.realpath)}

        def realpath(path, resolve=os.path.realpath):
            self.assertIn(str(path), own, "to resolve another path is a look at what is behind it")
            return resolve(path)

        for name in (r"docs\a.md", r"docs\deep\a.md", "docs", r"again\a.md", "a.md", r"pictures\..\docs\a.md", "round"):
            with self.subTest(name), mock.patch.object(os.path, "exists", self.fail), mock.patch.object(os.path, "lexists", self.fail), \
                    mock.patch.object(os.path, "realpath", realpath):
                path = str(site / name)
                self.assertTrue(system.is_elsewhere(path, str(site)))
                self.assertIsNone(links.path_of(path, str(site)))
                self.assertEqual(links.named_files(f"Read `{path}`."), [])
                with self.assertRaisesRegex(paths.Refused, "is on another computer"):
                    prompt.allowed(path, str(site))
        for name in (r"pictures\logo.png", r"door\logo.png", r"art\logo.png"):
            self.assertEqual(prompt.allowed(str(site / name), str(site)), str(site / "art" / "logo.png"))
        self.assertFalse(system.is_elsewhere(str(site / "none" / "a.md"), str(site)))

    @on_windows
    def test_nothing_looks_at_one(self):
        (self.home / "site").mkdir()

        def guarded(name, real):
            def look(path, *args, **more):
                self.assertFalse(str(path).replace("/", "\\").startswith("\\\\"), f"{name} looked at {path}")
                return real(path, *args, **more)
            return mock.patch.object(os, name, look)

        with guarded("lstat", os.lstat), guarded("stat", os.stat), guarded("open", os.open), guarded("listdir", os.listdir), \
                mock.patch.object(os.path, "lexists", lambda path: self.fail(path) if str(path)[:2] in ("\\\\", "//") else False), \
                mock.patch.object(os.path, "exists", lambda path: self.fail(path) if str(path)[:2] in ("\\\\", "//") else False):
            for path in self.AWAY:
                for text in (f"[a]({path})", f"[a](<{path}>)", f"[a](file:{path})", f"[a](file:///{path})", f'[Attached file "x" is saved at: {path}]',
                             f"Read `{path}`.", f"{path}"):
                    with self.subTest(text=text):
                        self.assertEqual(prompt.Request([{"type": "text", "text": text}], str(self.home / "site")).files, [])
                with self.assertRaisesRegex(paths.Refused, "is on another computer"):
                    prompt.allowed(path, str(self.home / "site"))


@on_windows
class WindowsLinkTests(AccountTestCase):
    """The ways in which people and programs write a path there."""

    def setUp(self):
        super().setUp()
        self.project = self.home / "my site"
        self.logo = self.file("my site/art (new)/logo.png")

    def test_links_that_name_a_file(self):
        native, slashed = str(self.logo), self.logo.as_posix()
        for target in (f"<{native}>", f"<{slashed}>", native.replace(" ", "%20"), slashed.replace(" ", "%20"), native.replace("\\", "%5C").replace(" ", "%20"),
                       self.logo.as_uri(), f"file://{slashed}".replace(" ", "%20"), f"</{slashed}>", r"<art (new)\logo.png>", r"art%20(new)\logo.png",
                       r"<~\my site\art (new)\logo.png>", "<~/my site/art (new)/logo.png>", slashed.replace(" ", "%20").lower(), f"<{native}:12>"):
            with self.subTest(target=target):
                found, = links.find(f"See [a]({target}).", self.project)
                self.assertTrue(os.path.samefile(found.path, self.logo))

    def test_files_that_are_only_named(self):
        native = str(self.logo)
        self.assertEqual(links.named_files(f"Use `{native}`."), [native])
        plain = str(self.file("plain/logo.png"))
        self.assertEqual(links.named_files(f"Use {plain}, please."), [plain])

    def test_how_a_link_is_written(self):
        self.assertEqual(links.target_for(r"C:\site\logo.png"), "C:/site/logo.png")
        self.assertEqual(links.target_for(r"C:\my site\logo.png"), "<C:/my site/logo.png>")
        self.assertEqual(links.target_for(r"C:\site\100%.png"), "C:/site/100%25.png")


class TerminalTests(unittest.TestCase):
    def test_what_a_program_gets_as_its_input_from_an_agent_is_none(self):
        """On Windows, Python itself calls the null device a terminal."""
        code = f"import sys; sys.path.insert(0, {str(SKILL)!r}); from muse_subagent import system; print(system.is_terminal(sys.stdin))"
        for stdin in (subprocess.DEVNULL, subprocess.PIPE):
            done = subprocess.run([sys.executable, "-c", code], stdin=stdin, capture_output=True, text=True)
            self.assertEqual(done.stdout, "False\n", done.stderr)


class GoneTests(unittest.TestCase):
    def test_a_client_that_went_away(self):
        self.assertTrue(system.is_gone(BrokenPipeError(errno.EPIPE, "Broken pipe")))
        self.assertFalse(system.is_gone(OSError(errno.ENOSPC, "No space left on device")))
        with as_on_windows:
            self.assertTrue(system.is_gone(OSError(errno.EINVAL, "Invalid argument")))
            self.assertFalse(system.is_gone(OSError(errno.EINVAL, "Invalid argument", "a:b")), "a file's name was wrong")

    def test_what_is_written_to_a_pipe(self):
        """On Windows, Python would write the encoding of the computer's language, and \\r\\n."""
        code = f"import sys; sys.path.insert(0, {str(SKILL)!r}); from muse_subagent import system; system.write_plainly(); print('好 é')"
        env = {name: value for name, value in os.environ.items() if name not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, env={**env, "PYTHONUTF8": "0", "LC_ALL": "C.UTF-8"})
        self.assertEqual(done.stdout, "好 é\n".encode(), done.stderr)


class DownloadTests(AccountTestCase):
    """What Windows' file manager would do with a file from Muse."""

    def test_a_file_that_windows_acts_on_by_itself_can_not_come(self):
        self.set_up("muse-2")
        self.put_task("muse-2", where="claimed")
        names = ("report.pdf.lnk", "SITE.URL", "x.scf", "music.library-ms", "x.searchConnector-ms", "desktop.ini", "Desktop.INI", "dark.theme",
                 "dark.themepack", "x.website", "x.appref-ms")
        with as_on_windows:
            for name in names:
                run = self.gate_put(f"task-one out/pictures/{name}", b"x")
                self.assertEqual((run.code, "Windows acts on a file of this kind" in run.err), (2, True), (name, run.err))
            for name in ("theme.css", "lnk", "url.txt", "desktop.ini.txt", "x.url.md", "film.mp4"):
                self.assertFalse(system.acts_alone(name), name)
        self.assertFalse(WINDOWS and self.tree(self.account().root / "claimed" / "task-one" / "out"))
        self.assertFalse(not WINDOWS and any(map(system.acts_alone, names)), "elsewhere, they are files like any other")

    @on_windows
    def test_every_other_file_has_the_mark_of_a_download(self):
        self.set_up("muse-2")
        folder = self.put_task("muse-2", where="claimed")
        for data in (b"first", b"second"):
            self.assertEqual(self.gate_put("task-one out/run.cmd", data).code, 0)
            path = folder / "out" / "run.cmd"
            self.assertEqual(path.read_bytes(), data)
            with open(f"{path}:Zone.Identifier", encoding="ascii") as stream:
                self.assertEqual(stream.read(), "[ZoneTransfer]\nZoneId=3\n")

    def test_a_disk_that_can_not_keep_the_mark(self):
        with as_on_windows, mock.patch("builtins.open", side_effect=OSError(errno.EINVAL, "Invalid argument")):
            system.mark_as_download(self.home / "x")


class HeldTests(AccountTestCase):
    """The user looks at a file of a task, or a virus scanner does, when Muse ends the task. Windows does not move it then."""

    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.ready()
        self.folder = self.put_task("muse-2", where="claimed")
        self.assertEqual(self.gate_put("task-one out/film.mp4", b"x").code, 0)

    @on_windows
    def test_it_ends_and_is_moved_when_the_file_is_closed(self):
        with open(self.folder / "out" / "film.mp4", "rb"), mock.patch.object(system, "PATIENCE", 0.1):
            self.assertEqual(self.gate_finish("task-one done", b"Here it is.").text, "finished=task-one status=done\n")
            self.assertTrue(tasks.task_state(self.muse, "task-one")["held"])
        self.assertEqual(tasks.task_state(self.muse, "task-one")["state"], "done")
        self.assertEqual(tasks.Result(self.muse, "task-one").text, "Here it is.")

    def test_as_long_as_it_can_not_be_moved_it_has_ended_all_the_same(self):
        self.put_task("muse-2", "task-two")
        with mock.patch.object(runs, "put_away", lambda *args, **more: None):
            self.assertEqual(self.gate_finish("task-one done", b"Here it is.").code, 0)
            self.assertEqual(self.gate_finish("task-one done", b"Here it is.").text, "finished=task-one status=done already=yes\n")
            for words in ("touch task-one", "claim task-one 1", "get task-one in/x"):
                self.assertIn("it has ended", self.gate(words).err, words)
            self.assertIn("it has ended", self.gate_put("task-one out/more.txt", b"x").err)
            tasks.cancel(self.muse, "task-one")
            state = tasks.task_state(self.muse, "task-one")
            self.assertEqual((state["state"], state["held"], len(state["files"])), ("claimed", True, 1))
            self.assertIn("another program has a file of the task open", follow.title_of(state))
            self.assertIn("claim task-two 1", self.gate("watch").text, "the next task does not wait for it")
            tasks.cancel(self.muse, "task-two", why="the user changed their mind")
        self.assertEqual(self.tasks_in("claimed"), ["task-one", "task-two"])
        self.assertEqual(tasks.task_state(self.muse, "task-one")["state"], "done")
        self.assertEqual(tasks.Result(self.muse, "task-one").text, "Here it is.")

    def test_a_waiting_task_that_was_cancelled_does_not_go_to_muse(self):
        self.gate_finish("task-one done")
        self.put_task("muse-2", "task-two")
        with mock.patch.object(runs, "put_away", lambda *args, **more: None), mock.patch.object(gate, "WATCH_SECONDS", 0):
            tasks.cancel(self.muse, "task-two")
            self.assertEqual(self.gate("watch").text, "silent: no task is waiting\n")
        runs.settle(self.muse.root, time.time())
        self.assertEqual(self.tasks_in("done"), ["task-one", "task-two"])

    @on_windows
    def test_a_new_task_waits_for_a_scanner_that_reads_its_files(self):
        project, copy = self.file("site/film.mp4").parent, tasks.copy_file

        def scanned(source, destination):
            copy(source, destination)
            stream = open(destination, "rb")
            threading.Timer(0.5, stream.close).start()

        with mock.patch.object(tasks, "copy_file", scanned), mock.patch.object(system, "PATIENCE", 0.1):
            task_id = tasks.submit(self.muse, "Look at it.", [("film.mp4", str(project / "film.mp4"), 4)])
        self.assertEqual(self.tasks_in("inbox"), [task_id])


class OpenWhileItEndsTests(AccountTestCase):
    """A connection breaks in the middle of a file, and its call still has the file open when the task ends. On Windows, no
    folder with an open file in it can be moved, so the file is somewhere else until it is whole."""

    def test_the_task_ends_all_the_same_and_nothing_is_left(self):
        root = self.set_up("muse-2").root
        self.put_task("muse-2", where="claimed")
        begun, go = threading.Event(), threading.Event()

        class Hanging:
            def read(self, size=-1):
                if begun.is_set():
                    go.wait(30)
                begun.set()
                return b"x"

        result = []
        thread = threading.Thread(target=lambda: result.append(self.gate("put task-one out/film.mp4 5", Hanging())))
        thread.start()
        self.assertTrue(begun.wait(10))
        self.assertEqual(self.gate_finish("task-one done", b"ok").code, 0)
        self.assertTrue((root / "done" / "task-one" / "result.md").exists())
        go.set()
        thread.join(30)
        self.assertEqual(result[0].code, 2, result[0].err)
        self.assertEqual([path for path in runs.on_their_way(root, "task-one").rglob("*")], [])
        shutil.rmtree(root)

    def test_a_task_can_end_while_a_file_of_it_goes_out(self):
        root = self.set_up("muse-2").root
        self.put_task("muse-2", inputs={"film.mp4": b"x" * (3 * paths.CHUNK)}, where="claimed")
        test, wrote = self, []

        class Slow:
            """What sshd does with the bytes: it takes a piece, and meanwhile the task ends."""

            def write(self, data):
                if not wrote:
                    test.assertEqual(test.gate_finish("task-one done", b"ok").code, 0)
                wrote.append(len(data))

            def flush(self):
                pass

        self.assertEqual(self.gate("get task-one in/film.mp4", stdout=Slow()).code, 1)
        self.assertEqual(wrote, [paths.CHUNK], "the rest is gone with the task")
        self.assertTrue((root / "done" / "task-one" / "result.md").exists())


if __name__ == "__main__":
    unittest.main()
