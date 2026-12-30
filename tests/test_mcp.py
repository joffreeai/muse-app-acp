"""The MCP server's tests: a client such as Claude Code or Codex on one side, Muse on the other, and what each of them sees.

    python3 -m unittest discover -s tests -v

The client starts `muse-subagent mcp` as a program of its own. Muse's part is done with the gate (`self.gate`).
"""
import json
import os
import re
import time
import unittest
from unittest import mock

from support import HOSTS, SKILL, AccountTestCase, Client, config, gate, jsonrpc, mcp, runs, tasks

VERSION, CAPABILITIES = mcp.PREFIX + "protocolVersion", mcp.PREFIX + "clientCapabilities"
NAMES = ["muse_delegate", "muse_result", "muse_cancel", "muse_status"]


class McpClient(Client):
    """`meta` goes along with every request: a client of version 2026-07-28 names the version and its capabilities there."""

    meta = None

    def send(self, method, params=None, notification=False):
        if self.meta and not notification:
            params = {**(params or {}), "_meta": {**self.meta, **(params or {}).get("_meta", {})}}
        return super().send(method, params, notification)

    def shake_hands(self, version="2025-06-18"):
        """The handshake of the older versions."""
        result = self.call("initialize", {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})["result"]
        self.send("notifications/initialized", notification=True)
        return result

    def speak_the_newest(self, *extensions):
        self.meta = {VERSION: mcp.NEWEST, CAPABILITIES: {"extensions": {name: {} for name in extensions}} if extensions else {}}

    def use(self, tool, token=None, **arguments):
        """Call a tool, and return the request's number."""
        return self.send("tools/call", {"name": tool, "arguments": arguments, **({"_meta": {"progressToken": token}} if token else {})})

    def got(self, number):
        """(the text of the result, whether it is an error)"""
        result = self.answer(number)["result"]
        (content,) = result["content"]
        return content["text"], result["isError"]

    def ask(self, tool, **arguments):
        return self.got(self.use(tool, **arguments))


class McpCase(AccountTestCase):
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

    def connect(self, wait=20, account="muse-2", **settings):
        client = McpClient("mcp", account, "--wait", str(wait), cwd=self.project, **settings)
        self.addCleanup(client.leave, kill=True)
        return client

    def with_handshake(self, **settings):
        client = self.connect(**settings)
        client.shake_hands()
        return client

    def with_tasks(self, **settings):
        """A client with the tasks extension, as Claude Code is."""
        client = self.connect(**settings)
        client.speak_the_newest(mcp.TASKS)
        return client


class ProtocolTests(McpCase):
    def test_the_handshake_agrees_on_a_version(self):
        for asked, given in (("2025-06-18", "2025-06-18"), ("2025-11-25", "2025-11-25"), ("2024-11-05", "2024-11-05"),
                             ("2026-07-28", "2025-11-25"), ("1999-01-01", "2025-11-25")):
            with self.subTest(asked):
                result = self.connect().shake_hands(asked)
                self.assertEqual((result["protocolVersion"], result["capabilities"], result["serverInfo"]["name"]), (given, {"tools": {}}, "muse-subagent"))
                self.assertEqual(result["instructions"], mcp.INSTRUCTIONS)

    def test_the_newest_version_needs_no_handshake(self):
        client = self.with_tasks()
        found = client.call("server/discover")["result"]
        self.assertEqual((found["resultType"], found["supportedVersions"]), ("complete", ["2026-07-28"]))
        self.assertEqual(found["capabilities"], {"tools": {}, "extensions": {mcp.TASKS: {}}})
        self.assertEqual(found["_meta"][mcp.PREFIX + "serverInfo"]["name"], "muse-subagent")
        listed = client.call("tools/list")["result"]
        self.assertEqual((listed["resultType"], listed["cacheScope"], listed["ttlMs"] > 0), ("complete", "public", True))
        self.assertEqual([tool["name"] for tool in listed["tools"]], NAMES)

    def test_an_older_client_gets_nothing_of_the_newest_version(self):
        listed = self.with_handshake().call("tools/list")["result"]
        self.assertEqual(sorted(listed), ["tools"])
        self.assertEqual([tool["name"] for tool in listed["tools"]], NAMES)

    def test_what_is_wrong_gets_an_error(self):
        client = self.connect()
        self.assertEqual(client.call("ping")["result"], {})
        error = client.call("tools/list")["error"]
        self.assertEqual(error["code"], jsonrpc.WRONG_PARAMS)
        self.assertIn("Send initialize first", error["message"])
        client.meta = {VERSION: mcp.NEWEST}
        self.assertEqual(client.call("tools/list")["error"]["code"], jsonrpc.WRONG_PARAMS, "it does not name its capabilities")
        client.meta = {VERSION: "2030-01-01", CAPABILITIES: {}}
        error = client.call("server/discover")["error"]
        self.assertEqual((error["code"], error["data"]["requested"], error["data"]["supported"][:2]),
                         (mcp.WRONG_VERSION, "2030-01-01", ["2026-07-28", "2025-11-25"]))
        client.speak_the_newest()
        self.assertEqual(client.call("resources/list")["error"]["code"], jsonrpc.NO_METHOD)
        for name in ("other", None, 5, [], {}, ["muse_status"]):
            self.assertEqual(client.call("tools/call", {"name": name})["error"]["code"], jsonrpc.WRONG_PARAMS)
        error = client.call("tasks/get", {"taskId": "task-one"})["error"]
        self.assertEqual((error["code"], error["data"]), (mcp.NOT_DECLARED, {"requiredCapabilities": {"extensions": {mcp.TASKS: {}}}}))
        client.write(b'{"jsonrpc":"2.0","id":null,"method":"tools/list"}\n')
        self.assertEqual(client.answer(None)["error"]["code"], jsonrpc.WRONG_REQUEST)
        client.write(b"[" * 100000 + b"\n")
        self.assertEqual(client.answer(None)["error"]["code"], jsonrpc.UNREADABLE, "a line that is nested too deeply")
        for number in (99, None, [], {}):
            client.send("notifications/cancelled", {"requestId": number}, notification=True)
        client.send("notifications/other", notification=True)
        self.assertIn("result", client.call("tools/list"), "the server goes on")

    def test_the_tools_say_what_they_take(self):
        for tool in mcp.TOOLS:
            with self.subTest(tool["name"]):
                self.assertTrue(tool["title"] and 40 < len(tool["description"]) < 1024)
                schema = tool["inputSchema"]
                self.assertEqual((schema["type"], schema["additionalProperties"]), ("object", False))
                self.assertLessEqual(set(schema.get("required", [])), set(schema["properties"]))
                self.assertTrue(all(value["description"] for value in schema["properties"].values()))
        self.assertEqual([tool["annotations"]["readOnlyHint"] for tool in mcp.TOOLS], [False, True, False, True])

    def test_the_first_part_of_the_instructions_stands_by_itself(self):
        """Codex may show its model the first 512 characters alone, and Claude Code cuts them at 4096."""
        first = mcp.INSTRUCTIONS.split("\n\n")[0]
        self.assertLessEqual(len(first), 512)
        self.assertIn("goes to Meta's servers", first)
        self.assertLess(len(mcp.INSTRUCTIONS), 4096)

    def test_the_instructions_lead_to_the_guide_of_this_copy(self):
        named = re.search(r"It is in (.+?SKILL\.md)\. ", mcp.INSTRUCTIONS).group(1)
        self.assertTrue(os.path.isabs(named) and os.path.samefile(named, os.path.join(SKILL, "SKILL.md")), named)

    def test_the_program_ends_with_its_client(self):
        client = self.with_handshake()
        client.use("muse_delegate", task="Make a logo.")
        self.wake()
        self.assertEqual(client.leave(), 0)
        self.assertEqual((client.errors, len(self.tasks_in("claimed"))), (b"", 1))


class WaitTests(McpCase):
    """A client without the tasks extension: the call waits."""

    def test_a_task_from_the_call_to_its_result(self):
        self.file("site/script.txt", "Hello")
        self.file("site/art/logo.png", "LOGO")
        client = self.with_handshake()
        number = client.use("muse_delegate", task="Narrate the script.", files=["script.txt", str(self.project / "art")])
        task_id, text = self.wake()
        self.assertEqual(text, "Narrate the script.\n\nInput files:\n- in/script.txt\n- in/art\n")
        self.assertIn("\nAsked by: another agent\n", self.claimed.text)
        self.assertEqual(self.gate(f"get {task_id} in/script.txt").out, b"Hello")
        self.assertEqual(self.gate(f"get {task_id} in/art/logo.png").out, b"LOGO")
        self.gate_put(f"{task_id} out/voice.mp3", b"VOICE")
        self.gate_finish(f"{task_id} done", b"I made [voice.mp3](out/voice.mp3).")
        path = f"{self.root.as_posix()}/done/{task_id}/out/voice.mp3"
        self.assertEqual(client.got(number), (f"Task {task_id}: done.\n\nSent: art/logo.png (4 bytes), script.txt (5 bytes)\n\n"
                                              f"I made [voice.mp3]({path}).\n\n![voice.mp3]({path})", False))

    def test_a_blocked_task_is_a_result_and_a_failed_one_an_error(self):
        client = self.with_handshake()
        for status, report, failed in (("blocked", "I need the font.", False), ("failed", "The model said no.", True)):
            with self.subTest(status):
                number = client.use("muse_delegate", task="Make a logo.")
                task_id, _ = self.do(status, report)
                text, is_error = client.got(number)
                self.assertTrue(text.startswith(f"Task {task_id}: {status}.\n\n"), text)
                self.assertIn(report, text)
                self.assertEqual(is_error, failed)

    def test_a_task_that_takes_longer_than_a_call_may(self):
        client = self.with_handshake(wait=1)
        text, failed = client.ask("muse_delegate", task="Make a film.")
        task_id, = self.tasks_in("inbox")
        self.assertEqual((text, failed), (f"Task {task_id} is not over yet. Waiting for Muse to take the task.\n\nMuse goes on, whether or "
                                          f"not you wait. Get the result with muse_result.", False))
        self.wake()
        self.gate_put(f"{task_id} out/a.txt", b"abc")
        text, _ = client.ask("muse_result", id=task_id)
        self.assertIn(f"Task {task_id} is not over yet. Muse is at work. So far: a.txt (3 bytes).", text)
        self.gate_finish(f"{task_id} done", b"A film.")
        text, _ = client.ask("muse_result", id=task_id)
        self.assertTrue(text.startswith(f"Task {task_id}: done.\n\nA film.\n\n- [a.txt]("), text)

    def test_an_agent_that_does_not_want_to_wait(self):
        client = self.with_handshake()
        begun = time.monotonic()
        text, _ = client.ask("muse_delegate", task="Make a film.", wait=False)
        task_id, = self.tasks_in("inbox")
        self.assertIn(f"Task {task_id} is not over yet. Waiting for Muse to take the task.", text)
        self.assertIn(f"Task {task_id} is not over yet.", client.ask("muse_result", id=task_id, wait=False)[0])
        self.assertLess(time.monotonic() - begun, 10)
        number = client.use("muse_result", id=task_id)
        self.do(result="A film.")
        self.assertEqual(client.got(number), (f"Task {task_id}: done.\n\nA film.", False))

    def test_signs_of_life_for_a_client_that_wants_them(self):
        client = self.with_handshake()
        number = client.use("muse_delegate", token="t-1", task="Make a logo.")
        while not client.notes:
            client.hear()
        task_id, _ = self.wake()
        while "Muse is at work" not in client.notes[-1]["message"]:
            client.hear()
        self.gate_finish(f"{task_id} done", b"Done.")
        client.got(number)
        self.assertEqual({note["progressToken"] for note in client.notes}, {"t-1"})
        self.assertEqual([note["progress"] for note in client.notes], list(range(1, len(client.notes) + 1)))
        self.assertEqual(client.notes[0]["message"], "Waiting for Muse to take the task")

    def test_a_client_that_gives_up_on_a_call(self):
        """It gets no answer any more, and Muse goes on: the client may only be tired of waiting."""
        client = self.with_handshake()
        number = client.use("muse_delegate", task="Make a logo.")
        task_id, _ = self.wake()
        client.send("notifications/cancelled", {"requestId": number}, notification=True)
        time.sleep(0.5)
        self.assertEqual(self.gate(f"touch {task_id}").lines, ["cancel=no"])
        self.gate_finish(f"{task_id} done", b"A logo.")
        self.assertEqual(client.ask("muse_result", id=task_id)[0], f"Task {task_id}: done.\n\nA logo.")
        self.assertNotIn(number, client.answers)

    def test_the_newest_version_without_the_tasks_extension(self):
        client = self.connect()
        client.speak_the_newest()
        number = client.use("muse_delegate", task="Make a logo.")
        self.do(result="A logo.")
        result = client.answer(number)["result"]
        self.assertEqual((result["resultType"], result["isError"]), ("complete", False))

    def test_a_task_of_an_earlier_session(self):
        first = self.with_handshake(wait=1)
        first.ask("muse_delegate", task="Make a logo.")
        first.leave()
        task_id, _ = self.do(result="A logo.")
        self.assertEqual(self.with_handshake().ask("muse_result", id=task_id), (f"Task {task_id}: done.\n\nA logo.", False))


class GiveUpTests(McpCase):
    def test_a_client_that_gives_up_just_as_the_call_ends(self):
        """The call is over between two looks at the list of calls."""
        server = mcp.Tools(self.muse, str(self.project), None, None)

        class Ending(dict):
            def __contains__(self, number):
                return super().__contains__(number) and self.pop(number) is not None

        server.calls = Ending({7: mcp.Call(server, None, {})})
        call = server.calls[7]
        server.notice("notifications/other", {"requestId": 7})
        self.assertFalse(call.stop.is_set())
        for _ in range(2):
            server.notice("notifications/cancelled", {"requestId": 7})
        self.assertTrue(call.stop.is_set())


class FollowsTests(McpCase):
    def test_a_task_goes_on_from_an_earlier_one(self):
        client = self.with_handshake()
        number = client.use("muse_delegate", task="Make a logo.")
        first, _ = self.do(result="I made it.", logo__png=b"LOGO")
        client.got(number)
        other = self.with_handshake()                      # in another session, too
        number = other.use("muse_delegate", task="Make it blue.", follows=first)
        second, text = self.wake()
        self.assertTrue(text.startswith("Make it blue.\n\n# What came before in this conversation\n"))
        self.assertIn("## Request 1, from another agent\n\nMake a logo.\n\n## What came of request 1: done\n\nI made it.\n", text)
        self.assertEqual(self.gate(f"get {second} in/before/1/out/logo.png").out, b"LOGO")
        self.gate_finish(f"{second} done", b"Blue.")
        self.assertEqual(other.got(number)[0], f"Task {second}: done.\n\nBlue.", "the files of earlier tasks are nothing that was sent")
        number = client.use("muse_delegate", task="And bigger.", follows=second)
        _, text = self.do()
        self.assertIn("## Request 2, from another agent\n\nMake it blue.\n", text)
        self.assertIn("## Request 1, from another agent\n\nMake a logo.\n", text)
        self.assertFalse(client.got(number)[1])

    def test_two_tasks_go_on_from_the_same_one(self):
        """Each knows what came before it, and nothing of the other."""
        client = self.with_handshake()
        client.ask("muse_delegate", task="Make a logo.", wait=False)
        first, _ = self.do(result="I made it.")
        for task in ("Make it blue.", "Make it red."):
            client.ask("muse_delegate", task=task, follows=first, wait=False)
        blue, text = self.do(result="Blue.")
        self.assertTrue(text.startswith("Make it blue."), text)
        _, text = self.do(result="Red.")
        self.assertTrue(text.startswith("Make it red."), text)
        self.assertIn("## Request 1, from another agent\n\nMake a logo.\n", text)
        self.assertNotIn("blue", text)
        client.ask("muse_delegate", task="And bigger.", follows=blue, wait=False)
        _, text = self.do()
        self.assertIn("## Request 2, from another agent\n\nMake it blue.\n", text)
        self.assertNotIn("red", text)

    def test_one_that_can_not_be_gone_on_from(self):
        client = self.with_handshake()
        text, failed = client.ask("muse_delegate", task="Go on.", follows="task-none")
        self.assertEqual((text, failed), ("Muse account muse-2 has no task task-none: muse_status lists the newest ones", True))
        client.ask("muse_delegate", task="Make a logo.", wait=False)
        open_one, = self.tasks_in("inbox")
        self.assertIn(f"Muse still has the task {open_one}", client.ask("muse_delegate", task="Go on.", follows=open_one)[0])
        self.do()
        self.put_task("muse-2", "task-by-hand", where="done")
        text, _ = client.ask("muse_delegate", task="Go on.", follows="task-by-hand")
        self.assertIn("what was asked in the task task-by-hand is no longer known here", text)
        self.assertEqual(self.tasks_in("inbox", "claimed"), [])


class TasksExtensionTests(McpCase):
    """A client with the tasks extension: the call returns at once, and the client asks for the result by itself."""

    def test_a_task_from_the_handle_to_its_result(self):
        client = self.with_tasks()
        handle = client.answer(client.use("muse_delegate", task="Make a logo."))["result"]
        task_id, = self.tasks_in("inbox")
        self.assertEqual((handle["resultType"], handle["taskId"], handle["status"], handle["statusMessage"], handle["ttlMs"]),
                         ("task", task_id, "working", "Waiting for Muse to take the task", None))
        self.assertTrue(250 <= handle["pollIntervalMs"] <= 30000)
        self.assertTrue(config.parse_iso(handle["createdAt"]) and config.parse_iso(handle["lastUpdatedAt"]))
        self.assertNotIn("content", handle)
        self.wake()
        self.gate_put(f"{task_id} out/logo.png", b"LOGO")
        ends = time.monotonic() + 20
        while "So far: logo.png (4 bytes)" not in self.stands(client, task_id)["statusMessage"]:
            self.assertLess(time.monotonic(), ends)
        self.assertEqual(self.stands(client, task_id)["resultType"], "complete")
        self.gate_finish(f"{task_id} done", b"A logo.")
        found = self.ended(client, task_id)
        self.assertEqual((found["status"], found["result"]["isError"]), ("completed", False))
        path = f"{self.root.as_posix()}/done/{task_id}/out/logo.png"
        self.assertEqual(found["result"]["content"], [{"type": "text", "text": f"Task {task_id}: done.\n\nA logo.\n\n![logo.png]({path})"}])

    def stands(self, client, task_id):
        return client.call("tasks/get", {"taskId": task_id})["result"]

    def ended(self, client, task_id):
        ends = time.monotonic() + 20
        while time.monotonic() < ends:
            found = self.stands(client, task_id)
            if found["status"] != "working":
                return found
        self.fail("it did not end")

    def test_a_failed_task_is_completed_with_an_error(self):
        """In the extension's words, `failed` is for a fault of the protocol alone."""
        client = self.with_tasks()
        client.answer(client.use("muse_delegate", task="Make a logo."))
        task_id, _ = self.do("failed", "The model said no.")
        found = self.ended(client, task_id)
        self.assertEqual((found["status"], found["result"]["isError"]), ("completed", True))
        self.assertIn("The model said no.", found["result"]["content"][0]["text"])

    def test_a_cancel(self):
        client = self.with_tasks()
        client.answer(client.use("muse_delegate", task="Make a logo."))
        task_id, = self.tasks_in("inbox")
        self.assertEqual(client.call("tasks/cancel", {"taskId": task_id})["result"]["resultType"], "complete")
        found = self.ended(client, task_id)
        self.assertEqual((found["status"], self.tasks_in("inbox", "claimed")), ("cancelled", []))
        self.assertIn("cancelled", found["statusMessage"])

    def test_a_later_session_goes_on_asking(self):
        client = self.with_tasks()
        client.answer(client.use("muse_delegate", task="Make a logo."))
        client.leave()
        client, (task_id, _) = self.with_tasks(), self.do(result="A logo.")
        self.assertIn("A logo.", self.ended(client, task_id)["result"]["content"][0]["text"])
        self.assertEqual(client.call("tasks/update", {"taskId": task_id, "inputResponses": {}})["result"]["resultType"], "complete")

    def test_a_task_that_is_not_there(self):
        client = self.with_tasks()
        for method in ("tasks/get", "tasks/cancel", "tasks/update"):
            for params in ({"taskId": "task-none"}, {"taskId": "../../x"}, {"taskId": 5}, {"taskId": []}, {"taskId": {}}, {}):
                with self.subTest(method=method, params=params):
                    self.assertEqual(client.call(method, params)["error"]["code"], jsonrpc.WRONG_PARAMS)

    def test_a_refusal_is_a_plain_result(self):
        self.report(weekly_used_percent=97)
        client = self.with_tasks()
        result = client.answer(client.use("muse_delegate", task="Make a logo."))["result"]
        self.assertEqual((result["resultType"], result["isError"]), ("complete", True))


class RefusedTests(McpCase):
    def setUp(self):
        super().setUp()
        self.client = self.with_handshake()

    def refused(self, tool="muse_delegate", **arguments):
        text, failed = self.client.ask(tool, **arguments)
        self.assertEqual((failed, self.tasks_in("inbox", "claimed")), (True, []))
        return text

    def test_arguments_that_are_wrong_are_named(self):
        for arguments, reason in (({}, "muse_delegate needs `task`"), ({"task": " "}, "`task` must be a text that is not empty"),
                                  ({"task": 5}, "`task` must be a text"), ({"task": "x", "file": "a"}, "no argument 'file': it takes task, files, follows, wait"),
                                  ({"task": "x", "files": "a.txt"}, "`files` must be a list of paths"), ({"task": "x", "files": [""]}, "`files` must be a list"),
                                  ({"task": "x", "wait": "no"}, "`wait` must be true or false")):
            with self.subTest(arguments):
                self.assertIn(reason, self.refused(**arguments))
        for nothing in ({}, {"id": None}, {"id": ""}):
            self.assertIn("muse_result needs `id`", self.refused("muse_result", **nothing))
        self.assertIn("has no task", self.refused("muse_result", id="../../x"))
        self.assertIn("has no task", self.refused("muse_cancel", id="task-none"))
        error = self.client.answer(self.client.send("tools/call", {"name": "muse_status", "arguments": ["x"]}))["result"]
        self.assertTrue(error["isError"])

    def test_an_argument_that_a_model_fills_with_nothing_is_left_out(self):
        """gpt-oss, in Codex, wrote null for each argument that it did not need."""
        for nothing in (None, ""):
            with self.subTest(nothing=nothing):
                number = self.client.use("muse_delegate", task="Make a logo.", files=[], follows=nothing, wait=nothing)
                self.do()
                self.assertFalse(self.client.got(number)[1])

    def test_files_that_may_not_go(self):
        self.file("site/.env", "SECRET")
        self.file("elsewhere/notes.txt", "x")
        self.assertIn(f"{HOSTS} is outside this project", self.refused(task="Read it.", files=[HOSTS]))
        self.assertIn("is outside this project", self.refused(task="Read it.", files=["../elsewhere/notes.txt"]))
        self.assertIn("is hidden", self.refused(task="Read it.", files=[".env"]))
        self.assertRegex(self.refused(task="Write pong.txt.", files=["pong.txt"]), "there is no file .*pong.txt. If Muse is to make it, do not list")
        self.assertIn("is outside this project", self.refused(task=f"Read [this]({HOSTS})."), "a link in the text sends a file too")

    def test_a_file_that_the_text_only_names(self):
        """Muse would find out after minutes that it lacks the file, so the agent hears it at once."""
        path = self.file("site/script.txt", "Hello")
        self.assertEqual(self.refused(task=f"Narrate {path}."), f"Muse would not get {path}: it can't see this computer. Put the files that it "
                         "needs in `files`, and leave the paths of the others out")
        number = self.client.use("muse_delegate", task=f"Narrate {path}.", files=[str(path)])
        self.do()
        self.assertFalse(self.client.got(number)[1])

    def test_a_muse_that_can_not_take_a_task(self):
        reset = config.iso(config.now_utc().replace(year=config.now_utc().year + 1, day=1))
        self.report(weekly_used_percent=97, weekly_resets_at=reset)
        self.assertEqual(self.refused(task="Make a logo."), f"Muse account muse-2 can't take a task now: 97% of its weekly allowance is used. It "
                         f"resets at {reset}")
        self.client = self.connect(account="muse-9")
        self.client.shake_hands()
        self.assertIn("Muse account muse-9 can't take a task now: it is not set up on this computer", self.refused(task="Make a logo."))

    def test_a_muse_that_stays_away_does_not_keep_the_task(self):
        """The task is taken back, whether or not a call still waits for it."""
        self.client = self.connect(wait=20, QUIET_MAX=0.2)
        self.client.shake_hands()
        self.alive(age=3600)
        text = self.refused(task="Make a logo.")
        self.assertRegex(text, r"^Task task-\S+: failed\.\n\nMuse account muse-2 can't take a task now: Muse last asked for work 60 minutes ago")
        self.assertTrue(text.endswith("The task was taken back"))
        first, = self.tasks_in("failed")
        self.client.ask("muse_delegate", task="Make a logo.", wait=False)
        ends = time.monotonic() + 20
        while self.tasks_in("inbox"):
            self.assertLess(time.monotonic(), ends)
            time.sleep(0.02)
        self.assertEqual((len(self.tasks_in("failed")), self.tasks_in("done")), (2, []))

        # A later session hears the same of it: it failed, and why.
        text, failed = self.with_handshake().ask("muse_result", id=first)
        self.assertTrue(failed)
        self.assertTrue(text.startswith(f"Task {first}: failed.\n\nMuse did not finish this task: it was taken back, because Muse last asked for "
                                        f"work 60 minutes ago"), text)

    def test_a_bug_is_an_error_and_the_server_goes_on(self):
        self.client = self.connect(more="def broken(*_, **__): raise KeyError('x')\nconversation.Conversation.send = broken")
        self.client.shake_hands()
        error = self.client.answer(self.client.use("muse_delegate", task="x"))["error"]
        self.assertEqual((error["code"], error["message"]), (jsonrpc.FAILED, "muse-subagent failed: KeyError: 'x'"))
        self.assertFalse(self.client.ask("muse_status")[1])


class CancelAndStatusTests(McpCase):
    def setUp(self):
        super().setUp()
        self.client = self.with_handshake()

    def test_a_task_that_waits_and_one_that_muse_has(self):
        self.client.ask("muse_delegate", task="One.", wait=False)
        first, _ = self.wake()
        self.client.ask("muse_delegate", task="Two.", wait=False)
        second, = self.tasks_in("inbox")
        self.assertIn("Waiting: Muse has 1 other task first", self.client.ask("muse_result", id=second, wait=False)[0])
        for task_id in (first, second):
            self.assertEqual(self.client.ask("muse_cancel", id=task_id),
                             (f"Task {task_id} is cancelled. If Muse had begun, it stops within a few minutes.", False))
        self.assertEqual((self.tasks_in("inbox"), self.gate(f"touch {first}").lines), ([], ["cancel=yes"]))
        self.gate_finish(f"{first} cancelled")
        text, failed = self.client.ask("muse_result", id=first)
        self.assertEqual((text, failed), (f"Task {first}: cancelled.\n\nThe task was cancelled.", False))
        self.assertEqual(self.client.ask("muse_cancel", id=first)[0], f"Task {first} had ended before: cancelled.")

    def test_how_muse_stands(self):
        self.report(weekly_used_percent=14, weekly_resets_at="2099-01-18T00:00:00Z")
        self.assertEqual(self.client.ask("muse_status"), ("Muse account muse-2 can take a task now. 14% of its weekly allowance is used, and it "
                                                         "resets at 2099-01-18T00:00:00Z.", False))
        for number, words in enumerate(("Make a logo.\nIn blue.", "Make a film."), 1):
            tasks.submit(self.muse, words, task_id=f"task-2026011{number}-000000-aaaaaa")
        self.wake()
        self.assertTrue(self.client.ask("muse_status")[0].endswith(
            "\n\nIts newest tasks:\n- task-20260112-000000-aaaaaa: waiting. Make a film.\n- task-20260111-000000-aaaaaa: at work. Make a logo."))
        for number, words in enumerate(("[T3 Code: an agent sent this message.]\n\nMake a map.\nIn green.", "[T3 Code: an agent sent this.]"), 3):
            tasks.submit(self.muse, words, task_id=f"task-2026011{number}-000000-aaaaaa")
        self.assertIn("\n- task-20260114-000000-aaaaaa: waiting. [T3 Code: an agent sent this.]"
                      "\n- task-20260113-000000-aaaaaa: waiting. Make a map.\n", self.client.ask("muse_status")[0])
        self.report(weekly_used_percent=97, weekly_resets_at="2099-01-18T00:00:00Z")
        self.assertTrue(self.client.ask("muse_status")[0].startswith("Muse account muse-2 can't take a task now: 97% of its weekly allowance is "
                                                                    "used. It resets at 2099-01-18T00:00:00Z.\n"))


class ProjectTests(McpCase):
    def test_the_project_is_the_one_that_the_client_names(self):
        """Claude Code says it in CLAUDE_PROJECT_DIR. Others start the server in the project's folder."""
        self.file("other/script.txt", "Hello")
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.home / "other")}):
            client = self.with_handshake()
        number = client.use("muse_delegate", task="Read it.", files=["script.txt"])
        self.assertIn("- in/script.txt", self.do()[1])
        client.got(number)

    def test_the_documented_command_runs(self):
        self.assertTrue(os.access(SKILL / "bin" / "muse-subagent", os.X_OK))
        self.assertEqual(runs.MAX_RUNS * runs.RUN_OVER // 60, 66, "about an hour, as the texts say")


if __name__ == "__main__":
    unittest.main()
