# Troubleshooting and limits

## Troubleshooting

| You see | Likely cause | Do |
|---|---|---|
| `there is no settings file` | No worker has been added yet | Add one with `muse-task init`: see [docs/workers.md](workers.md#set-up-a-worker) |
| `a worker has a key that is not one of name, root, enabled, note: ...` | An older `workers.json` still has `kind` or email worker settings | Remove the whole entry of an email worker; remove only `kind` from an SSH worker's entry |
| `no worker can take a task now` | Every worker is disabled, stopped, quiet, failing to start, or over 95% | Read the per-worker reasons `submit` prints, fix one, or wait for a weekly reset |
| `muse-task workers` says `no heartbeat` | The hook is not installed or running, or SSH fails | On the worker, run `~/workspace/muse-pool/gate watch < /dev/null` and check `~/.local/state/muse-gate/<worker>.log` on your computer |
| `no heartbeat for 12m` or `note=<worker> has had no heartbeat for ...` | The worker's hook stopped (quiet for more than 5 minutes), your computer slept, or Remote Login or Tailscale is off | Wake your computer, verify Remote Login and Tailscale, and check the `muse-pool` hook in Muse. Run `muse-task cancel <id>` if you want to move a waiting task to another worker |
| `its agent did not start after 2 wakes` or `note=<worker>'s agent did not start after ...` | The hook is reaching your computer, but Muse's agent did not run `gate claim` after two or more wakes (wakes back off: 5 minutes, 10 minutes, 20 minutes) | Open the Muse account to see whether the agent hit a prompt, error, or limit. Run `muse-task cancel <id>` to take the task back |
| `result.md` says `its 6 runs were over before it was finished` | The task needed more than 6 runs (each run is cut off by Muse after 10 minutes) | Fetch the task with `muse-task fetch <id> --to DIR` to inspect the files already saved in `out/`. Split the remaining work into a smaller task and submit it again |
| `muse-task workers` shows `no report` | `subscription-status status` failed, printed text the parser could not read, or no report arrived in the last 10 minutes | Run `subscription-status status` on the worker to inspect its output. An unreadable or old report does not block the worker when no other worker has a good report |
| `Permission denied (publickey)` in the worker | The key line is not in `~/.ssh/authorized_keys`, or `~/.ssh` permissions are too open | Add the line from `muse-task init` and run `chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys` |
| `Connection timed out during banner exchange` | Your computer is asleep, off the tailnet, or Remote Login is off | Wake it and check Tailscale (incoming connections allowed) and Remote Login |
| `Host key verification failed` | Your computer's SSH host key changed | Stop and confirm the new fingerprint yourself before pinning it again on the worker |
| `refused: unknown verb` | The worker sent a command outside the six verbs | Expected behavior for a restricted key; use only the six gate verbs |
| `refused: another agent has this task` | Muse took so long to start an agent that another one was woken, and the other one claimed the task first | Nothing: this agent ends its run, and the other one does the task |
| `error: only 1000 of 5000 bytes came` | The connection broke in the middle of a file, or the agent gave a wrong size | Nothing: the gate kept nothing of it, and the agent sends the file again |
| `refused: the path starts with out/` (or `in/`) | The agent named a file without its folder | Nothing: the agent sends it again as `out/<path>`, the name the task gives it |
| `refused: a later call sends this file` | The agent sent the same file twice at once, or again after a connection that hung | Nothing: the later call goes on |
| `refused: the worker's queue is not set up` | A queue folder is missing | Run `muse-task init <worker>` |
| Extra text before `wake: ` or `silent: ` (the hook then says `no answer from the owner's computer`), or corrupt `get` bytes | A shell startup file (`~/.zshenv` for zsh, `~/.bashrc` for bash) prints text in non-interactive shells | Guard output behind an interactive shell check, or run the pool under a clean user account |

### Removing a worker

Let its tasks finish, then remove its line from `~/.ssh/authorized_keys` and delete its device from your tailnet. Remove its entry from `workers.json` and delete its queue folder.

## Limits

- POSIX only (macOS or Linux); Windows is not supported natively (WSL is untested). Python 3.9+ standard library only on your computer; the worker needs `bash`, `python3`, `ssh`, and `timeout` (present on Muse cloud computers).
- Tasks: up to 1 GiB per input batch, 1 GiB per output file, 2 GiB total outputs per task, 1000 files in `in/` and 1000 in `out/`, 1 MiB for `task.md` and `result.md`, 8 path levels, and 255 bytes per relative path.
- Runs: one task per worker at a time; Muse cuts runs off at 10 minutes; up to 6 runs per task; unanswered wakes back off starting at 5 minutes. The pool is for jobs of minutes, not seconds.
- No priorities, automatic retries after failure, or task schedules. A failed task is yours to submit again.
- `muse-pool` cannot predict how much allowance a task will consume; it passes over a worker at 95% weekly usage based on the worker's report.
