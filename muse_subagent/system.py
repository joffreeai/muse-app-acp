"""What differs between Windows and the other systems, in one place.

- **An open file stands in the way.** On Windows, a file that some program has open can't be renamed, replaced or deleted,
  and neither can a folder that it is in. A virus scanner or a reader does that for a moment to any file. So whatever may
  meet one is tried again for a while (`patiently`).
- **Names.** Some names that a Mac or Linux takes can't be a file's name on Windows, or mean something else there, such as a
  printer (`is_name`, `as_name`).
- **Links.** Windows has a second kind of link to a folder, the junction, which looks like a folder (`is_link`).
- **Other computers.** To ask Windows whether `\\\\server\\share\\file` is there signs in to that server, with a hash of the
  user's password. So a path that comes from a text is looked at first (`is_elsewhere`), and Muse can't send a file that
  makes Windows do it by itself (`acts_alone`).
- **Downloads.** Windows warns before it runs a file that came from elsewhere, but only when it is told so (`mark_as_download`).

Python 3.9 standard library only. Tests: tests/test_system.py.
"""
import contextlib
import errno
import os
import re
import stat
import sys
import time
from pathlib import Path

WINDOWS = os.name == "nt"

if WINDOWS:
    import msvcrt
else:
    import fcntl

# How an absolute path begins in a text.
ABSOLUTE = r"[A-Za-z]:[\\/]" if WINDOWS else "/"
# A new folder's mode. On Windows it has the rights of the folder that it is in, and in the home folder these keep other users
# out. Python 3.12 and newer would give 0700 a meaning there, and then no other program of the user could open the folder.
PRIVATE = 0o777 if WINDOWS else 0o700
PATH_MAX = 259 if WINDOWS else None                       # characters of a whole path: most programs on Windows open no longer one
PATIENCE = 5                                              # seconds
LOCK_AGAIN = 0.02                                         # seconds
NAME_SURROGATE = 0x20000000                               # in a reparse tag: it is a link to something else
BAD_IN_NAMES_RE = re.compile(r'[<>:"|?*\\/\x00-\x1f]')
DEVICE_RE = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])(?: *\..*)?", re.I | re.S)
# Windows reads these as soon as it shows the folder that they are in. They can name an icon, or a place, on another computer.
ACTS_ALONE_RE = re.compile(r"desktop\.ini|.*\.(?:lnk|url|website|scf|library-ms|searchconnector-ms|appref-ms|(?:desk)?theme(?:pack)?)", re.I | re.S)


def lock(handle, wait=True):
    """Hold the lock of an open file, until it is closed or this program ends. False when another one holds it, and `wait` is
    False."""
    while True:
        try:
            if WINDOWS:
                os.lseek(handle, 0, os.SEEK_SET)
                msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)          # the other way, LK_LOCK, looks only once a second
            else:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            return True
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN):
                raise
        if not wait:
            return False
        time.sleep(LOCK_AGAIN)


def patiently(act, *args, seconds=None):
    """Do something to a file or a folder. On Windows, try again for so long while another program has it open."""
    ends = time.monotonic() + (PATIENCE if seconds is None else seconds)
    while True:
        try:
            return act(*args)
        except PermissionError:
            if not WINDOWS or time.monotonic() > ends:
                raise
        time.sleep(LOCK_AGAIN)


def open_file(path, flags, mode=0o600):
    """`os.open`, for a file whose path may end in a symlink: that one is not followed, but gives ELOOP."""
    if not WINDOWS:
        return os.open(path, flags | os.O_NOFOLLOW, mode)
    try:
        info = patiently(os.lstat, path)                   # Windows has no flag for "do not follow", so this looks first
    except FileNotFoundError:
        info = None
    if info and is_link(info):
        raise OSError(errno.ELOOP, "a symlink", str(path))
    if info and stat.S_ISDIR(info.st_mode):                # else it is taken for a file that somebody has open
        raise IsADirectoryError(errno.EISDIR, "a folder", str(path))
    return patiently(os.open, path, flags | os.O_BINARY | os.O_NOINHERIT, mode)


def is_link(info):
    """Whether this `os.lstat` is that of a symlink, or of a junction."""
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE)


def is_hidden(path):
    """Whether a file or a folder is hidden: by a dot in front of its name, or by Windows' own mark. A drive is not."""
    name = os.path.basename(path)
    if name.startswith(".") or not WINDOWS or not name:
        return name.startswith(".")
    try:
        return bool(os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)
    except OSError:
        return True                                        # who asks wants to keep a secret: in doubt, it is one


def is_name(text):
    """Whether a file can have this name on this computer."""
    return not WINDOWS or not (BAD_IN_NAMES_RE.search(text) or text.endswith((".", " ")) or DEVICE_RE.fullmatch(text))


def as_name(text):
    """This name, or one like it that a file can have on this computer."""
    if is_name(text):
        return text
    text = re.sub(r"[. ]+$", lambda end: "_" * len(end.group()), BAD_IN_NAMES_RE.sub("_", text))
    return text if is_name(text) else f"_{text}"


def acts_alone(name):
    """Whether Windows does something with a file of this name before anybody opens it."""
    return WINDOWS and ACTS_ALONE_RE.fullmatch(name) is not None


def mark_as_download(path):
    """Tell Windows that a file came from elsewhere, as a browser does: it then warns before it runs the file, and Office opens
    it without its macros."""
    if WINDOWS:
        with contextlib.suppress(OSError), open(f"{path}:Zone.Identifier", "w", encoding="ascii") as stream:          # some disks can't keep it
            stream.write("[ZoneTransfer]\nZoneId=3\n")


def is_elsewhere(path, folder, links=40):
    """Whether this path leads to another computer, or to a device, and not to where the folder is: by itself, or through one of
    the links on its way. Only on Windows, where a look at such a place signs in there. The folder must be one of the user's own:
    this looks at where it is."""
    if not WINDOWS:
        return False
    path = os.path.normpath(path)
    drive, home = (os.path.splitdrive(one)[0].lower() for one in (path, os.path.normpath(folder)))
    if drive != home and re.fullmatch("[a-z]:", drive) is None:
        return True
    for place in (*map(str, reversed(Path(path).parents)), path):          # from the drive on: nothing behind a link is looked at
        try:
            target = os.readlink(place) if is_link(os.lstat(place)) else None
        except ValueError:                                 # a kind of link that Python can't read
            return True
        except OSError:
            return False                                   # it is not there, and so nothing below it is
        if target is None or target.lower().startswith("\\\\?\\volume{"):             # that is another disk of this computer
            continue
        target = os.path.join(os.path.dirname(place), target.replace("\\\\?\\UNC\\", "\\\\", 1).replace("\\\\?\\", "", 1))
        return links == 0 or is_elsewhere(target + path[len(place):], os.path.realpath(folder), links - 1)
    return False


def is_gone(error):
    """Whether this OSError says that nobody reads what this program writes any more. Windows calls that an invalid argument."""
    return isinstance(error, BrokenPipeError) or (WINDOWS and error.errno == errno.EINVAL and error.filename is None)


def is_terminal(stream):
    """Whether this is a terminal, with somebody in front of it. Python calls Windows' `NUL` one too, where all input ends."""
    if not WINDOWS or not stream.isatty():
        return stream.isatty()
    import ctypes
    from ctypes import wintypes
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(wintypes.DWORD())))


def write_plainly():
    """Write UTF-8 and plain line ends to a pipe or a file. On Windows, Python would write another encoding there."""
    for stream in (sys.stdout, sys.stderr):
        if WINDOWS and stream is not None and not is_terminal(stream):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
