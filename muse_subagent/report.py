"""What came of a task, as the client shows it: Muse's report, with links that open here, and the files it did not show.

Python 3.9 standard library only. Tests: tests/test_report.py.
"""
import os
import re

from . import links
from .tasks import fmt_size

TEXT_MAX = 100000                  # characters of Muse's report: the rest stays in result.md
SHOWN_MAX = 10                     # pictures, sounds and films are shown when there are no more of them than this
LISTED_MAX = 50
MEDIA = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".mp3", ".wav", ".m4a", ".ogg", ".mp4", ".mov", ".webm")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
WEB_RE = re.compile(r"\s*<?(?:https?://|mailto:|#)", re.I)
FIRST_LINES = {"blocked": "Muse is blocked: the task needs something that it does not have.",
               "cancelled": "The task was cancelled."}


def write(result, notes=()):
    text, shown = with_links(CONTROL_RE.sub("", result.text.replace("\r\n", "\n")), result.folder)
    if len(text) > TEXT_MAX:
        text = f"{text[:TEXT_MAX]}\n\n(The report is long. The whole of it is in {link('result.md', result.folder / 'result.md')}.)"
    parts = [FIRST_LINES.get(result.status), text, listed(result, shown), *(f"Note: {note}" for note in notes)]
    return "\n\n".join(part for part in parts if part)


def with_links(text, folder):
    """Muse's text, with links to the task's files that open on this computer, and the paths of the files that it shows: a
    picture, a sound or a film counts only when the text embeds it. A link that leads neither to one of them nor to the web
    could open another file here, so it becomes text, and so does what only looks like a link."""
    if text.count("](") > links.LINKS_MAX:              # `links` reads no more of them, and no honest report has so many
        return text.replace("](", "] ("), set()
    parts, done, shown = [], 0, set()
    inside = os.path.realpath(folder) + os.sep
    for one in links.every(text, folder, folder / "out"):
        path = os.path.realpath(one.path) if one.path else ""
        if path.startswith(inside) and os.path.isfile(path):
            parts += [text[done:one.start], links.target_for(path)]
            done = one.end
            if one.embedded or not is_media(path):
                shown.add(path)
        elif one.end is None or not WEB_RE.match(text[one.start:one.end]):
            parts.append(text[done:one.start - 1] + " ")
            done = one.start - 1
    return "".join(parts) + text[done:], shown


def listed(result, shown):
    """The files that Muse's text does not show."""
    rest = [(relative, path, size) for relative, path, size in result.files if os.path.realpath(path) not in shown]
    media = [file for file in rest if is_media(file[1])]
    media = media if len(media) <= SHOWN_MAX else []
    others = [file for file in rest if file not in media]
    lines = [f"- {link(relative, path)} ({fmt_size(size)})" for relative, path, size in others[:LISTED_MAX]]
    if len(others) > LISTED_MAX:
        lines.append(f"- and {len(others) - LISTED_MAX} more in {link('the folder', result.folder / 'out')}")
    return "\n\n".join([f"!{link(relative, path)}" for relative, path, _ in media] + (["\n".join(lines)] if lines else []))


def is_media(path):
    return str(path).lower().endswith(MEDIA)


def link(name, path):
    return f"[{links.label_for(name)}]({links.target_for(os.path.realpath(path))})"
