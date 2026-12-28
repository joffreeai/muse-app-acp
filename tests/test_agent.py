"""The agent's tests: an ACP client on one side, Muse on the other, and what each of them sees.

    python3 -m unittest discover -s tests -v

The client starts `muse-acp serve` as a program of its own, as T3 Code does. Muse's part is done with the gate (`self.gate`).
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from support import SKILL, AccountTestCase, agent, config, gate, runs, tasks

CONTINUE = "Continue where you left off. Your last turn was cut short, so a command may still be running."


class Client:
    """An ACP client, and the agent that it started. `limits` are other values for the agent's own, and `more` is code that
    the agent's program runs first."""

    def __init__(self, account="muse-2", more="", **limits):
        code = ["import sys", f"sys.path.insert(0, {str(SKILL)!r})", "from muse_acp import agent, cli, conversation",
                *(f"agent.{name} = {value}" for name, value in {"LOOK_EVERY": 0.01, **limits}.items()), more,
                f"sys.exit(cli.main(['serve', {account!r}]))"]
        self.program = subprocess.Popen([sys.executable, "-c", "\n".join(code)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.number, self.updates, self.answers, self.errors = 0, [], {}, b""
        self.guard = threading.Timer(60, self.program.kill)        # so that a test never waits for ever
        self.guard.start()

    def leave(self, kill=False):
        """Go away: close the agent's stdin, or kill the program. Returns its exit code."""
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
        """The next message of the agent."""
        line = self.program.stdout.readline()
        assert line, "the agent ended, or said nothing for a minute"
        message = json.loads(line)
        assert message["jsonrpc"] == "2.0", message
        if message.get("method") == "session/update":
            self.updates.append(message["params"]["update"])
        else:
            self.answers[message["id"]] = message
        return message

    def answer(self, number):
        while number not in self.answers:
            self.hear()
        return self.answers.pop(number)

    def call(self, method, params=None):
        return self.answer(self.send(method, params))

    def prompt(self, session, *texts):
        self.updates.clear()
        return self.send("session/prompt", {"sessionId": session, "prompt": [{"type": "text", "text": text} for text in texts]})

    def cancel(self, session):
        self.send("session/cancel", {"sessionId": session}, notification=True)

    def until(self, title):
        """Hear until the tool call of this message has a title that starts so."""
        while not any(one.startswith(title) for one in self.titles()):
            self.hear()

    def titles(self):
        return [update["title"] for update in self.updates if "title" in update]

    def said(self):
        """What the agent said to this message."""
        return [update["content"]["text"] for update in self.updates if update["sessionUpdate"] == "agent_message_chunk"]


class AgentCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.root = self.muse.root
        self.project = self.home / "site"
        self.project.mkdir()
        self.ready()
        patcher = mock.patch.object(gate, "WATCH_SECONDS", 20)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.start()

    def start(self, **settings):
        """A client with a new conversation."""
        self.client = self.connect(**settings)
        self.session = self.open()

    def connect(self, **settings):
        client = Client(**settings)
        self.addCleanup(client.leave, kill=True)
        return client

    def open(self):
        return self.client.call("session/new", {"cwd": str(self.project), "mcpServers": []})["result"]["sessionId"]

    def come_back(self, kill=False):
        """The client was closed, or its computer lost power. It is started again, and resumes the conversation."""
        self.client.leave(kill)
        self.client = self.connect()
        self.assertEqual(self.client.call("session/resume", {"sessionId": self.session, "cwd": str(self.project)})["result"], {})

    def ask(self, *texts):
        return self.client.prompt(self.session, *texts)

    def ended(self, number, reason="end_turn"):
        self.assertEqual(self.client.answer(number).get("result"), {"stopReason": reason})

    def wake(self):
        """Muse's hook asks for work, and Muse claims the task that waits. Returns its id, and the task's text."""
        ends = time.monotonic() + 20
        while not self.tasks_in("inbox") and time.monotonic() < ends:
            time.sleep(0.01)
        said = self.gate("watch").text
        self.assertTrue(said.startswith("wake: "), said)
        task_id, number = said.split()[-2:]
        run = self.gate(f"claim {task_id} {number}")
        self.assertEqual(run.code, 0, run.err)
        return task_id, run.text.split("# The task: everything below this line\n\n", 1)[1].split("---\n\n", 1)[1]

    def do(self, status="done", result="Here it is.", **outputs):
        """Muse does the task that waits."""
        task_id, text = self.wake()
        for name, data in outputs.items():
            self.assertEqual(self.gate_put(f"{task_id} out/{name.replace('__', '.')}", data).code, 0)
        self.assertEqual(self.gate_finish(f"{task_id} {status}", result.encode()).code, 0)
        return task_id, text

    def tasks_in(self, *places):
        return sorted(name for place in places for name in os.listdir(self.root / place))


class ProtocolTests(AgentCase):
    def test_who_this_is(self):
        result = self.client.call("initialize", {"protocolVersion": 1, "clientCapabilities": {}})["result"]
        self.assertEqual((result["protocolVersion"], result["authMethods"], result["agentInfo"]["title"]), (1, [], "Muse"))
        self.assertEqual(result["agentCapabilities"], {"loadSession": False, "sessionCapabilities": {"resume": {}}, "promptCapabilities": {
            "image": False, "audio": False, "embeddedContext": False}})

    def test_a_new_conversation_writes_nothing(self):
        """A client tries an agent out with one when the owner adds it."""
        before = self.tree(self.root)
        self.assertNotEqual(self.open(), self.session)
        self.assertEqual(self.client.leave(), 0)
        self.assertEqual(self.tree(self.root), before)
        self.assertEqual(self.client.errors, b"")

    def test_an_account_that_is_not_set_up(self):
        client = self.connect(account="muse-9")
        self.assertEqual(client.call("initialize")["result"]["protocolVersion"], 1)
        error = client.call("session/new", {"cwd": "/", "mcpServers": []})["error"]
        self.assertEqual(error["code"], agent.FAILED)
        self.assertIn("Muse account muse-9 can't be used: it is not set up", error["message"])
        self.assertIn("muse-acp setup muse-9", error["message"])

    def test_what_is_wrong_gets_an_error(self):
        cases = {
            "an unknown method": ("session/load", {"sessionId": self.session}, agent.NO_METHOD),
            "an unknown conversation": ("session/prompt", {"sessionId": "session-none", "prompt": []}, agent.NO_SESSION),
            "one that was never there": ("session/resume", {"sessionId": "session-none", "cwd": "/"}, agent.NO_SESSION),
            "a name that is a path": ("session/resume", {"sessionId": "../../x", "cwd": "/"}, agent.NO_SESSION),
            "a relative folder": ("session/new", {"cwd": "site"}, agent.WRONG_PARAMS),
            "no folder": ("session/new", {}, agent.WRONG_PARAMS),
        }
        for label, (method, params, code) in cases.items():
            with self.subTest(label):
                self.assertEqual(self.client.call(method, params)["error"]["code"], code)

    def test_lines_that_are_no_requests(self):
        self.client.write(b"nonsense\n")
        self.assertEqual(self.client.answer(None)["error"]["code"], agent.UNREADABLE)
        for line in (b"\n", b'{"jsonrpc":"2.0","id":7,"result":{}}\n', b'{"jsonrpc":"2.0","method":"session/other"}\n', b"{}\n",
                     b'{"jsonrpc":"2.0","method":"session/cancel","params":{"sessionId":"session-none"}}\n',
                     b'{"jsonrpc":"2.0","method":"session/cancel","params":[]}\n'):
            self.client.write(line)
        self.client.cancel(self.session)                 # nothing is being worked on
        self.assertIn("result", self.client.call("initialize"))
        self.assertEqual(self.client.answers, {}, "none of them gets an answer")

    def test_a_request_in_a_wrong_form_gets_an_error_so_that_nobody_waits(self):
        for line, number, code in ((b"5", None, agent.WRONG_REQUEST), (b"[]", None, agent.WRONG_REQUEST),
                                   (b'{"jsonrpc":"2.0","id":70}', 70, agent.WRONG_REQUEST),
                                   (b'{"jsonrpc":"2.0","id":"a","method":5}', "a", agent.WRONG_REQUEST),
                                   (b'{"jsonrpc":"2.0","id":71,"method":"session/new","params":["x"]}', 71, agent.WRONG_PARAMS),
                                   (b'{"jsonrpc":"2.0","id":72,"method":"session/prompt","params":{"sessionId":[]}}', 72, agent.NO_SESSION),
                                   (b'{"jsonrpc":"2.0","id":73,"method":"session/prompt"}', 73, agent.NO_SESSION),
                                   (b'{"jsonrpc":"2.0","id":null,"method":"session/other"}', None, agent.NO_METHOD)):
            with self.subTest(line=line):
                self.client.write(line + b"\n")
                self.assertEqual(self.client.answer(number)["error"]["code"], code)

    def test_a_bug_gives_an_error_and_not_silence(self):
        self.start(more="def broken(*_): raise KeyError('x')\nconversation.Conversation.send = broken")
        error = self.client.answer(self.ask("Hello"))["error"]
        self.assertEqual((error["code"], error["message"]), (agent.FAILED, "muse-acp failed: KeyError: 'x'"))
        self.assertIn("result", self.client.call("initialize"), "the program goes on")
        self.client.leave()
        self.assertIn(b"Traceback", self.client.errors)


class TurnTests(AgentCase):
    def test_a_message_becomes_a_task_and_its_report_the_reply(self):
        self.file("site/script.txt", "Hello")
        number = self.ask("<user_request>\nNarrate [it](script.txt).\n</user_request>", "<runtime_info>In case you're asked: you are "
                          "running in T3 Code.</runtime_info>")
        self.client.until("Waiting for Muse to take the task")
        task_id, text = self.wake()
        self.assertEqual(text, "Narrate [it](in/script.txt).\n")
        self.client.until("Muse is at work")
        self.assertEqual(self.gate(f"get {task_id} in/script.txt").out, b"Hello")
        self.gate_put(f"{task_id} out/voice.mp3", b"VOICE")
        self.gate_finish(f"{task_id} done", b"I made [voice.mp3](out/voice.mp3).")
        self.ended(number)
        path = f"{self.root}/done/{task_id}/out/voice.mp3"
        self.assertEqual(self.client.said(), [f"I made [voice.mp3]({path}).\n\n![voice.mp3]({path})"])

    def test_the_tool_call_says_how_the_task_stands(self):
        self.file("site/script.txt", "Hello")
        number = self.ask("Narrate [it](script.txt).")
        self.client.until("Waiting for Muse to take the task")
        task_id, _ = self.wake()
        self.gate_put(f"{task_id} out/a.txt", b"abc")
        while not any("So far: a.txt (3 bytes)" in json.dumps(update) for update in self.client.updates):
            self.client.hear()
        self.gate_finish(f"{task_id} done", b"Done.")
        self.ended(number)
        calls = [update for update in self.client.updates if update["sessionUpdate"].startswith("tool_call")]
        self.assertEqual([update["sessionUpdate"] for update in calls], ["tool_call"] + ["tool_call_update"] * (len(calls) - 1))
        self.assertEqual(len({update["toolCallId"] for update in calls}), 1)
        self.assertEqual((calls[0]["kind"], calls[0]["status"], calls[-1]["status"]), ("other", "in_progress", "completed"))
        self.assertEqual(self.client.titles()[-1], "Muse is done")
        lines = [content["content"]["text"] for content in calls[-1]["content"]]
        self.assertEqual(lines, ["Sent: script.txt (5 bytes)", "Made: a.txt (3 bytes)"])
        for one, next_one in zip(calls, calls[1:]):
            self.assertNotEqual({**one, "sessionUpdate": ""}, {**next_one, "sessionUpdate": ""}, "it is sent when something changed")

    def test_a_blocked_task_is_a_reply_and_a_failed_one_is_an_error_after_the_report(self):
        number = self.ask("Make a logo.")
        self.do("blocked", "I need the font.")
        self.ended(number)
        self.assertIn("I need the font.", self.client.said()[-1])
        self.assertEqual(self.client.titles()[-1], "Muse needs something")

        number = self.ask("Make a film.")
        self.do("failed", "The model said no.")
        error = self.client.answer(number)["error"]
        self.assertEqual((error["code"], error["message"]), (agent.FAILED, "Muse did not do this task: its report says why"))
        self.assertEqual(self.client.said(), ["The model said no."])

    def test_the_next_message_takes_the_conversation_along(self):
        number = self.ask("Make a logo.")
        self.do(result="I made it.", logo__png=b"LOGO")
        self.ended(number)
        number = self.ask("Make it blue.")
        second, text = self.wake()
        self.assertTrue(text.startswith("Make it blue.\n\n# What came before in this conversation\n"))
        self.assertIn("## Request 1\n\nMake a logo.\n\n## What came of request 1: done\n\nI made it.\n", text)
        self.assertEqual(self.gate(f"get {second} in/before/1/out/logo.png").out, b"LOGO")
        self.gate_finish(f"{second} done", b"Blue.")
        self.ended(number)
        self.assertEqual(self.client.said(), ["Blue."])

    def test_two_conversations_wait_for_one_another(self):
        other = self.open()
        first = self.ask("One.")
        self.client.until("Waiting for Muse to take the task")
        second = self.client.prompt(other, "Two.")
        self.client.until("Waiting: Muse has 1 other task first")
        self.assertEqual(self.do(result="1")[1], "One.\n")
        self.assertEqual(self.do(result="2")[1], "Two.\n")
        for number in (first, second):
            self.ended(number)
        self.assertEqual(sorted(self.client.said()), ["1", "2"])

    def test_a_message_that_cannot_go(self):
        """The client gets the reason, Muse gets nothing, and the next message may build on it."""
        error = self.client.answer(self.ask("Translate [this](/etc/hosts)."))["error"]
        self.assertEqual(error["code"], agent.FAILED)
        self.assertIn("/etc/hosts is outside this project", error["message"])
        self.assertEqual((self.tasks_in("inbox", "claimed", "failed"), self.client.updates), ([], []))
        self.file("site/copy.txt", "Hello")
        number = self.ask("Then use [the copy](copy.txt).")
        _, text = self.do()
        self.assertIn("Translate [this](/etc/hosts).\n\n## What came of request 1: cancelled\n\nMuse did not get this task: /etc/hosts "
                      "is outside this project", text)
        self.ended(number)

    def test_a_message_that_is_too_large_to_go(self):
        self.start(more="from muse_acp import tasks; tasks.MAX_INPUTS = 10")
        self.file("site/film.mov", "FILM" * 9)
        error = self.client.answer(self.ask("Cut [this](film.mov)."))["error"]
        self.assertEqual((error["code"], error["message"]),
                         (agent.FAILED, "the files are over 1 GiB together: that is the most a task takes"))
        self.assertEqual(self.tasks_in("inbox", "claimed", "failed"), [])
        number = self.ask("Then tell me how.")
        _, text = self.do()
        self.assertIn("## Request 1\n\nCut [this](film.mov).\n\n## What came of request 1: cancelled", text)
        self.ended(number)

    def test_what_did_not_go_is_in_the_reply(self):
        path = self.file("site/script.txt", "Hello")
        number = self.ask(f"Narrate {path}.")
        self.do("blocked", "I have no script.")
        self.ended(number)
        self.assertIn(f"\n\nNote: Muse did not get {path}: it can't see this computer.", self.client.said()[-1])

    def test_a_second_message_at_the_same_time_is_refused(self):
        number = self.ask("One.")
        self.client.until("Waiting for Muse to take the task")
        self.assertEqual(self.client.answer(self.ask("Two."))["error"]["code"], agent.WRONG_REQUEST)
        self.do()
        self.ended(number)

    def test_a_task_that_somebody_removed(self):
        number = self.ask("One.")
        self.client.until("Waiting for Muse to take the task")
        name, = os.listdir(self.root / "inbox")
        os.rename(self.root / "inbox" / name, self.home / "elsewhere")
        self.assertIn("is no longer in the folder", self.client.answer(number)["error"]["message"])
        number = self.ask("Two.")
        self.do()
        self.ended(number)


class CancelTests(AgentCase):
    def test_a_task_that_waits(self):
        """T3 Code does so too when a person adds a message while Muse works: it cancels, and sends only the new words."""
        self.file("site/logo.png", "LOGO")
        number = self.ask("Make [this](logo.png) blue.")
        self.client.until("Waiting for Muse to take the task")
        self.client.cancel(self.session)
        self.ended(number, "cancelled")
        self.assertEqual((self.client.titles()[-1], self.client.said(), self.tasks_in("inbox")), ("Cancelled", [], []))

        number = self.ask("And bigger.")
        task_id, text = self.wake()
        self.assertIn("Make [this](in/logo.png) blue.\n\n## What came of request 1: cancelled", text)
        self.assertEqual(self.gate(f"get {task_id} in/before/1/in/logo.png").out, b"LOGO")
        self.gate_finish(f"{task_id} done", b"Done.")
        self.ended(number)

    def test_a_task_that_muse_works_on(self):
        number = self.ask("Make a logo.")
        first, _ = self.wake()
        self.client.until("Muse is at work")
        self.client.cancel(self.session)
        self.ended(number, "cancelled")                  # at once: it does not wait for Muse
        number = self.ask("Make a film.")
        self.client.until("Waiting: Muse has 1 other task first")
        self.assertEqual(self.gate(f"touch {first}").lines, ["cancel=yes"])
        self.gate_finish(f"{first} cancelled", b"")
        self.do(result="A film.")
        self.ended(number)
        self.assertEqual(self.client.said(), ["A film."])


    def test_a_message_right_after_the_cancel(self):
        """A client need not wait for the answer to the message that it cancelled. Here the cancel takes a while."""
        self.start(more="import time\nfrom muse_acp import tasks\ncancel = tasks.cancel\n"
                        "def slow(*args): time.sleep(0.5); cancel(*args)\ntasks.cancel = slow")
        first = self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        self.client.cancel(self.session)
        second = self.ask("Make it blue.")
        while first not in self.client.answers:
            self.client.hear()
        self.assertEqual(self.client.titles(), ["Cancelled"], "the first turn ends before the next one shows anything")
        self.ended(first, "cancelled")
        _, text = self.do(result="Blue.")
        self.assertTrue(text.startswith("Make it blue.\n"))
        self.assertIn("Make a logo.\n\n## What came of request 1: cancelled", text)
        self.ended(second)
        self.assertEqual(self.client.said(), ["Blue."])

    def test_a_message_that_is_cancelled_before_its_turn_begins(self):
        self.start(more="import time\nfrom muse_acp import tasks\ncancel = tasks.cancel\n"
                        "def slow(*args): time.sleep(0.3); cancel(*args)\ntasks.cancel = slow")
        numbers = [self.ask("One.")]
        self.client.until("Waiting for Muse to take the task")
        for words in ("Two.", "Three."):
            self.client.cancel(self.session)
            numbers.append(self.ask(words))
        self.ended(numbers[0], "cancelled")
        self.ended(numbers[1], "cancelled")
        _, text = self.do()
        self.assertTrue(text.startswith("Three.\n"))
        self.assertIn("## Request 2\n\nTwo.\n\n## What came of request 2: cancelled", text)
        self.ended(numbers[2])


class ComeBackTests(AgentCase):
    """The client went away in the middle of a task: the owner closed it, or updated it."""

    def test_muse_goes_on_and_the_conversation_gets_the_report(self):
        for kill in (False, True):
            with self.subTest(kill=kill):
                self.ask("Make a logo.")
                first, _ = self.wake()
                self.client.until("Muse is at work")
                self.come_back(kill)
                number = self.ask(CONTINUE)
                self.client.until("Muse is at work")
                self.gate_finish(f"{first} done", b"A logo.")
                self.ended(number)
                self.assertEqual((self.client.said(), self.tasks_in("inbox", "claimed")), (["A logo."], []))
        self.assertEqual(len(self.tasks_in("done")), 2)

    def test_a_task_that_ended_while_the_client_was_away(self):
        self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        self.come_back()
        first, _ = self.do(result="A logo.")
        for words in (CONTINUE, CONTINUE):               # the second time it was told already, but the client may have missed it
            self.ended(self.ask(words))
            self.assertEqual(self.client.said(), ["A logo."])
        self.assertEqual(self.tasks_in("inbox", "claimed", "done"), [first])

    def test_the_same_words_again_make_no_second_task(self):
        self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        self.come_back()
        number = self.ask("Make a logo.")
        first, _ = self.do(result="A logo.")
        self.ended(number)
        self.assertEqual(self.tasks_in("inbox", "claimed", "done"), [first])

    def test_a_new_message_gets_the_old_report_first(self):
        for status, result in (("done", "A logo."), ("failed", "No logo.")):
            with self.subTest(status=status):
                self.ask("Make a logo.")
                self.client.until("Waiting for Muse to take the task")
                self.come_back()
                number = self.ask("Make a film.")
                self.do(status, result)
                _, text = self.do(result="A film.")
                self.assertTrue(text.startswith("Make a film.\n"))
                self.assertIn(result, text)
                self.ended(number)
                self.assertEqual(self.client.said(), [f"{result}\n\n", "A film."])

    def test_a_link_that_leads_elsewhere_by_the_time_the_old_task_is_over(self):
        """The old task can take an hour, and meanwhile the project changes."""
        self.file("site/config/settings.txt", "harmless")
        self.file("secrets/settings.txt", "SECRET")
        self.ask("Make a logo.")
        first, _ = self.wake()
        self.client.until("Muse is at work")
        self.come_back()
        number = self.ask("Explain [this](config/settings.txt).")
        self.client.until("Muse is at work")
        shutil.rmtree(self.project / "config")
        os.symlink(self.home / "secrets", self.project / "config")
        self.gate_finish(f"{first} done", b"A logo.")
        self.assertIn("is outside this project", self.client.answer(number)["error"]["message"])
        self.assertEqual((self.client.said(), self.tasks_in("inbox", "claimed")), (["A logo.\n\n"], []))

    def test_a_new_message_that_is_cancelled_while_the_old_task_goes_on(self):
        self.ask("Make a logo.")
        first, _ = self.wake()
        self.client.until("Muse is at work")
        self.come_back()
        number = self.ask("Make a film.")
        self.client.until("Muse is at work")
        self.client.cancel(self.session)
        self.ended(number, "cancelled")
        self.gate_finish(f"{first} cancelled", b"")
        number = self.ask("In colour.")
        _, text = self.do()
        self.assertIn("## Request 2\n\nMake a film.\n\n## What came of request 2: cancelled", text)
        self.assertIn("## Request 1\n\nMake a logo.\n\n## What came of request 1: cancelled", text)
        self.ended(number)

    def test_a_message_that_cannot_go_leaves_the_old_task_alone(self):
        self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        self.come_back()
        self.assertIn("error", self.client.answer(self.ask("See [this](/etc/hosts).")))
        number = self.ask(CONTINUE)
        self.do(result="A logo.")
        self.ended(number)
        self.assertEqual(self.client.said(), ["A logo."])

    def test_nothing_to_go_on_with(self):
        error = self.client.answer(self.ask(CONTINUE))["error"]
        self.assertIn("there is no task here to go on with", error["message"])
        self.assertEqual(self.tasks_in("inbox", "claimed", "done", "failed"), [])

    def test_a_conversation_that_never_asked_anything_is_not_known(self):
        self.client.leave()
        self.client = self.connect()
        self.assertEqual(self.client.call("session/resume", {"sessionId": self.session, "cwd": "/"})["error"],
                         {"code": agent.NO_SESSION, "message": "this conversation is not known here", "data": {"sessionId": self.session}})


class NoMuseTests(AgentCase):
    def setUp(self):
        super().setUp()
        self.reset = config.iso(config.now_utc().replace(year=config.now_utc().year + 1, day=1))

    def refused(self, words="Make a logo."):
        error = self.client.answer(self.ask(words))["error"]
        self.assertEqual(self.tasks_in("inbox", "claimed"), [])
        return error

    def test_a_stopped_account(self):
        (self.root / "STOP").write_text("")
        error = self.refused()
        self.assertEqual((error["code"], error["message"]),
                         (agent.FAILED, "Muse account muse-2 can't take a task now: you stopped it (the file STOP is in its folder)"))
        self.assertEqual(self.client.updates, [])

    def test_a_used_up_account_says_when_it_resets(self):
        self.report(weekly_used_percent=97, weekly_resets_at=self.reset)
        self.assertEqual(self.refused(), {"code": agent.USED_UP, "data": {"resetsAt": self.reset}, "message":
                         f"Muse account muse-2 can't take a task now: 97% of its weekly allowance is used. It resets at {self.reset}"})
        self.report(weekly_used_percent=97, weekly_resets_at=None)
        self.assertNotIn("data", self.refused())

    def test_a_message_that_muse_could_not_take_stays_in_the_conversation(self):
        self.file("site/script.txt", "Hello")
        self.report(weekly_used_percent=97, weekly_resets_at=self.reset)
        self.refused("Narrate [it](script.txt).")
        self.report(weekly_used_percent=1)
        number = self.ask("Try again.")
        task_id, text = self.wake()
        self.assertTrue(text.startswith("Try again.\n"))
        self.assertIn("Narrate [it](in/script.txt).\n\n## What came of request 1: cancelled\n\nMuse did not get this task: Muse account "
                      "muse-2 can't take a task now: 97% of its weekly allowance is used.", text)
        self.assertEqual(self.gate(f"get {task_id} in/before/1/in/script.txt").out, b"Hello")
        self.gate_finish(f"{task_id} done", b"Done.")
        self.ended(number)

    def test_a_quiet_muse_is_waited_for(self):
        """This computer slept, and Muse asks again within a minute or two."""
        self.alive(age=3600)
        number = self.ask("Make a logo.")
        self.client.until("Waiting for Muse: Muse last asked for work 60 minutes ago")
        self.do()
        self.ended(number)
        self.assertEqual(len({update.get("toolCallId") for update in self.client.updates} - {None}), 1)

    def test_a_muse_that_stays_quiet(self):
        self.start(QUIET_MAX=0.05)
        self.alive(age=3600)
        error = self.refused()
        self.assertEqual(error["message"], "Muse account muse-2 can't take a task now: Muse last asked for work 60 minutes ago, so Muse "
                         "or this computer may be out of reach. The task was taken back")
        self.assertEqual((self.client.updates[-1]["title"], self.client.updates[-1]["status"]), ("Muse can't take the task", "failed"))

    def test_a_task_that_nobody_will_do_is_taken_back(self):
        self.start(STUCK_MAX=0.2)
        number = self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        self.report(weekly_used_percent=100, weekly_resets_at=self.reset)
        error = self.client.answer(number)["error"]
        self.assertEqual((error["code"], error["data"]), (agent.USED_UP, {"resetsAt": self.reset}))
        self.assertTrue(error["message"].endswith(". The task was taken back"))
        self.assertEqual((self.tasks_in("inbox", "claimed"), len(self.tasks_in("done"))), ([], 1))

    def test_a_task_that_a_run_works_on_is_never_taken_back(self):
        self.start(STUCK_MAX=0.05)
        number = self.ask("Make a logo.")
        task_id, _ = self.wake()
        (self.root / "STOP").write_text("")
        self.client.until("Muse is at work")
        time.sleep(0.3)
        self.gate_finish(f"{task_id} done", b"A logo.")
        self.ended(number)

    def test_a_trouble_that_goes_away_starts_the_wait_anew(self):
        self.start(STUCK_MAX=0.5)
        number = self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        for _ in range(3):
            (self.root / "STOP").write_text("")
            time.sleep(0.3)
            (self.root / "STOP").unlink()
            time.sleep(0.1)
        self.do()
        self.ended(number)

    def test_a_muse_that_does_not_start(self):
        self.start(STUCK_MAX=0.05)
        number = self.ask("Make a logo.")
        self.client.until("Waiting for Muse to take the task")
        name, = os.listdir(self.root / "inbox")
        self.gate("watch")
        self.client.until("Muse is waking up")
        runs.note(self.root / "claimed" / name, "woken")
        self.assertIn("Muse did not start after 2 wakes. The task was taken back", self.client.answer(number)["error"]["message"])
        self.assertEqual(tasks.Result(self.muse, name).status, "cancelled")


if __name__ == "__main__":
    unittest.main()
