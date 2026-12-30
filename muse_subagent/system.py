"""What differs between Windows and the other systems, in one place.

- **An open file stands in the way.** On Windows, a file that some program has open can't be renamed, replaced or deleted,
  and neither can a folder that it is in. A virus scanner or a reader does that for a moment to any file. So whatever may
  meet one is tried again for a while (`patiently`).
- **Names.** Some names that a Mac or Linux takes can't be a file's name on Windows, or mean something else there, such as a
  printer (`is_name`, `as_name`).
- **Links.** Windows has a second kind of link to a folder, the junction, which looks like a folder (`is_link`).
- **Other computers.** To ask Windows whether `\\\\server\\share\\file` is there signs in to that server, with a hash of the
  user's password. So a path that comes from a text is looked at first (`is_elsewhere`).

Python 3.9 standard library only. Tests: tests/test_system.py.
"""
import errno
import os
import re
import stat
import sys
import time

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


def patiently(act, *args):
    """Do something to a file or a folder. On Windows, try again while another program has it open."""
    ends = time.monotonic() + PATIENCE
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
    return stat.S_ISLNK(info.st_mode) or (WINDOWS and bool(info.st_reparse_tag & NAME_SURROGATE))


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


def is_elsewhere(path, folder):
    """Whether this path leads to another computer, or to a device, and not to where the folder is. Only on Windows, where
    the path alone can do that."""
    drive, home = (os.path.splitdrive(os.path.normpath(one))[0].lower() for one in (path, folder))
    return WINDOWS and drive != home and re.fullmatch("[a-z]:", drive) is None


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
