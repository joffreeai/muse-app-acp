"""Let Muse in, and tell Muse where to connect to: what `muse-subagent allow` and `muse-subagent message` do.

- `allow` adds Muse's key to the ones that this computer's SSH server takes. That list is the only file outside `~/muse-tasks`
  that this program changes, and it does so only when the user has seen the line and typed `yes` in a terminal.
- `message` makes one of the three messages for Muse, and puts it on the clipboard: only the user can send it.

Python 3.9 standard library only. Tests: tests/test_connect.py.
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from . import config, keys, system
from .paths import Refused, clean, make_private_folders, remove, temp_name

ADMINISTRATORS, THE_SYSTEM = "S-1-5-32-544", "S-1-5-18"          # Windows' names for them in every language
# Where Tailscale's program is when it is not among the commands: in the Mac's app, and in its folder on Windows.
TAILSCALE_AT = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", r"C:\Program Files\Tailscale\tailscale.exe")
MESSAGES = ("setup", "address", "hook")
SERVER_IS_OFF = {"darwin": "Turn on Remote Login: System Settings, General, Sharing",
                 "win32": "In a terminal with administrator rights, run `Start-Service sshd`. If that fails, install OpenSSH Server first",
                 }.get(sys.platform, "Install openssh-server, and start it")
START_UP = ("PowerShell's `$PROFILE`, or `AutoRun` in the registry, under HKEY_CURRENT_USER\\Software\\Microsoft\\Command Processor"
            if system.WINDOWS else "`.zshenv` or `.bashrc`")


def say(text=""):
    print(text, flush=True)


def ask(program, *words, **more):
    """What a program prints, or None when it is not here, fails or hangs."""
    try:
        done = subprocess.run([program, *words], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
                              **{"stdin": subprocess.DEVNULL, **more})
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def of_windows(name):
    """The path of one of Windows' own programs. Git's Bash has others with the same name."""
    return os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", name)


# --- the key

def allow(account, answer=input):
    """Show the user the line that lets Muse in, and add it when they type yes."""
    again = config.command(*config.program("muse-subagent"), "allow", account.name)
    if not system.is_terminal(sys.stdin):
        where = "PowerShell, as Git Bash gives this program no terminal" if system.WINDOWS else "a terminal"
        raise Refused(f"only the user lets Muse in. They open {where}, and run: {again}")
    if not account.is_set_up():
        raise Refused(f"{account.name} is not set up on this computer: `setup` comes first")
    key, comment, fingerprint = keys.parse_public_key(read_key(account), account.name, config.now_utc().strftime("%Y-%m-%d"))
    words = config.program("muse-gate")
    line = keys.authorized_line(words, account.name, key, comment, server_shell())
    path, of_administrators = keys_file()
    if of_administrators and not is_elevated():
        raise Refused("this Windows account is an administrator's, and only a terminal with administrator rights may change the list "
                      f"of its keys. Press Windows+X, choose Terminal (Admin), and run: {again}")
    old = path.read_bytes() if path.exists() else b""
    new = keys.with_line(old, line, account.name)
    if new == old:
        say(f"Muse's key is in {path} already.")
        return
    say(f"The key that you were given for {account.name} has this fingerprint:\n    {fingerprint}")
    say("Compare it with the one that Muse showed you.\n")
    say(f"If they are the same, this line lets Muse in. It goes into {path}" +
        ("" if new.startswith(old) else f", in the place of the one for {account.name} there") + f":\n    {line}")
    say("With it, Muse's key can start one program here, muse-gate, and only over Tailscale.\n")
    if any("WindowsApps" in word for word in words):
        say("This Python is from the Microsoft Store, and may not start for the SSH server. If Muse then can't connect, install another "
            "one with `winget install Python.Python.3.14`, and run this again with that one.\n")
    try:
        said = answer("Add it? Type yes: ")
    except EOFError:
        said = ""
    if said.strip().lower() != "yes":
        raise Refused("nothing was changed")
    write_line(path, line, account, of_administrators)
    say("Muse's key is in the list now.")


def read_key(account):
    path = account.root / "key.pub"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise Refused(f"first save Muse's public key, the one line that starts with {keys.KEY_TYPE}, as {path}") from None
    if len(data) > keys.MAX_KEY_INPUT:
        raise Refused(f"{path} has too much text for a public key")
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")          # PowerShell writes both


def shell_of_windows():
    """The path of the shell with which Windows' SSH server starts a command."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OpenSSH", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as settings:
            return winreg.QueryValueEx(settings, "DefaultShell")[0]
    except FileNotFoundError:
        return of_windows("cmd.exe")


def server_shell():
    """What the SSH server starts a command with, in the words of `keys.authorized_line`."""
    if not system.WINDOWS:
        return "sh"
    shell = shell_of_windows()
    name = os.path.basename(shell).lower()
    if name in ("powershell.exe", "pwsh.exe"):
        return "powershell"
    if name == "cmd.exe" or (name == "bash.exe" and "system32" not in shell.lower()):          # that one is Linux' Bash, in WSL
        return "cmd"
    raise Refused(f"the SSH server starts commands with {shell}, and this program can't write a line for that one. Make cmd.exe, "
                  r"PowerShell or Git's Bash its shell: `DefaultShell` in the registry, under HKEY_LOCAL_MACHINE\SOFTWARE\OpenSSH")


def keys_file():
    """The file with the keys that the SSH server takes for this user, and whether it is the one for Windows' administrators."""
    if system.WINDOWS and ADMINISTRATORS in (ask(of_windows("whoami.exe"), "/groups") or ""):
        folder = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "ssh"
        try:
            settings = (folder / "sshd_config").read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:                          # the server makes this folder itself, and lets no other user write into it
            raise Refused(f"the SSH server was never started on this computer. {SERVER_IS_OFF}") from None
        except PermissionError:
            settings = "AuthorizedKeysFile administrators_authorized_keys"
        if re.search(r"^[ \t]*AuthorizedKeysFile[ \t].*administrators_authorized_keys", settings, re.I | re.M):
            return folder / "administrators_authorized_keys", True
    return Path.home() / ".ssh" / "authorized_keys", False


def is_elevated():
    import ctypes
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def write_line(path, line, account, of_administrators=False):
    """Put the line into the file, whose other lines stay as they are. A new file takes the place of the old one at once, so that
    the user never loses the keys in it. The SSH server reads it only when nobody else can change it."""
    make_private_folders(path.parent)
    path = Path(os.path.realpath(path))                    # some people keep it with their other settings, and link it
    old, mode = (path.read_bytes(), os.stat(path).st_mode & 0o755) if path.exists() else (b"", 0o600)
    temp = temp_name(path.parent, path.name)
    try:
        with os.fdopen(system.open_file(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as stream:
            stream.write(keys.with_line(old, line, account.name))
            stream.flush()
            os.fsync(stream.fileno())
        if not system.WINDOWS:
            os.chmod(temp, mode)
            os.chmod(path.parent, os.stat(path.parent).st_mode & 0o7755)
        elif of_administrators and ask(of_windows("icacls.exe"), temp, "/inheritance:r", "/grant", f"*{ADMINISTRATORS}:F",
                                       "/grant", f"*{THE_SYSTEM}:F") is None:
            raise Refused(f"nothing was changed: Windows did not close the new {path.name} to all but administrators and SYSTEM")
        system.patiently(os.replace, temp, path)
    except BaseException:
        remove(temp)
        raise


# --- the messages

def message(account, which):
    """One of the three messages for Muse."""
    if which == "address":
        return address()
    text = (config.repository() / "muse-side" / f"{which}-message.md").read_text(encoding="utf-8")
    return text.replace("<account>", account.name)


def address():
    """What Muse needs to connect to this computer. Refused when it could not."""
    status = tailscale("status", "--json") or {}
    if status.get("BackendState") != "Running":
        raise Refused("Tailscale is not connected. Open it, and sign in")
    here = next((one for one in (status.get("Self") or {}).get("TailscaleIPs") or () if "." in one), None)
    if here is None:
        raise Refused("this computer has no IPv4 address in Tailscale, and Muse needs one")
    settings = tailscale("debug", "prefs")                 # `tailscale get` tells them too, but an older one doesn't know that
    if not isinstance(settings, dict):
        raise Refused("Tailscale does not tell its settings (`tailscale debug prefs`), and one of them could let Muse in without this "
                      "computer's own SSH server. Update Tailscale")
    if settings.get("ShieldsUp"):
        raise Refused("Tailscale blocks incoming connections. Allow them in its settings, or with `tailscale set --shields-up=false`")
    if settings.get("RunSSH"):
        raise Refused("Tailscale SSH is on, and takes the place of this computer's own SSH server. Turn it off with "
                      "`tailscale set --ssh=false`")
    fingerprint = host_fingerprint("127.0.0.1") or host_fingerprint(here)
    if fingerprint is None:
        raise Refused(f"no SSH server answers on this computer. {SERVER_IS_OFF}")
    noise = shell_noise()
    if noise:
        raise Refused(f"your shell prints something whenever a program starts in it: {clean(noise.strip() or noise)!r}. It would come before "
                      f"every answer for Muse, and no task would begin. Let it print that in a terminal only. Look in {START_UP}")
    return ("Here is what you need to connect to my computer:\n"
            f"- user name: {user_name()}\n- tailnet address: {here}\n- fingerprint of its host key: {fingerprint}\n")


def shell_noise():
    """What the user's shell prints by itself when the SSH server starts a program with it. As a rule, nothing."""
    if system.WINDOWS:
        return ask(shell_of_windows(), "/c" if server_shell() == "cmd" else "-c", "exit")
    import pwd
    shell, (one, other) = pwd.getpwuid(os.getuid()).pw_shell, socket.socketpair()
    with one, other:                                       # Bash reads .bashrc for a program that comes over a network
        other.shutdown(socket.SHUT_WR)
        return ask(shell, "-c", "exit", stdin=one, env={"HOME": str(Path.home()), "SHELL": shell, "PATH": os.defpath, "SSH_CLIENT": "192.0.2.1 1 22"})


def tailscale(*command):
    """What Tailscale's program says, or None when it can't say it."""
    program = shutil.which("tailscale") or next(filter(os.path.exists, TAILSCALE_AT), None)
    if program is None:
        raise Refused("Tailscale is not on this computer. Install it from https://tailscale.com/download, and sign in")
    try:
        return json.loads(ask(program, *command, env={**os.environ, "TAILSCALE_BE_CLI": "1"}) or "null")          # not the Mac's app
    except ValueError:
        return None


def host_fingerprint(host):
    """The fingerprint of the key with which the SSH server shows that it is this computer. None when none answers."""
    for line in (ask("ssh-keyscan", "-T", "5", "-t", "ed25519", host) or "").splitlines():
        fields = line.split()
        if fields[1:2] == [keys.KEY_TYPE] and len(fields) == 3:
            return keys.fingerprint(base64.b64decode(fields[2]))
    return None


def user_name():
    """The name with which this user signs in at the SSH server."""
    if not system.WINDOWS:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    name, domain, computer = (os.environ.get(one, "") for one in ("USERNAME", "USERDOMAIN", "COMPUTERNAME"))
    if domain.lower() == "azuread":
        raise Refused("this Windows account is one of Microsoft Entra ID, and Windows' SSH server lets no such account in with a key. "
                      "Use a local account, or one of an Active Directory domain")
    return name if domain.lower() in ("", computer.lower()) else f"{domain}\\{name}"


def copy(text):
    """Put a text on the clipboard. False when there is none, or no program for it."""
    if system.WINDOWS:
        ways = [([of_windows("clip.exe")], "utf-16-le")]
    elif sys.platform == "darwin":
        ways = [(["pbcopy"], "utf-8")]
    else:
        ways = [(words, "utf-8") for screen, words in (("WAYLAND_DISPLAY", ["wl-copy"]), ("DISPLAY", ["xclip", "-selection", "clipboard"]),
                                                       ("DISPLAY", ["xsel", "--clipboard", "--input"])) if os.environ.get(screen)]
    for words, encoding in ways:
        try:
            done = subprocess.run(words, input=text.encode(encoding), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                                  env={**os.environ, "LC_ALL": "en_US.UTF-8"})          # else pbcopy may take the text for MacRoman
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0:
            return True
    return False
