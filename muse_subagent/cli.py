"""muse-subagent: Muse, Meta's agent app, as a subagent of your coding agent.

    muse-subagent mcp <account>      be an MCP server, for Claude Code, Codex and other agents: they start this, and talk to it
                                     over stdin and stdout. --wait SECONDS is the longest that one call may take
    muse-subagent acp <account>      be an agent, for T3 Code and other clients of the Agent Client Protocol (ACP)
    muse-subagent setup <account>    make the account's folder, and say how to add Muse to each client. With Muse's public key
                                     on stdin, print the key's line for ~/.ssh/authorized_keys
    muse-subagent status [--json]    how each account stands: is Muse there, how much of its allowance is used, what is waiting

Exit codes: 0 done, 1 refused or failed (the reason is on stderr), 2 wrong usage.

Python 3.9 standard library only. Tests: tests/test_cli.py.
"""
import argparse
import json
import os
import select
import stat
import sys

from . import acp, config, keys, mcp, tasks
from .paths import Refused, check_id

LONG_WAIT = 3600                   # seconds: Muse gives a task up after about an hour
HOW_TO_ADD = """

Claude Code: run
    claude mcp add --scope user {account} -- {program} mcp {account} --wait {wait}

Codex: add to ~/.codex/config.toml
    [mcp_servers.{account}]
    command = "{program}"
    args = ["mcp", "{account}", "--wait", "{wait}"]
    tool_timeout_sec = {timeout}

T3 Code: Settings, Providers, Add provider, Local command
    command: {program}
    arguments: acp, and {account}
"""


def how_to_add(account, program):
    """What to add to each client, so that its agents can use this account."""
    return HOW_TO_ADD.format(program=program, account=account, wait=LONG_WAIT, timeout=LONG_WAIT + 300)


def say(text=""):
    print(text, flush=True)


def note(text):
    print(f"muse-subagent: {text}", file=sys.stderr, flush=True)


def read_piped(stream):
    """Text piped to the command, or None when nothing is: a terminal, /dev/null, an idle pipe, or an empty one."""
    try:
        mode = os.fstat(stream.fileno()).st_mode
    except (AttributeError, OSError, ValueError):               # not a real file: a test's stand-in
        mode = 0
    if stat.S_ISCHR(mode):
        return None
    if (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)) and not select.select([stream.fileno()], [], [], 1.0)[0]:
        return None
    data = stream.read(keys.MAX_KEY_INPUT + 1)
    if len(data) > keys.MAX_KEY_INPUT:
        raise Refused("that is too much text for a public key")
    return data if data.strip() else None


def account_of(args):
    return config.Account(check_id(args.account, "an account's name"))


def serve_acp(args):
    serve(acp.Agent(account_of(args), sys.stdin.buffer, sys.stdout.buffer))


def serve_mcp(args):
    folder = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()          # Claude Code names the project; others start us in it
    serve(mcp.Tools(account_of(args), folder, sys.stdin.buffer, sys.stdout.buffer, args.wait))


def serve(server):
    server.serve()
    os._exit(0)                    # at once: a thread may still be waiting for Muse, which goes on without this program


def setup(args):
    account = account_of(args)
    key = read_piped(sys.stdin)
    if key:
        key, comment, fingerprint = keys.parse_public_key(key, account.name, config.now_utc().strftime("%Y-%m-%d"))
        line = keys.authorized_line(account.name, config.program("muse-gate"), key, comment)
    tasks.make_folders(account)
    note(f"the account's folder is ready: {account.root}")
    if key:
        note(f"the key's fingerprint is {fingerprint}: compare it with what Muse shows")
        note("add this line to ~/.ssh/authorized_keys on this computer (this program never changes that file):")
        say(line)
    else:
        note(f"to let Muse in, save its public key as {account.root / 'key.pub'}, and give it to this command: "
             f"{config.program('muse-subagent')} setup {account.name} < {account.root / 'key.pub'}")
    note("to add Muse to the agent that you use:" + how_to_add(account.name, config.program("muse-subagent")))
    return 0


def status(args):
    views = [tasks.look(account) for account in config.all_accounts()]
    if args.json:
        say(json.dumps(views, indent=2))
        return 0
    if not views:
        note("no account is set up here: start with `muse-subagent setup muse-1`")
        return 0
    rows = [("ACCOUNT", "CAN TAKE A TASK", "MUSE ASKED FOR WORK", "ALLOWANCE USED", "WAITING", "AT WORK")]
    for view in views:
        used, age = view["used_percent"], view["heartbeat_age"]
        rows.append((view["account"], "no" if view["problem"] else "yes", "never" if age is None else f"{tasks.fmt_age(age)} ago",
                     "not known" if used is None else f"{used:g}%" + (f", resets {view['resets_at']}" if view["resets_at"] else ""),
                     str(view["waiting"]), str(view["claimed"])))
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        say("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
    for view in views:
        if view["problem"]:
            say(f"{view['account']}: {view['why']}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="muse-subagent", description="Muse, Meta's agent app, as a subagent of your coding agent.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, run, text in (("mcp", serve_mcp, "be an MCP server: Claude Code, Codex and other agents start this"),
                            ("acp", serve_acp, "be an agent: T3 Code and other ACP clients start this"),
                            ("setup", setup, "make an account's folder, and say how to add Muse to your agent"),
                            ("status", status, "how each account stands")):
        one = commands.add_parser(name, help=text, description=text)
        one.set_defaults(run=run)
        if name == "status":
            one.add_argument("--json", action="store_true", help="print the data as JSON")
        else:
            one.add_argument("account", help="the account's name here, such as muse-1")
        if name == "mcp":
            one.add_argument("--wait", type=int, default=mcp.WAIT, metavar="SECONDS",
                             help="the longest that one call may take, below the client's own limit (default: %(default)s)")
    return parser


def main(argv):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else 2
    try:
        return args.run(args)
    except Refused as error:
        note(str(error))
    except BrokenPipeError:
        pass
    except OSError as error:
        note(f"{error.strerror or error.__class__.__name__}")
    except KeyboardInterrupt:
        return 130
    return 1
