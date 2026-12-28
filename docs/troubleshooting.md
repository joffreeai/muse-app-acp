# Troubleshooting

Start with `~/.claude/skills/muse-app-acp/bin/muse-acp status`. It says how each account stands, and why it can't take a task.

## In your client

| You see | Why | Do |
|---|---|---|
| `Muse account muse-1 can't be used: it is not set up` | The account has no folder on this computer | Do the steps of [Set up](setup.md) |
| `can't take a task now: 97% of its weekly allowance is used` | From 95% on, Muse gets no new task | Use another agent until the time that the message gives |
| `can't take a task now: Muse last asked for work 60 minutes ago` | Your computer slept, Remote Login or Tailscale is off, or Muse's hook has stopped | Check all three. Then ask Muse to run `~/workspace/muse-pool/gate watch < /dev/null`, and to tell you what it prints |
| `can't take a task now: Muse has not asked for work yet` | The hook is not installed | Step 7 of [Set up](setup.md) |
| `can't take a task now: Muse did not start after 2 wakes` | The hook reaches your computer, but Muse's agent does not start | Open Muse. It may ask you for an approval, or show an error |
| `can't take a task now: you stopped it` | There is a file `STOP` in the account's folder | Remove it |
| `is outside this project` | The linked file is not in the project's folder | Copy it there or to a temporary folder, and link the copy |
| `is hidden, or in a hidden folder` | Hidden files often hold secrets, so they never go | If it holds none, copy it under a name that is not hidden, and link the copy |
| `Note: Muse did not get ...` in a reply | The message named a file without a link | Link it, as in `[script.txt](script.txt)` |
| `Muse did not do this task`, after a report that says `its 6 runs were over` | The task was too long | The files that came are in the reply. Ask for the rest in the next message |
| T3 Code says that the command is not available | The path of `bin/muse-acp` in the provider's settings is wrong | Use the path that `muse-acp setup muse-1` prints, from `/` on |

## On Muse's side

| Muse says | Why | Do |
|---|---|---|
| `Permission denied (publickey)` | The key's line is not in `~/.ssh/authorized_keys`, or others may write to that folder | Step 5 of [Set up](setup.md) prints the line, adds it and sets the rights |
| `Connection timed out during banner exchange` | Your computer sleeps, is not connected to Tailscale, or has Remote Login off | Wake it, and check both |
| `Host key verification failed` | Your computer's host key is not the one that Muse knows | Stop. Compare the fingerprint yourself before Muse learns a new one |
| `refused: your owner's computer has no Muse account called ...` | The name in the key's line has no folder | `muse-acp setup <account>` |
| `refused: another run has this task` | Muse started late, and a second run was woken meanwhile | Nothing: the other run does the task |
| `error: only 1000 of 5000 bytes came` | The connection broke in the middle of a file | Nothing: Muse sends the file again |
| Every check says `no answer from the owner's computer` | The connection fails, or a file such as `~/.zshenv` prints text each time a shell starts | Run `gate watch` as above. If other text comes first, make that file print only in a terminal |

## The programs do not start

Both start with `/usr/bin/python3`, because sshd and your client may not have your `PATH`. If Python is somewhere else, change the first line of `bin/muse-gate` and `bin/muse-acp`.

## Still stuck

Open a [setup report](https://github.com/joffreeai/muse-app-acp/issues/new?template=setup-report.md) with the message that you see. Take out names, addresses, keys and fingerprints first.
