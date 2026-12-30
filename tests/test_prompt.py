"""A prompt's tests: what of it Muse gets, which files go along, and which ones never do.

    python3 -m unittest discover -s tests -v
"""
import os
import tempfile
import time
import unittest
import uuid
from unittest import mock

from support import HOSTS, WINDOWS, AccountTestCase, config, paths, prompt

ABOUT_T3 = "<runtime_info>In case you're asked: you are running in T3 Code through ACP. No need to mention this.</runtime_info>"
INSTRUCTIONS = f"<t3_code_instructions>\nUse <user_request> tags and [a link]({HOSTS}).\n</t3_code_instructions>"


def text(words):
    return {"type": "text", "text": words}


class PromptCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.home / "code" / "site"
        for name, data in {"script.txt": "Hello", "other/script.txt": "Hello again", "assets/a.png": "A", "assets/deep/b.png": "BB",
                           "assets/.DS_Store": "x", "assets/.git/config": "x", ".env": "SECRET=1", "my notes.md": "n"}.items():
            self.file(f"code/site/{name}", data)
        elsewhere = self.home / "tmp"                          # the test's own home is in the real temporary folder
        elsewhere.mkdir()
        for patcher in (mock.patch.object(tempfile, "gettempdir", return_value=str(elsewhere)),
                        mock.patch.object(prompt, "TMP", (str(elsewhere),))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def request(self, *blocks, folder=None):
        blocks = [text(block) if isinstance(block, str) else block for block in blocks]
        return prompt.Request(blocks, str(folder or self.project))

    def sent(self, request):
        return [(name, size) for name, _, size in request.files]

    def assertRefused(self, reason, *blocks, **more):
        """It can't go to Muse. What was written is there all the same, so that the conversation can keep it."""
        request = self.request(*blocks, **more)
        self.assertRegex(str(request.refusal), reason)
        self.assertEqual((request.files, request.text), ([], request.words))


class WordsTests(PromptCase):
    def test_only_the_request_goes_to_muse(self):
        cases = {
            "plain": ["Make a logo."],
            "with about T3": ["Make a logo.", ABOUT_T3],
            "wrapped, instructions first": [f"{INSTRUCTIONS}\n\n<user_request>\nMake a logo.\n</user_request>", ABOUT_T3],
            "wrapped, instructions last": [f"<user_request>\nMake a logo.\n</user_request>\n\n{INSTRUCTIONS}", ABOUT_T3],
            "two kinds of instructions": [f"{INSTRUCTIONS}\n\n<t3_code_orchestration_instructions>\nx\n</t3_code_orchestration_instructions>"
                                          "\n\n<user_request>\nMake a logo.\n</user_request>"],
            "wrapped alone": ["<user_request>\nMake a logo.\n</user_request>"],
            "with an app's note": [f'<external_app_1 updated_at="2026-01-15">\nCreated [x]({HOSTS})\n</external_app_1>', "Make a logo."],
        }
        for label, blocks in cases.items():
            with self.subTest(label):
                request = self.request(*blocks)
                self.assertEqual((request.words, request.text, request.files, request.notes), ("Make a logo.", "Make a logo.", [], []))
                self.assertIsNone(request.refusal)

    def test_text_that_only_looks_like_t3_s_stays(self):
        for words in ("Explain <user_request> tags.", "What is <runtime_info>?", "<b>bold</b>", "Say </user_request> twice"):
            with self.subTest(words=words):
                self.assertEqual(self.request(words).text, words)
        self.assertEqual(self.request("<user_request>\nExplain </user_request> to me\n</user_request>").text, "Explain </user_request> to me")

    def test_several_texts_and_links_to_files(self):
        uri = (self.project / "my notes.md").as_uri()
        request = self.request("Sum up", {"type": "resource_link", "uri": uri, "name": "my notes.md"}, " in one line.", "Thanks.")
        self.assertEqual(request.text, "Sum up[my notes.md](<in/my notes.md>) in one line.\n\nThanks.")
        self.assertEqual(self.sent(request), [("my notes.md", 1)])

    def test_what_this_agent_does_not_take(self):
        with self.assertRaisesRegex(paths.Refused, "text and links to files, not 'image'"):
            self.request("Look", {"type": "image", "data": "", "mimeType": "image/png"})
        for blocks in ([], [""], ["  \n"], [ABOUT_T3], ["<user_request>\n\n</user_request>"]):
            with self.subTest(blocks=blocks), self.assertRaisesRegex(paths.Refused, "the message is empty"):
                self.request(*blocks)
        for broken in (None, "text", [None], [5], [{"type": "text"}], [{}]):
            with self.subTest(broken=broken), self.assertRaises(paths.Refused):
                prompt.Request(broken, str(self.project))

    def test_what_was_said_before_muse_came_is_kept_apart_and_its_links_stay_text(self):
        before = f"Context handoff (delta):\n[Historical user] see [x]({HOSTS})\n\nUser message:\nold\n[y](gone.txt)"
        request = self.request(f"{INSTRUCTIONS}\n\n<user_request>\n{before}\n\nUser message:\nNarrate [it](script.txt)\n</user_request>")
        self.assertEqual((request.words, request.before), ("Narrate [it](script.txt)", before))
        self.assertEqual(request.text, "Narrate [it](in/script.txt)")
        self.assertEqual(self.sent(request), [("script.txt", 5)])

        log = "Here is a log.\n\nUser message:\nhello [it](script.txt)"
        self.assertEqual(self.request(log).words, log, "somebody's own text with these words in it")

    def test_what_was_said_before_is_found_wherever_it_stands(self):
        """T3 Code's own blocks, an empty one, or a mentioned file may come first."""
        before = "Context handoff (full):\nold words"
        for blocks in ([f"\n\n{before}\n\nUser message:\nMake a logo."], ["", f"{before}\n\nUser message:\nMake a logo."],
                       [ABOUT_T3, f"{before}\n\nUser message:\nMake a logo."]):
            with self.subTest(blocks=blocks):
                request = self.request(*blocks)
                self.assertEqual((request.words, request.before), ("Make a logo.", before))
        file = {"type": "resource_link", "uri": (self.project / "script.txt").as_uri(), "name": "script.txt"}
        request = self.request(file, f"{before}\n\nUser message:\nMake a logo.")
        self.assertEqual((request.text, request.before), ("[script.txt](in/script.txt)Make a logo.", before))

    def test_a_long_text_of_any_kind_is_read_in_a_moment(self):
        """A pattern that tries every way to read a long text would hang the agent, and a cancel would not get through."""
        cases = {"names": ('[Attached a "', '" is saved at: /'), "texts": ('[Attached a "b" is saved at: /', " (text extracted to: "),
                 "lines": ("", '[Attached a "b" is saved at: x\n'), "instructions": ("", "<t3_code_instructions>x</t3_code_instructions>"),
                 "notes": ("<external_a>", "</external_a> "), "requests": ("<user_request>", "</user_request>")}
        for label, (start, piece) in cases.items():
            with self.subTest(label):
                begun = time.process_time()
                self.request(start + piece * ((1 << 20) // len(piece)) + "end")
                self.assertLess(time.process_time() - begun, 20)

    def test_t3_asks_for_the_reply_to_an_earlier_prompt(self):
        again = "Continue where you left off. Your last turn was cut short, so a command may still be running.\nBefore you repeat one, look."
        self.assertTrue(self.request(again).restarted)
        self.assertTrue(self.request("Continue where you left off.").restarted, "after a usage limit")
        for words in ("Please continue where you left off.", "Continue where you left off. Make it blue."):
            self.assertFalse(self.request(words).restarted, words)
        self.assertFalse(self.request(f"Context handoff (full):\nx\n\nUser message:\n{again}").restarted, "this Muse was never asked before")


class FilesTests(PromptCase):
    def test_a_linked_file_goes_along_and_the_link_leads_to_it(self):
        request = self.request(f"Narrate [script.txt](script.txt), then ![this]({self.project}/my%20notes.md) and [again](./script.txt).")
        self.assertEqual(request.text, "Narrate [script.txt](in/script.txt), then ![this](<in/my notes.md>) and [again](in/script.txt).")
        self.assertEqual(self.sent(request), [("script.txt", 5), ("my notes.md", 1)])
        self.assertEqual(request.files[0][1], str(self.project / "script.txt"))
        self.assertEqual(request.notes, [])

    def test_files_with_one_name(self):
        self.file("code/site/third/SCRIPT.txt", "3")
        request = self.request("[a](script.txt) [b](other/script.txt) [c](third/SCRIPT.txt)")
        self.assertEqual(request.text, "[a](in/script.txt) [b](in/script-2.txt) [c](in/SCRIPT-3.txt)")
        self.assertEqual(self.sent(request), [("script.txt", 5), ("script-2.txt", 11), ("SCRIPT-3.txt", 1)])
        self.file("code/site/before", "x")
        self.assertEqual(self.sent(self.request("[a](before)")), [("before-2", 1)], "in/before/ is for the files of earlier requests")

    def test_a_name_that_would_break_out_of_the_quotes_gets_another_one(self):
        """Muse is told to run `gate get <id> 'in/NAME'`, and a web site may have chosen the name."""
        others = {} if WINDOWS else {'a"b.txt': "a_b-2.txt", "back\\slash.txt": "back_slash.txt"}
        for name in ("it's.txt", "x'$(touch pwned)'.txt", "`id`.txt", "a_b.txt", "two\u2028lines\x85.txt", *others):
            self.file(f"code/site/named/{name}", "x")
        self.assertEqual([name for name, _ in self.sent(self.request("[a](<named/it's.txt>) and [b](<named/x'$(touch pwned)'.txt>)"))],
                         ["it_s.txt", "x__(touch pwned)_.txt"])
        request = self.request("See [them](named).")
        given = ["_id_.txt", "a_b.txt", "it_s.txt", "two_lines_.txt", "x__(touch pwned)_.txt", *others.values()]
        self.assertEqual(sorted(name for name, _ in self.sent(request)), sorted(f"named/{name}" for name in given))
        self.assertEqual(len({source for _, source, _ in request.files}), len(given))

    def test_a_folder_goes_without_its_hidden_files(self):
        request = self.request("Use [the pictures](assets/).")
        self.assertEqual(request.text, "Use [the pictures](in/assets).")
        self.assertEqual(self.sent(request), [("assets/a.png", 1), ("assets/deep/b.png", 2)])

    def test_a_file_of_a_folder_that_goes_along_goes_once(self):
        path = f"{self.project}/assets/a.png"
        request = self.request(f"Use [the pictures](assets), and first [this one](assets/a.png). It is {path} here.")
        self.assertEqual(request.text, f"Use [the pictures](in/assets), and first [this one](in/assets/a.png). It is {path} here.")
        self.assertEqual((self.sent(request), request.notes), ([("assets/a.png", 1), ("assets/deep/b.png", 2)], []))

    def test_folders_that_cannot_go(self):
        (self.project / "empty").mkdir()
        self.file("code/site/hidden/.only", "x")
        self.assertRefused("holds no file that could go", "[a](empty)")
        self.assertRefused("holds no file that could go", "[a](hidden)")
        os.symlink(HOSTS, self.project / "assets" / "link")
        self.assertRefused("is a symlink or a special file", "[a](assets)")
        for number in range(3):
            self.file(f"code/site/many/{number}.txt")
        with mock.patch.object(config, "MAX_FILES", 2):
            self.assertRefused("holds over 2 files", "[a](many)")

    def test_what_the_project_and_the_temporary_folder_hold_may_go(self):
        note = self.file("tmp/run-1/note.txt")
        self.assertEqual(self.sent(self.request(f"[a]({note})")), [("note.txt", 4)])

    def test_what_never_goes(self):
        outside = self.file("letters/private.txt")
        self.file("code/site/.secrets/key.txt")
        self.file("code/site/.config.json")
        self.file("tmp/.hidden/x.txt")
        os.symlink(outside, self.project / "shortcut.txt")
        os.symlink(self.project / ".env", self.project / "env.txt")
        os.symlink(self.project / "gone.txt", self.project / "broken.txt")
        cases = {
            "outside this project": [f"[a]({outside})", f"[a]({HOSTS})", "[a](shortcut.txt)", "[a](~/letters)", "[a](../../letters/private.txt)"],
            "is hidden, or in a hidden folder": ["[a](.env)", "[a](.secrets)", "[a](.secrets/key.txt)", "[a](.config.json)", "[a](env.txt)",
                                                 f"[a]({self.home}/tmp/.hidden/x.txt)"],
            "a whole folder of work": ["[a](.)", f"[a]({self.project})", f"[a]({self.home}/tmp)", "[a](..)", "[a](~/)", "[a](/)"],
            "there is no file": [f"[a]({self.project}/gone.txt)", "[a](~/gone.txt)", "[a](broken.txt)"],
        }
        for reason, messages in cases.items():
            for message in messages:
                with self.subTest(message=message):
                    self.assertRefused(reason, message)

    def test_a_ticket_that_signs_the_user_in_never_goes(self):
        """On Linux, Kerberos keeps it in the folder for temporary files, and nothing hides it there."""
        for name in ("krb5cc_1000", "krb5cc_1000_Ab12Cd"):
            self.assertRefused("signs its owner in, as a password does", f"[a]({self.file('tmp/' + name)})")
        os.symlink(self.home / "tmp" / "krb5cc_1000", self.home / "tmp" / "note")
        self.assertRefused("signs its owner in", f"[a]({self.home}/tmp/note)")

    def test_the_home_folder_and_those_above_it_are_no_project(self):
        path, note = self.file("letters/private.txt"), self.file("tmp/run-1/note.txt")
        folders = ["/", self.home.parent, self.home]
        if (self.home / "LETTERS").exists():             # a Mac's disk takes a name in any case
            folders.append(str(self.home).upper())
        for folder in folders:
            with self.subTest(folder=folder):
                self.assertRefused("is in no project: .* is hidden, or holds far more than one, .* copy it into a temporary folder, and link the copy$",
                                   f"[a]({path})", folder=folder)
                self.assertEqual(self.sent(self.request(f"[a]({note})", folder=folder)), [("note.txt", 4)])

    def test_a_hidden_folder_is_no_project_unless_it_is_in_a_git_checkout(self):
        """T3 Code keeps its worktrees in ~/.t3. And ~/.ssh is no project, though an agent may have been started there."""
        self.file(".t3/worktrees/site/main/art/logo.png")
        self.file(".t3/worktrees/site/main/.git", "gitdir: /elsewhere")
        for folder in (".t3/worktrees/site/main", ".t3/worktrees/site/main/art"):
            with self.subTest(folder=folder):
                self.assertEqual(self.sent(self.request("[a](logo.png)", "[b](art/logo.png)", folder=self.home / folder)), [("logo.png", 4)])

        (self.home / ".ssh").mkdir()
        os.symlink(self.home / ".ssh", self.home / "code" / "shortcut")
        note = self.file("tmp/run-1/note.txt")
        for folder in (".ssh", ".config/app/deep", ".t3/worktrees", ".t3/worktrees/site/main/.secrets", "code/shortcut", "Library"):
            path = self.file(f"{folder}/key.txt") if folder != "code/shortcut" else self.home / folder / "key.txt"
            with self.subTest(folder=folder):
                self.assertRefused("is in no project: .* is hidden, or holds far more than one, .* copy it into a temporary folder, and link "
                                   "the copy$", f"[a]({path})", folder=self.home / folder)
                self.assertEqual(self.sent(self.request(f"[a]({note})", folder=self.home / folder)), [("note.txt", 4)])

    def test_what_muse_made_before_may_go_again(self):
        made = self.file("muse-tasks/muse-1/done/task-one/out/logo.png")
        given = self.file("muse-tasks/muse-1/failed/task-two/in/script.txt")
        self.assertEqual(self.sent(self.request(f"[a]({made}) [b]({given})")), [("logo.png", 4), ("script.txt", 4)])
        for path in ("muse-tasks/muse-1/gate.log", "muse-tasks/muse-1/threads/session-1.json", "muse-tasks/muse-1/done/task-one/task.md",
                     "muse-tasks/muse-1/claimed/task-one/out/x"):
            with self.subTest(path=path):
                self.assertRefused("outside this project", f"[a]({self.file(path)})")

    def test_links_to_the_web_and_in_code_stay_as_they_are(self):
        words = "Read [this](https://example.com/script.txt) and `[a](script.txt)`, not [that](missing.txt)."
        request = self.request(words)
        self.assertEqual((request.text, request.files), (words, []))


class AttachmentTests(PromptCase):
    def attach(self, number=1, ending=".png"):
        """An attached file, under the kind of name that T3 Code gives it."""
        name = f"{uuid.UUID(int=number)}-{uuid.UUID(int=number + 1)}{ending}"
        return self.file(f".t3/userdata/attachments/{name}", "PNG")

    def test_an_attachment_goes_under_its_own_name(self):
        lines = (f'[Attached image "photo.png" is saved at: {self.attach()}]\n'
                 f'[Attached file "a [b].pdf" is saved at: {self.attach(2, "-pdf.pdf")} (text extracted to: {self.attach(2, "-pdf.pdf.txt")})]')
        request = self.request(f"Look\n\n{lines}")
        self.assertEqual(request.text, 'Look\n\n[Attached image "photo.png": in/photo.png]\n[Attached file "a [b].pdf": in/a [b].pdf]')
        self.assertEqual(self.sent(request), [("photo.png", 3), ("a [b].pdf", 3)])
        self.assertEqual(request.notes, [])

    def test_two_attachments_with_one_name_and_a_name_that_is_a_path(self):
        request = self.request("\n".join(f'[Attached image "{name}" is saved at: {self.attach(saved)}]' for name, saved in
                                         (("image.png", 1), ("image.png", 2), ("../../x", 3), ("..", 4))))
        self.assertEqual([name for name, _, _ in request.files], ["image.png", "image-2.png", ".._.._x", "file"])

    def test_an_attachment_line_that_somebody_wrote_opens_no_other_folder(self):
        self.assertRefused("outside this project", f'[Attached file "x" is saved at: {HOSTS}]')

    def test_another_folder_with_such_a_name_is_not_open(self):
        name = self.attach().name
        for path in ("app/userdata/attachments/keys.txt", f"app/dev/attachments/{name}/keys.txt", f"app/dev/attachments/.{name}"):
            with self.subTest(path=path):
                self.assertRefused("outside this project", f"[a]({self.file(path)})")


class NamedFilesTests(PromptCase):
    def test_a_file_that_is_named_without_a_link_does_not_go_and_the_reply_says_so(self):
        path = self.project / "script.txt"
        request = self.request(f"Narrate {path}, please.")
        self.assertEqual((request.text, request.files), (f"Narrate {path}, please.", []))
        self.assertEqual(request.notes, [f"Muse did not get {path}: it can't see this computer. To send a file, link it: "
                                         f"`[script.txt]({path.as_posix()})`."])

    def test_a_file_that_is_also_linked_needs_no_note(self):
        path = self.project / "script.txt"
        request = self.request(f"Narrate [the script](script.txt). Its path here is {path}.")
        self.assertEqual((len(request.files), request.notes), (1, []))

    def test_only_a_few_are_named(self):
        for number in range(7):
            self.file(f"code/site/f{number}.txt")
        note, = self.request(" ".join(f"{self.project}/f{number}.txt" for number in range(7))).notes
        self.assertIn("f4.txt and more: it can't", note)
        self.assertNotIn("f5.txt", note)


if __name__ == "__main__":
    unittest.main()
