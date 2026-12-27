# Commands

`muse-task --help` lists all commands and options.

| Command | Does |
|---|---|
| `workers [--json]` | One row per worker: heartbeat, allowance, waiting and claimed counts, and whether it can take a task |
| `submit --instructions FILE [--in PATH ...] [--deadline 2h] [--worker NAME\|auto] [--title TEXT] [--id ID] [--created-by TEXT]` | Stages the task and hands it to a worker. `FILE` is `-` for stdin. `--in` copies files and folders in under their own names (symlinks are refused). The deadline is `90m`, `2h`, `1d2h`, or a future UTC time. `--created-by TEXT` records who created the task. Prints `<id> <worker>` |
| `status <id> [--json]` | Prints `id=`, `worker=`, `state=` (`waiting`, `claimed`, or an ending status), `runs=` (once at least one run has started), `age=` and `cancel_requested=yes` (while claimed), `deadline=`, and `note=` lines (such as a quiet hook or unanswered wakes). Settles expired tasks automatically |
| `wait <id> [--timeout SECONDS]` | Polls every 2 seconds. Settles expired tasks automatically so it returns on its own when a task's time is over. Without `--timeout`, waits past the deadline plus one last run window and 60 seconds of grace |
| `fetch <id> --to DIR` | Copies `result.md` and `out/` from an ended task into `DIR`, which must be new or empty. Refuses unfinished tasks and includes any `status` notes in the error |
| `cancel <id>` | Removes a waiting task, ends a claimed task at once when no agent is working on it, or writes a `cancel` marker that the agent sees on its next `put` or `touch` |
| `init <worker> [--root PATH]` | Adds a worker to `~/.config/muse-pool/workers.json`, creates its queue folders, and with a public key on stdin prints its `authorized_keys` line |

## Exit codes

Exit codes: `0` done (for `wait`: the task ended `done`), `1` refused (reason on stderr), `2` usage, `3` blocked, `4` failed, expired or invalid, `5` cancelled, `75` no worker can take a task, `124` `wait` timed out, `130` Ctrl-C.

A waiting task removed by `cancel` disappears from the queue, so a later `status` exits 1. A claimed task ended by `cancel` stays in `done/` with state `cancelled`.
