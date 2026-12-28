"""Markdown links to files on this computer: how a message names a file for Muse, and how a reply names one from Muse.

T3 Code writes a file that you mention with @ as such a link, and agents write their links that way too:
`[logo.png](/home/you/site/logo.png)`. A link inside code is text like any other.

Python 3.9 standard library only. Tests: tests/test_links.py.
"""
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote

LINK_RE = re.compile(r"!?\[(?P<label>(?:\\.|[^\[\]\\\n]|\[[^\[\]\n]*\])*)\]"
                     r"\((?P<target>[ \t]*<[^<>\n]*>[^()\n]*|(?:\\.|[^()\\\n]|\([^()\n]*\))+)\)")
TITLE_RE = re.compile(r"""(?P<target>.*?)[ \t]+(?:"[^"]*"|'[^']*')[ \t]*""")
CODE_RE = re.compile(r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)"
                     r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)", re.M | re.S)
SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")
LINE_RE = re.compile(r":[0-9]+(?::[0-9]+)?(?:-[0-9]+)?$")
QUOTED_PATH_RE = re.compile(r"`(~?/[^`\n]+)`|\"(~?/[^\"\n]+)\"|'(~?/[^'\n]+)'")
BARE_PATH_RE = re.compile(r"(?<![\w/.:~\\<(-])~?/[^\s\"'`<>()\[\]{}|*]+")


class Link:
    """A link in a text: `start` and `end` of its target, between the brackets, the path that it names here, and whether it
    is `embedded`, as in `![logo](logo.png)`."""

    def __init__(self, match, path):
        self.start, self.end = match.span("target")
        self.path, self.embedded = path, match.group(0).startswith("!")


def find(text, *folders):
    """The links in a text that name something on this computer. A relative one is looked up in each of the folders."""
    code = [match.span() for match in CODE_RE.finditer(text)]
    found = []
    for match in LINK_RE.finditer(text):
        if not any(start <= match.start() < end for start, end in code):
            path = next(filter(None, (path_of(match.group("target"), folder) for folder in folders)), None)
            if path:
                found.append(Link(match, path))
    return found


def path_of(target, folder):
    """The path that a link's target names, or None when it names a web page, a heading, or nothing here.

    A path that is not there is given back too when it can only be a path of this computer: it starts with ~/ or file://,
    or its first folder is here. A link such as /docs/start in the text of a web site is not one.
    """
    target = target.strip()
    if target.startswith("<"):
        target = target[1:target.rindex(">")]
    else:
        titled = TITLE_RE.fullmatch(target)
        target = titled.group("target") if titled else re.sub(r"\\([()\[\] ])", r"\1", target)
    here = target.startswith("~/")
    if target.lower().startswith("file://"):
        host, _, rest = target[7:].partition("/")
        if host not in ("", "localhost"):
            return None
        target, here = "/" + rest, True
    elif not target or target[0] in "#?" or target.startswith("//") or SCHEME_RE.match(target):
        return None
    forms = []
    for form in (target, unquote(target)):
        for shorter in (form, form.partition("#")[0], LINE_RE.sub("", form.partition("#")[0])):
            if shorter and "\x00" not in shorter:
                forms.append(os.path.normpath(os.path.join(folder, os.path.expanduser(shorter))))
    for form in forms:
        if os.path.lexists(form):
            return form
    parts = Path(forms[-1]).parts if forms else ()
    if here or (target.startswith("/") and len(parts) > 2 and os.path.isdir(os.path.join(parts[0], parts[1]))):
        return forms[-1]
    return None


def named_files(text):
    """The files that a text names by their path alone, without a link. Only those that are there."""
    found = []
    rest = LINK_RE.sub(" ", text)
    for match in QUOTED_PATH_RE.finditer(rest):
        found.append(next(group for group in match.groups() if group))
    found += [match.group(0).rstrip(".,:;!?") for match in BARE_PATH_RE.finditer(QUOTED_PATH_RE.sub(" ", rest))]
    files = []
    for name in found:
        for form in (name, LINE_RE.sub("", name)):
            if os.path.isfile(os.path.expanduser(form)) and form not in files:
                files.append(form)
                break
    return files


def target_for(path):
    """A path as a link's target: as it is, between < and > when it has a space or a bracket, and with %20 and the like when
    it has a character that would mean something else there."""
    path = str(path)
    if re.search(r"[<>%\\]|[^\S ]", path):
        return "".join(char if re.match(r"[^\s()<>%\\]", char) else quote(char) for char in path)
    return f"<{path}>" if re.search(r"[ ()]", path) else path


def label_for(text):
    """A file's name as a link's label, with nothing in it that would end the label or be taken for Markdown."""
    return re.sub(r"([\\\[\]*_`<>])", r"\\\1", re.sub(r"[\x00-\x1f\x7f]", "?", text))
