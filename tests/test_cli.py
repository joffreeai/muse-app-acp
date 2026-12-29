"""The command's tests: what `setup` and `status` print, the exit codes, and both programs run as T3 Code and sshd run them.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import unittest

from support import SKILL, AccountTestCase, FakeStdin, cli, config, fake_key
from muse_subagent import keys


class SetupTests(AccountTestCase):
    def test_no_key_makes_the_folder_and_says_what_comes_next(self):
        run = self.cli("setup", "muse-2")
        self.assertEqual((run.code, run.out), (0, b""))
        self.assertTrue(self.account().is_set_up())
        self.assertIn(f"the account's folder is ready: {self.home}/muse-tasks/muse-2\n", run.err)
        self.assertIn(f"{SKILL}/bin/muse-subagent setup muse-2 < {self.home}/muse-tasks/muse-2/key.pub\n", run.err)
        program = f"{SKILL}/bin/muse-subagent"
        self.assertIn(f"    claude mcp add --scope user muse-2 -- {program} mcp muse-2 --wait 3600\n", run.err)
        self.assertIn(f'    [mcp_servers.muse-2]\n    command = "{program}"\n    args = ["mcp", "muse-2", "--wait", "3600"]\n'
                      f'    tool_timeout_sec = 3900\n', run.err)
        self.assertIn(f"    command: {program}\n    arguments: acp, and muse-2\n", run.err)

    def test_a_key_on_stdin_prints_exactly_the_line_on_stdout(self):
        key = fake_key(comment="muse-2")
        run = self.cli("setup", "muse-2", stdin=key)
        self.assertEqual(run.code, 0, run.err)
        self.assertEqual(run.lines, [f'from="{keys.TAILSCALE}",restrict,command="{SKILL}/bin/muse-gate muse-2" ssh-ed25519 {key.split()[1]} muse-2'])
        self.assertIn("SHA256:", run.err)
        self.assertIn("never changes that file", run.err)
        self.assertNotIn(key.split()[1], run.err, "the key itself is not echoed to stderr")
        self.assertFalse((self.home / ".ssh").exists())

    def test_what_is_wrong_is_exit_1_and_changes_nothing(self):
        cases = {"another kind of key": ("muse-2", "ssh-rsa AAAA x\n", "ssh-ed25519"), "too much": ("muse-2", "x" * 9000, "too much text"),
                 "a name that is a path": ("../muse-2", "", "not an account's name"), "a name with a capital": ("Muse-2", "", "not an account's name")}
        for label, (name, stdin, reason) in cases.items():
            with self.subTest(label):
                run = self.cli("setup", name, stdin=stdin)
                self.assertEqual((run.code, run.out), (1, b""))
                self.assertIn(reason, run.err)
        self.assertFalse((self.home / "muse-tasks").exists())

    def test_a_second_time_changes_nothing(self):
        self.cli("setup", "muse-2")
        self.put_task("muse-2", "task-one")
        before = self.tree(self.home)
        self.assertEqual(self.cli("setup", "muse-2").code, 0)
        self.assertEqual(self.tree(self.home), before)


class StatusTests(AccountTestCase):
    def test_no_account(self):
        run = self.cli("status")
        self.assertEqual((run.code, run.out), (0, b""))
        self.assertIn("no account is set up here", run.err)
        self.assertEqual(self.cli("status", "--json").text, "[]\n")

    def test_the_table_says_who_can_take_a_task_and_why_not(self):
        self.set_up("muse-1", "muse-2", "muse-3")
        self.ready("muse-1", weekly_resets_at="2099-01-18T00:00:00Z")
        self.put_task("muse-1", "task-one")
        self.ready("muse-2", weekly_used_percent=97.5, weekly_resets_at="2099-01-18T00:00:00Z")
        run = self.cli("status")
        self.assertEqual(run.code, 0, run.err)
        rows = [line.split("  ") for line in run.lines]
        rows = [[cell.strip() for cell in row if cell.strip()] for row in rows]
        self.assertEqual(rows[0], ["ACCOUNT", "CAN TAKE A TASK", "MUSE ASKED FOR WORK", "ALLOWANCE USED", "WAITING", "AT WORK"])
        self.assertRegex(rows[1][2], r"^\d seconds ago$")
        self.assertEqual(rows[1][:2] + rows[1][3:], ["muse-1", "yes", "30%, resets 2099-01-18T00:00:00Z", "1", "0"])
        self.assertEqual(rows[2][:2] + rows[2][3:], ["muse-2", "no", "97.5%, resets 2099-01-18T00:00:00Z", "0", "0"])
        self.assertEqual(rows[3], ["muse-3", "no", "never", "not known", "0", "0"])
        self.assertEqual(run.lines[4:], ["muse-2: 97.5% of its weekly allowance is used. It resets at 2099-01-18T00:00:00Z",
                                         "muse-3: Muse has not asked for work yet, so its hook may not be installed"])

    def test_json_has_the_same_facts(self):
        self.set_up("muse-1")
        self.ready("muse-1")
        view, = json.loads(self.cli("status", "--json").text)
        self.assertEqual(sorted(view), ["account", "claimed", "heartbeat_age", "problem", "resets_at", "used_percent", "waiting", "why"])
        self.assertEqual((view["account"], view["problem"], view["used_percent"]), ("muse-1", None, 30))

    def test_other_folders_are_no_accounts(self):
        self.set_up("muse-1")
        for name in ("notes", "Not_One", ".hidden"):
            (self.home / "muse-tasks" / name).mkdir()
        os.symlink(self.home / "muse-tasks" / "muse-1", self.home / "muse-tasks" / "muse-9")
        self.assertEqual([view["account"] for view in json.loads(self.cli("status", "--json").text)], ["muse-1"])


class UsageTests(AccountTestCase):
    def test_usage_mistakes_are_exit_2(self):
        for argv in ([], ["submit"], ["acp"], ["mcp"], ["setup"], ["status", "muse-1"], ["setup", "muse-1", "--json"], ["mcp", "muse-1", "--wait", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli(*argv).code, 2)

    def test_a_name_that_is_none_is_refused(self):
        for command in ("acp", "mcp"):
            with self.subTest(command):
                run = self.cli(command, "../muse-1")
                self.assertEqual((run.code, run.out), (1, b""))


class ReadPipedTests(AccountTestCase):
    def test_a_stand_in_is_read(self):
        self.assertEqual(cli.read_piped(FakeStdin("key\n")), "key\n")
        self.assertIsNone(cli.read_piped(FakeStdin("")))
        self.assertIsNone(cli.read_piped(FakeStdin("  \n")))

    def test_a_file_is_read(self):
        path = self.file("key.pub", fake_key())
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(cli.read_piped(handle), fake_key())

    def test_a_terminal_or_dev_null_gives_nothing_and_does_not_wait(self):
        with open(os.devnull, encoding="utf-8") as handle:
            self.assertIsNone(cli.read_piped(handle))

    def test_a_pipe_with_data_is_read_and_an_idle_pipe_is_not_waited_for(self):
        read_end, write_end = os.pipe()
        os.write(write_end, fake_key().encode())
        os.close(write_end)
        with os.fdopen(read_end, encoding="utf-8") as handle:
            self.assertEqual(cli.read_piped(handle), fake_key())
        read_end, write_end = os.pipe()
        try:
            with os.fdopen(read_end, encoding="utf-8") as handle:
                self.assertIsNone(cli.read_piped(handle))
        finally:
            os.close(write_end)


class ProgramTests(AccountTestCase):
    """The two programs, started the way T3 Code and sshd start them, with only a HOME and a PATH."""

    def setUp(self):
        super().setUp()
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}

    def muse_subagent(self, *argv, stdin=""):
        return subprocess.run([str(SKILL / "bin" / "muse-subagent"), *argv], input=stdin, capture_output=True, text=True, env=self.env, timeout=60)

    def muse_gate(self, command, stdin=b""):
        return subprocess.run([str(SKILL / "bin" / "muse-gate"), "muse-2"], input=stdin, capture_output=True,
                              env={**self.env, "SSH_ORIGINAL_COMMAND": command}, timeout=60)

    def test_help_for_every_command(self):
        for command in (None, "acp", "mcp", "setup", "status"):
            with self.subTest(command=command):
                done = self.muse_subagent(*([command] if command else []), "--help")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("usage: muse-subagent", done.stdout)

    def test_setting_an_account_up_and_a_message_all_the_way_through(self):
        done = self.muse_subagent("setup", "muse-2", stdin=fake_key())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith(f'from="{keys.TAILSCALE}",restrict,command="{SKILL}/bin/muse-gate muse-2" ssh-ed25519 '), done.stdout)
        self.alive()
        script = self.file("site/script.txt", b"hello")
        client = subprocess.Popen([str(SKILL / "bin" / "muse-subagent"), "acp", "muse-2"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  env=self.env, cwd=script.parent)

        def ask(number, method, **params):
            client.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}).encode() + b"\n")
            client.stdin.flush()

        def hear(number):
            """What the agent said until its answer to this request, and the answer."""
            said = []
            while True:
                message = json.loads(client.stdout.readline())
                if message.get("id") == number:
                    return said, message["result"]
                said.append(message["params"]["update"])

        ask(1, "initialize", protocolVersion=1)
        self.assertEqual(hear(1)[1]["agentInfo"]["title"], "Muse")
        ask(2, "session/new", cwd=str(script.parent), mcpServers=[])
        session = hear(2)[1]["sessionId"]
        ask(3, "session/prompt", sessionId=session, prompt=[{"type": "text", "text": "Shout [this](script.txt)."}])
        wake = self.muse_gate("watch").stdout.decode()
        self.assertTrue(wake.startswith("wake: "), wake)
        task_id = wake.split()[-2]
        self.assertEqual(self.muse_gate(f"claim {task_id} 1").returncode, 0)
        self.assertEqual(self.muse_gate(f"get {task_id} in/script.txt").stdout, b"hello")
        self.assertEqual(self.muse_gate(f"put {task_id} out/shout.txt 5", b"HELLO").returncode, 0)
        self.assertEqual(self.muse_gate(f"finish {task_id} done 5", b"Done.").returncode, 0)
        said, result = hear(3)
        self.assertEqual(result, {"stopReason": "end_turn"})
        path = self.account().root / "done" / task_id / "out" / "shout.txt"
        self.assertEqual(said[-1]["content"]["text"], f"Done.\n\n- [shout.txt]({path}) (5 bytes)")
        self.assertEqual(path.read_bytes(), b"HELLO")
        client.stdin.close()
        self.assertEqual(client.wait(20), 0)
        client.stdout.close()
        self.assertIn("muse-2", self.muse_subagent("status").stdout)

    def test_it_also_runs_on_the_python_that_runs_the_tests(self):
        done = subprocess.run([sys.executable, str(SKILL / "bin" / "muse-subagent"), "setup", "muse-2"], capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(config.Account("muse-2").is_set_up())


if __name__ == "__main__":
    unittest.main()
