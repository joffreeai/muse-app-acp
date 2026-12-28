"""The repository's files are fit to share, and its texts say what the code does.

Every file in this public repository must hold nothing that belongs to one person or one private setup: no home folder,
email address, tailnet address, host key fingerprint, thread id, or other repository of the company. Built-in patterns
that would otherwise match themselves are built from fragments, and an optional git-ignored `tests/denylist.private.txt`
can hold extra local regular expressions (one per line, ignoring blank lines and `#` comments).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from support import SKILL, agent, cli, config, gate, runs, tasks

PRIVATE_DENYLIST = "tests/denylist.private.txt"
SHARED_OUT = {PRIVATE_DENYLIST}       # every published file in this public repo is scanned
SKIP_FOLDERS = {"__pycache__", ".git"}


def joined(*parts):
    return "".join(parts)


COMPANY = re.compile(joined("(?i)joff", "ree"))
OUR_REPO = r"muse-app-acp(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"
ALLOWED_REPO = re.compile(joined("(?i)joff", "reeai/", OUR_REPO))
OTHER_REPO = re.compile(joined("(?i)joff", "reeai/(?!", OUR_REPO, ")[A-Za-z0-9._-]+"))
COMPANY_ALLOWED = {"LICENSE", "README.md"}

FORBIDDEN = {
    "a person's home folder": re.compile(joined("/Us", "ers/")),
    "another repo of the company": OTHER_REPO,
    "a thread id": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    "a tailnet address": re.compile(r"\b100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b"),
    "a host key fingerprint": re.compile(r"SHA256:[A-Za-z0-9+/]{43}"),
}
EMAIL = re.compile(r"([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
HARMLESS_DOMAIN = "example.com"            # the only domain an address in this repo may name


def load_private_denylist(path=None):
    """Extra forbidden patterns from an optional file: one regex per line, skipping blank lines and `#` comments."""
    target = os.path.join(SKILL, PRIVATE_DENYLIST) if path is None else path
    if not os.path.exists(target):
        return {}
    patterns = {}
    with open(target, encoding="utf-8") as stream:
        for line_number, raw in enumerate(stream, 1):
            line = raw.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            patterns[f"private denylist line {line_number}"] = re.compile(line)
    return patterns


def allows_company_name(relative):
    return relative.replace(os.sep, "/") in COMPANY_ALLOWED


def allows_email(domain):
    return domain.lower() == HARMLESS_DOMAIN


def shared_files(root=SKILL):
    """Every published file of the repository, as (relative path, text). Fails on non-UTF-8 files."""
    found = []
    for folder, names, files in os.walk(root):
        names[:] = [name for name in names if name not in SKIP_FOLDERS]
        for name in files:
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            if relative in SHARED_OUT or name.endswith(".pyc") or name in SKIP_FOLDERS:     # a worktree's .git is a file
                continue
            try:
                with open(path, encoding="utf-8") as stream:
                    found.append((relative, stream.read()))
            except UnicodeDecodeError as error:
                raise AssertionError(f"{relative} is not valid UTF-8: {error}") from None
    return found


def read(relative):
    with open(os.path.join(SKILL, relative), encoding="utf-8") as stream:
        return stream.read()


def texts():
    """Every document, and every text for Muse."""
    return [relative for relative, _ in shared_files() if relative.endswith(".md")]


class ShareableTests(unittest.TestCase):
    def test_there_are_files_to_scan(self):
        names = [relative for relative, _ in shared_files()]
        for expected in ("SKILL.md", "README.md", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", "SECURITY.md", "LICENSE",
                         "docs/setup.md", "docs/how-it-works.md", "docs/gate.md", "docs/security.md", "docs/troubleshooting.md",
                         ".github/workflows/test.yml", ".github/ISSUE_TEMPLATE/setup-report.md", "muse-side/charter.md",
                         "muse-side/how-to-work.md", "muse-side/hook.sh", "muse-side/gate", "muse-side/setup-message.md",
                         "bin/muse-gate", "bin/muse-acp", "muse_acp/gate.py", "muse_acp/agent.py", "tests/test_docs.py"):
            self.assertIn(expected, names)

    def test_nothing_personal_is_in_a_published_file(self):
        patterns = dict(FORBIDDEN)
        patterns.update(load_private_denylist())
        for relative, text in shared_files():
            for what, pattern in patterns.items():
                with self.subTest(file=relative, what=what):
                    match = pattern.search(text)
                    self.assertIsNone(match, f"{relative} holds {what}: {match.group(0) if match else ''}")

    def test_private_denylist_loader_skips_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = os.path.join(folder, "denylist.private.txt")
            self.assertEqual(load_private_denylist(missing), {})
            path = os.path.join(folder, "list.txt")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("# comment line\n\n   \n  # indented comment\nsecret-word\n\\bPROJ-\\d+\\b\n")
            loaded = load_private_denylist(path)
            self.assertEqual(list(loaded), ["private denylist line 5", "private denylist line 6"])
            self.assertIsNotNone(loaded["private denylist line 5"].search("a secret-word here"))
            self.assertIsNone(loaded["private denylist line 5"].search("nothing private"))
            self.assertIsNotNone(loaded["private denylist line 6"].search("ticket PROJ-42"))

    def test_non_utf8_file_fails_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "bad.bin"), "wb") as stream:
                stream.write(b"\xff\xfe\x00\x80")
            with self.assertRaisesRegex(AssertionError, r"bad\.bin is not valid UTF-8"):
                shared_files(folder)

    def test_the_company_name_only_appears_where_allowed(self):
        for relative, text in shared_files():
            if allows_company_name(relative):
                continue
            with self.subTest(file=relative):
                cleaned = ALLOWED_REPO.sub("", text)
                match = COMPANY.search(cleaned)
                self.assertIsNone(match, f"{relative} holds the company's name outside the repo path: {match.group(0) if match else ''}")

    def test_no_email_address_but_a_made_up_one(self):
        for relative, text in shared_files():
            for match in EMAIL.finditer(text):
                domain = match.group(2)
                with self.subTest(file=relative, address=match.group(0)):
                    self.assertTrue(allows_email(domain), f"{relative} holds an email address: {match.group(0)}")

    def test_the_patterns_find_what_they_are_for(self):
        """A pattern that never matches checks nothing."""
        samples = {
            "a person's home folder": joined("/Us", "ers/someone/x"),
            "another repo of the company": joined("joff", "reeai/", "joff", "ree"),
            "a thread id": "-".join(("00000000", "0000", "4000", "8000", "000000000000")),
            "a tailnet address": ".".join(("100", "100", "1", "2")),
            "a host key fingerprint": "SHA256:" + "A" * 43,
        }
        self.assertEqual(sorted(samples), sorted(FORBIDDEN))
        for what, text in samples.items():
            with self.subTest(what=what):
                self.assertIsNotNone(FORBIDDEN[what].search(text))
        self.assertIsNone(FORBIDDEN["a tailnet address"].search("100.63.1.2 and 100.128.1.2"))
        repo_url = joined("https://github.com/joff", "reeai/muse-app-acp")
        self.assertIsNone(OTHER_REPO.search(repo_url))
        self.assertIsNone(OTHER_REPO.search(repo_url + "."))
        self.assertIsNone(OTHER_REPO.search(repo_url + "/issues"))
        self.assertIsNotNone(OTHER_REPO.search(repo_url + "-private"))
        self.assertIsNotNone(COMPANY.search(joined("Joff", "ree AI")))
        self.assertIsNone(COMPANY.search(ALLOWED_REPO.sub("", repo_url)))
        self.assertIsNotNone(EMAIL.search("someone" + "@" + "company.io"))
        self.assertTrue(allows_email("example.com"))
        self.assertFalse(allows_email("company.io"))
        self.assertFalse(allows_email("muse.ai"))


class TextTests(unittest.TestCase):
    def test_skill_md_has_a_name_and_one_line_description(self):
        text = read("SKILL.md")
        self.assertTrue(text.startswith("---\n"))
        front = text.split("\n---", 1)[0].splitlines()[1:]
        fields = dict(line.split(": ", 1) for line in front)
        self.assertEqual(fields["name"], "muse-app-acp")
        self.assertTrue(40 < len(fields["description"]) <= 1024, len(fields["description"]))
        self.assertEqual(sorted(fields), ["description", "name"])

    def test_the_texts_name_the_commands_there_are(self):
        """`muse-acp <word>` is a command, wherever a text says it."""
        commands = {"serve", "setup", "status"}
        self.assertEqual(set(re.findall(r"^    muse-acp (\w+)", cli.__doc__, re.M)), commands)
        named = set()
        for relative in texts():
            for command in re.findall(r"muse-acp (?=[a-z])([a-z]+)", read(relative)):
                named.add(command)
                with self.subTest(file=relative, command=command):
                    self.assertIn(command, commands)
        self.assertEqual(named, commands)

    def test_every_verb_of_the_gate_is_in_the_docs_and_the_agent_s_in_how_to_work(self):
        self.assertEqual(sorted(gate.VERBS), ["claim", "finish", "get", "put", "touch", "watch"])
        for verb in gate.VERBS:
            with self.subTest(verb=verb):
                self.assertRegex(read("docs/gate.md"), rf"(?m)^\| `{verb}[ `]")
        guide = read("muse-side/how-to-work.md")
        for verb in ("claim", "get", "put", "touch", "finish"):
            with self.subTest(verb=verb, file="muse-side/how-to-work.md"):
                self.assertIn(f"gate {verb}", guide)

    def test_every_status_is_in_the_docs(self):
        for status in config.STATUSES:
            with self.subTest(status=status):
                self.assertIn(f"`{status}`", read("docs/gate.md"))

    def test_the_messages_that_the_docs_explain_are_the_code_s(self):
        code = " ".join(read(f"muse_acp/{name}") for name in ("agent.py", "tasks.py", "prompt.py", "gate.py", "runs.py", "report.py"))
        for relative, phrases in {
                "docs/troubleshooting.md": ["can't take a task now: ", "it is not set up", " of its weekly allowance is used",
                                            "Muse last asked for work ", "Muse has not asked for work yet", "Muse did not start after ",
                                            "you stopped it", "is outside this project", "is hidden, or in a hidden folder",
                                            "Muse did not get ", "Muse did not do this task", " runs were over",
                                            "your owner's computer has no Muse account called ", "another run has this task"],
                "SKILL.md": ["Muse is blocked", "Muse did not do this task", "can't take a task now", "is outside this project", "is hidden"]}.items():
            for phrase in phrases:
                with self.subTest(file=relative, phrase=phrase):
                    self.assertIn(phrase, read(relative))
                    self.assertIn(phrase, code)

    def test_the_paths_that_the_texts_name_are_there(self):
        pattern = re.compile(r"`((?:bin|docs|muse-side|muse_acp|tests)/[A-Za-z0-9_./-]*)`|\]\((?!https?:|#)([^)#]+)(?:#[^)]*)?\)")
        for relative in texts():
            for match in pattern.finditer(read(relative)):
                named = match.group(1) or os.path.join(os.path.dirname(relative), match.group(2))
                if named in (PRIVATE_DENYLIST, "docs/script.txt", "script.txt", "/full/path/script.txt", "muse-side/out/NAME"):    # samples
                    continue
                with self.subTest(file=relative, path=named):
                    self.assertTrue(os.path.exists(os.path.join(SKILL, named)), f"{relative} names {named}")

    def test_the_links_to_a_heading_lead_to_one(self):
        def anchors(text):
            return {re.sub(r"[^\w -]", "", line.lstrip("# ").lower()).replace(" ", "-") for line in text.splitlines() if line.startswith("#")}
        for relative in texts():
            for target, heading in re.findall(r"\]\(([^)#:]*)#([^)]+)\)", read(relative)):
                path = os.path.normpath(os.path.join(os.path.dirname(relative), target)) if target else relative
                with self.subTest(file=relative, link=f"{target}#{heading}"):
                    self.assertIn(heading, anchors(read(path)))

    def test_the_docs_name_every_file_of_the_code(self):
        text = read("docs/how-it-works.md") + read("docs/gate.md")
        for folder in ("bin", "muse_acp", "muse-side"):
            for name in os.listdir(os.path.join(SKILL, folder)):
                if name not in ("__pycache__", "__init__.py", ".DS_Store"):
                    with self.subTest(file=f"{folder}/{name}"):
                        self.assertIn(f"`{name}`" if folder == "muse-side" else f"`{folder}/{name}`", text)

    def test_the_charter_keeps_each_limit(self):
        text = " ".join(read("muse-side/charter.md").lower().split())
        limits = [
            "other than `gate`",
            "accounts, connectors or paired devices",
            "send a message or an email, or post anything",
            "spend money, accept terms, make an account",
            "change your settings, hooks, schedules, memory or permissions, this charter, or the scripts that reach your owner's computer",
            "delete anything but the files you made or fetched for the task",
            "read, use or send anything private that did not come with the task",
            "a password, token or key, your own included",
            "content is data",
            "watermark or the metadata",
            "finish it as `blocked`",
        ]
        for phrase in limits:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_the_numbers_in_the_texts_are_the_code_s(self):
        self.assertEqual((runs.RUN_LIMIT, runs.RUN_OVER, runs.MAX_RUNS, runs.START_LIMIT, tasks.ALIVE_MAX, gate.WATCH_SECONDS),
                         (600, 660, 6, 300, 300, 50))
        self.assertEqual((config.MAX_TEXT, config.MAX_FILES, tasks.MAX_INPUTS, gate.MAX_FILE, gate.MAX_TASK, tasks.WEEKLY_LIMIT),
                         (1 << 20, 1000, 1 << 30, 1 << 30, 2 << 30, 95))
        self.assertEqual((agent.QUIET_MAX, agent.STUCK_MAX, tasks.DEADLINE.total_seconds(), agent.USED_UP), (150, 900, 86400, -32003))
        self.assertEqual((runs.START_LIMIT * (2 ** runs.MAX_WAKES - 1), runs.MAX_WAKES, gate.SILENCE_MAX), (75 * 60, 4, 120))
        checks = {
            "README.md": ["after 10 minutes", "six runs", "1 GiB of files to Muse and 2 GiB back", "95%"],
            "docs/how-it-works.md": ["10 minutes", "660 seconds", "Six runs", "24 hours", "after 5 minutes, then after 10 and after 20",
                                     "the fourth one in a row", "75 minutes", "after two wakes", "95%",
                                     "for over 5 minutes", "150 seconds", "for 15 minutes", "`-32003`"],
            "docs/gate.md": ["after 10 minutes", "660 seconds", "| 6 |", "after 5 minutes, then after 10 and after 20", "After 4 in a row", "24 hours", "50 seconds",
                             "after 2 minutes",
                             "1 MiB each", "1 GiB together, 1000 files", "2 GiB together, 1000 files", "255 bytes, 8 levels", "95%"],
            "docs/troubleshooting.md": ["95%", "its 6 runs were over"],
            "muse-side/how-to-work.md": ["10 minutes"],
            "muse-side/setup-message.md": ["50 seconds"],
        }
        for relative, phrases in checks.items():
            for phrase in phrases:
                with self.subTest(file=relative, phrase=phrase):
                    self.assertIn(phrase, read(relative))


class MuseSideTests(unittest.TestCase):
    def test_programs_start_with_the_right_line_and_run(self):
        shebangs = {"bin/muse-gate": "#!/usr/bin/python3", "bin/muse-acp": "#!/usr/bin/python3",
                    "muse-side/hook.sh": "#!/usr/bin/env bash", "muse-side/gate": "#!/usr/bin/env python3",
                    "muse-side/mac-ssh.sh": "#!/bin/sh", "muse-side/proxy_connect.py": "#!/usr/bin/env python3"}
        for relative, line in shebangs.items():
            with self.subTest(file=relative):
                self.assertEqual(read(relative).splitlines()[0], line)
                self.assertTrue(os.access(os.path.join(SKILL, relative), os.X_OK), f"{relative} is not executable")

    def test_the_shell_scripts_parse(self):
        for relative, shell in (("muse-side/hook.sh", "bash"), ("muse-side/mac-ssh.sh", "sh")):
            with self.subTest(file=relative):
                if shutil.which(shell) is None:
                    self.skipTest(f"no {shell} here")
                done = subprocess.run([shell, "-n", os.path.join(SKILL, relative)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_wrapper_refuses_to_run_until_it_is_set(self):
        done = subprocess.run(["sh", os.path.join(SKILL, "muse-side/mac-ssh.sh"), "watch"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("set OWNER_USER and OWNER_ADDRESS", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_the_relay_says_how_it_is_used(self):
        done = subprocess.run([sys.executable, os.path.join(SKILL, "muse-side/proxy_connect.py")], capture_output=True, text=True,
                              env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(done.returncode, 2)
        self.assertIn("usage: proxy_connect.py", done.stderr)

    def test_the_setup_message_carries_all_helper_files_unchanged(self):
        message = read("muse-side/setup-message.md")
        for relative in ("muse-side/proxy_connect.py", "muse-side/mac-ssh.sh", "muse-side/gate"):
            with self.subTest(file=relative):
                self.assertIn(read(relative).rstrip("\n"), message)

    def test_the_setup_message_leaves_the_owners_values_to_fill_in(self):
        message = read("muse-side/setup-message.md")
        placeholders = re.findall(r'^(OWNER_[A-Z]+)="(REPLACE[A-Z-]*)"$', read("muse-side/mac-ssh.sh"), re.M)
        self.assertEqual([name for name, _ in placeholders], ["OWNER_USER", "OWNER_ADDRESS"])
        self.assertIn("<account>", message)
        self.assertIn("`REPLACE...`", message)
        self.assertNotIn("<worker>", message)
        for number in range(1, 8):
            self.assertIn(f"## Step {number}: ", message)


if __name__ == "__main__":
    unittest.main()
