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

LINKS_MAX = 10000                  # a text's further links are left as they are
LABEL_MAX, TARGET_MAX = 1000, 4096 # characters
TARGET_RE = re.compile(r"[ \t]*<[^<>\n]*>[^()\n]*(?=\))|(?:\\.|[^()\\\n]|\([^()\n]*\))+(?=\))")
FENCE_RE = re.compile(r"[ \t]*(`{3,}|~{3,})")
LINE_RE = re.compile(r":[0-9]+(?::[0-9]+)?(?:-[0-9]+)?$")
PATH_RE = re.compile(r"`(~?/[^`\n]+)`|\"(~?/[^\"\n]+)\"|'(~?/[^'\n]+)'|(?<![\w/.:~\\<(-])(~?/[^\s\"'`<>()\[\]{}|*]+)")


class Link:
    """A link in a text: `start` and `end` of its target, between the brackets, the path that it names here, or None, and
    whether it is `embedded`, as in `![logo](logo.png)`."""

    def __init__(self, start, end, path, embedded):
        self.start, self.end, self.path, self.embedded = start, end, path, embedded


def every(text, *folders):
    """The links in a text. A relative one is looked up in each of the folders."""
    return [Link(start, end, next(filter(None, (path_of(text[start:end], folder) for folder in folders)), None),
                 text[label - 1:label] == "!") for label, start, end in links_in(text)]


def find(text, *folders):
    """The links in a text that name something on this computer."""
    return [link for link in every(text, *folders) if link.path]


def links_in(text):
    """[(where the label starts, where the target starts, where it ends)] for the links outside code, in order."""
    found, code, done = [], iter(code_in(text)), 0
    code_start, code_end = next(code, (len(text), len(text)))
    for number, match in enumerate(re.finditer(r"\]\(", text)):
        middle, start = match.span()
        while code_end <= middle:
            code_start, code_end = next(code, (len(text), len(text) + 1))
        if number == LINKS_MAX:
            break
        if middle < done or code_start <= middle:
            continue
        window = text[start:start + TARGET_MAX]
        target = TARGET_RE.match(window) if ")" in window else None
        label = label_before(text, middle) if target else None
        if label is not None:
            done = start + target.end()
            found.append((label, start, done))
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


def code_in(text):
    """[(start, end)] for the code in a text, in order: blocks between ``` lines, and pieces of a paragraph between
    backticks."""
    found, ticks, paragraph, place, fence, begin = [], [], 0, 0, None, 0
    for line in text.split("\n"):
        end = place + len(line)
        opening = FENCE_RE.match(line)
        if fence:
            if opening and opening.group(1).startswith(fence) and not line[opening.end():].strip():
                found.append((begin, end))
                fence = None
        elif opening:
            fence, begin, paragraph = opening.group(1), place, paragraph + 1
        elif not line.strip():
            paragraph += 1
        else:
            ticks += [(place + tick.start(), place + tick.end(), paragraph) for tick in re.finditer("`+", line)]
        place = end + 1
    if fence:
        found.append((begin, len(text)))
    partner, latest = [None] * len(ticks), {}              # the next backticks of the same number in the same paragraph
    for number in range(len(ticks) - 1, -1, -1):
        start, end, paragraph = ticks[number]
        partner[number] = latest.get((paragraph, end - start))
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

    A path that is not there is given back too when it can only be a path of this computer: it starts with ~/ or file://,
    or its first folder is here. A link such as /docs/start in the text of a web site is not one.
    """
    target = target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1:target.rindex(">")]
    else:
        target = re.sub(r"\\([()\[\] ])", r"\1", without_title(target))
    here = target.startswith("~/")
    if target.lower().startswith("file://"):
        host, _, rest = target[7:].partition("/")
        if host not in ("", "localhost"):
            return None
        target, here = "/" + rest, True
    elif not target or target[0] in "#?" or target.startswith("//") or "://" in target:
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
        parts.append(text[done:label])                     # empty when a link stands in another one's label
        done = max(done, end + 1)
    for number, match in enumerate(PATH_RE.finditer(" ".join(parts + [text[done:]]))):
        if number == LINKS_MAX:
            break
        name = match.group(match.lastindex)
        name = name.rstrip(".,:;!?") if match.lastindex == 4 else name
        for form in (name, LINE_RE.sub("", name)):
            if form not in files and os.path.isfile(os.path.expanduser(form)):
                files.append(form)
                break
    return files


def target_for(path):
    """A path as a link's target: as it is, between < and > when it has a space or a bracket, and with %20 and the like when
    it has a character that would mean something else there."""
    path = str(path)
    if re.search(r"[<>%\\#?]|[^\S ]|:[0-9]", path):
        return "".join(char if re.match(r"[^\s()<>%\\#?:]", char) else quote(char, safe="") for char in path)
    return f"<{path}>" if re.search(r"[ ()]", path) else path


def label_for(text):
    """A file's name as a link's label, with nothing in it that would end the label or be taken for Markdown."""
    return re.sub(r"([\\\[\]*_`<>])", r"\\\1", re.sub(r"[\x00-\x1f\x7f]", "?", text))
