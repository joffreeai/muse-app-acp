# Rules for changing this repository

They apply to everyone, person or agent, who changes `muse-subagent`.

## Pull requests and tests

- Every change goes through a pull request, and CI must pass before the merge.
- Before a pull request, run the tests twice from the repository's folder: with Python 3.9 (on a Mac, `/usr/bin/python3`) and with a newer one:

  ```bash
  python3 -m unittest discover -s tests -p "test_*.py" -v
  ```

- No test reads or writes outside a temporary home folder, or opens a network connection. The one exception is `tests/over_ssh.py`: it lets a key in at the computer that it runs on, so it runs only in CI.

## Code

- Python's standard library only, and Python 3.9: no `match` statement, no `X | Y` in annotations, no `hashlib.file_digest`, no backslash in the expression of an f-string.
- It runs on a Mac, Windows and Linux. What is different on Windows is in `muse_subagent/system.py`: use its `open_file`, `is_link`, `patiently` and the others, and never `os.O_NOFOLLOW`, `fcntl` or `os.path.islink` elsewhere. A file that is open can't be moved or replaced there, and neither can a folder that it is in.
- Match ids with `fullmatch`, never with `$`, which lets a newline through.
- `muse-side/hook.sh` runs on bash 3.2 and needs no `jq`.
- A text from a client or from Muse can be long, and can be anything: no pattern may run over all of it in more than one pass.
- The MCP server and the ACP agent share what they can: `muse_subagent/jsonrpc.py`, `muse_subagent/follow.py` and `muse_subagent/report.py`. No SDK is used: the official one needs a newer Python and an install, and this program runs with neither.

## The security boundary

- `bin/muse-gate`, `muse_subagent/gate.py`, `muse_subagent/runs.py`, `muse_subagent/paths.py`, `muse_subagent/system.py`, `muse_subagent/keys.py` and `muse_subagent/connect.py` decide what Muse can do on the computer. `allowed` in `muse_subagent/prompt.py` decides which files go to Muse. `typed_by_the_user` in `muse_subagent/t3.py` decides whether Muse hears that its owner asks: in any doubt, it does not. A change to one of them comes with a test that fails without the change.
- `docs/security.md` stays true.
- A refusal of the gate never names a folder of the computer, and its log never holds a file's contents.
- A change to `muse-side/charter.md`, `muse-side/hook.sh` or `muse-side/gate` reaches no account by itself: they are installed on Muse's computer. Say so in the pull request.

## Texts

- Keep them true. A new command, tool, verb, status or limit goes into `SKILL.md` or the file in `docs/` in the same pull request. `tests/test_docs.py` checks the names and the numbers.
- Nothing personal in any file: no home folder's path, name, email address, tailnet address, fingerprint, issue key or thread id. `tests/test_docs.py` looks for them in every file. For private words of your own, put one regular expression a line in `tests/denylist.private.txt`, which git ignores.
- Samples and tests are made up: no real output of a Muse account, no real task id.
- Give a section number of Muse's terms only after you read it in the current ones.
