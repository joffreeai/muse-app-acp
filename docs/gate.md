# The gate

`bin/muse-gate` is all that Muse can use on your computer. Muse's SSH key starts it with the account's name, and it works in that account's folder only, `~/muse-tasks/<account>/`.

On Muse's computer, a small program calls it over SSH: `~/workspace/muse-subagent/gate <verb> ...`.

## The six verbs

One call is one verb. The gate reads it from `$SSH_ORIGINAL_COMMAND`. Anything else exits 2, with `refused: ` and the reason.

| Verb | Does | Prints |
|---|---|---|
| `watch` | Muse's hook asks for work. Its input is what `subscription-status status` prints on Muse's computer: the allowance. It writes the heartbeat and the allowance down, and waits up to 50 seconds for a task | One line: `wake: ` and the command for the agent, or `silent: ` and a reason |
| `claim <id> <number>` | A run of Muse's agent takes the task. The number is that of the wake that started it. When two runs were woken, the first one gets the task, and the other is refused | The number of the run and when Muse ends it, who asks, how to work (`muse-side/how-to-work.md`), the input files, the files that came so far, and the task |
| `get <id> in/<path>` | Sends one input file | The file |
| `put <id> out/<path> <bytes>` | Takes one output file, whole or not at all. When the same file is sent again meanwhile, the later call wins | `put=out/<path> bytes=<n> sha256=<hex> cancel=no` (or `yes`) |
| `touch <id>` | Asks whether the task was cancelled. It does not make the run longer | `cancel=no` or `cancel=yes` |
| `finish <id> <status> <bytes>` | Takes the report, and ends the task with a status | `finished=<id> status=<status>` |

`put` and `finish` say how many bytes come, because a connection that breaks looks like the end of the file. A file has one name everywhere, `in/...` or `out/...`: in the task's text, in the lists and in the commands.

## Statuses

- Muse ends a task as `done`, `blocked` (it needs something that the task does not have), `cancelled` or `failed`.
- The gate ends it as `failed` when its runs or its time are over or no run starts, as `cancelled` when it was cancelled and no run works on it, as `expired` when its time was over before a run started, and as `invalid` when its files can't be read.

## Limits

| What | Limit |
|---|---|
| The text of a task, and the report | 1 MiB each |
| The files that go with a message | 1 GiB together, 1000 files |
| One file from Muse | 1 GiB |
| The files from Muse, for one task | 2 GiB together, 1000 files |
| A path in `in/` or `out/` | 255 bytes, 8 levels, no `..`, no symlink. Two names must differ in more than capital letters: on most Macs and on Windows they are one file |
| The same on Windows | Also only names that a file can have there: no `:`, `?` or `*`, say, no dot or space at the end, and not `nul` or `con`. The whole path has 259 characters at most. And from Muse no file that Windows [acts on by itself](security.md#what-comes-back), such as `.lnk`, `.url` or `desktop.ini` |
| The name of a file from Muse | Also no quote, `$`, backtick or backslash. It may go into a later task, where Muse writes the name in a command |
| A run of Muse's agent | Muse ends it after 10 minutes. It counts as over 660 seconds after its claim |
| Runs for one task | 6 |
| A wake that no run answers | Repeated after 5 minutes, then after 10 and after 20. After 4 in a row the task is given up |
| The time for a task | 24 hours |
| A connection on which nothing comes | Given up after 2 minutes |
| Tasks at a time | One. The others wait, the oldest first |
| The weekly allowance | From 95% on, Muse gets no new task |

## What runs on Muse's computer

All of it is in [`muse-side/`](../muse-side):

- `setup-message.md`: your first message to Muse. It holds `gate`, `connect.sh` and `proxy_connect.py`.
- `gate`: the program that calls the gate. It quotes each word, so that no file name can become a command.
- `connect.sh` and `proxy_connect.py`: the SSH connection, through Muse's Tailscale connector, with your computer's host key pinned.
- `hook-message.md`: your third message to Muse. It holds the hook's settings, `hook.sh` and `charter.md`.
- `hook.sh`: the hook, once a minute. It sends the allowance to `gate watch`, and wakes Muse's agent when the answer says so. An answer that did not come whole wakes nobody.
- `charter.md`: what the agent is told when it is woken, and what a task may have it do.
- `how-to-work.md`: the steps of a task. `claim` prints it from your computer, so a change needs nothing on Muse's computer.

## A key that opens a shell

If Muse has a key already that opens a shell on your Mac or Linux computer, it can use the gate too. In `~/workspace/muse-subagent/gate` on Muse's computer, set `BEFORE` to the gate's path and the account's name:

```python
BEFORE = [".agents/skills/muse-subagent/bin/muse-gate", "muse-1"]
```

The path starts in your home folder. An absolute path works too, and `~` does not.

[The line that `allow` writes](security.md#what-muse-can-do-on-your-computer) is better. Muse reads web pages, and a page may try to give it orders. A key that opens a shell can then run any command as you, and the restricted one can't.
