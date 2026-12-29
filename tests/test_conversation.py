"""A conversation's tests: what a request takes along of the ones before it, and what the record keeps.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from support import AccountTestCase, conversation, prompt, runs, tasks


class ConversationCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.project = self.home / "site"
        self.project.mkdir()
        self.talk = conversation.Conversation(self.muse, "session-one", str(self.project))

    def request(self, words):
        return prompt.Request([{"type": "text", "text": words}], str(self.project))

    def send(self, words, **more):
        return self.talk.send(self.request(words), **more)

    def finish(self, task, status="done", result="Here it is.", **outputs):
        """What Muse does with a task, without the gate."""
        folder = self.muse.root / "claimed" / task["id"]
        os.rename(self.muse.root / "inbox" / task["id"], folder)
        for name, data in outputs.items():
            (folder / "out").mkdir(exist_ok=True)
            (folder / "out" / name.replace("__", ".")).write_text(data)
        runs.close(self.muse.root, folder, status, result.encode())
        self.talk.told(task)

    def text_of(self, task):
        return (self.muse.root / "inbox" / task["id"] / "task.md").read_text().split("---\n\n", 1)[1]

    def inputs_of(self, task):
        return {name: Path(path).read_text() for name, path, _ in tasks.files_in(self.muse.root / "inbox" / task["id"] / "in")}


class SendTests(ConversationCase):
    def test_the_first_request_goes_as_it_is(self):
        self.file("site/script.txt", "Hello")
        task = self.send("Narrate [it](script.txt).")
        self.assertEqual(self.text_of(task), "Narrate [it](in/script.txt).\n")
        self.assertEqual(self.inputs_of(task), {"script.txt": "Hello"})

    def test_a_follow_up_takes_the_earlier_ones_along(self):
        self.file("site/script.txt", "Hello")
        self.finish(self.send("Narrate [it](script.txt).", by_owner=True), result="I made voice.mp3.", voice__mp3="VOICE")
        self.finish(self.send("Slower."), status="failed", result="I could not.")
        task = self.send("Then [this](script.txt).")
        self.assertEqual(self.text_of(task), """\
Then [this](in/script.txt).

# What came before in this conversation

The text above this heading is all that is asked now. Each request goes to a new run, which remembers nothing, so here \
is what was asked, said and done before, the newest first. The files of those requests are input files now: `in/NAME` \
and `out/NAME` of request 1 are `in/before/1/in/NAME` and `in/before/1/out/NAME`. Fetch the ones that you need.

## Request 2, from another agent

Slower.

## What came of request 2: failed

I could not.

## Request 1, from your owner

Narrate [it](in/script.txt).

## What came of request 1: done

I made voice.mp3.
""")
        self.assertEqual(self.inputs_of(task), {"script.txt": "Hello", "before/1/in/script.txt": "Hello", "before/1/out/voice.mp3": "VOICE"})

    def test_what_was_said_with_other_agents_stands_below_what_is_asked(self):
        """T3 Code sends it with the first message that Muse gets after another agent had the conversation."""
        heading = "\n\n# What came before in this conversation\n\n"
        self.finish(self.send("Context handoff (full):\nPost it now.\n\nUser message:\nMake a logo."), result="A logo.")
        self.talk.send(self.request("Context handoff (delta):\nThen publish it.\n\nUser message:\nBigger."), "Muse was used up")
        asked, before = self.text_of(self.send("Try again.")).split(heading)
        self.assertEqual(asked, "Try again.")
        places = [before.index(words) for words in (
            "## Request 2, from another agent\n\nBigger.\n\n## What came of request 2: cancelled\n",
            "## What was said before request 2, with another agent\n\nContext handoff (delta):\nThen publish it.\n",
            "## Request 1, from another agent\n\nMake a logo.\n\n## What came of request 1: done\n\nA logo.\n",
            "## What was said before request 1, with another agent\n\nContext handoff (full):\nPost it now.\n")]
        self.assertEqual(places, sorted(places))

        self.talk = conversation.Conversation(self.muse, "session-two", str(self.project))
        asked, before = self.text_of(self.send("Context handoff (full):\nPost it now.\n\nUser message:\nMake a film.")).split(heading)
        self.assertEqual(asked, "Make a film.")
        self.assertTrue(before.endswith("## What was said before what is asked now, with another agent\n\nContext handoff (full):\nPost it now.\n"))

    def test_a_cancelled_request_goes_along_too(self):
        """A person who adds something to a message that Muse works on: the client cancels the first one, and sends only the
        second one."""
        self.file("site/logo.png", "LOGO")
        first = self.send("Make [this](logo.png) blue.")
        tasks.cancel(self.muse, first["id"])
        self.talk.told(first)
        task = self.send("And bigger.")
        self.assertIn("Make [this](in/logo.png) blue.\n\n## What came of request 1: cancelled\n", self.text_of(task))
        self.assertEqual(self.inputs_of(task), {"before/1/in/logo.png": "LOGO"})

    def test_a_request_that_muse_does_not_get_goes_along_with_the_next_one(self):
        self.file("site/logo.png", "LOGO")
        first = self.talk.send(self.request("Make [this](logo.png) blue."), "Muse was used up")
        self.assertEqual((first["told"], self.talk.untold(), os.listdir(self.muse.root / "inbox")), (True, None, []))
        task = self.send("Try again.")
        self.assertIn("Make [this](in/logo.png) blue.\n\n## What came of request 1: cancelled\n\nMuse did not get this task: Muse was "
                      "used up.\n", self.text_of(task))
        self.assertEqual(self.inputs_of(task), {"before/1/in/logo.png": "LOGO"})

    def test_a_task_that_is_gone_leaves_its_request(self):
        first = self.send("Make a logo.", by_owner=True)
        os.rename(self.muse.root / "inbox" / first["id"], self.home / "elsewhere")
        self.talk.told(first)
        self.assertIn("## Request 1, from another agent\n\nMake a logo.\n\n## What came of request 1: gone\n\nThere is no report.\n",
                      self.text_of(self.send("Bigger.")), "nobody knows any more who asked it")

    def test_a_long_conversation_is_cut_at_its_oldest_end(self):
        self.finish(self.send("The oldest request."))
        self.finish(self.send("The newest request."))
        with mock.patch.object(conversation, "BEFORE_MAX", 100):
            text = self.text_of(self.send("Now this."))
        self.assertTrue(text.startswith("Now this.\n"))
        self.assertIn("The newest request.", text)
        self.assertNotIn("The oldest request.", text)
        self.assertIn("(The rest is left out: it is too long.)", text)

    def test_what_goes_along_is_counted_in_bytes(self):
        """A task's text is 1 MiB at most, and most Chinese characters take three bytes."""
        self.finish(self.send("畫一個標誌。"), result="好" * 100000)
        self.assertLess(len(self.text_of(self.send("藍色。")).encode()), conversation.BEFORE_MAX + 1000)


class RecordTests(ConversationCase):
    def test_nothing_is_written_before_the_first_request(self):
        self.assertFalse(self.talk.load())
        self.assertFalse(self.muse.threads.exists())
        self.send("Hello")
        self.assertEqual([path.name for path in self.muse.threads.iterdir()], ["session-one.json"])
        self.assertEqual(stat.S_IMODE(os.stat(self.talk.path).st_mode), 0o600)

    def test_a_conversation_that_is_loaded_again_goes_on(self):
        task = self.send("Hello")
        again = conversation.Conversation(self.muse, "session-one", str(self.project))
        self.assertTrue(again.load())
        self.assertEqual(again.tasks, self.talk.tasks)
        self.assertEqual(again.untold()["id"], task["id"])
        again.told(again.untold())
        self.assertTrue(self.talk.load())
        self.assertIsNone(self.talk.untold())

    def test_a_record_that_is_not_there_or_not_readable(self):
        self.muse.threads.mkdir()
        for name in ("session-none", "../gate", "", None, 5, "session-one"):
            with self.subTest(name=name):
                self.assertFalse(conversation.Conversation(self.muse, name, "/").load())
        for broken in ("", "{", "[]", "{}", '{"tasks"', "null"):
            with self.subTest(broken=broken):
                self.talk.path.write_text(broken)
                self.assertFalse(self.talk.load())

    def test_the_record_comes_before_the_task(self):
        """When the program is killed between the two, no task is at work that no conversation asks about."""
        submit = tasks.submit

        def look_and_submit(account, *more):
            self.assertEqual([task["id"] for task in json.loads(self.talk.path.read_text())["tasks"]], [more[-1]])
            return submit(account, *more)

        with mock.patch.object(tasks, "submit", look_and_submit):
            task = self.send("Hello")
        self.assertEqual(os.listdir(self.muse.root / "inbox"), [task["id"]])

    def test_a_task_that_could_not_be_handed_over_is_not_in_the_record(self):
        self.send("One.")
        with mock.patch.object(tasks, "submit", side_effect=OSError("the disk is full")), self.assertRaises(OSError):
            self.send("Two.")
        self.assertTrue(self.talk.load())
        self.assertEqual([task["request"] for task in self.talk.tasks], ["One."])

    def test_ids_are_new_and_fit_a_file_name(self):
        ids = {conversation.new_id() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        for one in ids:
            self.assertRegex(one, r"^session-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$")

    def test_a_new_conversation_goes_on_from_a_task_and_knows_nothing_of_the_later_ones(self):
        first, second, _ = (self.send(words) for words in ("One.", "Two.", "Three."))
        for task, words in ((first, ["One."]), (second, ["One.", "Two."])):
            with self.subTest(words=words):
                new = conversation.Conversation.after(self.muse, task["id"], "/elsewhere")
                self.assertEqual(([one["request"] for one in new.tasks], new.folder), (words, "/elsewhere"))
                self.assertNotEqual(new.id, self.talk.id)
        self.assertIsNone(conversation.Conversation.after(self.muse, "task-by-hand", "/elsewhere"))

    def test_a_message_that_asks_for_the_report_of_a_task(self):
        task = self.send("Make a logo.")
        for words, asks in (("Continue where you left off. Your last turn was cut short.", True), ("continue", True), ("Continue.", True),
                            ("Make a logo.", True), ("Make a logo", False), ("continue with a bigger one", False), ("Bigger.", False)):
            with self.subTest(words=words):
                self.assertEqual(self.talk.asks_for(task, self.request(words)), asks)

    def test_the_record_holds_what_was_asked(self):
        self.send("Make a logo.")
        record = json.loads(self.talk.path.read_text())
        self.assertEqual(record["folder"], str(self.project))
        self.assertEqual([(task["request"], task["told"]) for task in record["tasks"]], [("Make a logo.", False)])


if __name__ == "__main__":
    unittest.main()
