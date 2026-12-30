"""The report's tests: Muse's words with links that open here, and the files that it did not show.

    python3 -m unittest discover -s tests -v
"""
import os
import unittest
from unittest import mock

from support import HOSTS, AccountTestCase, links, report, tasks


class ReportCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.muse = self.set_up("muse-2")
        self.folder = self.muse.root / "done" / "task-one"

    def write(self, text, *files, status="done", notes=()):
        """The report on a task that ended with this text and these output files."""
        for name in files:
            self.file(f"muse-tasks/muse-2/done/task-one/out/{name}", "x" * 10)
        self.folder.mkdir(exist_ok=True)
        (self.folder / "result.md").write_bytes(text.encode("utf-8"))
        (self.folder / "status").write_text(status)
        return report.write(tasks.Result(self.muse, "task-one"), notes)

    def out(self, name):
        return f"{self.folder.as_posix()}/out/{name}"


class ReportTests(ReportCase):
    def test_a_text_alone(self):
        self.assertEqual(self.write("\n# Done\n\nIt is 42.\n"), "# Done\n\nIt is 42.")

    def test_links_to_the_files_open_here(self):
        text = self.write("I made [the notes](out/notes.txt), [the data](sub/data.csv) and ![the logo](<out/my logo.png>).",
                          "notes.txt", "sub/data.csv", "my logo.png")
        self.assertEqual(text, f"I made [the notes]({self.out('notes.txt')}), [the data]({self.out('sub/data.csv')}) and "
                               f"![the logo](<{self.out('my logo.png')}>).")

    def test_the_files_that_the_text_does_not_show_come_after_it(self):
        text = self.write("I made `out/notes.txt` and [a logo](out/logo.png).", "notes.txt", "logo.png", "voice_1.mp3")
        self.assertEqual(text, "\n\n".join([
            f"I made `out/notes.txt` and [a logo]({self.out('logo.png')}).",
            f"![logo.png]({self.out('logo.png')})",
            f"![voice\\_1.mp3]({self.out('voice_1.mp3')})",
            f"- [notes.txt]({self.out('notes.txt')}) (10 bytes)"]))

    def test_no_text_at_all(self):
        self.assertEqual(self.write("", "a.txt"), f"- [a.txt]({self.out('a.txt')}) (10 bytes)")

    def test_many_files(self):
        names = [f"p{number:02}.png" for number in range(60)]
        text = self.write("Pictures.", *names)
        self.assertNotIn("![", text, "too many to show them all")
        lines = text.splitlines()
        self.assertEqual(lines[2], f"- [p00.png]({self.out('p00.png')}) (10 bytes)")
        self.assertEqual(lines[-1], f"- and 10 more in [the folder]({self.folder.as_posix()}/out)")
        self.assertEqual(len(lines), 53)

    def test_links_to_the_web_and_in_code_stay_as_they_are(self):
        text = "[web](https://example.com/a.png) ![b](<HTTP://example.com/b>) [me](mailto:you@example.com) [up](#top) `[a](out/a.txt)`"
        self.assertEqual(self.write(text), text)

    def test_a_link_that_leads_anywhere_else_becomes_text(self):
        """Muse reads web pages, and its report may repeat what one of them wants you to open. And a link to a file that did
        not come would open the project's own file of that name."""
        self.file("private.txt")
        self.file("muse-tasks/muse-2/gate.log")
        for target in (f"{self.home}/private.txt", f"{self.home.as_uri()}/private.txt", "../../gate.log", "~/private.txt", "README.md",
                       "out/none.txt", "<out/no ne.txt>", HOSTS, "vscode://file/etc/hosts", "//example.com/a", "javascript:x"):
            with self.subTest(target=target):
                self.assertEqual(self.write(f"See [this]({target}), [a](out/a.txt) and ![that]({target}).", "a.txt"),
                                 f"See [this] ({target}), [a]({self.out('a.txt')}) and ![that] ({target}).")

    def test_what_another_program_could_take_for_such_a_link_becomes_text_too(self):
        """Programs read Markdown in their own ways. What can't be read as a link here is no reason to let it stand."""
        for text in ("[a](\n/etc/hosts)", f"[{'a' * 1001}](/etc/hosts)", "[a](/etc/(((hosts))))", "[a](/etc/hosts", "[z [a](b](/etc/hosts))",
                     "[z [a](https://example.com/ b](/etc/hosts))", "\\`[a](/etc/hosts)`", "```a``` [b](/etc/hosts)", "# `a\n[b](/etc/hosts)`"):
            with self.subTest(text=text[:60]):
                self.assertEqual(self.write(text), text.replace("](", "] ("))

    def test_a_report_with_more_links_than_are_read(self):
        with mock.patch.object(links, "LINKS_MAX", 2):
            self.assertEqual(self.write(f"[a]({HOSTS}) [b](https://example.com) [c]({HOSTS})", "a.txt"),
                             f"[a] ({HOSTS}) [b] (https://example.com) [c] ({HOSTS})\n\n- [a.txt]({self.out('a.txt')}) (10 bytes)")
            self.assertEqual(self.write(f"[a]({HOSTS}) [b](https://example.com)"), f"[a] ({HOSTS}) [b](https://example.com)\n\n"
                             f"- [a.txt]({self.out('a.txt')}) (10 bytes)")

    def test_control_characters_go_and_other_characters_stay(self):
        self.assertEqual(self.write("a\x1b[31mred\x00\x07\r\nb\tc　d \U0001F469‍\U0001F4BB"),
                         "a[31mred\nb\tc　d \U0001F469‍\U0001F4BB")

    def test_a_long_report_is_cut_and_says_where_the_whole_of_it_is(self):
        with mock.patch.object(report, "TEXT_MAX", 10):
            self.assertEqual(self.write("0123456789abc"), "0123456789\n\n(The report is long. The whole of it is in "
                                                         f"[result.md]({self.folder.as_posix()}/result.md).)")

    def test_how_it_ended_and_the_notes(self):
        self.assertEqual(self.write("I need the font.", status="blocked", notes=["one.", "two."]),
                         "Muse is blocked: the task needs something that it does not have.\n\nI need the font.\n\nNote: one.\n\nNote: two.")
        self.assertEqual(self.write("Why.", status="cancelled"), "The task was cancelled.\n\nWhy.")

    def test_a_link_through_a_symlink_is_no_link_to_a_file_of_the_task(self):
        (self.folder / "out").mkdir(parents=True)
        os.symlink(self.file("private.txt"), self.folder / "out" / "planted.txt")
        self.assertEqual(self.write("[a](out/planted.txt)"), "[a] (out/planted.txt)")


if __name__ == "__main__":
    unittest.main()
