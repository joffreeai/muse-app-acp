# Troubleshooting

Start with `~/.agents/skills/muse-subagent/bin/muse-subagent status`. It says how each account stands, and why it can't take a task.

## In your client

| You see | Why | Do |
|---|---|---|
| `Muse account muse-1 can't be used: it is not set up` | The account has no folder on this computer | Do the steps of [Set up](setup.md) |
| `can't take a task now: 97% of its weekly allowance is used` | From 95% on, Muse gets no new task | Use another agent until the time that the message gives |
| `can't take a task now: Muse last asked for work 60 minutes ago` | Your computer slept, Remote Login or Tailscale is off, Muse's hook has stopped, or the Tailscale key of a device has expired | Check all of them: [Tailscale's list](https://login.tailscale.com/admin/machines) says which key has expired. Then ask Muse to run `~/workspace/muse-subagent/gate watch < /dev/null`, and to tell you what it prints |
| `can't take a task now: Muse has not asked for work yet` | The hook is not installed | Step 7 of [Set up](setup.md) |
| `can't take a task now: Muse did not start after 2 wakes` | The hook reaches your computer, but Muse's agent does not start | Open Muse. It may ask you for an approval, or show an error |
| `can't take a task now: you stopped it` | There is a file `STOP` in the account's folder | Remove it |
| `is outside this project` | The file is not in the project's folder | Copy it there or to a temporary folder, and send the copy |
| `is in no project` | Your client was started in a hidden folder, or in one that holds far more than a project, such as your home folder | Start it in the project's folder, or copy the file to a temporary folder and send the copy |
| `is hidden, or in a hidden folder` | Hidden files often hold secrets, so they never go | If it holds none, copy it under a name that is not hidden, and send the copy |
| `there is no file ...` | A path that does not start with `/` or `~` is read from the project's folder | Give the full path |
| `Muse would not get ...`, or `Note: Muse did not get ...` in a reply | The task names a file that does not go with it | Put its path in `files`. In T3 Code, link it, as in `[script.txt](script.txt)` |
| `Muse is blocked`, because it may not use your accounts | An agent wrote the task, and only you may ask for that | Type it to Muse yourself in T3 Code, or ask Muse in its own app |
| `Muse did not do this task`, after a report that says `its 6 runs were over` | The task was too long | The files that came are in the reply. Ask for the rest in the next message |
| Claude Code or Codex has no Muse tools | It was open already, or could not start the server | Start a new session. `claude mcp get muse-1` and `codex mcp get muse-1` show the command that they run: run it yourself, and see what it says |
| Codex gives up on a call after a minute | It has a limit of its own | Set `tool_timeout_sec`, as in [Set up](setup.md#codex). Muse goes on meanwhile: `muse_result` gets the result |
| T3 Code says that the command is not available | The path of `bin/muse-subagent` in the provider's settings is wrong | Use the path that `muse-subagent setup muse-1` prints, from `/` on |

## On Muse's side

| Muse says | Why | Do |
|---|---|---|
| `Permission denied (publickey)` | The key's line is not in `~/.ssh/authorized_keys`, others may write to that folder, or the connection did not come through Tailscale | Step 5 of [Set up](setup.md) prints the line, adds it and sets the rights |
| `Connection timed out during banner exchange` | Your computer sleeps, is not connected to Tailscale, or has Remote Login off | Wake it, and check both |
| `Host key verification failed` | Your computer's host key is not the one that Muse knows | Stop. Compare the fingerprint yourself before Muse learns a new one |
| `refused: your owner's computer has no Muse account called ...` | The name in the key's line has no folder | `muse-subagent setup <account>` |
| `refused: another run has this task` | Muse started late, and a second run was woken meanwhile | Nothing: the other run does the task |
| `error: only 1000 of 5000 bytes came` | The connection broke in the middle of a file | Nothing: Muse sends the file again |
| Every check says `no answer from the owner's computer` | The connection fails, or a file such as `~/.zshenv` prints text each time a shell starts | Run `gate watch` as above. If other text comes first, make that file print only in a terminal |

## The programs do not start

Both start with `/usr/bin/python3`, because sshd and your client may not have your `PATH`. If Python is somewhere else, change the first line of `bin/muse-gate` and `bin/muse-subagent`.

## Still stuck

Open a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md) with the message that you see. Take out names, addresses, keys and fingerprints first.
