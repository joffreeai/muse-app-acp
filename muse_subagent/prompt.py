"""A prompt, as an ACP client sends it, turned into what Muse gets: the request, and the files that go with it.

T3 Code puts text of its own around a request, for an agent that works on this computer: that stays here (`words_of`). When
a conversation is handed over to Muse, what was said in it before goes along (`Request.before`).

Muse can't see this computer. So a file goes with the request when the request links it, as in
`[logo.png](/home/you/site/logo.png)`, or when it is attached. A path alone sends nothing: the reply then says so. All of it
goes to Meta's servers, and a link is easily written. So Muse gets only files of the project's folder, temporary files,
attachments, and what Muse made before. It never gets a hidden file, such as `.env` or a key in `.ssh`. The home folder is no
project, for it holds all there is, and neither is a hidden folder, unless it is a Git checkout.

Python 3.9 standard library only. Tests: tests/test_prompt.py.
"""
import os
import re
import stat
import tempfile
from pathlib import Path

from . import config, links, system
from .paths import UNSAFE_RE, Refused, clean, one_name

# What T3 Code puts around a request (v0.1.17 puts its instructions before it, v0.1.18 after it).
SECTION_RE = re.compile(r"\s*<(t3_code(?:_[a-z]+)*_instructions)>.*?</\1>\s*", re.S)
ABOUT_T3_RE = re.compile(r"\s*<runtime_info>In case you're asked: you are running in T3 Code")
APP_CONTEXT_RE = re.compile(r"\s*<(external_[^\s<>]+)(?: updated_at=\"[^\"]*\")?>.*</\1>\s*", re.S)
CONTEXTS = ("Context handoff (", "The preceding assistant response in this thread")     # what was said while Muse was away
AFTER_CONTEXT = "\n\nUser message:\n"
# What T3 Code itself says when an agent was cut off in the middle of its work.
RESTARTED_RE = re.compile(r"Continue where you left off\.(?: Your last turn was cut short\b.*)?", re.S)
ATTACHED_RE = re.compile(r"^\[Attached (?P<kind>[^\n\"]{1,50}) \"(?P<name>[^\n]{0,500}?)\" is saved at: "
                         rf"(?P<path>{system.ABSOLUTE}[^\n]{{0,1500}}?)"
                         r"(?: \(text extracted to: [^\n]{0,1500}\))?\]$", re.M)      # with limits: any text may stand here
ATTACHMENTS_RE = re.compile(r".*/(?:userdata|dev)/attachments/[\w-]*[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}[^/]*")
RESULTS_RE = re.compile(r"[^/]+/(?:done|failed)/[^/]+/(?:in|out)/.+")
TMP = () if system.WINDOWS else ("/tmp",)                  # beside the user's own temporary folder


class Request:
    """What a prompt asks. `words` is what was written, `text` is what Muse gets of it, and `before` is what was said while
    another agent had the conversation. `files` go with it as [(path in in/, source, size)], `named` are files that the words
    name without a link, and `notes` say that those did not go. `restarted` says that T3 Code asks for the reply to an
    earlier prompt. `refusal` is why the prompt can't go to Muse, or None (`refuse`).

    The argument `files` has paths that go along without a link."""

    def __init__(self, blocks, folder, files=()):
        self.before, self.words = words_of(blocks)
        self.restarted = not self.before and RESTARTED_RE.fullmatch(self.words) is not None
        if not self.words:
            raise Refused("the message is empty")
        self.files, self.notes, self.refusal = [], [], None
        self._folder, self._names, self._given = folder, {"before"}, {}      # in/before/ is for the files of earlier requests
        try:
            self.text = self._with_links(self._with_attachments(self.words))
            given = [self._add(path, os.path.basename(os.path.normpath(path))) for path in files]
            self.text += "\n\nInput files:\n" + "\n".join(f"- {name}" for name in given) if given else ""
        except Refused as error:
            self.refuse(error)
        self.named = [name for name in links.named_files(ATTACHED_RE.sub("", self.words))
                      if os.path.realpath(os.path.expanduser(name)) not in self._given]
        if self.named:
            example = links.target_for(os.path.abspath(os.path.expanduser(self.named[0])))
            self.notes.append(f"Muse did not get {listed(self.named)}: it can't see this computer. To send a file, link it: "
                              f"`[{os.path.basename(self.named[0])}]({example})`.")

    def refuse(self, error):
        """It can't go to Muse: it links a file that may not go, say. Its text stays as it was written, and no file goes."""
        self.text, self.files, self.refusal = self.words, [], error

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
            name = self._free("file" if name in ("", ".", "..") else system.as_name(name))
            if stat.S_ISDIR(info.st_mode):
                for relative, source, size in visible_files(real):
                    free = self._free(f"{name}/{UNSAFE_RE.sub('_', relative)}")
                    self.files.append((free, source, size))
                    self._given.setdefault(source, f"in/{free}")
            elif stat.S_ISREG(info.st_mode):
                self.files.append((name, real, info.st_size))
            else:
                raise Refused(f"{path} is neither a file nor a folder")
            self._given[real] = f"in/{name}"
        return self._given[real]

    def _free(self, path):
        """The path that a file gets in in/: this one, or `logo-2.png` when there is a `logo.png` already."""
        (stem, ending), free, number = os.path.splitext(path), path, 2
        while one_name(free) in self._names:
            free, number = f"{stem}-{number}{ending}", number + 1
        self._names.add(one_name(free))
        return free


def listed(names):
    return ', '.join(names[:5]) + (' and more' if len(names) > 5 else '')


def words_of(blocks):
    """(what was said before, what is asked now), out of the content blocks of a prompt."""
    before, text, after_link = [], "", False
    for block in blocks if isinstance(blocks, list) else ():
        kind = block.get("type") if isinstance(block, dict) else None
        if kind == "text" and isinstance(block.get("text"), str):
            piece = block["text"]
            if ABOUT_T3_RE.match(piece) or APP_CONTEXT_RE.fullmatch(piece):
                continue
            piece = unwrapped(piece)
            if piece.lstrip().startswith(CONTEXTS):
                context, _, piece = piece.rpartition(AFTER_CONTEXT)
                before.append(context.strip())
            text, after_link = text + ("" if after_link or not text else "\n\n") + piece, False
        elif kind == "resource_link" and isinstance(block.get("uri"), str):       # some clients send a mentioned file this way
            name = links.label_for(str(block.get("name") or os.path.basename(block["uri"])))
            text, after_link = text + f"[{name}](<{block['uri']}>)", True
        else:
            raise Refused(f"this agent takes text and links to files, not {clean(kind)!r}")
    return "\n\n".join(filter(None, before)), text.strip()


def unwrapped(text):
    """A text block without the instructions and tags that T3 Code puts around a request."""
    rest = text
    while SECTION_RE.match(rest):
        rest = rest[SECTION_RE.match(rest).end():]
    opened, end = re.match(r"\s*<user_request>", rest), rest.rfind("</user_request>")
    return rest[opened.end():end].strip("\r\n") if opened and end >= opened.end() else rest


def allowed(path, folder):
    """The real path of a file or folder that may go to Muse. Else Refused, which says what to do instead."""
    if system.is_elsewhere(path, folder):                  # first of all: only to look would sign in there
        raise Refused(f"{path} is on another computer. If Muse needs it, copy it into the project's folder, and link the copy")
    if not os.path.exists(path):
        raise Refused(f"there is no file {path}. If Muse is to make it, do not list or link it: it comes back by itself")
    real, home = os.path.realpath(path), Path(os.path.realpath(Path.home()))
    if os.path.basename(real).startswith("krb5cc"):        # Linux keeps it in /tmp, in plain sight
        raise Refused(f"{path} signs its owner in, as a password does (it is a ticket of Kerberos), so it can't go to Muse")
    ours = os.path.realpath(config.accounts_folder()) + os.sep
    if ATTACHMENTS_RE.fullmatch(slashed(real)) or (real.startswith(ours) and RESULTS_RE.fullmatch(slashed(real[len(ours):]))):
        return real
    folders = (*(() if in_hidden(folder) else (folder,)), tempfile.gettempdir(), *TMP)
    roots = [root for root in map(os.path.realpath, folders)                     # those left out hold far more than one project
             if root != os.path.dirname(root) and not any(is_same(root, one) for one in (home, home / "Library", *home.parents))]
    project, hidden = os.path.realpath(folder) in roots, False
    where = "the project's folder or a temporary folder" if project else "a temporary folder"
    for root in roots:
        if (root + os.sep).startswith(real.rstrip(os.sep) + os.sep):
            raise Refused(f"{path} is a whole folder of work: link the files or folders in it that Muse needs")
        if real.startswith(root + os.sep):
            if not is_hidden_below(root, real):
                return real
            hidden = True
    if hidden:
        raise Refused(f"{path} is hidden, or in a hidden folder, and such files often hold secrets. If Muse needs it, copy it "
                      f"under another name into {where}, and link the copy")
    why = f"{path} is outside this project" if project else f"{path} is in no project: {folder} is hidden, or holds far more than one"
    raise Refused(f"{why}, and what you link goes to Meta's servers. If Muse needs it, copy it into {where}, and link the copy")


def slashed(path):
    return path.replace(os.sep, "/")


def is_hidden_below(root, path):
    """Whether a path is hidden, or in a hidden folder, somewhere below the root."""
    while path != root:
        if system.is_hidden(path):
            return True
        path = os.path.dirname(path)
    return False


def in_hidden(folder):
    """Whether a folder is hidden, or in a hidden one, as ~/.ssh is. A Git checkout is not: T3 Code keeps its worktrees in ~/.t3."""
    folder = Path(os.path.realpath(folder))
    for one in (folder, *folder.parents):
        if (one / ".git").exists():
            return False
        if system.is_hidden(one):
            return True
    return False


def is_same(one, other):
    """Whether two paths lead to one folder, however they are written: a Mac and Windows take `library` for `Library`."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def visible_files(folder):
    """[(relative path, path, size)]: the files of a folder, without the hidden ones. A symlink in it is refused."""
    found = []

    def visit(current, prefix):
        for entry in sorted(os.listdir(current)):
            path = os.path.join(current, entry)
            if system.is_hidden(path):
                continue
            info = os.lstat(path)
            if stat.S_ISDIR(info.st_mode) and not system.is_link(info):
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
