"""Muse's public key, checked, and the one line that lets it in: a line of the file in which the SSH server finds the keys that it
takes, `authorized_keys`.

Nothing here reads or writes a file: `connect.py` does. The key comes in as text (the `.pub` file that Muse shows); it is never
echoed back in a message, and a private key is refused.

Python 3.9 standard library only. Tests: tests/test_core.py.
"""
import base64
import binascii
import hashlib
import re
import shlex

from .paths import Refused, clean

KEY_TYPE = "ssh-ed25519"
BLOB_PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"      # the key type, then the 32-byte key
BLOB_LENGTH = len(BLOB_PREFIX) + 32
MAX_KEY_INPUT = 8192
COMMENT_RE = re.compile(r"[A-Za-z0-9._@-]{1,100}")
TAILSCALE = "100.64.0.0/10,fd7a:115c:a1e0::/48"                  # the addresses of every device in a Tailscale network
# A path in quotes that cmd, PowerShell and Git's Bash all read as it stands. PowerShell takes curly quotes for straight ones.
WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\"%$`\u201c\u201d\u201e\x00-\x1f\x7f]+")


def parse_public_key(text, account, today):
    """(base64 of the key, comment, fingerprint) for exactly one `ssh-ed25519` public key. Else Refused.

    The comment is the key's own when it starts with the account's name and has only safe characters; otherwise it is
    `<account>-<today>`, so that a stranger's text never lands in `authorized_keys`.
    """
    if "PRIVATE KEY" in text:
        raise Refused("that is a private key: never give one to anyone. Give the public key (the .pub file)")
    lines = [line.strip() for line in text.replace("\r", "").split("\n") if line.strip()]
    if not lines:
        raise Refused("no public key was given")
    if len(lines) != 1:
        raise Refused("give exactly one public key, on one line")
    fields = lines[0].split(None, 2)
    if len(fields) < 2 or fields[0] != KEY_TYPE:
        raise Refused(f"expected one line `{KEY_TYPE} <key> [comment]`: only {KEY_TYPE} keys, with no options before them")
    try:
        blob = base64.b64decode(fields[1], validate=True)
    except (binascii.Error, ValueError):
        raise Refused("the key is not valid base64") from None
    if len(blob) != BLOB_LENGTH or not blob.startswith(BLOB_PREFIX):
        raise Refused(f"the key is not a {KEY_TYPE} public key")
    comment = fields[2].strip() if len(fields) == 3 else ""
    if not (COMMENT_RE.fullmatch(comment) and comment.startswith(account)):
        comment = f"{account}-{today}"
    return fields[1], comment, fingerprint(blob)


def fingerprint(blob):
    """The SHA256 fingerprint `ssh-keygen -l` shows."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")


def authorized_line(words, account, key, comment, shell="sh"):
    """The line for the SSH server: this key can run the gate for this account, and nothing else.

    `words` start the gate, and `shell` is what the SSH server starts a command with: sh, or on Windows cmd or powershell.

    `from=` lets it in from Tailscale's addresses only. `restrict` turns off the shell's extras (no pty, no forwarding, no
    agent, no X11, no rc file), and `command=` makes sshd run only the gate, whatever the key's owner asks for.
    """
    if shell == "sh":
        command = shlex.join([*words, account])
        good = re.search(r"[\"\\\x00-\x1f\x7f]", command) is None
    else:                                                  # sshd reads \" as a quote, and every other backslash as itself
        command = " ".join(f'\\"{word}\\"' for word in words) + f" {account}"
        command = f"& {command}; exit $LASTEXITCODE" if shell == "powershell" else command
        good = all(WINDOWS_PATH_RE.fullmatch(word) for word in words)
    if not good:
        raise Refused(f"the SSH server could not start the gate from a path like this one: {clean(' '.join(words), 300)}")
    return f'from="{TAILSCALE}",restrict,command="{command}" {KEY_TYPE} {key} {comment}'


def with_line(data, line, account):
    """The bytes of a list of keys with this line in it: in the place of the account's older ones, or at the end. Refused when
    the line's key is there for something else, because the SSH server takes the first line that has the key."""
    older = re.compile(rf"muse-gate(?:'|\\\")? {re.escape(account)}[\";]")
    key, kept, there = line.split()[-2], [], False
    for one in data.split(b"\n"):
        text = one.decode("utf-8", "replace").strip()
        if text.startswith("#"):
            kept.append(one)
        elif older.search(text):
            kept += [] if there else [one if text == line else line.encode("utf-8")]
            there = True
        elif key in text.split():
            raise Refused("the SSH server takes this key already, for something else. Remove the line with it first")
        else:
            kept.append(one)
    if not there:
        kept[-1:] = [*filter(None, kept[-1:]), line.encode("utf-8"), b""]
    return b"\n".join(kept)
