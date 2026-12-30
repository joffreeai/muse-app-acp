"""The tests of what connects Muse to this computer: the line that lets it in, and the messages for it.

    python3 -m unittest discover -s tests -v

No test asks Tailscale, an SSH server or Windows' registry, or touches the clipboard: stand-ins answer. tests/over_ssh.py does
the whole of it with a real SSH server.
"""
import base64
import contextlib
import errno
import io
import json
import ntpath
import os
import re
import subprocess
import sys
import types
import unittest
from unittest import mock

from support import PEM_HEAD, PEM_TAIL, WINDOWS, AccountTestCase, config, connect, fake_key, paths, system
from muse_subagent import keys


class ConnectCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")

    def patch(self, target, name, *value, **more):
        patcher = mock.patch.object(target, name, *value, **more)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assertRefused(self, reason, call, *args):
        with self.assertRaisesRegex(paths.Refused, reason):
            call(*args)


class AllowTests(ConnectCase):
    def setUp(self):
        super().setUp()
        self.keys, self.said, self.questions = self.home / ".ssh" / "authorized_keys", [], []
        (self.muse.root / "key.pub").write_text(fake_key())
        for target, name, value in ((system, "is_terminal", lambda stream: True), (connect, "say", lambda text="": self.said.append(text)),
                                    (connect, "server_shell", lambda: "cmd" if WINDOWS else "sh"), (connect, "keys_file", lambda: (self.keys, False))):
            self.patch(target, name, value)
        self.line = keys.authorized_line(config.program("muse-gate"), "muse-2", fake_key().split()[1], "muse-2", connect.server_shell())

    def allow(self, answer="yes"):
        """What `allow` says, when the user gives this answer."""
        def reply(question):
            self.questions.append(question)
            return answer() if callable(answer) else answer

        self.said.clear()
        connect.allow(self.muse, reply)
        return "\n".join(self.said)

    def test_the_user_sees_the_fingerprint_the_file_and_the_line_and_types_yes(self):
        said = self.allow()
        self.assertEqual(self.keys.read_text(encoding="utf-8"), self.line + "\n")
        for part in (keys.parse_public_key(fake_key(), "muse-2", "d")[2], str(self.keys), self.line, "only over Tailscale"):
            self.assertIn(part, said)
        self.assertEqual((self.questions, self.said[-1]), (["Add it? Type yes: "], "Muse's key is in the list now."))
        self.assertMode(self.keys, 0o600)
        self.assertMode(self.keys.parent, 0o700)

    def test_any_other_answer_changes_nothing(self):
        def end():
            raise EOFError

        before = self.tree(self.home)
        for answer in ("", "no", "y", "yes please", end):
            with self.subTest(answer=answer):
                self.assertRefused("nothing was changed", self.allow, answer)
                self.assertEqual(self.tree(self.home), before)
        self.allow(" YES ")
        self.assertTrue(self.keys.exists())

    def test_only_somebody_at_a_terminal_can_do_it(self):
        """An agent has none, so it can't let anyone in by mistake."""
        with mock.patch.object(system, "is_terminal", lambda stream: stream is not sys.stdin):
            self.assertRefused("only the user lets Muse in. They open .*muse-subagent'? allow muse-2$", self.allow)
        self.assertEqual((self.questions, self.keys.exists()), ([], False))

    def test_a_second_time_it_is_there_already(self):
        self.allow()
        self.assertEqual(self.allow(), f"Muse's key is in {self.keys} already.")
        self.assertEqual((len(self.questions), self.keys.read_text(encoding="utf-8").count("\n")), (1, 1))

    def test_the_other_lines_stay_and_the_account_s_older_line_goes(self):
        """The path of the Python changes with an update of it, and Muse may get a new key."""
        self.file(".ssh/authorized_keys", 'ssh-rsa BBBB me\ncommand="/old/muse-gate muse-2" ssh-ed25519 CCCC muse-2\nssh-rsa DDDD you')
        self.assertIn("in the place of the one for muse-2 there:", self.allow())
        self.assertEqual(self.keys.read_text(encoding="utf-8"), f"ssh-rsa BBBB me\n{self.line}\nssh-rsa DDDD you")

    def test_what_changes_while_the_user_thinks_stays(self):
        self.file(".ssh/authorized_keys", "ssh-rsa BBBB me\n")

        def answer():
            with open(self.keys, "ab") as stream:
                stream.write(b"ssh-rsa DDDD you\n")
            return "yes"

        self.allow(answer)
        self.assertEqual(self.keys.read_text(encoding="utf-8"), f"ssh-rsa BBBB me\nssh-rsa DDDD you\n{self.line}\n")

    def test_a_full_disk_costs_the_user_none_of_their_keys(self):
        old = 'command="/old/muse-gate muse-2" ssh-ed25519 CCCC muse-2\nssh-rsa BBBB me\n'
        self.file(".ssh/authorized_keys", old)

        class Full(io.FileIO):
            def write(self, data):
                super().write(data[:10])
                raise OSError(errno.ENOSPC, "No space left on device")

        with mock.patch.object(connect.os, "fdopen", lambda handle, mode: Full(handle, mode)), self.assertRaises(OSError):
            self.allow()
        self.assertEqual((self.keys.read_text(encoding="utf-8"), os.listdir(self.keys.parent)), (old, ["authorized_keys"]))

    @unittest.skipIf(WINDOWS, "the rights are in no mode there")
    def test_the_file_keeps_its_rights_but_others_may_no_longer_change_it(self):
        """The SSH server takes no key from a file that others may change."""
        self.file(".ssh/authorized_keys", "ssh-rsa BBBB me\n").chmod(0o664)
        self.keys.parent.chmod(0o775)
        self.allow()
        self.assertMode(self.keys, 0o644)
        self.assertMode(self.keys.parent, 0o755)

    def test_a_link_to_the_file_stays_a_link(self):
        """Some people keep the file with their other settings, and link it."""
        real = self.file("settings/keys", "ssh-rsa BBBB me\n")
        self.keys.parent.mkdir()
        os.symlink(real, self.keys)
        self.allow()
        self.assertTrue(self.keys.is_symlink())
        self.assertEqual(real.read_text(encoding="utf-8"), f"ssh-rsa BBBB me\n{self.line}\n")

    def test_a_key_that_opens_something_else_is_refused_before_the_question(self):
        self.file(".ssh/authorized_keys", fake_key(comment="me"))
        self.assertRefused("for something else", self.allow)
        self.assertEqual((self.questions, self.keys.read_text(encoding="utf-8")), ([], fake_key(comment="me")))

    def test_the_key_file_as_windows_programs_write_it(self):
        for encoding in ("utf-16", "utf-8-sig"):
            with self.subTest(encoding):
                (self.muse.root / "key.pub").write_bytes(fake_key().replace("\n", "\r\n").encode(encoding))
                self.allow()
                self.assertEqual(self.keys.read_text(encoding="utf-8"), self.line + "\n")
                self.keys.unlink()

    def test_a_key_file_that_can_not_be_used(self):
        key = self.muse.root / "key.pub"
        for text, reason in ((f"{PEM_HEAD}\nx\n{PEM_TAIL}\n", "a private key"), ("x" * 9000, "too much text"), ("", "no public key")):
            with self.subTest(reason):
                key.write_text(text)
                self.assertRefused(reason, self.allow)
        key.unlink()
        self.assertRefused("first save Muse's public key, .* as .*key.pub$", self.allow)
        self.assertRefused("muse-9 is not set up", connect.allow, config.Account("muse-9"))
        self.assertEqual((self.questions, self.keys.exists()), ([], False))

    def test_the_python_of_the_microsoft_store_gets_a_note(self):
        self.assertNotIn("Microsoft Store", self.allow())
        with mock.patch.object(config, "program", lambda name: [r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\python.exe", rf"C:\bin\{name}"]), \
                mock.patch.object(connect, "server_shell", return_value="cmd"):
            self.assertIn("This Python is from the Microsoft Store", self.allow())


class WindowsAccountTests(ConnectCase):
    """How `allow` reads what Windows says of the account. These run on every system."""

    def setUp(self):
        super().setUp()
        self.patch(system, "WINDOWS", True)
        self.server = self.home / "ProgramData" / "ssh"
        self.server.mkdir(parents=True)
        (self.muse.root / "key.pub").write_text(fake_key())
        env = mock.patch.dict(os.environ, {"PROGRAMDATA": str(self.server.parent)})
        env.start()
        self.addCleanup(env.stop)

    def groups(self, *sids):
        self.patch(connect, "ask", return_value="".join(f"SOME NAME  Well-known group {sid}  Enabled group\r\n" for sid in sids))

    def test_an_administrator_has_another_list_of_keys_as_long_as_the_server_s_settings_say_so(self):
        block = "Match Group administrators\n       AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys\n"
        own, shared = (self.home / ".ssh" / "authorized_keys", False), (self.server / "administrators_authorized_keys", True)
        self.groups("S-1-1-0", connect.ADMINISTRATORS)
        with mock.patch.object(connect.Path, "read_text", side_effect=PermissionError):
            self.assertEqual(connect.keys_file(), shared, "somebody closed them to all but administrators at work, and this one is not at work")
        for text, file in ((block, shared), (block.lower(), shared), (block.replace("Match", "#Match").replace("  Auth", "# Auth"), own), ("", own)):
            with self.subTest(text):
                (self.server / "sshd_config").write_text(text)
                self.assertEqual(connect.keys_file(), file)
        self.groups("S-1-1-0", "S-1-5-32-545")
        (self.server / "sshd_config").write_text(block)
        self.assertEqual(connect.keys_file(), own)

    def test_before_the_server_s_first_start_nothing_is_made_in_its_folder(self):
        """The server makes the folder so that no other user can write into it. One that is there already, it leaves as it is."""
        self.server.rmdir()
        self.groups("S-1-1-0", connect.ADMINISTRATORS)
        self.patch(system, "is_terminal", return_value=True)
        self.patch(connect, "server_shell", return_value="cmd")
        self.patch(config, "program", lambda name: [r"C:\Python\python.exe", rf"C:\muse\bin\{name}"])
        self.assertRefused("the SSH server was never started on this computer", connect.allow, self.muse)
        self.assertFalse(self.server.exists())

    def test_an_administrator_needs_a_terminal_with_their_rights(self):
        self.patch(system, "is_terminal", return_value=True)
        self.patch(connect, "server_shell", return_value="cmd")
        self.patch(connect, "keys_file", return_value=(self.server / "administrators_authorized_keys", True))
        self.patch(connect, "is_elevated", return_value=False)
        self.patch(config.Account, "is_set_up", return_value=True)
        self.patch(config, "program", lambda name: [r"C:\Python\python.exe", rf"C:\muse\bin\{name}"])
        self.assertRefused(r"choose Terminal \(Admin\), and run: C:/Python/python.exe C:/muse/bin/muse-subagent allow muse-2$", connect.allow, self.muse)

    def test_the_list_of_the_administrators_is_closed_to_all_others(self):
        """The file is closed before it takes the place of the old one: the server takes no key from an open one."""
        path, calls, line = self.server / "administrators_authorized_keys", [], 'command="muse-gate muse-2" ssh-ed25519 AAAA c'
        for name in ("O_BINARY", "O_NOINHERIT"):
            self.patch(os, name, getattr(os, name, 0), create=True)

        def icacls(program, temp, *words):
            calls.append((os.path.dirname(temp), path.exists(), *words))
            return ""

        self.patch(connect, "ask", icacls)
        connect.write_line(path, line, self.muse, of_administrators=True)
        self.assertEqual(path.read_bytes(), line.encode() + b"\n")
        self.assertEqual(calls, [(os.path.realpath(self.server), False, "/inheritance:r", "/grant", "*S-1-5-32-544:F", "/grant", "*S-1-5-18:F")])
        self.patch(connect, "ask", return_value=None)
        self.assertRefused("nothing was changed", connect.write_line, path, line + "2", self.muse, True)
        self.assertEqual((path.read_bytes(), os.listdir(self.server)), (line.encode() + b"\n", [path.name]))

    def test_the_shell_that_the_server_starts(self):
        settings = types.SimpleNamespace(HKEY_LOCAL_MACHINE=0, KEY_READ=1, KEY_WOW64_64KEY=2, OpenKey=mock.MagicMock(), QueryValueEx=mock.Mock())
        cases = {r"C:\Windows\System32\cmd.exe": "cmd", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe": "powershell",
                 r"C:\Program Files\PowerShell\7\pwsh.exe": "powershell", r"C:\Program Files\Git\bin\bash.exe": "cmd",
                 r"C:\Windows\System32\bash.exe": None, r"C:\nu\nu.exe": None}
        with mock.patch.dict(sys.modules, {"winreg": settings}), mock.patch.object(connect, "os", types.SimpleNamespace(path=ntpath, environ={})):
            for shell, form in cases.items():
                with self.subTest(shell):
                    settings.QueryValueEx.return_value = (shell, 1)
                    if form:
                        self.assertEqual(connect.server_shell(), form)
                    else:
                        self.assertRefused("can't write a line for that one", connect.server_shell)
            settings.QueryValueEx.side_effect = FileNotFoundError
            self.assertEqual((connect.server_shell(), connect.shell_of_windows()), ("cmd", r"C:\Windows\System32\cmd.exe"), "none is set")

    def test_the_name_to_sign_in_with(self):
        cases = {("Kim", "LAPTOP-1", "LAPTOP-1"): "Kim", ("Kim", "laptop-1", "LAPTOP-1"): "Kim", ("Kim", "", "LAPTOP-1"): "Kim",
                 ("kim", "CORP", "LAPTOP-1"): r"CORP\kim"}
        for (name, domain, computer), expected in cases.items():
            with self.subTest(expected), mock.patch.dict(os.environ, {"USERNAME": name, "USERDOMAIN": domain, "COMPUTERNAME": computer}):
                self.assertEqual(connect.user_name(), expected)
        with mock.patch.dict(os.environ, {"USERNAME": "Kim", "USERDOMAIN": "AzureAD", "COMPUTERNAME": "LAPTOP-1"}):
            self.assertRefused("Microsoft Entra ID", connect.user_name)


class AddressTests(ConnectCase):
    """The message with this computer's address, and why there may be none."""

    def setUp(self):
        super().setUp()
        self.status = {"BackendState": "Running", "Self": {"TailscaleIPs": ["fd7a:115c:a1e0::1", "192.0.2.1"]}, "AuthURL": "https://example.com/secret"}
        self.settings, self.key, self.asked = {"ShieldsUp": False, "RunSSH": False}, fake_key().split()[1], []
        self.scanned = {"127.0.0.1"}
        self.patch(connect.shutil, "which", return_value="/somewhere/tailscale")
        self.patch(connect, "ask", self.answer)
        self.patch(connect, "user_name", return_value="me")
        self.patch(connect, "shell_noise", return_value="")

    def answer(self, program, *words, **more):
        self.asked.append((program, *words))
        if program == "/somewhere/tailscale":
            self.assertEqual(more["env"]["TAILSCALE_BE_CLI"], "1", "else the Mac's app opens its window")
            found = {("status", "--json"): self.status, ("debug", "prefs"): self.settings}[words]
            return found if found is None or isinstance(found, str) else json.dumps(found)
        self.assertEqual(program, "ssh-keyscan")
        return f"# a comment\n{words[-1]} ssh-ed25519 {self.key}\n" if words[-1] in self.scanned else ""

    def test_what_muse_needs(self):
        self.assertEqual(connect.message(self.muse, "address"), "Here is what you need to connect to my computer:\n- user name: me\n"
                         f"- tailnet address: 192.0.2.1\n- fingerprint of its host key: {keys.fingerprint(base64.b64decode(self.key))}\n")

    def test_a_server_that_answers_on_the_tailnet_only(self):
        self.scanned = {"192.0.2.1"}
        self.assertIn("SHA256:", connect.address())

    def test_a_tailscale_that_does_not_tell_its_settings(self):
        """Its own SSH server could be on, and that one knows nothing of the line that keeps Muse to one program."""
        for answer in (None, "unknown command: prefs\n", "", "[]"):
            self.settings = answer
            self.assertRefused("Tailscale does not tell its settings", connect.address)

    def test_a_shell_that_says_something_at_each_start(self):
        """Muse would get that in front of `wake: ...`, and its hook would not know the answer."""
        for noise, shown in (("Welcome back, me!\n\x1b]0;me\x07", "'Welcome back, me!"), ("\n", repr("?"))):
            with mock.patch.object(connect, "shell_noise", return_value=noise):
                self.assertRefused(f"your shell prints something whenever a program starts in it: {re.escape(shown)}", connect.address)
        with mock.patch.object(connect, "shell_noise", return_value=None):
            self.assertIn("SHA256:", connect.address(), "a shell that can't be asked is no reason")

    def test_why_muse_could_not_connect(self):
        self.scanned = set()
        self.assertRefused("no SSH server answers on this computer", connect.address)
        self.settings = {"RunSSH": True}
        self.assertRefused("Tailscale SSH is on, .*`tailscale set --ssh=false`", connect.address)
        self.settings = {"ShieldsUp": True, "RunSSH": True}
        self.assertRefused("Tailscale blocks incoming connections", connect.address)
        for here in ({"TailscaleIPs": ["fd7a:115c:a1e0::1"]}, {"TailscaleIPs": None}, None):
            self.status["Self"] = here
            self.assertRefused("no IPv4 address", connect.address)
        for status in ({**self.status, "BackendState": "NeedsLogin"}, {}, None, "nonsense"):
            self.status = status
            with self.assertRaisesRegex(paths.Refused, "Tailscale is not connected") as caught:
                connect.address()
            self.assertNotIn("example.com", str(caught.exception), "the link to sign in is a secret")
        with mock.patch.object(connect.shutil, "which", return_value=None), mock.patch.object(connect, "TAILSCALE_AT", (str(self.home / "none"),)):
            self.assertRefused("Tailscale is not on this computer", connect.address)

    def test_the_program_of_the_app(self):
        app = self.file("Tailscale.app/Tailscale")
        with mock.patch.object(connect.shutil, "which", return_value=None), mock.patch.object(connect, "TAILSCALE_AT", ("/none", str(app))), \
                mock.patch.object(connect, "ask", return_value=None) as ask:
            self.assertIsNone(connect.tailscale("debug", "prefs"))
        self.assertEqual(ask.call_args.args, (str(app), "debug", "prefs"))

    def test_the_two_messages_that_are_the_same_for_everybody(self):
        for which in ("setup", "hook"):
            text = connect.message(config.Account("muse-7"), which)
            self.assertNotIn("<account>", text)
            self.assertIn("This message is from your owner", text)
        self.assertIn("as `muse-7`", connect.message(config.Account("muse-7"), "setup"))
        self.assertEqual(self.asked, [])


class ProgramsTests(ConnectCase):
    """How other programs are asked, and the clipboard."""

    def test_what_a_program_says(self):
        self.assertEqual(connect.ask(sys.executable, "-c", "import sys; sys.stdout.buffer.write('é'.encode()); sys.stderr.write('x')"), "é")
        self.assertIsNone(connect.ask(sys.executable, "-c", "print(1); raise SystemExit(3)"))
        self.assertIsNone(connect.ask(str(self.home / "none")))
        with mock.patch.object(connect.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 30)):
            self.assertIsNone(connect.ask("x"))

    @unittest.skipIf(WINDOWS, "tests/over_ssh.py asks the shells of Windows")
    def test_what_the_user_s_shell_prints_by_itself(self):
        """The SSH server starts the gate with this shell, and each one has a file that it reads then too."""
        import pwd
        for shell, start_up in (("/bin/bash", ".bashrc"), ("/bin/zsh", ".zshenv"), ("/bin/sh", ".none")):
            if not os.path.exists(shell):
                continue
            with self.subTest(shell), mock.patch.object(pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_shell=shell)):
                self.assertEqual(connect.shell_noise(), "")
                self.file(start_up, 'case $- in *i*) ;; *) echo "Welcome back";; esac\ncat\n')
                self.assertEqual(connect.shell_noise(), "" if start_up == ".none" else "Welcome back\n")

    @contextlib.contextmanager
    def on(self, platform, works=("pbcopy", "clip.exe", "wl-copy", "xclip", "xsel"), **env):
        """A computer of this kind, with these programs for the clipboard. Gives the calls: (the program's name, the text, its bytes)."""
        calls = []

        def run(words, **more):
            name = words[0].replace("\\", "/").rsplit("/", 1)[-1]
            calls.append((name, more["input"]))
            if name not in works:
                raise FileNotFoundError
            return subprocess.CompletedProcess(words, 1 if works == ("xclip", "fails") else 0)

        with mock.patch.object(system, "WINDOWS", platform == "win32"), mock.patch.object(connect.sys, "platform", platform), \
                mock.patch.object(connect.subprocess, "run", run), mock.patch.dict(os.environ, env):
            for name in {"WAYLAND_DISPLAY", "DISPLAY"} - set(env):
                os.environ.pop(name, None)
            yield calls

    def test_the_clipboard_of_each_system(self):
        for platform, env, called in (("darwin", {}, [("pbcopy", "好\n".encode())]), ("win32", {}, [("clip.exe", "好\n".encode("utf-16-le"))]),
                                      ("linux", {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, [("wl-copy", "好\n".encode())]),
                                      ("linux", {"DISPLAY": ":0"}, [("xclip", "好\n".encode())])):
            with self.subTest(platform, env=env), self.on(platform, **env) as calls:
                self.assertTrue(connect.copy("好\n"))
                self.assertEqual(calls, called)

    def test_a_computer_without_a_clipboard(self):
        with self.on("linux") as calls:
            self.assertFalse(connect.copy("x"))
            self.assertEqual(calls, [], "no screen, no clipboard")
        with self.on("linux", works=("xsel",), DISPLAY=":0") as calls:
            self.assertTrue(connect.copy("x"))
            self.assertEqual([name for name, _ in calls], ["xclip", "xsel"], "the next one, when one is not installed")
        with self.on("linux", works=("xclip", "fails"), DISPLAY=":0"):
            self.assertFalse(connect.copy("x"))


if __name__ == "__main__":
    unittest.main()
