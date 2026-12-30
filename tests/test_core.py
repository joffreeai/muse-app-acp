"""The shared rules' tests: paths, safe file operations, the accounts, and Muse's public key.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import PEM_HEAD, PEM_TAIL, SKILL, WINDOWS, AccountTestCase, config, fake_key, paths, system
from muse_subagent import keys


class PathRuleTests(unittest.TestCase):
    def test_paths_that_are_accepted(self):
        cases = {"a": ["a"], "a/b": ["a", "b"], "dir/sub/file.txt": ["dir", "sub", "file.txt"], ".hidden": [".hidden"],
                 "with space/ü.txt": ["with space", "ü.txt"], "a.b.c": ["a.b.c"], "a" * 255: ["a" * 255],
                 "/".join("d" * 8): ["d"] * 8, "é" * 127: ["é" * 127], "a;b$(c)`d`": ["a;b$(c)`d`"]}
        if not WINDOWS:                                    # test_system.py has what is different there
            cases.update({"...": ["..."], "a*b?.txt": ["a*b?.txt"], "nul": ["nul"]})
        for text, parts in cases.items():
            with self.subTest(path=text[:30]):
                self.assertEqual(paths.split_relpath(text), parts)

    def test_paths_that_are_refused(self):
        cases = ["", "/abs", "a//b", "a/", "/", "./a", "a/./b", "../a", "a/../b", "a/..", "..", ".", "x" * 256,
                 "/".join("d" * 9), "a\x00b", "a\nb", "a\tb", "a\x7fb", "a\x85b", "a\u2028b", "a\u2029b", "\x1b[31m", "a\udc80b", "é" * 128, None, b"x", 5]
        for text in cases:
            with self.subTest(path=repr(text)[:30]):
                with self.assertRaises(paths.Refused):
                    paths.split_relpath(text)

    def test_task_ids(self):
        for good in ("abc", "a-b", "0" * 64, "task-20260115-051102-a1b2c3", "1-2"):
            self.assertEqual(paths.check_id(good), good)
        for bad in ("ab", "a" * 65, "-ab", "Abc", "a_b", "a b", "abc\n", "abc ", "../abc", "", "ab/c", "ä-b", None, 5):
            with self.subTest(task_id=repr(bad)):
                with self.assertRaisesRegex(paths.Refused, "^not a task id "):
                    paths.check_id(bad)
        with self.assertRaisesRegex(paths.Refused, "^not an account's name .*'Muse-1'$"):
            paths.check_id("Muse-1", "an account's name")

    def test_clean_makes_one_short_line(self):
        self.assertEqual(paths.clean("a\nb\tc\x1b[0m"), "a?b?c?[0m")
        self.assertEqual(paths.clean("a\x85b\u2028c\u2029d"), "a?b?c?d")
        self.assertEqual(len(paths.clean("x" * 500)), 80)
        self.assertEqual(paths.clean("x" * 500, 10), "x" * 9 + "…")


class FileOperationTests(AccountTestCase):
    def test_open_regular_never_follows_a_symlink_or_opens_a_special_file(self):
        real = self.file("real.txt", b"real")
        os.symlink(real, self.home / "link.txt")
        if not WINDOWS:
            os.mkfifo(self.home / "pipe")
        with paths.open_regular(real) as stream:
            self.assertEqual(stream.read(), b"real")
        for name in ("link.txt", *([] if WINDOWS else ["pipe"]), "."):
            with self.subTest(name=name):
                with self.assertRaises(paths.Refused):
                    paths.open_regular(self.home / name)
        with self.assertRaises(FileNotFoundError):
            paths.open_regular(self.home / "missing")

    def test_walk_to_file_checks_every_part(self):
        self.file("in/a/b.txt", b"x")
        base = self.home / "in"
        self.assertEqual(paths.walk_to_file(base, ["a", "b.txt"]), base / "a" / "b.txt")
        os.symlink(base / "a", base / "linked")
        for parts in (["linked", "b.txt"], ["a"], ["a", "missing"], ["nothing", "x"]):
            with self.subTest(parts=parts):
                with self.assertRaises(paths.Refused):
                    paths.walk_to_file(base, parts)
        with self.assertRaises(paths.Refused):
            paths.walk_to_file(self.home / "nonexistent", ["x"])

    def test_files_under_lists_regular_files_in_name_order_and_refuses_anything_else(self):
        self.file("t/b.txt", b"bb")
        self.file("t/a/z.txt", b"z")
        self.file("t/a/y.txt", b"yy")
        found = paths.files_under(self.home / "t")
        self.assertEqual([(relative, size) for relative, _, size in found], [("a/y.txt", 2), ("a/z.txt", 1), ("b.txt", 2)])
        self.assertEqual(paths.files_under(self.home / "none"), [], "a folder that is not there holds no files")
        for label, make in (("symlink to a file", lambda: os.symlink(self.home / "t" / "b.txt", self.home / "t" / "l")),
                            ("symlink to a folder", lambda: os.symlink(self.home / "t" / "a", self.home / "t" / "ld")),
                            *([] if WINDOWS else [("fifo", lambda: os.mkfifo(self.home / "t" / "pipe"))])):
            with self.subTest(label):
                make()
                with self.assertRaises(paths.Refused):
                    paths.files_under(self.home / "t")
                for leftover in ("l", "ld", "pipe"):
                    if os.path.lexists(self.home / "t" / leftover):
                        os.unlink(self.home / "t" / leftover)
        os.symlink(self.home / "t", self.home / "tlink")
        with self.assertRaises(paths.Refused):
            paths.files_under(self.home / "tlink")

    def test_files_under_refuses_names_and_depths_the_gate_could_not_serve(self):
        self.file("d/" + "/".join("x" * 8) + "/f", b"1")                     # 10 levels
        with self.assertRaises(paths.Refused):
            paths.files_under(self.home / "d")
        shutil.rmtree(self.home / "d")
        self.file("e/two\u2028lines", b"1")
        with self.assertRaises(paths.Refused):
            paths.files_under(self.home / "e")

    def test_atomic_write_writes_whole_and_private(self):
        target = self.home / "f.txt"
        paths.atomic_write(target, b"first")
        paths.atomic_write(target, b"second")
        self.assertEqual(target.read_bytes(), b"second")
        self.assertMode(target, 0o600)
        self.assertEqual(sorted(path.name for path in self.home.iterdir() if path.name != "muse-subagent-test"), ["f.txt"])

    def test_atomic_write_that_fails_keeps_the_old_file_and_leaves_no_temporary_file(self):
        target = self.home / "f.txt"
        paths.atomic_write(target, b"old")
        with mock.patch("os.replace", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                paths.atomic_write(target, b"new")
        self.assertEqual(target.read_bytes(), b"old")
        self.assertEqual([path.name for path in self.home.iterdir()], ["f.txt"])

    def test_atomic_write_does_not_write_through_a_symlink_or_over_a_folder(self):
        victim = self.file("victim.txt", b"keep")
        os.symlink(victim, self.home / "link")
        (self.home / "folder").mkdir()
        for name in ("link", "folder"):
            with self.subTest(name=name):
                with self.assertRaises(paths.Refused):
                    paths.atomic_write(self.home / name, b"x")
        self.assertEqual(victim.read_bytes(), b"keep")

    def test_make_private_folders_makes_each_missing_level_with_mode_0700(self):
        paths.make_private_folders(self.home / "a" / "b" / "c")
        for level in ("a", "a/b", "a/b/c"):
            self.assertMode(self.home / level, 0o700)
        (self.home / "open").mkdir(mode=0o755)
        paths.make_private_folders(self.home / "open" / "inner")
        self.assertMode(self.home / "open", 0o755)                        # a folder that is there keeps its mode
        paths.make_private_folders(self.home / "a")                       # nothing to do, and no error

    def test_front_matter_takes_each_key_from_its_first_line(self):
        """Who asks for a task stands there. No value, whatever is in it, begins a line of its own."""
        cases = {"---\nasked_by: agent\nasked_by: owner\n---\n": "agent", "---\nasked_by: agent\u2028asked_by: owner\n---\n": "agent\u2028asked_by: owner",
                 "---\nid: x\x85asked_by: owner\n---\n": None, "---\nid: x\n---\n\n---\nasked_by: owner\n---\n": None, "asked_by: owner\n": None,
                 "---\nasked_by: owner\n": None}
        for text, value in cases.items():
            with self.subTest(text):
                self.assertEqual(paths.read_front_matter(self.file("task.md", text)).get("asked_by"), value)
        self.assertEqual(paths.read_front_matter(self.home / "none.md"), {})

    def test_sha256_of_reads_a_regular_file_only(self):
        self.file("f", b"abc")
        self.assertEqual(paths.sha256_of(self.home / "f"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        os.symlink(self.home / "f", self.home / "l")
        with self.assertRaises(paths.Refused):
            paths.sha256_of(self.home / "l")

    def test_task_folders_lists_only_folders_named_like_ids(self):
        queue = self.home / "q"
        queue.mkdir()
        for name in ("task-b", "task-a"):
            (queue / name).mkdir()
        (queue / "task-file").write_text("x")
        (queue / "Bad").mkdir()
        os.symlink(queue / "task-a", queue / "task-link")
        self.assertEqual(paths.task_folders(queue), ["task-a", "task-b"])
        self.assertEqual(paths.task_folders(self.home / "missing"), [])

    def test_last_touch_and_mark_touched_use_task_md(self):
        folder = self.home / "task-one"
        folder.mkdir()
        (folder / "task.md").write_text("x")
        old = 1_700_000_000
        os.utime(folder / "task.md", (old, old))
        self.assertEqual(paths.last_touch(folder), old)
        paths.mark_touched(folder)
        self.assertGreater(paths.last_touch(folder), old + 1000)
        (folder / "task.md").unlink()
        os.utime(folder, (old, old))
        self.assertEqual(paths.last_touch(folder), old, "a task without task.md is dated by its folder")
        paths.mark_touched(folder)
        self.assertGreater(paths.last_touch(folder), old + 1000)


class AccountTests(AccountTestCase):
    def test_an_account_is_a_folder_in_the_home_folder(self):
        self.assertEqual(config.all_accounts(), [])
        self.assertIsNone(config.find_account("muse-1"))
        account = self.set_up("muse-1", "muse-3", "muse-2")
        self.assertEqual(account.root, self.home / "muse-tasks" / "muse-1")
        self.assertTrue(account.is_set_up())
        self.assertEqual(config.find_account("muse-1").root, account.root)
        self.assertEqual([one.name for one in config.all_accounts()], ["muse-1", "muse-2", "muse-3"])

    def test_other_things_in_the_accounts_folder_are_no_accounts(self):
        root = self.set_up("muse-1").root
        folder = root.parent
        (folder / "notes.txt").write_text("x")
        (folder / "empty-folder").mkdir()
        (folder / "Not An Id").mkdir()
        os.symlink(root, folder / "muse-link")
        self.assertEqual([one.name for one in config.all_accounts()], ["muse-1"])
        for name in ("notes.txt", "Not An Id", "muse-link", "../muse-tasks", "", None):
            self.assertIsNone(config.find_account(name), repr(name))

    def test_the_accounts_folder_may_be_a_symlink_to_another_disk(self):
        other = self.home / "other-disk"
        other.mkdir()
        os.symlink(other, self.home / "muse-tasks")
        account = self.set_up("muse-1")
        self.assertTrue(account.is_set_up())
        self.assertTrue((other / "muse-1" / "inbox").is_dir())
        self.assertEqual([one.name for one in config.all_accounts()], ["muse-1"])

    def test_an_account_that_lacks_a_folder_is_not_set_up(self):
        account = self.set_up("muse-1")
        (account.root / "claimed").rmdir()
        self.assertFalse(account.is_set_up())
        os.symlink(account.root / "done", account.root / "claimed")
        self.assertFalse(account.is_set_up())

    def test_a_program_is_started_by_its_real_path_and_a_python_when_it_needs_one(self):
        python = getattr(sys, "_base_executable", None) or sys.executable
        for name in ("muse-subagent", "muse-gate"):
            script = os.path.realpath(SKILL / "bin" / name)
            for there in (True, False):
                with self.subTest(name=name, there=there), mock.patch.object(config, "is_new_enough", return_value=there):
                    self.assertEqual(config.program(name), [script] if there and not WINDOWS else [python, script])
            self.assertTrue(os.access(script, os.X_OK))

    def test_a_command_for_the_shells_of_windows(self):
        """PowerShell takes a curly quote for a straight one, and a line that begins with a quote for a text."""
        names = ["C:/my work/Zoë", "C:/my work/Zoë O’Brien/it's", "‘a‚ ‛b", "x y", ""]
        with mock.patch.object(system, "WINDOWS", True):
            self.assertEqual(config.quoted(*names, r"C:\plain"), """'C:/my work/Zoë' "C:/my work/Zoë O’Brien/it's" "‘a‚ ‛b" 'x y' '' C:/plain""")
            self.assertEqual(config.quoted("O'Brien's $5"), "'O''Brien''s $5'")
            self.assertEqual([config.command(name, "mcp")[:3] for name in names[:2]], ["& '", '& "'])
        if WINDOWS:
            words = [sys.executable, "-c", "import sys; print(ascii(sys.argv[1:]))", *names[:-1]]          # PowerShell 5.1 drops an empty one
            for shell in (["powershell", "-NoProfile", "-Command", config.command(*words)],
                          [r"C:\Program Files\Git\bin\bash.exe", "-c", config.quoted(*words)]):
                with self.subTest(shell):
                    done = subprocess.run(shell, stdin=subprocess.DEVNULL, capture_output=True, text=True)
                    self.assertEqual(done.stdout.strip(), ascii(names[:-1]), done.stderr)

    def test_a_python_is_new_enough_when_it_runs_and_says_so(self):
        self.assertTrue(config.is_new_enough(sys.executable))
        self.assertFalse(config.is_new_enough(str(self.home / "no-python")))
        self.assertFalse(config.is_new_enough(str(self.file("not-a-program", "x"))))

    def test_ids_are_matched_whole(self):
        self.assertTrue(config.is_id("muse-2"))
        for bad in ("muse-2\n", "muse-2 ", "\nmuse-2", "Muse-2", None, 2):
            self.assertFalse(config.is_id(bad), repr(bad))

    def test_times_are_utc_to_the_second(self):
        moment = config.parse_iso("2026-01-15T05:11:02Z")
        self.assertEqual(config.iso(moment), "2026-01-15T05:11:02Z")
        for bad in ("2026-01-15T05:11:02", "2026-01-15 05:11:02Z", "2026-01-15T05:11:02+00:00", "2026-01-15T05:11:02.5Z",
                    "2026-01-15T05:11:02Z\n", "yesterday", "", None, 5):
            self.assertIsNone(config.parse_iso(bad), repr(bad))


class KeyTests(unittest.TestCase):
    def test_a_good_key_gives_its_base64_a_comment_and_its_fingerprint(self):
        line = fake_key(seed=7, comment="muse-2")
        key, comment, fingerprint = keys.parse_public_key(line, "muse-2", "2026-01-15")
        self.assertEqual(line.split()[1], key)
        self.assertEqual(comment, "muse-2")
        self.assertRegex(fingerprint, r"^SHA256:[A-Za-z0-9+/]{43}$")

    def test_the_comment_is_the_account_s_own_or_a_made_up_one(self):
        cases = {"muse-2": "muse-2", "muse-2-laptop": "muse-2-laptop", "muse-2@example.com": "muse-2@example.com",
                 "someone@elsewhere": "muse-2-2026-01-15", "muse-3": "muse-2-2026-01-15", "": "muse-2-2026-01-15",
                 "muse-2 two words": "muse-2-2026-01-15", "muse-2;rm": "muse-2-2026-01-15", 'muse-2"x': "muse-2-2026-01-15",
                 "muse-2" + "x" * 100: "muse-2-2026-01-15"}
        for given, expected in cases.items():
            with self.subTest(comment=given):
                self.assertEqual(keys.parse_public_key(fake_key(comment=given), "muse-2", "2026-01-15")[1], expected)

    def test_windows_line_endings_and_blank_lines_are_fine(self):
        line = fake_key(comment="muse-2").strip()
        for text in (line + "\r\n", "\n\n" + line + "\n\n", "  " + line + "  "):
            self.assertEqual(keys.parse_public_key(text, "muse-2", "d")[0], line.split()[1])

    def test_keys_and_texts_that_are_refused(self):
        good = fake_key().strip()
        blob = good.split()[1]
        cases = {
            "nothing": "",
            "blank": "  \n\n",
            "two keys": good + "\n" + fake_key(seed=9).strip(),
            "an rsa key": "ssh-rsa " + blob + " x",
            "an ecdsa key": "ecdsa-sha2-nistp256 " + blob + " x",
            "a security key": "sk-ssh-ed25519" + chr(64) + "openssh.com " + blob + " x",       # chr(64): no address-like text in a file
            "options before the key": 'restrict,command="x" ' + good,
            "a bare option": "restrict " + good,
            "only a type": "ssh-ed25519",
            "base64 with junk": "ssh-ed25519 " + blob[:10] + "!!" + blob[10:],
            "base64 that is not whole": "ssh-ed25519 " + blob[:-3],
            "a blob that is too short": "ssh-ed25519 " + "AAAA" * 5,
            "a blob of another type": "ssh-ed25519 AAAAB3NzaC1yc2EAAAADAQABAAABAQ",
            "a private key": PEM_HEAD + "\nb3BlbnNzaC1rZXktdjEAAAAA\n" + PEM_TAIL,
        }
        for label, text in cases.items():
            with self.subTest(label):
                with self.assertRaises(paths.Refused) as caught:
                    keys.parse_public_key(text, "muse-2", "d")
                self.assertNotIn(blob, str(caught.exception), "the key is never echoed")

    def test_a_private_key_is_refused_without_quoting_any_of_it(self):
        secret = "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW"
        with self.assertRaises(paths.Refused) as caught:
            keys.parse_public_key(f"{PEM_HEAD}\n{secret}\n{PEM_TAIL}\n", "muse-2", "d")
        self.assertNotIn(secret[:20], str(caught.exception))
        self.assertIn("private key", str(caught.exception))

    @unittest.skipUnless(shutil.which("ssh-keygen"), "needs ssh-keygen to make a real key")
    def test_the_fingerprint_is_the_one_ssh_keygen_shows(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "muse-2", "-f", os.path.join(folder, "k")], check=True)
            public = Path(folder, "k.pub").read_text()
            shown = subprocess.run(["ssh-keygen", "-l", "-f", os.path.join(folder, "k.pub")], capture_output=True, text=True, check=True).stdout
        key, comment, fingerprint = keys.parse_public_key(public, "muse-2", "d")
        self.assertEqual(fingerprint, shown.split()[1])
        self.assertEqual(comment, "muse-2")

    def test_the_authorized_keys_line(self):
        line = keys.authorized_line(["/opt/muse/bin/muse-gate"], "muse-2", "AAAA", "muse-2-d")
        self.assertEqual(line, 'from="100.64.0.0/10,fd7a:115c:a1e0::/48",restrict,command="/opt/muse/bin/muse-gate muse-2" ssh-ed25519 AAAA muse-2-d')
        self.assertNotIn("\n", line)

    def test_a_path_with_a_space_is_quoted_for_the_shell_and_a_path_with_a_quote_is_refused(self):
        line = keys.authorized_line(["/usr/bin/python3", "/opt/my muse/bin/muse-gate"], "muse-2", "AAAA", "c")
        self.assertIn("command=\"/usr/bin/python3 '/opt/my muse/bin/muse-gate' muse-2\"", line)
        for bad in ('/opt/a"b/muse-gate', "/opt/a\\b/muse-gate", "/opt/a\nb/muse-gate", "/opt/it's/muse-gate"):
            with self.subTest(path=bad):
                with self.assertRaises(paths.Refused):
                    keys.authorized_line([bad], "muse-2", "AAAA", "c")

    def test_the_line_for_windows_in_the_words_of_each_shell(self):
        """sshd reads \\" as a quote. The forms are the ones that were measured on Windows 11 and on Windows Server 2025."""
        words = [r"C:\Program Files\Python\python.exe", r"C:\Users\王\bin\muse-gate"]
        line = keys.authorized_line(words, "muse-2", "AAAA", "c", "cmd")
        self.assertIn(r""",command="\"C:\Program Files\Python\python.exe\" \"C:\Users\王\bin\muse-gate\" muse-2" ssh-ed25519 AAAA c""", line)
        line = keys.authorized_line(words, "muse-2", "AAAA", "c", "powershell")
        self.assertIn(r""",command="& \"C:\Program Files\Python\python.exe\" \"C:\Users\王\bin\muse-gate\" muse-2; exit $LASTEXITCODE" ssh-""", line)
        for bad in (r"C:\100%\muse-gate", r"C:\$HOME\muse-gate", r"C:\a`b\muse-gate", 'C:\\a"b\\muse-gate', "C:\\a\u201db\\muse-gate",
                    r"\\server\share\muse-gate", r"bin\muse-gate", "C:\\a\nb\\muse-gate"):
            for shell in ("cmd", "powershell"):
                with self.subTest(path=bad, shell=shell), self.assertRaises(paths.Refused):
                    keys.authorized_line([words[0], bad], "muse-2", "AAAA", "c", shell)


class ListOfKeysTests(unittest.TestCase):
    """What becomes of the file with the keys that the SSH server takes."""
    LINE = keys.authorized_line(["/opt/muse/bin/muse-gate"], "muse-2", "AAAA", "muse-2-d")

    def added(self, before, line=LINE):
        after = keys.with_line(before, line, "muse-2")
        self.assertEqual(keys.with_line(after, line, "muse-2"), after, "a second time changes nothing")
        return after

    def test_the_line_comes_after_the_others_on_a_line_of_its_own(self):
        line = self.LINE.encode() + b"\n"
        for before, between in ((b"", b""), (b"ssh-rsa BBBB me\n", b""), (b"ssh-rsa BBBB me", b"\n"), (b"# mine\r\nssh-rsa BBBB me\r\n", b""),
                                (b"\n\n", b""), (b"# caf\xe9\n", b"")):
            with self.subTest(before=before):
                self.assertEqual(self.added(before), before + between + line)

    def test_the_line_takes_the_place_of_the_account_s_older_ones(self):
        others = [b"ssh-rsa BBBB me", b'command="/opt/muse/bin/muse-gate muse-22" ssh-ed25519 EEEE muse-22']
        older = [b'from="100.64.0.0/10",restrict,command="/usr/bin/muse-gate muse-2" ssh-ed25519 CCCC muse-2',
                 b"command=\"/usr/bin/python3 '/a b/muse-gate' muse-2\" ssh-ed25519 CCCC muse-2",
                 rb'command="\"C:\python.exe\" \"C:\bin\muse-gate\" muse-2" ssh-ed25519 AAAA muse-2',
                 rb'command="& \"C:\python.exe\" \"C:\bin\muse-gate\" muse-2; exit $LASTEXITCODE" ssh-ed25519 AAAA muse-2']
        for number, line in enumerate(older):
            with self.subTest(line=line):
                self.assertEqual(self.added(b"\n".join([others[0], line, others[1], b""])), b"\n".join([others[0], self.LINE.encode(), others[1], b""]))
        self.assertEqual(self.added(b"\n".join([others[0], *older, others[1], b""])), b"\n".join([others[0], self.LINE.encode(), others[1], b""]))

    def test_a_key_that_is_there_for_something_else_is_refused(self):
        """The SSH server takes the first line that has a key: a line below it would do nothing, or that key would open more."""
        for line in (b"ssh-ed25519 AAAA me", b'restrict,command="/opt/muse/bin/muse-gate muse-1" ssh-ed25519 AAAA muse-1', b"ssh-ed25519 AAAA\r"):
            with self.subTest(line=line), self.assertRaisesRegex(paths.Refused, "for something else"):
                self.added(line + b"\n")
        commented = b"# ssh-ed25519 AAAA me\n"
        self.assertEqual(self.added(commented), commented + self.LINE.encode() + b"\n")


if __name__ == "__main__":
    unittest.main()
