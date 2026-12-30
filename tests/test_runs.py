"""The run rules' tests: when a run is going or over, wake back-off, run limit, deadlines, cancel, and settling.

    python3 -m unittest discover -s tests -v
"""
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from support import AccountTestCase, config, paths, runs

BASE = datetime(2026, 1, 15, 6, 0, 0, tzinfo=timezone.utc)
T0 = BASE.timestamp()


def at(offset_seconds):
    return BASE + timedelta(seconds=offset_seconds)


def iso_at(offset_seconds):
    return config.iso(at(offset_seconds))


class RunsCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.set_up("muse-2")
        self.root = self.account("muse-2").root

    def make_task(self, task_id="task-one", where="claimed", deadline=None, mtime=T0):
        header = f"---\nid: {task_id}\n"
        if deadline is not None:
            header += f"deadline: {deadline}\n"
        header += "---\n\nDo the work.\n"
        folder = self.put_task("muse-2", task_id, text=header, where=where)
        os.utime(folder / "task.md", (mtime, mtime))
        return folder

    def write_runs(self, folder, entries):
        """Write `runs` lines from [(offset_seconds, word), ...]."""
        lines = [f"{iso_at(offset)} {word}" for offset, word in entries]
        (folder / "runs").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def touch(self, folder, offset_seconds):
        stamp = T0 + offset_seconds
        os.utime(folder / "task.md", (stamp, stamp))


class StateRuleTests(RunsCase):
    def test_working_starting_and_over(self):
        folder = self.make_task(mtime=T0)
        # No runs file yet: neither working nor starting.
        state = runs.Runs(folder)
        self.assertEqual((state.wakes, state.count, state.unanswered), (0, 0, 0))
        self.assertFalse(state.working(T0))
        self.assertFalse(state.starting(T0))
        self.assertFalse(state.resting(T0))

        # Woken at T0: starting until T0 + START_LIMIT (300s), not working.
        self.write_runs(folder, [(0, "woken")])
        state = runs.Runs(folder)
        self.assertEqual((state.wakes, state.count, state.unanswered), (1, 0, 1))
        self.assertTrue(state.starting(T0))
        self.assertTrue(state.starting(T0 + runs.START_LIMIT - 1))
        self.assertFalse(state.starting(T0 + runs.START_LIMIT))
        self.assertFalse(state.working(T0 + 10))

        # Started at T0 + 10: working until RUN_OVER (660s) after the start.
        self.write_runs(folder, [(0, "woken"), (10, "started")])
        state = runs.Runs(folder)
        self.assertEqual((state.wakes, state.count, state.unanswered), (1, 1, 0))
        self.assertFalse(state.starting(T0 + 10))
        self.assertTrue(state.working(T0 + 10))
        self.assertTrue(state.working(T0 + 10 + runs.RUN_OVER - 1))
        self.assertFalse(state.working(T0 + 10 + runs.RUN_OVER))

    def test_a_script_that_a_run_left_behind_does_not_keep_the_run_going(self):
        """Muse cut the run off, and a loop that it started in the background still calls `gate touch` every minute."""
        folder = self.make_task(deadline=iso_at(3000))
        self.write_runs(folder, [(0, "woken"), (0, "started")])
        self.touch(folder, runs.RUN_OVER - 1)
        with mock.patch.object(config, "now_utc", return_value=at(runs.RUN_OVER)):
            self.assertEqual(runs.next_run(self.root, T0 + runs.RUN_OVER), ("task-one", 2))
        self.touch(folder, 3000)
        runs.settle(self.root, T0 + 3000)
        self.assertEqual((self.root / "failed" / "task-one" / "status").read_text(), "failed\n")

    def test_a_time_from_a_clock_that_was_wrong_holds_nothing_up(self):
        """The clock was a year ahead when these lines were written, and has been set right since."""
        year = 365 * 86400
        for entries in ([(year, "woken")], [(year, "woken"), (year, "started")], [(year, "woken")] * 3):
            with self.subTest(entries=len(entries)):
                folder = self.make_task(f"task-{len(entries)}")
                self.write_runs(folder, entries)
                state = runs.Runs(folder)
                self.assertEqual((state.working(T0), state.starting(T0), state.resting(T0)), (False, False, False))
                with mock.patch.object(config, "now_utc", return_value=BASE):
                    self.assertEqual(runs.next_run(self.root, T0), (f"task-{len(entries)}", state.wakes + 1))
                runs.end(self.root, "claimed", folder.name, "failed", "the test is over")

        # A clock that went back by a few seconds changes nothing: the run that has just started keeps the task.
        folder = self.make_task("task-near")
        self.write_runs(folder, [(0, "woken"), (0, "started")])
        self.assertTrue(runs.Runs(folder).working(T0 - 5))
        self.assertTrue(runs.Runs(folder).working(T0 - runs.CLOCK_SLACK + 1))
        self.assertFalse(runs.Runs(folder).working(T0 - runs.CLOCK_SLACK))

    def test_malformed_and_oversized_runs_files_are_ignored_safely(self):
        folder = self.make_task()
        (folder / "runs").write_text(f"garbage\n{iso_at(0)} unknown\nbad-time woken\n{iso_at(5)} woken\n")
        state = runs.Runs(folder)
        self.assertEqual((state.wakes, state.count, state.unanswered, state.last), (1, 0, 1, T0 + 5))
        (folder / "runs").write_text("x" * (runs.RECORD_MAX + 1))
        state = runs.Runs(folder)
        self.assertEqual((state.wakes, state.count, state.unanswered), (0, 0, 0))

    def test_the_growing_wait_between_unanswered_wakes(self):
        folder = self.make_task()
        expected_waits = [(1, 300), (2, 600), (3, 1200), (4, 2400)]
        entries = []
        for count, wait in expected_waits:
            entries.append((count * 10, "woken"))
            self.write_runs(folder, entries)
            state = runs.Runs(folder)
            self.assertEqual(state.unanswered, count)
            self.assertTrue(state.resting(T0 + count * 10 + wait - 1))
            self.assertFalse(state.resting(T0 + count * 10 + wait))

        # In next_run: it waits while the wakes rest, and then wakes again.
        self.write_runs(folder, [(0, "woken"), (300, "woken")])
        with mock.patch.object(config, "now_utc", return_value=at(899)):
            task_id, reason = runs.next_run(self.root, T0 + 899)
        self.assertIsNone(task_id)
        self.assertEqual(reason, "the last 2 wakes were not answered: the next one waits")
        with mock.patch.object(config, "now_utc", return_value=at(900)):
            task_id, number = runs.next_run(self.root, T0 + 900)
        self.assertEqual((task_id, number), ("task-one", 3))


class OverAndSettleTests(RunsCase):
    def test_a_task_that_no_run_starts_on_is_given_up_so_that_the_next_one_gets_its_turn(self):
        """Muse is told of the task, and does not come: each wake of a new task is a new try."""
        folder = self.make_task("task-stuck")
        self.make_task("task-next", where="inbox")
        woken = [0, 300, 900, 2100]
        self.assertEqual(len(woken), runs.MAX_WAKES)
        for number, moment in enumerate(woken, 1):
            with mock.patch.object(config, "now_utc", return_value=at(moment)):
                self.assertEqual(runs.next_run(self.root, T0 + moment), ("task-stuck", number))
        self.assertIsNone(runs.why_over(folder, T0 + 4499), "the last wake may still be answered")
        with mock.patch.object(config, "now_utc", return_value=at(4500)):
            self.assertEqual(runs.next_run(self.root, T0 + 4500), ("task-next", 1))
        ended = self.root / "failed" / "task-stuck"
        self.assertEqual(((ended / "status").read_text(), (ended / "result.md").read_text()),
                         ("failed\n", "Muse did not finish this task: no run started after its last 4 wakes. Muse was woken 4 times "
                                      "and started 0 runs.\n"))

        # A run that starts in between makes the count begin again.
        folder = self.make_task("task-slow")
        self.write_runs(folder, [(0, "woken"), (300, "woken"), (900, "woken"), (910, "started 3"), (2000, "woken")])
        self.assertIsNone(runs.why_over(folder, T0 + 9000))

    def test_the_run_limit(self):
        folder = self.make_task()
        # 5 runs over -> not over yet, gets a 6th wake.
        self.write_runs(folder, [(0, "woken"), (1, "started")] * 5)
        self.touch(folder, 1)
        self.assertIsNone(runs.why_over(folder, T0 + 1000))

        # 6 runs still working -> not over while working.
        self.write_runs(folder, [(0, "woken"), (1, "started")] * runs.MAX_RUNS)
        self.touch(folder, 1)
        self.assertIsNone(runs.why_over(folder, T0 + 100))

        # 6 runs and over -> failed.
        self.assertEqual(runs.why_over(folder, T0 + 1000),
                         ("failed", f"its {runs.MAX_RUNS} runs were over before it was finished"))
        runs.settle(self.root, T0 + 1000)
        self.assertFalse(folder.exists())
        self.assertEqual((self.root / "failed" / "task-one" / "status").read_text(), "failed\n")

    def test_deadline_in_inbox_and_in_claimed(self):
        # Inbox task: not expired before deadline, expired at/after deadline.
        inbox_task = self.make_task("task-inbox", where="inbox", deadline=iso_at(100))
        runs.settle(self.root, T0 + 99)
        self.assertTrue(inbox_task.exists())
        runs.settle(self.root, T0 + 100)
        self.assertFalse(inbox_task.exists())
        self.assertEqual((self.root / "failed" / "task-inbox" / "status").read_text(), "expired\n")
        self.assertIn("its deadline passed before Muse could start it",
                      (self.root / "failed" / "task-inbox" / "result.md").read_text())

        # Claimed task: stays while working even past deadline, fails once run is over.
        claimed = self.make_task("task-claimed", where="claimed", deadline=iso_at(100))
        self.write_runs(claimed, [(0, "woken"), (0, "started")])
        self.touch(claimed, 0)
        runs.settle(self.root, T0 + 200)
        self.assertTrue(claimed.exists(), "still working: do not cut it off")
        runs.settle(self.root, T0 + runs.RUN_OVER)
        self.assertFalse(claimed.exists())
        self.assertEqual((self.root / "failed" / "task-claimed" / "status").read_text(), "failed\n")
        self.assertIn("its deadline passed before it was finished",
                      (self.root / "failed" / "task-claimed" / "result.md").read_text())

        # Claimed task with no deadline never expires.
        no_due = self.make_task("task-open", where="claimed", deadline=None)
        self.write_runs(no_due, [(0, "woken"), (0, "started")])
        self.touch(no_due, 0)
        self.assertIsNone(runs.why_over(no_due, T0 + 100000))

    def test_a_cancelled_task_whose_run_is_over_moves_to_done(self):
        folder = self.make_task("task-cancel", where="claimed")
        self.write_runs(folder, [(0, "woken"), (0, "started")])
        self.touch(folder, 0)
        (folder / "cancel").write_text("cancel requested\n")
        # While working, the cancel waits for the run.
        self.assertIsNone(runs.why_over(folder, T0 + 100))
        # Once the run is over, settle ends it as cancelled in done/.
        self.assertEqual(runs.why_over(folder, T0 + runs.RUN_OVER), ("cancelled", "it was cancelled"))
        runs.settle(self.root, T0 + runs.RUN_OVER)
        self.assertFalse(folder.exists())
        self.assertEqual((self.root / "done" / "task-cancel" / "status").read_text(), "cancelled\n")
        self.assertIn("it was cancelled", (self.root / "done" / "task-cancel" / "result.md").read_text())

    def test_what_end_writes_and_where_it_moves(self):
        folder = self.make_task("task-end", where="claimed")
        self.write_runs(folder, [(0, "woken"), (10, "started"), (800, "woken")])
        (folder / "out" / "sub").mkdir(parents=True)
        (folder / "out" / "b.txt").write_bytes(b"bb")
        (folder / "out" / "sub" / "a.txt").write_bytes(b"a")
        (folder / "cancel").write_text("cancel requested\n")
        scratch = runs.on_their_way(self.root, "task-end")
        scratch.mkdir()
        (scratch / "half-a-file").write_bytes(b"x")
        runs.end(self.root, "claimed", "task-end", "failed", "its 6 runs were over before it was finished")
        moved = self.root / "failed" / "task-end"
        self.assertFalse(folder.exists())
        self.assertEqual((moved / "status").read_text(), "failed\n")
        self.assertEqual((moved / "result.md").read_text(), "Muse did not finish this task: its 6 runs were over before it was "
                                                            "finished. Muse was woken 2 times and started 1 runs.\n")
        self.assertEqual((moved / "out" / "b.txt").read_bytes(), b"bb")
        self.assertEqual(sorted(path.name for path in moved.iterdir()), ["in", "out", "result.md", "runs", "status", "task.md"])
        self.assertFalse(scratch.exists())

        # A symlink in out/ does not stop end() from ending the task.
        bad = self.make_task("task-sym", where="claimed")
        (bad / "out").mkdir()
        os.symlink(self.home, bad / "out" / "link")
        runs.end(self.root, "claimed", "task-sym", "cancelled", "it was cancelled")
        moved_sym = self.root / "done" / "task-sym"
        self.assertIn("it was cancelled", (moved_sym / "result.md").read_text())


class NextRunAndStartTests(RunsCase):
    def test_one_task_at_a_time_and_oldest_first(self):
        self.assertEqual(runs.next_run(self.root, T0), (None, "no task is waiting"))
        # Three waiting tasks: oldest mtime first, then id on a tie.
        self.make_task("task-b", where="inbox", mtime=T0 - 20)
        self.make_task("task-c", where="inbox", mtime=T0 - 30)
        self.make_task("task-a", where="inbox", mtime=T0 - 30)
        with mock.patch.object(config, "now_utc", return_value=BASE):
            self.assertEqual(runs.next_run(self.root, T0), ("task-a", 1))
        self.assertTrue((self.root / "claimed" / "task-a").is_dir())
        self.assertFalse((self.root / "inbox" / "task-a").exists())

        # While task-a is starting, task-c and task-b wait.
        self.assertEqual(runs.next_run(self.root, T0 + 10), (None, "a task is being worked on"))

        # Start task-a: still working, other tasks wait.
        with mock.patch.object(config, "now_utc", return_value=at(20)):
            run_no, cut = runs.start(self.root / "claimed" / "task-a", "1")
        self.assertEqual((run_no, cut), (1, T0 + 20 + runs.RUN_LIMIT - 60))
        self.touch(self.root / "claimed" / "task-a", 20)
        self.assertEqual(runs.next_run(self.root, T0 + 300), (None, "a task is being worked on"))

        # Once task-a's run is over, task-a itself gets wake 2 (not task-c).
        with mock.patch.object(config, "now_utc", return_value=at(1000)):
            self.assertEqual(runs.next_run(self.root, T0 + 1000), ("task-a", 2))

        # Cancel task-a and let the wake expire: settle ends task-a, and task-c (oldest remaining) runs next.
        (self.root / "claimed" / "task-a" / "cancel").write_text("")
        with mock.patch.object(config, "now_utc", return_value=at(1300)):
            self.assertEqual(runs.next_run(self.root, T0 + 1300), ("task-c", 1))
        self.assertTrue((self.root / "done" / "task-a").is_dir())

    def test_a_used_up_allowance_stops_only_the_task_that_has_not_begun(self):
        self.assertEqual(runs.next_run(self.root, T0, used_up=True), (None, "no task is waiting"))
        self.make_task("task-b", where="inbox")
        self.assertEqual(runs.next_run(self.root, T0, used_up=True), (None, "the weekly allowance is used up, so the next task waits"))
        self.assertTrue((self.root / "inbox" / "task-b").is_dir())

        begun = self.make_task("task-a")
        self.write_runs(begun, [(-1000, "woken"), (-990, "started 1")])
        with mock.patch.object(config, "now_utc", return_value=BASE):
            self.assertEqual(runs.next_run(self.root, T0, used_up=True), ("task-a", 2))
        self.assertTrue((self.root / "inbox" / "task-b").is_dir())

    def start_at(self, folder, offset_seconds, number):
        with mock.patch.object(config, "now_utc", return_value=at(offset_seconds)):
            return runs.start(folder, number)

    def assertNotOpenTo(self, folder, *numbers):
        for number in numbers:
            with self.subTest(number=number), self.assertRaisesRegex(paths.Refused, "another run has this task: end yours"):
                runs.start(folder, number)

    def test_the_first_run_to_ask_gets_the_task(self):
        """Muse took so long to start the run of wake 1 that a second one was woken."""
        for first, other in (("1", "2"), ("2", "1")):
            with self.subTest(first=first):
                folder = self.make_task(f"task-{first}")
                self.write_runs(folder, [(0, "woken"), (300, "woken")])
                self.assertNotOpenTo(folder, "3", "0", "02", "two", "")
                answer = self.start_at(folder, 310, first)
                self.assertEqual(answer, (1, T0 + 310 + runs.RUN_LIMIT - 60))
                record = (folder / "runs").read_text()
                self.assertEqual(record.splitlines()[2:], [f"{iso_at(310)} started {first}"])

                # It may ask again, for an answer that was lost: that adds no run. The other one never gets the task.
                self.assertEqual(self.start_at(folder, 350, first), answer)
                self.assertNotOpenTo(folder, other)
                self.assertEqual((folder / "runs").read_text(), record)

    def test_a_run_from_an_earlier_wake_is_refused(self):
        folder = self.make_task()
        self.write_runs(folder, [(0, "woken"), (300, "woken"), (310, "started 1"), (1000, "woken")])
        self.assertNotOpenTo(folder, "1", "2")
        self.assertEqual(self.start_at(folder, 1010, "3"), (2, T0 + 1010 + runs.RUN_LIMIT - 60))

    def test_a_start_without_a_number_answers_the_last_wake(self):
        """So wrote an earlier version of this program."""
        folder = self.make_task()
        self.write_runs(folder, [(0, "woken"), (180, "woken"), (200, "started")])
        self.assertNotOpenTo(folder, "1", "")
        self.assertEqual(self.start_at(folder, 250, "2"), (1, T0 + 200 + runs.RUN_LIMIT - 60))

    def test_nobody_claims_a_task_for_which_nobody_was_woken(self):
        folder = self.make_task()
        self.assertNotOpenTo(folder, "0", "1", "")
        self.assertFalse((folder / "runs").exists())

    def test_a_task_that_disappears_in_the_middle(self):
        # In waiting(): a task whose task.md disappears is skipped.
        vanishing = self.make_task("task-gone", where="inbox", mtime=T0 - 10)
        self.make_task("task-stay", where="inbox", mtime=T0)
        (vanishing / "task.md").unlink()
        self.assertEqual(runs.waiting(self.root), ["task-stay"])

        # In settle(): an OSError on one task does not stop settling another.
        self.make_task("task-a", where="inbox", deadline=iso_at(10))
        self.make_task("task-b", where="inbox", deadline=iso_at(10))
        real_end = runs.end
        calls = []

        def flaky_end(root, place, task_id, status, reason):
            calls.append(task_id)
            if task_id == "task-a":
                raise FileNotFoundError("taken back")
            return real_end(root, place, task_id, status, reason)

        with mock.patch.object(runs, "end", flaky_end):
            runs.settle(self.root, T0 + 100)
        self.assertEqual(calls, ["task-a", "task-b"])
        self.assertTrue((self.root / "failed" / "task-b").is_dir())


if __name__ == "__main__":
    unittest.main()
