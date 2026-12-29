"""The queue's tests on this side: how an account stands, submit, how a task stands, cancel, and what came of it.

    python3 -m unittest discover -s tests -v

Muse's side of a task is done with the real gate (`self.gate`).
"""
import hashlib
import json
import os
import stat
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from support import AccountTestCase, config, gate, paths, runs, tasks

NOW = datetime(2026, 1, 15, 5, 11, 2, tzinfo=timezone.utc)


def write_runs(folder, entries):
    """Write `runs` lines [(datetime_utc, word), ...]."""
    (folder / "runs").write_text("".join(f"{config.iso(moment)} {word}\n" for moment, word in entries), encoding="utf-8")


class TasksCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.root = self.muse.root

    def watch_and_claim(self, task_id):
        with mock.patch.object(gate, "WATCH_SECONDS", 0):
            self.assertIn(f"claim {task_id} 1", self.gate("watch").text)
        self.assertEqual(self.gate(f"claim {task_id} 1").code, 0)


class SmallThingsTests(AccountTestCase):
    def test_ages(self):
        self.assertEqual([tasks.fmt_age(seconds) for seconds in (0, 45, 120, 3600, 10800, 100000, 259200)],
                         ["0 seconds", "45 seconds", "2 minutes", "60 minutes", "3 hours", "28 hours", "3 days"])

    def test_sizes(self):
        self.assertEqual([tasks.fmt_size(size) for size in (0, 1, 999, 1000, 1500, 34000, 2_500_000, 40_000_000, 1 << 30)],
                         ["0 bytes", "1 bytes", "999 bytes", "1.0 KB", "1.5 KB", "34 KB", "2.5 MB", "40 MB", "1.1 GB"])

    def test_a_list_of_files_for_a_person(self):
        self.assertEqual(tasks.describe([("a.txt", "/x", 5), ("b\n.txt", "/y", 2000)]), "a.txt (5 bytes), b?.txt (2.0 KB)")
        many = [(f"f{number}", "/x", 1) for number in range(11)]
        self.assertTrue(tasks.describe(many).endswith("f7 (1 bytes) and 3 more"))


class LookTests(TasksCase):
    def problem(self):
        view = tasks.look(self.muse)
        return view["problem"], view["why"]

    def test_an_account_whose_muse_asked_just_now_can_take_a_task(self):
        self.ready()
        view = tasks.look(self.muse)
        self.assertEqual((view["account"], view["problem"], view["why"], view["waiting"], view["claimed"], view["used_percent"]),
                         ("muse-2", None, None, 0, 0, 30))
        self.assertLess(view["heartbeat_age"], 5)
        self.assertIsNotNone(config.parse_iso(view["resets_at"]))

    @mock.patch.object(config, "now_utc", new=lambda: NOW)       # the clock stands still: this tests exact limits
    def test_the_heartbeat_is_good_for_5_minutes(self):
        for age, problem in ((0, None), (299, None), (300, None), (301, "quiet"), (3600, "quiet")):
            self.alive(age=age)
            self.assertEqual(self.problem()[0], problem, age)
        self.assertEqual(self.problem()[1], "Muse last asked for work 60 minutes ago, so Muse or this computer may be out of reach")

    def test_no_heartbeat_or_one_that_cannot_be_trusted(self):
        never = ("quiet", "Muse has not asked for work yet, so its hook may not be installed")
        self.assertEqual(self.problem(), never)
        for text in ("hello", "2026-01-15T05:11:02Z maybe", "", "\x00\x01", "2026-01-15T05:11:02Z", "a b c"):
            (self.root / ".alive").write_text(text)
            self.assertEqual(self.problem(), never, repr(text))
        self.alive(age=-3600)
        self.assertEqual(self.problem(), never, "a heartbeat from the future says nothing")
        (self.root / ".alive").unlink()
        os.symlink(self.file("victim", f"{config.iso()} ok\n"), self.root / ".alive")
        self.assertEqual(self.problem(), never, "a symlink is not read")

    def test_stopped_by_the_owner(self):
        self.alive(state="stopped")
        self.assertEqual(self.problem(), ("stopped", "you stopped it (the file STOP is in its folder)"))
        self.alive()
        self.assertIsNone(self.problem()[0])
        (self.root / "STOP").write_text("")
        self.assertEqual(self.problem()[0], "stopped", "at once, before Muse asks again")

    def test_an_account_that_lacks_a_folder(self):
        self.ready()
        (self.root / "tmp").rmdir()
        problem, why = self.problem()
        self.assertEqual(problem, "not set up")
        self.assertIn("muse-subagent setup muse-2", why)
        self.assertEqual(tasks.look(config.Account("muse-9"))["problem"], "not set up")

    def test_a_muse_that_does_not_start_after_two_wakes(self):
        self.ready()
        folder = self.put_task("muse-2", "task-one", where="claimed")
        write_runs(folder, [(NOW, "woken")])
        self.assertIsNone(self.problem()[0], "the first one may still be starting")
        write_runs(folder, [(NOW, "woken")] * 3)
        self.assertEqual(self.problem(), ("no start", "Muse did not start after 3 wakes"))
        write_runs(folder, [(NOW, "woken"), (NOW, "woken"), (NOW, "started 2")])
        self.assertIsNone(self.problem()[0])

    def test_the_queue_counts_task_folders_only(self):
        self.put_task("muse-2", "task-a")
        self.put_task("muse-2", "task-b")
        self.put_task("muse-2", "task-c", where="claimed")
        (self.root / "inbox" / "README").write_text("x")
        (self.root / "inbox" / "Not_An_Id").mkdir()
        self.alive()
        view = tasks.look(self.muse)
        self.assertEqual((view["waiting"], view["claimed"]), (2, 1))

    # --- the allowance

    def test_an_account_that_has_used_95_percent_is_used_up(self):
        self.alive()
        for used, problem in ((0, None), (94.9, None), (95, "used up"), (100, "used up"), (250, "used up")):
            self.report(weekly_used_percent=used, weekly_resets_at="2099-01-18T00:00:00Z" if problem else None)
            self.assertEqual(self.problem()[0], problem, used)
        self.assertEqual(self.problem()[1], "250% of its weekly allowance is used. It resets at 2099-01-18T00:00:00Z")
        self.report(weekly_used_percent=95, weekly_resets_at=None)
        self.assertEqual(self.problem()[1], "95% of its weekly allowance is used")

    @mock.patch.object(config, "now_utc", new=lambda: NOW)
    def test_an_old_report_says_nothing_unless_it_said_used_up(self):
        self.alive()
        for age, used in ((600, 30), (601, None), (7200, None)):
            self.report(age=age)
            self.assertEqual(tasks.look(self.muse)["used_percent"], used, age)
        reset = config.iso(NOW + timedelta(days=2))
        self.report(age=7200, weekly_used_percent=97, weekly_resets_at=reset)
        self.assertEqual(self.problem()[0], "used up", "use only grows until the reset")
        self.report(age=7200, weekly_used_percent=97, weekly_resets_at=config.iso(NOW - timedelta(seconds=1)))
        self.assertIsNone(self.problem()[0], "it was reset since")
        self.report(age=7200, weekly_used_percent=97, weekly_resets_at=None)
        self.assertIsNone(self.problem()[0], "nobody knows whether it was reset since")

    def test_a_report_that_cannot_be_used_does_not_hold_the_account_back(self):
        good = {"checked_at": config.iso(), "weekly_used_percent": 99, "weekly_resets_at": None, "ok": True}
        cases = {
            "not JSON": "{nope", "NaN": json.dumps(good).replace("99", "NaN"), "an array": "[]",
            "no time": json.dumps({**good, "checked_at": None}), "a bad time": json.dumps({**good, "checked_at": "2026-01-15 05:11:02"}),
            "the future": json.dumps({**good, "checked_at": config.iso(config.now_utc() + timedelta(hours=1))}),
            "not ok": json.dumps({**good, "ok": False}), "ok as text": json.dumps({**good, "ok": "true"}),
            "percent as text": json.dumps({**good, "weekly_used_percent": "99"}), "percent as bool": json.dumps({**good, "weekly_used_percent": True}),
            "percent too big": json.dumps({**good, "weekly_used_percent": 5000}), "too long": json.dumps(good) + " " * 5000,
        }
        self.alive()
        for label, text in cases.items():
            with self.subTest(label):
                (self.root / "status.json").write_text(text)
                view = tasks.look(self.muse)
                self.assertEqual((view["problem"], view["used_percent"]), (None, None))
        (self.root / "status.json").unlink()
        os.symlink(self.file("victim.json", json.dumps(good)), self.root / "status.json")
        self.assertIsNone(tasks.look(self.muse)["used_percent"], "a symlink is not read")


class SubmitTests(TasksCase):
    def files(self, **contents):
        """Files for a task: {name in in/: bytes}, with `__` for a slash."""
        found = []
        for name, data in contents.items():
            path = self.file(f"source/{name}", data)
            found.append((name.replace("__", "/"), str(path), len(data)))
        return found

    def nothing_was_made(self):
        for place in ("inbox", "tmp"):
            self.assertEqual(os.listdir(self.root / place), [], place)

    def test_a_task_is_a_folder_with_task_md_and_the_files(self):
        task_id = tasks.submit(self.muse, "First line.\n\nSecond line.\n\n\n", self.files(one=b"1", sub__two=b"\x00\x02"), now=NOW)
        self.assertRegex(task_id, r"^task-20260115-051102-[0-9a-f]{6}$")
        folder = self.root / "inbox" / task_id
        self.assertEqual(self.tree(folder), ["in", "in/one", "in/sub", "in/sub/two", "task.md"])
        self.assertEqual((folder / "in" / "sub" / "two").read_bytes(), b"\x00\x02")
        self.assertEqual((folder / "task.md").read_text(), f"---\nid: {task_id}\ncreated_at: 2026-01-15T05:11:02Z\n"
                                                           "deadline: 2026-01-16T05:11:02Z\nasked_by: agent\n---\n\nFirst line.\n\nSecond line.\n")
        self.assertEqual(os.listdir(self.root / "tmp"), [])
        self.assertTrue((self.home / "source" / "one").exists(), "files are copied, never moved")
        self.assertEqual([stat.S_IMODE(os.stat(folder / name).st_mode) for name in ("", "task.md", "in/one")], [0o700, 0o600, 0o600])

    def test_muse_gets_what_was_submitted(self):
        data = os.urandom(3000) * 400
        task_id = tasks.submit(self.muse, "Do it.", [("big file.bin", str(self.file("big", data)), len(data))])
        with mock.patch.object(gate, "WATCH_SECONDS", 0):
            self.assertIn(f"claim {task_id} 1", self.gate("watch").text)
        run = self.gate(f"claim {task_id} 1")
        self.assertIn(f"in/big file.bin\t{len(data)} bytes\tsha256 {hashlib.sha256(data).hexdigest()}", run.lines)
        self.assertEqual(self.gate(f"get {task_id} 'in/big file.bin'").out, data)

    def test_files_that_do_not_fit_are_refused_and_nothing_is_left(self):
        with mock.patch.object(tasks, "MAX_INPUTS", 5):
            with self.assertRaisesRegex(paths.Refused, "over 1 GiB"):
                tasks.submit(self.muse, "x", self.files(a=b"123", b=b"456"))
        with mock.patch.object(config, "MAX_FILES", 1):
            with self.assertRaisesRegex(paths.Refused, "at most 1"):
                tasks.submit(self.muse, "x", self.files(a=b"123", b=b"456"))
        with self.assertRaisesRegex(paths.Refused, "8 levels"):
            tasks.submit(self.muse, "x", [("/".join("d" * 9), str(self.file("deep")), 4)])
        with self.assertRaisesRegex(paths.Refused, "over 1 MiB"):
            tasks.submit(self.muse, "x" * config.MAX_TEXT)
        self.nothing_was_made()

    def test_a_copy_that_fails_halfway_leaves_nothing(self):
        files = self.files(one=b"1", two=b"2")
        os.unlink(files[1][1])
        with self.assertRaises(FileNotFoundError):
            tasks.submit(self.muse, "x", files)
        os.symlink(files[0][1], files[1][1])
        with self.assertRaisesRegex(paths.Refused, "symlink"):
            tasks.submit(self.muse, "x", files)
        self.nothing_was_made()

    def test_an_account_that_is_not_set_up_is_refused(self):
        with self.assertRaisesRegex(paths.Refused, "not set up"):
            tasks.submit(config.Account("muse-9"), "x")
        self.assertFalse((self.home / "muse-tasks" / "muse-9").exists())

    def test_files_of_earlier_tasks_are_linked_as_far_as_they_fit(self):
        old = self.files(old1=b"1234", old2=b"56", old3=b"7")
        earlier = [(f"before/1/out/{name}", path, size) for name, path, size in old]
        with mock.patch.object(tasks, "MAX_INPUTS", 6):
            task_id = tasks.submit(self.muse, "x", self.files(new=b"abc"), earlier)
        inputs = self.root / "inbox" / task_id / "in"
        self.assertEqual([name for name in self.tree(inputs) if "." in name or name[-1].isdigit() or name == "new"],
                         ["before/1", "before/1/out/old2", "before/1/out/old3", "new"], "the first of them is too big, the others fit")
        self.assertEqual(os.stat(inputs / "before/1/out/old2").st_ino, os.stat(old[1][1]).st_ino, "a second name takes no room")

        with mock.patch.object(config, "MAX_FILES", 2):
            task_id = tasks.submit(self.muse, "x", self.files(new=b"abc"), earlier)
        self.assertEqual(len(tasks.files_in(self.root / "inbox" / task_id / "in")), 2)

    def test_an_earlier_file_that_is_gone_or_lies_too_deep_is_left_out(self):
        path = str(self.file("kept", b"x"))
        earlier = [("before/1/in/gone", str(self.home / "gone"), 1), ("/".join("d" * 9), path, 1), ("before/1/in/kept", path, 1)]
        task_id = tasks.submit(self.muse, "x", (), earlier)
        self.assertEqual([name for name, _, _ in tasks.files_in(self.root / "inbox" / task_id / "in")], ["before/1/in/kept"])

    def test_a_disk_that_cannot_link_gets_copies(self):
        earlier = [("before/1/in/a", str(self.file("a", b"abc")), 3)]
        with mock.patch.object(os, "link", side_effect=OSError(45, "Operation not supported")):
            task_id = tasks.submit(self.muse, "x", (), earlier)
        self.assertEqual((self.root / "inbox" / task_id / "in/before/1/in/a").read_bytes(), b"abc")

    def test_a_task_that_muse_does_not_get_is_kept(self):
        task_id = tasks.submit(self.muse, "Do it.", self.files(one=b"1"), refused="you stopped it")
        self.assertEqual((os.listdir(self.root / "inbox"), os.listdir(self.root / "tmp")), ([], []), "Muse never sees it")
        result = tasks.Result(self.muse, task_id)
        self.assertEqual((result.status, result.text, [name for name, _, _ in result.inputs]),
                         ("cancelled", "Muse did not get this task: you stopped it.", ["one"]))

    def test_what_a_killed_program_left_is_swept_after_a_day(self):
        old, new = self.root / "tmp" / "task-old", self.root / "tmp" / "task-new"
        for folder in (old, new):
            (folder / "in").mkdir(parents=True)
        os.utime(old, (time.time() - tasks.LEFT_OVER - 5,) * 2)
        tasks.submit(self.muse, "x")
        self.assertEqual(os.listdir(self.root / "tmp"), ["task-new"])


class StateTests(TasksCase):
    def state(self, task_id="task-one"):
        state = tasks.task_state(self.muse, task_id)
        return state["state"], state["ahead"], state["run"], state["working"]

    def test_a_task_waits_is_claimed_and_ends(self):
        self.assertEqual(self.state(), ("gone", 0, 0, False))
        self.put_task("muse-2", "task-one")
        self.assertEqual(self.state(), ("waiting", 0, 0, False))
        with mock.patch.object(gate, "WATCH_SECONDS", 0):
            self.gate("watch")
        self.assertEqual(self.state(), ("claimed", 0, 0, False), "woken, and not started yet")
        self.gate("claim task-one 1")
        self.assertEqual(self.state(), ("claimed", 0, 1, True))
        self.gate_put("task-one out/a.txt", b"abc")
        self.assertEqual([(name, size) for name, _, size in tasks.task_state(self.muse, "task-one")["files"]], [("a.txt", 3)])
        self.gate_finish("task-one blocked", b"I need a file.")
        self.assertEqual(self.state(), ("blocked", 0, 0, False))

    def test_the_tasks_ahead(self):
        for number, task_id in enumerate(("task-a", "task-b", "task-c")):
            folder = self.put_task("muse-2", task_id)
            os.utime(folder / "task.md", (1000 + number, 1000 + number))
        self.put_task("muse-2", "task-d", where="claimed")
        self.assertEqual([self.state(task_id)[1] for task_id in ("task-a", "task-b", "task-c", "task-d")], [1, 2, 3, 0])

    def test_a_task_whose_time_is_over_ends_when_it_is_looked_at(self):
        self.put_task("muse-2", "task-one", text="---\nid: task-one\ndeadline: 2026-01-15T05:11:02Z\n---\n\nx\n")
        self.assertEqual(self.state()[0], "expired")

    def test_a_status_that_the_place_does_not_allow_is_not_believed(self):
        for place, word, status in (("done", "failed", "done"), ("done", "x" * 100, "done"), ("done", "blocked", "blocked"),
                                    ("failed", "done", "failed"), ("failed", "", "failed"), ("failed", "expired", "expired")):
            with self.subTest(place=place, word=word):
                folder = self.put_task("muse-2", "task-one", where=place)
                (folder / "status").write_text(word + "\n")
                self.assertEqual(self.state()[0], status)
                (folder / "status").unlink()
                (folder / "task.md").unlink()
                (folder / "in").rmdir()
                folder.rmdir()


class CancelTests(TasksCase):
    def result(self, task_id):
        return tasks.Result(self.muse, task_id)

    def test_a_waiting_task_ends_at_once_and_keeps_its_files(self):
        self.put_task("muse-2", "task-one", inputs={"a": b"1"})
        tasks.cancel(self.muse, "task-one")
        result = self.result("task-one")
        self.assertEqual((result.status, [name for name, _, _ in result.inputs]), ("cancelled", ["a"]))
        self.assertIn("it was cancelled", result.text)
        self.assertEqual(self.gate("claim task-one 1").code, 2)

    def test_a_claimed_task_that_no_run_works_on_ends_at_once(self):
        now, old = config.now_utc(), config.now_utc() - timedelta(seconds=runs.RUN_OVER + 200)
        for task_id, entries in (("task-woken", [(now, "woken")]), ("task-over", [(old, "woken"), (old, "started 1")])):
            with self.subTest(task_id):
                write_runs(self.put_task("muse-2", task_id, where="claimed"), entries)
                tasks.cancel(self.muse, task_id)
                self.assertEqual((self.root / "done" / task_id / "status").read_text(), "cancelled\n")

    def test_a_task_that_a_run_works_on_ends_at_muse_s_next_call(self):
        self.put_task("muse-2", "task-one", inputs={"a": b"1"})
        self.watch_and_claim("task-one")
        self.gate_put("task-one out/half.txt", b"h")
        tasks.cancel(self.muse, "task-one")
        self.assertTrue((self.root / "claimed" / "task-one" / "cancel").is_file())
        result = self.result("task-one")
        self.assertEqual((result.status, result.text, len(result.inputs), len(result.files)), ("cancelled", "", 1, 1))
        self.assertEqual(self.gate("touch task-one").lines, ["cancel=yes"])
        self.assertIn("cancel=yes", self.gate_put("task-one out/b.txt", b"x").text)
        self.gate_finish("task-one cancelled", b"")
        self.assertEqual(sorted(os.listdir(self.root / "done" / "task-one")), ["in", "out", "result.md", "runs", "status", "task.md"])

    def test_a_task_that_has_ended_or_is_not_there_stays_as_it_is(self):
        self.put_task("muse-2", "task-one")
        self.watch_and_claim("task-one")
        self.gate_finish("task-one done", b"All of it.")
        tasks.cancel(self.muse, "task-one")
        tasks.cancel(self.muse, "task-none")
        self.assertEqual((self.result("task-one").status, self.result("task-one").text), ("done", "All of it."))

    def test_a_run_that_starts_at_the_same_moment_gets_the_marker(self):
        """The task was only woken when the cancel began, and a run claimed it before the cancel had the queue's lock."""
        folder = self.put_task("muse-2", "task-one", where="claimed")
        write_runs(folder, [(config.now_utc(), "woken")])
        thread = threading.Thread(target=tasks.cancel, args=(self.muse, "task-one"))
        with runs.locked(self.root):
            thread.start()
            time.sleep(0.2)
            runs.note(folder, "started 1")
        thread.join(30)
        self.assertTrue((folder / "cancel").is_file())


class ResultTests(TasksCase):
    def test_what_came_of_a_task(self):
        self.put_task("muse-2", "task-one", inputs={"script.txt": b"Hello"})
        self.watch_and_claim("task-one")
        self.gate_put("task-one out/sub/voice.mp3", b"V" * 10)
        self.gate_finish("task-one done", b"\n# Done\n\nHere it is.\n\n")
        result = tasks.Result(self.muse, "task-one")
        self.assertEqual((result.status, result.text, result.folder), ("done", "# Done\n\nHere it is.", self.root / "done" / "task-one"))
        self.assertEqual(result.files, [("sub/voice.mp3", str(result.folder / "out/sub/voice.mp3"), 10)])
        self.assertEqual([name for name, _, _ in result.inputs], ["script.txt"])

    def test_a_task_that_is_gone(self):
        result = tasks.Result(self.muse, "task-none")
        self.assertEqual((result.status, result.folder, result.text, result.files, result.inputs), ("gone", None, "", [], []))

    def test_nothing_is_read_through_a_symlink(self):
        folder = self.put_task("muse-2", "task-one", where="done")
        (folder / "out").mkdir()
        victim = self.file("private.txt", b"private")
        os.symlink(victim, folder / "result.md")
        os.symlink(victim, folder / "out" / "planted")
        result = tasks.Result(self.muse, "task-one")
        self.assertEqual((result.status, result.text, result.files), ("done", "", []))


if __name__ == "__main__":
    unittest.main()
