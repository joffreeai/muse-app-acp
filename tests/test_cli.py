"""The command's tests: what `setup`, `message` and `status` print, the exit codes, and both programs run as clients and sshd run
them. tests/test_connect.py has more on `message`, and `allow`.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from support import SKILL, WINDOWS, AccountTestCase, config, connect


class SetupTests(AccountTestCase):
    def test_it_makes_the_folder_and_says_how_to_add_muse_to_each_client(self):
        with mock.patch.object(config, "is_new_enough", return_value=True):
            run = self.cli("setup", "muse-2")
        self.assertEqual((run.code, run.err), (0, ""))
        self.assertTrue(self.account().is_set_up())
        self.assertIn(f"The account's folder is ready: {self.home / 'muse-tasks' / 'muse-2'}\n", run.text)
        *python, script = config.program("muse-subagent")
        if not WINDOWS:
            self.assertIn(f"    claude mcp add --scope user muse-2 -- {script} mcp muse-2 --wait 3600\n", run.text)
            self.assertIn(f'    [mcp_servers.muse-2]\n    command = "{script}"\n    args = ["mcp", "muse-2", "--wait", "3600"]\n'
                          f'    tool_timeout_sec = 3900\n', run.text)
            self.assertIn(f"    command: {script}\n    arguments, each in a row of its own: acp and muse-2\n", run.text)
            return
        python, script = (word.replace("\\", "/") for word in (*python, script))
        self.assertRegex(run.text, r"    claude mcp add --scope user muse-2 '--' '?[A-Z]:/\S.*/python\S*?'? '?[A-Z]:/\S.*/bin/muse-subagent'? mcp ")
        self.assertIn(f'    [mcp_servers.muse-2]\n    command = "{python}"\n    args = ["{script}", "mcp", "muse-2", "--wait", "3600"]\n', run.text)
        self.assertRegex(run.text, r"    command: [A-Z]:\\.*\n    arguments, each in a row of its own: [A-Z]:\\.*\\bin\\muse-subagent and acp and muse-2\n")

    def test_a_python_that_is_not_the_system_s_comes_before_the_program(self):
        with mock.patch.object(config, "program", return_value=["/opt/my python/python3", "/opt/muse/bin/muse-subagent"]):
            run = self.cli("setup", "muse-2")
        self.assertIn("muse-2 -- '/opt/my python/python3' /opt/muse/bin/muse-subagent mcp muse-2 --wait 3600\n" if not WINDOWS else
                      "muse-2 '--' '/opt/my python/python3' /opt/muse/bin/muse-subagent mcp muse-2 --wait 3600\n", run.text)
        self.assertIn('    command = "/opt/my python/python3"\n    args = ["/opt/muse/bin/muse-subagent", "mcp", ', run.text)
        self.assertIn("    command: /opt/my python/python3\n    arguments, each in a row of its own: /opt/muse/bin/muse-subagent and acp and muse-2\n",
                      run.text)

    def test_a_name_that_is_wrong_is_exit_1_and_changes_nothing(self):
        for name in ("../muse-2", "Muse-2"):
            with self.subTest(name):
                run = self.cli("setup", name)
                self.assertEqual((run.code, run.out), (1, b""))
                self.assertIn("not an account's name", run.err)
        self.assertFalse((self.home / "muse-tasks").exists())

    def test_a_second_time_changes_nothing(self):
        self.cli("setup", "muse-2")
        self.put_task("muse-2", "task-one")
        before = self.tree(self.home)
        self.assertEqual(self.cli("setup", "muse-2").code, 0)
        self.assertEqual(self.tree(self.home), before)


class MessageTests(AccountTestCase):
    def message(self, *words, copied=True):
        """`message`, with a stand-in for the clipboard. Returns the run, and what is on the clipboard."""
        clipboard = []
        with mock.patch.object(connect, "copy", side_effect=lambda text: copied and clipboard.append(text) is None):
            return self.cli("message", "muse-2", *words), clipboard

    def test_it_goes_on_the_clipboard(self):
        run, clipboard = self.message("setup")
        self.assertEqual((run.code, run.out), (0, b""))
        self.assertIn("the message is on the clipboard", run.err)
        self.assertIn("as `muse-2`", clipboard[0])

    def test_it_is_printed_on_request_and_when_there_is_no_clipboard(self):
        run, clipboard = self.message("hook", "--print")
        self.assertEqual((clipboard, run.err, run.text), ([], "", (SKILL / "muse-side" / "hook-message.md").read_text(encoding="utf-8")))
        run, _ = self.message("hook", copied=False)
        self.assertIn("there is no clipboard here", run.err)
        self.assertTrue(run.text.startswith("# Your hook\n"))

    def test_the_address_is_shown_too_so_that_the_agent_can_check_it(self):
        with mock.patch.object(connect, "address", return_value="- user name: me\n"):
            run, clipboard = self.message("address")
        self.assertEqual((clipboard, run.lines), (["- user name: me\n"], ["- user name: me"]))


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
        for argv in ([], ["submit"], ["acp"], ["mcp"], ["setup"], ["allow"], ["status", "muse-1"], ["setup", "muse-1", "--json"],
                     ["mcp", "muse-1", "--wait", "x"], ["message", "muse-1"], ["message", "muse-1", "other"], ["allow", "muse-1", "--yes"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli(*argv).code, 2)

    def test_a_name_that_is_none_is_refused(self):
        for command, *more in (["acp"], ["mcp"], ["allow"], ["message", "setup"]):
            with self.subTest(command):
                run = self.cli(command, "../muse-1", *more, terminal=True)
                self.assertEqual((run.code, run.out), (1, b""))


class ProgramTests(AccountTestCase):
    """The two programs, started the way T3 Code and sshd start them, with next to nothing in the environment."""

    def muse_subagent(self, *argv):
        return subprocess.run([*config.program("muse-subagent"), *argv], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                              env=self.bare_environment(), timeout=60)

    def muse_gate(self, command, stdin=b""):
        return subprocess.run([*config.program("muse-gate"), "muse-2"], input=stdin, capture_output=True,
                              env=self.bare_environment(SSH_ORIGINAL_COMMAND=command), timeout=60)

    def test_help_for_every_command(self):
        for command in (None, "acp", "mcp", "setup", "message", "allow", "status"):
            with self.subTest(command=command):
                done = self.muse_subagent(*([command] if command else []), "--help")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("usage: muse-subagent", done.stdout)

    def test_setting_an_account_up_and_a_message_all_the_way_through(self):
        done = self.muse_subagent("setup", "muse-2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.alive()
        script = self.file("site/script.txt", b"hello")
        client = subprocess.Popen([*config.program("muse-subagent"), "acp", "muse-2"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  env=self.bare_environment(), cwd=script.parent)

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
        self.assertEqual(said[-1]["content"]["text"], f"Done.\n\n- [shout.txt]({path.as_posix()}) (5 bytes)")
        self.assertEqual(path.read_bytes(), b"HELLO")
        client.stdin.close()
        self.assertEqual(client.wait(20), 0)
        client.stdout.close()
        self.assertIn("muse-2", self.muse_subagent("status").stdout)

    def test_it_also_runs_on_the_python_that_runs_the_tests(self):
        done = subprocess.run([sys.executable, str(SKILL / "bin" / "muse-subagent"), "setup", "muse-2"], stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", env=self.bare_environment(), timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(config.Account("muse-2").is_set_up())


if __name__ == "__main__":
    unittest.main()
