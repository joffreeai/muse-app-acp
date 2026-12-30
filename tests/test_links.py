"""Markdown links to files: which ones name something on this computer, and how one is written.

    python3 -m unittest discover -s tests -v
"""
import os
import time
import unittest

from support import HOSTS, AccountTestCase, links, system


class LinksCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.home / "project"
        self.uri = self.project.as_uri()
        for name in ("logo.png", "my logo.png", "a(1).png", "100%.txt", "sub/deep.txt", "講稿.txt", "notes.md"):
            self.file(f"project/{name}")

    def found(self, text):
        """The paths that a text's links name: short when they lie in the project."""
        return [os.path.relpath(link.path, self.project) if link.path.startswith(str(self.project)) else link.path
                for link in links.find(text, self.project)]


class FindTests(LinksCase):
    def test_links_to_files_that_are_here(self):
        cases = {
            "[a](logo.png)": "logo.png",
            "[a](./logo.png)": "logo.png",
            "see [the logo](logo.png), please": "logo.png",
            "![a](logo.png)": "logo.png",
            "[a](my%20logo.png)": "my logo.png",
            "[a](<my logo.png>)": "my logo.png",
            "[a](my logo.png)": "my logo.png",
            "[a](a(1).png)": "a(1).png",
            "[a](a\\(1\\).png)": "a(1).png",
            "[a](<a(1).png>)": "a(1).png",
            "[a](100%.txt)": "100%.txt",
            "[a](100%25.txt)": "100%.txt",
            "[a](%E8%AC%9B%E7%A8%BF.txt)": "講稿.txt",
            "[a](講稿.txt)": "講稿.txt",
            "[a](sub)": "sub",
            "[a](sub/)": "sub",
            "[a](sub/../logo.png)": "logo.png",
            '[a](logo.png "The logo")': "logo.png",
            "[a](<my logo.png> 'The logo')": "my logo.png",
            "[a](notes.md#part)": "notes.md",
            "[a](notes.md:12)": "notes.md",
            "[a](notes.md:12:3)": "notes.md",
            "[a [b] c](logo.png)": "logo.png",
            "[a\\]](logo.png)": "logo.png",
            f"[a]({self.project}/logo.png)": "logo.png",
            f"[a]({self.uri}/my%20logo.png)": "my logo.png",
            f"[a]({self.uri.replace('file://', 'file://localhost')}/logo.png)": "logo.png",
            f"[a]({self.project.as_posix()}/logo.png)": "logo.png",
            "[a](~/project/logo.png)": "logo.png",
            "1. `code` and [a](logo.png)": "logo.png",
            "a ` b [a](logo.png)": "logo.png",
            "```code``` [a](logo.png)": "logo.png",
            "```code``` is no block\n[a](logo.png)": "logo.png",
            "\\`[a](logo.png)`": "logo.png",
            "`a\\` [a](logo.png) `": "logo.png",
            "[b](two\nlines) [a](logo.png)": "logo.png",
            "[b [a](logo.png)": "logo.png",
        }
        for text, name in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [name])

    def test_what_is_no_link_to_a_file_here(self):
        for text in ("[a](https://example.com/logo.png)", "[a](mailto:x)", "[a](//example.com/x)", "[a](#part)", "[a](?x=1)", "[a]()",
                     "[a](nothing-here.txt)", "[a](/docs/start)", "[a](/nothing)", "[a](file://other-host/etc/hosts)", "[a](file://other-host/C:/Windows/win.ini)", "`[a](logo.png)`",
                     "```\n[a](logo.png)\n```", "```md\n[a](logo.png)", "~~~\n[a](logo.png)\n~~~", "``[a](logo.png) ` x``", "[a] (logo.png)",
                     "logo.png", "[a](\x00)"):
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [])

    def test_a_piece_of_code_ends_with_its_paragraph(self):
        for text in ("# `a\n[b](logo.png)`", "a `b\n# [c](logo.png)`", "- `a\n- [b](logo.png)`", "> `a\n\n> [b](logo.png)`", "1. `a\n2. [b](logo.png)`",
                     "| `a |\n| [b](logo.png)` |", "`a\n---\n[b](logo.png)`", "`a\n\n[b](logo.png)`", "- ```\n[b](logo.png)```", "`a\n<b>\n[c](logo.png)`"):
            with self.subTest(text=text):
                self.assertEqual(self.found(text), ["logo.png"])
        self.assertEqual(self.found("`a\n[b](logo.png)`"), [], "two lines of one paragraph")

    def test_a_block_of_code_in_a_list_and_where_it_ends(self):
        self.assertEqual(self.found("1. a\n\n   ```\n   [a](logo.png)\n\n   [b](logo.png)\n   ```\n   [c](notes.md)"), ["notes.md"])
        self.assertEqual(self.found("  ```\n  [a](logo.png)\n```\n[c](notes.md)"), ["notes.md"])
        self.assertEqual(self.found("- a\n  ```\n  [a](logo.png)\n[c](notes.md)"), ["notes.md"], "the item is over, and its code with it")

    def test_a_path_that_can_only_be_one_of_this_computer_is_given_back_though_nothing_is_there(self):
        gone = str(self.home / "project" / "gone.txt")
        for text in (f"[a]({gone})", "[a](~/project/gone.txt)", f"[a]({self.uri}/gone.txt)"):
            with self.subTest(text=text):
                self.assertEqual(self.found(text), ["gone.txt"])

    def test_several_links_and_where_their_targets_stand(self):
        text = "[a](logo.png) `[x](logo.png)` ![b](<my logo.png>) [c](https://example.com)"
        found = links.find(text, self.project)
        self.assertEqual([(text[link.start:link.end], link.embedded) for link in found], [("logo.png", False), ("<my logo.png>", True)])

    def test_a_link_is_looked_up_in_each_folder(self):
        text = "[a](deep.txt) [b](logo.png)"
        self.assertEqual([os.path.basename(link.path) for link in links.find(text, self.project, self.project / "sub")],
                         ["deep.txt", "logo.png"])

    def test_a_long_text_takes_no_time(self):
        """Muse's report is up to 1 MiB of anything."""
        size = 1 << 20
        cases = ("[", "`", "[[](", "[a](", "`a\n", "```\n", "(", "[a](b", "\\", "![", "[a]" * 3 + "(", "~~~", "[`", "<", "a b ", "[a](<", "/a ", '"/a',
                 "\\`", " ", "- ", "- `\n", "> ", "=", "= ", "#", "1. ", " ```\n", "[a](b](")
        for piece in cases:
            with self.subTest(piece=piece):
                text = piece * (size // len(piece))
                started = time.process_time()
                links.find(text, self.project)
                links.named_files(text)
                self.assertLess(time.process_time() - started, 20)


class NamedFilesTests(LinksCase):
    def test_files_named_by_their_path_alone(self):
        path = f"{self.project}/logo.png"
        spaced = f"{self.project}/my logo.png"
        for text, found in ((f"Use {path}.", [path]), (f"Use {path}, and {path}:12", [path]), (f"`{spaced}`", [spaced]), (f'"{spaced}"', [spaced]),
                            ("~/project/logo.png", ["~/project/logo.png"]), (f"({path})", []), (f"[a]({path})", []),
                            (f"https://example.com{path}", []), (f"{self.project}", []), ("logo.png", []), ("/nothing/here", [])):
            with self.subTest(text=text):
                self.assertEqual(links.named_files(text), found)


class WriteTests(LinksCase):
    def test_a_target_that_is_written_is_found_again(self):
        names = ("plain.txt", "with space.txt", "a(1).txt", "a((1.txt", "100%.txt", "50%20.txt", "<b>.txt", "back\\slash.txt", "講稿 二.txt",
                 "tab\there.txt", "new\nline.txt", "#1.txt", "q?.txt", "a:12", "é ü.txt")
        for name in filter(system.is_name, names):
            with self.subTest(name=name):
                path = self.file(f"project/{name}")
                self.assertEqual(self.found(f"see [x]({links.target_for(path)}) and more"), [name])

    def test_labels(self):
        self.assertEqual(links.label_for("a_b*[c]`d`<e>\\\n講稿.txt"), "a\\_b\\*\\[c\\]\\`d\\`\\<e\\>\\\\?講稿.txt")


if __name__ == "__main__":
    unittest.main()
