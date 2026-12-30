# Troubleshooting

Start with `muse-subagent status`. It says how each account stands, and why it can't take a task. ([Set up](setup.md) says how to write `muse-subagent` in full.)

## In your client

| You see | Why | Do |
|---|---|---|
| `Muse account muse-1 can't be used: it is not set up` | The account has no folder on this computer | Do the steps of [Set up](setup.md) |
| `can't take a task now: 97% of its weekly allowance is used` | From 95% on, Muse gets no new task | Use another agent until the time that the message gives |
| `can't take a task now: Muse last asked for work 60 minutes ago` | Your computer slept, its SSH server or Tailscale is off, Muse's hook has stopped, or the Tailscale key of a device has expired | Run `muse-subagent message muse-1 address`: it says when the server or Tailscale is off. [Tailscale's list](https://login.tailscale.com/admin/machines) says which key has expired. Then ask Muse to run `~/workspace/muse-subagent/gate watch < /dev/null`, and to tell you what it prints |
| `can't take a task now: Muse has not asked for work yet` | Muse never connected, or its hook is not installed | Step 6 of [Set up](setup.md), and then step 7 |
| `can't take a task now: Muse did not start after 2 wakes` | The hook reaches your computer, but Muse's agent does not start | Open Muse. It may ask you for an approval, or show an error |
| `can't take a task now: you stopped it` | There is a file `STOP` in the account's folder | Remove it |
| `is outside this project` | The file is not in the project's folder | If the user lets it go to Meta's servers, copy it to a temporary folder, and send the copy |
| `is in no project` | Your client was started in a hidden folder, or in one that holds far more than a project, such as your home folder | Start it in the project's folder. Or, if the user lets the file go to Meta's servers, copy it to a temporary folder, and send the copy |
| `is hidden, or in a hidden folder` | Hidden files often hold secrets, so they never go | If it holds none, and the user lets it go to Meta's servers, copy it under a name that is not hidden, and send the copy |
| `there is no file ...` | A path such as `art/logo.png` is read from the project's folder. Or the task lists a file that Muse is to make | Give the full path, or leave the file out |
| `is on another computer` | On Windows, no file goes from a path such as `\\server\share` | Copy it into the project's folder, and send the copy |
| `Muse would not get ...`, or `Note: Muse did not get ...` in a reply | The task names a file that does not go with it | Link it in the task's text, as in `[script.txt](script.txt)`, or put its path in `files` |
| `Muse is blocked`, because it may not use your accounts | An agent wrote the task, and only you may ask for that | Type it to Muse yourself in T3 Code, or ask Muse in its own app |
| `Muse did not do this task`, after a report that says `its 6 runs were over` | The task was too long | The files that came are in the reply. Ask for the rest in the next message |
| Claude Code or Codex has no Muse tools | It was open already, or could not start the server | Start a new session. `claude mcp get muse-1` and `codex mcp get muse-1` show the command that they run: run it yourself, and see what it says |
| Codex gives up on a call after some minutes | It has a limit of its own | Set `tool_timeout_sec`, as in [Set up](setup.md#codex). Muse goes on meanwhile: `muse_result` gets the result |
| `Muse is done, but another program has a file of the task open` | On Windows, an open file holds the task's folder in its place | Close the file. The result comes by itself then |
| T3 Code says that the command is not available | The command in the provider's settings is wrong | Use the command and the arguments that `muse-subagent setup muse-1` prints, each argument in a row of its own |

## On Muse's side

| Muse says | Why | Do |
|---|---|---|
| `Permission denied (publickey)` | Nobody let the key in, the user name is not the right one, or the connection did not come through Tailscale. On Linux, also when others may write to your home folder. On Windows Server, also when you are neither an administrator nor in the group `OpenSSH Users` | Step 5 of [Set up](setup.md) lets the key in, and step 6 gives the user name |
| `Not allowed at this time`, or the connection closes at once | After some failed sign-ins, a new SSH server refuses an address for up to 10 minutes | Let the key in, as above, and wait |
| `Connection timed out during banner exchange` | Your computer sleeps, is not connected to Tailscale, or its SSH server is off | Wake it, and run `muse-subagent message muse-1 address`: it says which of the two is off |
| `Host key verification failed` | Your computer's host key is not the one that Muse knows | Stop. Compare the fingerprint yourself before Muse learns a new one |
| `connection is not using a post-quantum key exchange algorithm` | The SSH server of Windows is older than this protection | Nothing: it is a warning, and the connection works |
| `refused: your owner's computer has no Muse account called ...` | The name in the key's line has no folder | `muse-subagent setup <account>` |
| `refused: another run has this task` | Muse started late, and a second run was woken meanwhile | Nothing: the other run does the task |
| `error: only 1000 of 5000 bytes came` | The connection broke in the middle of a file | Nothing: Muse sends the file again |
| `scheduled videos need a Muse subscription` | On Muse's free plan, a task can't use Meta's video model (December 2026) | Ask for a film of pictures with a slow camera move, voice and captions. Or ask Muse for the clip in its own app |
| Every check says `no answer from the owner's computer` | The connection fails, or other text comes before the answer: your shell prints something each time it starts | Run `muse-subagent message muse-1 address`: it finds both, and says what to change. If it finds nothing, have Muse run `gate watch` as above |
| `gate watch` says that a program was not found, or prints nothing. On Windows | The key's line names a Python that is gone, or another shell than the one that the SSH server starts now | Run `muse-subagent allow muse-1` again: it writes the line anew |

## The programs do not start

`muse-subagent` needs Python 3.9 or newer. On a Mac and on Linux, both programs in `bin/` start with `/usr/bin/python3`, because the SSH server and your client may not have your `PATH`. When that one is missing or older, start `muse-subagent` with another: `python3.12 ~/.agents/skills/muse-subagent/bin/muse-subagent setup muse-1`, say. What `setup` prints and what `allow` writes then have that Python in it, as they always do on Windows.

## Still stuck

Open a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md) with the message that you see. Take out names, addresses, keys and fingerprints first.
