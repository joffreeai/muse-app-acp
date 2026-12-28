"""A prompt, as an ACP client sends it, turned into what Muse gets: the request, and the files that go with it.

T3 Code puts text of its own around a request, for an agent that works on this computer: that stays here (`words_of`). When
a conversation is handed over to Muse, what was said in it before is a part of the request.

Muse can't see this computer. So a file goes with the request when the request links it, as in
`[logo.png](/home/you/site/logo.png)`, or when it is attached. A path alone sends nothing: the reply then says so. All of it
goes to Meta's servers, and a link is easily written. So Muse gets only files of the project's folder, temporary files,
attachments, and what Muse made before. It never gets a hidden file, such as `.env` or a key in `.ssh`.

Python 3.9 standard library only. Tests: tests/test_prompt.py.
"""
import os
import re
import stat
import tempfile
import unicodedata
from pathlib import Path

from . import config, links
from .paths import Refused, clean

# What T3 Code puts around a request (v0.1.17 puts its instructions before it, v0.1.18 after it).
SECTION_RE = re.compile(r"\s*<(t3_code(?:_[a-z]+)*_instructions)>.*?</\1>\s*", re.S)
ABOUT_T3_RE = re.compile(r"\s*<runtime_info>In case you're asked: you are running in T3 Code")
APP_CONTEXT_RE = re.compile(r"\s*<(external_[^\s<>]+)(?: updated_at=\"[^\"]*\")?>.*</\1>\s*", re.S)
CONTEXTS = ("Context handoff (", "The preceding assistant response in this thread")     # what was said while Muse was away
AFTER_CONTEXT = "\n\nUser message:\n"
RESTARTED = "Continue where you left off."        # what T3 Code says when it was closed while an agent was at work
ATTACHED_RE = re.compile(r"^\[Attached (?P<kind>[^\n\"]{1,50}) \"(?P<name>[^\n]{0,500}?)\" is saved at: (?P<path>/[^\n]{0,1500}?)"
                         r"(?: \(text extracted to: [^\n]{0,1500}\))?\]$", re.M)      # with limits: any text may stand here
ATTACHMENTS_RE = re.compile(r".*/(?:userdata|dev)/attachments/[\w-]*[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}[^/]*")
RESULTS_RE = re.compile(r"[^/]+/(?:done|failed)/[^/]+/(?:in|out)/.+")
UNSAFE_RE = re.compile(r"[\x00-\x1f\x7f'\"`$\\]")        # Muse writes the files' names in its commands, between quotes
TMP = "/tmp"


class Request:
    """What a prompt asks. `words` is what was written, `text` is what Muse gets, `files` go with it as [(path in in/,
    source, size)], and `notes` say what did not go. `restarted` says that T3 Code asks for the reply to an earlier prompt.
    `refusal` is why the prompt can't go to Muse, or None (`refuse`)."""

    def __init__(self, blocks, folder):
        context, self.words = words_of(blocks)
        self.restarted = not context and self.words.startswith(RESTARTED)
        if not self.words and not context:
            raise Refused("the message is empty")
        self.files, self.notes, self.refusal = [], [], None
        self._context = context + AFTER_CONTEXT if context else ""
        self._folder, self._names, self._given = folder, {"before"}, {}      # in/before/ is for the files of earlier requests
        try:
            self.text = self._context + self._with_links(self._with_attachments(self.words))
        except Refused as error:
            self.refuse(error)
        alone = [name for name in links.named_files(ATTACHED_RE.sub("", self.words))
                 if os.path.realpath(os.path.expanduser(name)) not in self._given]
        if alone:
            example = links.target_for(os.path.abspath(os.path.expanduser(alone[0])))
            self.notes.append(f"Muse did not get {', '.join(alone[:5])}{' and more' if len(alone) > 5 else ''}: it can't see this "
                              f"computer. To send a file, link it: `[{os.path.basename(alone[0])}]({example})`.")

    def refuse(self, error):
        """It can't go to Muse: it links a file that may not go, say. Its text stays as it was written, and no file goes."""
        self.text, self.files, self.refusal = self._context + self.words, [], error

    def _with_attachments(self, text):
        def one(match):
            name = self._add(match.group("path"), match.group("name"))
            return f"[Attached {match.group('kind')} \"{match.group('name')}\": {name}]"
        return ATTACHED_RE.sub(one, text)

    def _with_links(self, text):
        parts, done = [], 0
        for link in links.find(text, self._folder):
            parts += [text[done:link.start], links.target_for(self._add(link.path, os.path.basename(link.path)))]
            done = link.end
        return "".join(parts) + text[done:]

    def _add(self, path, name):
        """Take a file or a folder along. Returns its path in the task."""
        real = allowed(path, self._folder)
        if real not in self._given:
            info, name = os.lstat(real), UNSAFE_RE.sub("_", name).replace("/", "_").strip()
            name = self._free("file" if name in ("", ".", "..") else name)
            if stat.S_ISDIR(info.st_mode):
                self.files += [(self._free(f"{name}/{UNSAFE_RE.sub('_', relative)}"), source, size)
                               for relative, source, size in visible_files(real)]
            elif stat.S_ISREG(info.st_mode):
                self.files.append((name, real, info.st_size))
            else:
                raise Refused(f"{path} is neither a file nor a folder")
            self._given[real] = f"in/{name}"
        return self._given[real]

    def _free(self, path):
        """The path that a file gets in in/: this one, or `logo-2.png` when there is a `logo.png` already."""
        (stem, ending), free, number = os.path.splitext(path), path, 2
        while same_file(free) in self._names:
            free, number = f"{stem}-{number}{ending}", number + 1
        self._names.add(same_file(free))
        return free


def same_file(name):
    """The name as a disk may see it: on a Mac, `Logo.png` and `logo.png` are one file."""
    return unicodedata.normalize("NFC", name).casefold()


def words_of(blocks):
    """(what was said before, what is asked now), out of the content blocks of a prompt."""
    text, after_link = "", False
    for block in blocks if isinstance(blocks, list) else ():
        kind = block.get("type") if isinstance(block, dict) else None
        if kind == "text" and isinstance(block.get("text"), str):
            piece = block["text"]
            if ABOUT_T3_RE.match(piece) or APP_CONTEXT_RE.fullmatch(piece):
                continue
            text += ("" if after_link or not text else "\n\n") + unwrapped(piece)
            after_link = False
        elif kind == "resource_link" and isinstance(block.get("uri"), str):       # some clients send a mentioned file this way
            name = links.label_for(str(block.get("name") or os.path.basename(block["uri"])))
            text, after_link = text + f"[{name}](<{block['uri']}>)", True
        else:
            raise Refused(f"this agent takes text and links to files, not {clean(kind)!r}")
    context, _, words = text.rpartition(AFTER_CONTEXT) if text.startswith(CONTEXTS) else ("", "", text)
    return context.strip(), words.strip()


def unwrapped(text):
    """A text block without the instructions and tags that T3 Code puts around a request."""
    rest = text
    while SECTION_RE.match(rest):
        rest = rest[SECTION_RE.match(rest).end():]
    opened, end = re.match(r"\s*<user_request>", rest), rest.rfind("</user_request>")
    return rest[opened.end():end].strip("\r\n") if opened and end >= opened.end() else rest


def allowed(path, folder):
    """The real path of a file or folder that may go to Muse. Else Refused, which says what to do instead."""
    if not os.path.exists(path):
        raise Refused(f"there is no file {path}, which the message links")
    real, home = os.path.realpath(path), os.path.realpath(Path.home())
    ours = os.path.realpath(config.accounts_folder()) + os.sep
    if ATTACHMENTS_RE.fullmatch(real) or (real.startswith(ours) and RESULTS_RE.fullmatch(real[len(ours):])):
        return real
    hidden = False
    for root in map(os.path.realpath, (folder, tempfile.gettempdir(), TMP)):
        if any(is_same(root, above) for above in Path(home).parents):
            continue                                   # a folder above the home folder is no project
        if (root + os.sep).startswith(real.rstrip(os.sep) + os.sep):
            raise Refused(f"{path} is a whole folder of work: link the files or folders in it that Muse needs")
        if real.startswith(root + os.sep):
            below = real[len(root) + 1:].split(os.sep)
            library = is_same(os.path.join(root, below[0]), os.path.join(home, "Library"))
            if not library and not any(part.startswith(".") for part in below):
                return real
            hidden = True
    if hidden:
        raise Refused(f"{path} is hidden, or in a hidden folder, and such files often hold secrets. If Muse needs it, copy it "
                      f"under another name into the project's folder, and link the copy")
    raise Refused(f"{path} is outside this project, and what you link goes to Meta's servers. If Muse needs it, copy it into "
                  f"the project's folder or a temporary folder, and link the copy")


def is_same(one, other):
    """Whether two paths lead to one folder, however they are written: a Mac's disk takes `library` for `Library`."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def visible_files(folder):
    """[(relative path, path, size)]: the files of a folder, without the hidden ones. A symlink in it is refused."""
    found = []

    def visit(current, prefix):
        for entry in sorted(os.listdir(current)):
            if entry.startswith("."):
                continue
            path = os.path.join(current, entry)
            info = os.lstat(path)
            if stat.S_ISDIR(info.st_mode):
                visit(path, f"{prefix}{entry}/")
            elif stat.S_ISREG(info.st_mode):
                found.append((prefix + entry, path, info.st_size))
            else:
                raise Refused(f"{path} is a symlink or a special file: link the real files")
            if len(found) > config.MAX_FILES:
                raise Refused(f"{folder} holds over {config.MAX_FILES} files: that is the most a task takes")

    visit(folder, "")
    if not found:
        raise Refused(f"{folder} holds no file that could go to Muse")
    return found
