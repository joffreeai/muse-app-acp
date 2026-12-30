"""Markdown links to files on this computer: how a message names a file for Muse, and how a reply names one from Muse.

T3 Code writes a file that you mention with @ as such a link, and agents write their links that way too:
`[logo.png](/home/you/site/logo.png)`. A link inside code is text like any other.

A text may be long, and it may be anything. So it is read in one pass, and no pattern here runs over the whole of it.

Python 3.9 standard library only. Tests: tests/test_links.py.
"""
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote

from . import system
from .paths import CONTROL_RE

LINKS_MAX = 10000                  # a text's further links are left as they are
LABEL_MAX, TARGET_MAX = 1000, 4096 # characters
TARGET_RE = re.compile(r"[ \t]*<[^<>\n]*>[^()\n]*(?=\))|(?:\\.|[^()\\\n]|\([^()\n]*\))+(?=\))")
FENCE_RE = re.compile(r"[ \t]*(`{3,}(?=[^`]*$)|~{3,})")
# What ends the paragraph before it: a quote or an item of a list, and what is over with its line (group 2), such as a heading.
BLOCK_RE = re.compile(r"((?:[ \t]*(?:>|[-+*][ \t]|[0-9]{1,9}[.)][ \t]))*)[ \t]*(#{1,6}[ \t]|`{3}|~{3}|[<|]|[-=*_][-=*_ \t]*$)?")
LINE_RE = re.compile(r":[0-9]+(?::[0-9]+)?(?:-[0-9]+)?$")
START = rf"(?:~[\\/]|{system.ABSOLUTE})" if system.WINDOWS else "~?/"
PATH_RE = re.compile(rf"`({START}[^`\n]+)`|\"({START}[^\"\n]+)\"|'({START}[^'\n]+)'|"
                     rf"(?<![\w/.:~\\<(-])({START}[^\s\"'`<>()\[\]{{}}|*]+)")
HERE_RE = re.compile(START if system.WINDOWS else "~/")                          # what can only be a path of this computer


class Link:
    """A `](` in a text, outside code: `start` and `end` of the link's target, the path that it names here, or None, and whether
    it is `embedded`, as in `![logo](logo.png)`. `end` is None when it can't be read as a link here."""

    def __init__(self, start, end, path, embedded):
        self.start, self.end, self.path, self.embedded = start, end, path, embedded


def every(text, *folders):
    """The links in a text, and whatever another program could take for one. A relative one is looked up in each of the
    folders."""
    return [Link(start, end, end and next(filter(None, (path_of(text[start:end], folder) for folder in folders)), None),
                 end is not None and text[label - 1:label] == "!") for label, start, end in links_in(text)]


def find(text, *folders):
    """The links in a text that name something on this computer."""
    return [link for link in every(text, *folders) if link.path]


def links_in(text):
    """[(where the label starts, where the target starts, where it ends)] for each `](` outside code, in order. The first and
    the last are None when it can't be read as a link: when its target goes on in the next line, say."""
    found, code = [], iter(code_in(text))
    code_start, code_end = next(code, (len(text), len(text)))
    for number, match in enumerate(re.finditer(r"\]\(", text)):
        middle, start = match.span()
        while code_end <= middle:
            code_start, code_end = next(code, (len(text), len(text) + 1))
        if number == LINKS_MAX:
            break
        if code_start <= middle:
            continue
        window = text[start:start + TARGET_MAX]
        target = TARGET_RE.match(window) if ")" in window else None
        label = label_before(text, middle) if target and "](" not in target.group() else None
        found.append((label, start, None if label is None else start + target.end()))
    return found


def label_before(text, end):
    """Where the label starts that ends at this place, or None when there is no bracket for it."""
    begin, depth = max(0, end - LABEL_MAX), 0
    for bracket in reversed(list(re.finditer(r"[\[\]]", text[begin:end]))):
        place = begin + bracket.start()
        if text[place - 1:place] == "\\":
            continue
        if bracket.group() == "]":
            depth += 1
        elif depth:
            depth -= 1
        else:
            return place
    return None


def is_escaped(text, place):
    """Whether a backslash takes its meaning from the character at this place."""
    before = place
    while before and text[before - 1] == "\\":
        before -= 1
    return (place - before) % 2 == 1


def code_in(text):
    """[(start, end)] for the code in a text, in order: blocks between ``` lines, and pieces of a paragraph between
    backticks."""
    found, ticks, paragraph, place, fence, indent, begin = [], [], 0, 0, None, 0, 0
    for line in text.split("\n"):
        end, spaces, opening = place + len(line), len(line) - len(line.lstrip()), FENCE_RE.match(line)
        if fence and opening and opening.group(1).startswith(fence) and not line[opening.end():].strip():
            found.append((begin, end))
            fence = None
        elif not fence or (spaces < indent and line.strip()):
            if fence:                                      # it stands in an item of a list, and that is over
                found.append((begin, place))
                fence = None
            if opening:
                fence, indent, begin, paragraph = opening.group(1), spaces, end, paragraph + 1
            elif not line.strip():
                paragraph += 1
            else:
                inner, alone = BLOCK_RE.match(line).groups()
                paragraph += 1 if inner or alone else 0
                ticks += [(place + tick.start(), place + tick.end(), paragraph) for tick in re.finditer("`+", line)]
                paragraph += 1 if alone else 0
        place = end + 1
    if fence:
        found.append((begin, len(text)))
    partner, latest = [None] * len(ticks), {}              # the next backticks of the same number in the same paragraph
    for number in range(len(ticks) - 1, -1, -1):
        start, end, paragraph = ticks[number]
        opens = end - start - is_escaped(text, start)      # a backslash before them counts, except when they end a piece of code
        partner[number] = latest.get((paragraph, opens))
        latest[paragraph, end - start] = number
    number = 0
    while number < len(ticks):
        if partner[number] is not None:
            found.append((ticks[number][0], ticks[partner[number]][1]))
            number = partner[number]
        number += 1
    return sorted(found)


def path_of(target, folder):
    """The path that a link's target names, or None when it names a web page, a heading, or nothing here.

    A path that is not there is given back too when it can only be a path of this computer: it starts with ~/, a drive or
    file://, or its first folder is here. A link such as /docs/start in the text of a web site is not one.
    """
    target = target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1:target.rindex(">")]
        readings = [target]
    else:
        target = without_title(target)
        readings = [re.sub(r"\\([()\[\] ])", r"\1", target)] + ([target] if system.WINDOWS else [])      # a path has them there
    here = HERE_RE.match(unquote(target)) is not None
    if target.lower().startswith("file://"):
        if not re.match("(?i:file://(?:localhost)?/)", target) and not (system.WINDOWS and HERE_RE.match(target[7:])):
            return None                                    # it names another computer
        readings, here = [re.sub("^(?i:file://(?:localhost)?)", "", reading) for reading in readings], True
    elif not target or target[0] in "#?" or target.startswith("//") or "://" in target:
        return None
    forms = []
    for form in (way for reading in readings for way in (reading, unquote(reading))):
        for shorter in (form, form.partition("#")[0], LINE_RE.sub("", form.partition("#")[0])):
            if system.WINDOWS:
                shorter = re.sub(r"^[\\/](?=[A-Za-z]:)", "", shorter)                 # /C:/site is C:/site
            if shorter and "\x00" not in shorter:
                path = os.path.normpath(os.path.join(folder, os.path.expanduser(shorter)))
                if path not in forms and not system.is_elsewhere(path, folder):
                    forms.append(path)
    for form in forms:
        if os.path.lexists(form):
            return form
    parts = Path(forms[-1]).parts if forms else ()
    if forms and here or (target.startswith("/") and len(parts) > 2 and os.path.isdir(os.path.join(parts[0], parts[1]))):
        return forms[-1]
    return None


def without_title(target):
    """A target without the title that may follow it, as in `logo.png "The logo"`."""
    if target[-1:] in ("'", '"'):
        opening = target.rfind(target[-1], 0, -1)
        if opening > 0 and target[opening - 1] in " \t":
            return target[:opening].rstrip()
    return target


def named_files(text):
    """The files that a text names by their path alone, without a link. Only those that are there."""
    parts, done, files = [], 0, []
    for label, _, end in links_in(text):
        if end:
            parts.append(text[done:label])                 # empty when a link stands in another one's label
            done = max(done, end + 1)
    for number, match in enumerate(PATH_RE.finditer(" ".join(parts + [text[done:]]))):
        if number == LINKS_MAX:
            break
        name = match.group(match.lastindex)
        name = name.rstrip(".,:;!?") if match.lastindex == 4 else name
        for form in (name, LINE_RE.sub("", name)):
            path = os.path.expanduser(form)
            if form not in files and not system.is_elsewhere(path, Path.home()) and os.path.isfile(path):
                files.append(form)
                break
    return files


def target_for(path):
    """A path as a link's target: as it is, between < and > when it has a space or a bracket, and with %20 and the like when
    it has a character that would mean something else there. One of Windows gets slashes, as in C:/site/logo.png."""
    drive, path = os.path.splitdrive(str(path).replace("\\", "/") if system.WINDOWS else str(path))
    if re.search(r"[<>%\\#?]|[^\S ]|:[0-9]", path):
        return drive + "".join(char if re.match(r"[^\s()<>%\\#?:]", char) else quote(char, safe="") for char in path)
    return f"<{drive}{path}>" if re.search(r"[ ()]", path) else drive + path


def label_for(text):
    """A file's name as a link's label, with nothing in it that would end the label or be taken for Markdown."""
    return re.sub(r"([\\\[\]*_`<>])", r"\\\1", CONTROL_RE.sub("?", text))
