# Set up

For a coding agent that sets this up with its user, on a Mac, Windows or Linux. Do the steps in their order, one at a time, and say what each is for. What starts with **User:** only the user may do: ask for it, and wait until it is done. What starts with **Agent:** is yours.

There are three parts: [connect Muse to this computer](#1-connect-muse), [add it to the agent](#2-add-muse-to-your-agent), and [try it](#3-try-it).

In these steps, `muse-subagent` stands for:

| On | It is |
|---|---|
| A Mac or Linux | `~/.agents/skills/muse-subagent/bin/muse-subagent` |
| Windows, in PowerShell or Git Bash | `python "$HOME/.agents/skills/muse-subagent/bin/muse-subagent"` |

## Before you start

**Agent:** check what is there, and ask the user for the rest. After an install on Windows, open a new terminal.

| Needed | Mac | Windows 11 | Linux |
|---|---|---|---|
| Git | It comes with Python, below | `winget install Git.Git` | The package `git` |
| Python 3.9 or newer | `/usr/bin/python3 --version`. A window may ask to install the command line developer tools: the user clicks **Install** | `winget install Python.Python.3.14`. A `python` that only opens the Microsoft Store is none | `python3 --version` |
| [Tailscale](https://tailscale.com/download), signed in. `tailscale status` says so | The app. When there is no command `tailscale`, it is `/Applications/Tailscale.app/Contents/MacOS/Tailscale` | `winget install Tailscale.Tailscale` | As its site says |
| The computer stays awake while Muse works. A laptop sleeps when its lid is closed | System Settings, Battery, Options, **Prevent automatic sleeping on power adapter when the display is off**. On a desktop Mac, it is in System Settings, Energy | `powercfg /change standby-timeout-ac 0` | On a desktop, turn off automatic suspend in the power settings |

And a Muse account. Never make one for the user.

## 1. Connect Muse

Once for each Muse account. The steps call the account `muse-1`: use that name, unless the user has more than one.

1. **Agent: get the program.** It stays in this folder, because your client and Muse start it by its path:
   ```bash
   git clone https://github.com/joffreeai/muse-subagent "$HOME/.agents/skills/muse-subagent"
   ```
   If you cloned it somewhere else already, move that clone here instead. Codex and other agents find the skill here. For Claude Code, link it. On a Mac or Linux:
   ```bash
   mkdir -p ~/.claude/skills && ln -sfn ~/.agents/skills/muse-subagent ~/.claude/skills/muse-subagent
   ```
   On Windows, in PowerShell:
   ```powershell
   New-Item -ItemType Directory -Force "$HOME/.claude/skills"
   New-Item -ItemType Junction "$HOME/.claude/skills/muse-subagent" -Target "$HOME/.agents/skills/muse-subagent"
   ```

2. **Agent: make the account's folder,** `~/muse-tasks/muse-1/`, with `muse-subagent setup muse-1`. A folder is all that an account is here: there is no settings file. The command also prints what [part 2](#2-add-muse-to-your-agent) needs.

3. **User: turn on the SSH server** of this computer, so that Muse can connect.
   - **Mac:** System Settings, General, Sharing, and the ⓘ next to **Remote Login**. Turn it on, and at **Allow access for** choose **Only these users**, with only you in the list.
   - **Windows:** press Windows+X, choose **Terminal (Admin)**, and run these lines. The first one takes some minutes:
     ```powershell
     Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
     Set-Service sshd -StartupType Automatic
     Start-Service sshd
     ```
   - **Linux:** install OpenSSH's server, and start it. On Debian and Ubuntu, `sudo apt install openssh-server` does both.

   **Agent:** check it with `ssh-keyscan -t ed25519 127.0.0.1`. When it prints no line with `ssh-ed25519`, the server is off.

4. **Agent: write the first message to Muse.** It tells Muse how to connect. `muse-subagent message muse-1 setup` puts it on the clipboard. When there is no clipboard, it prints the message.

   **User:**
   1. Sign in to [Muse](https://muse.ai) in a browser, paste the message into the chat, and send it. Muse shows its public key with the key's fingerprint, and gives a link.
   2. Open the link, and approve Muse's device in Tailscale.
   3. In [Tailscale's list of machines](https://login.tailscale.com/admin/machines), open the menu at the right of the new device, and rename it to `muse-1` with **Edit machine name**. Then choose **Disable key expiry** in the same menu, and in the one of this computer: else the connection ends when a key expires, after 180 days.
   4. Tell Muse that its device is approved. Give the public key and the fingerprint to your agent.

   **Agent:** check that `tailscale status` lists `muse-1`.

5. **Agent: save Muse's public key** as `~/muse-tasks/muse-1/key.pub`. It is the one line that starts with `ssh-ed25519`, and nothing else of Muse's message. Then give the user the next command in full, so that they can paste it.

   **User: let the key in.** Open a terminal, and run `muse-subagent allow muse-1`. On Windows, open **Terminal (Admin)** as in step 3. The command shows the key's fingerprint, and the line that lets the key in. Compare the fingerprint with the one that Muse showed. When they are the same, type `yes`.

   The line goes into the list of keys that this computer's SSH server takes. With it, Muse's key can start one small program here, `bin/muse-gate`, over Tailscale only, and nothing else. [Security](security.md#what-muse-can-do-on-your-computer) shows the line.

6. **Agent: write the second message to Muse,** with `muse-subagent message muse-1 address`. It has this computer's user name, its address in Tailscale, and the fingerprint of its host key. The command also shows it to you. When Muse could not connect, because Tailscale or the SSH server is off, the command says so instead.

   **User:** send it to Muse, and approve the connection if Muse asks you to. Muse writes three small helper files, compares the fingerprint, and connects. Then it reports one line, such as `silent: no task is waiting`.

7. **Agent: show the user [the charter](../muse-side/charter.md),** the whole text. It says what a task may have Muse do.

   **User:** read it, and say whether it suits you. [Security](security.md#what-a-task-may-have-muse-do) says how to allow a task more.

   **Agent:** then put the third message on the clipboard, with `muse-subagent message muse-1 hook`. It gives Muse the charter and its hook, the small script that looks for tasks.

   **User:** send it to Muse, and approve the hook when Muse asks you to.

8. **Agent: check it** with `muse-subagent status`. Within a minute or two, it says `yes` under CAN TAKE A TASK. While it says `no`, wait a minute and run it again. If that lasts for five minutes, see [Troubleshooting](troubleshooting.md).

## 2. Add Muse to your agent

Do this for each client that the user has: they can share one account. When you run in one of them yourself, do that one last, because it must be started again to see the new tools.

**Agent:** run `muse-subagent setup muse-1` again. It prints what stands below, with the full paths of this computer. On Windows, a Python stands in front of the program.

### Claude Code

**Agent:** run the command that `setup` printed. On a Mac, for example:

```bash
claude mcp add --scope user muse-1 -- /full/path/to/muse-subagent/bin/muse-subagent mcp muse-1 --wait 3600
```

In a folder that Claude Code trusts, `claude mcp get muse-1` then says that it is connected. A session that is open already gets no new tools. If you are that session, the user closes you, and goes on with `claude --continue`.

### Codex

**Agent:** add the lines that `setup` printed to `config.toml` in the folder `.codex` of the user's home folder. On a Mac, for example:

```toml
[mcp_servers.muse-1]
command = "/full/path/to/muse-subagent/bin/muse-subagent"
args = ["mcp", "muse-1", "--wait", "3600"]
tool_timeout_sec = 3900
```

`tool_timeout_sec` matters: without it, Codex gives up on a call after 5 minutes. Codex asks the user before it sends a task to Muse. `default_tools_approval_mode = "approve"` stops that, if the user wants it. A session that is open already gets the tools after a restart.

### T3 Code

**User:** Settings, Providers, Add provider, **Local command** (in T3 Code 0.1.17: **Local ACP command**). `setup` printed the command and its arguments. Put each argument in a row of its own. Name it `Muse`.

### Another client

- **It speaks MCP:** use the command and arguments that `setup` printed for Codex. With `--wait 3600`, a call takes up to an hour. When the client allows no such calls, use a number of seconds below its limit, or leave `--wait` out: a call then takes 50 seconds at most, and the agent calls `muse_result` until Muse is done.
- **It speaks ACP:** use the ones that `setup` printed for T3 Code.

## 3. Try it

**User:** in each client that you added, start a new session, and ask: "Have Muse write the word pong into a file pong.txt." In T3 Code, start a thread with Muse, and write: "Write the word pong into a file pong.txt."

Done when the answer links a file `pong.txt`, and the file holds `pong`. It is in `~/muse-tasks/muse-1/done/<task>/out/`. If something fails, see [Troubleshooting](troubleshooting.md).

## Later

- **Another Muse account:** do the steps again from step 2 of part 1, with another name, such as `muse-2`. Each account has its own key, its own device in Tailscale, and its own entry in your client. Sign in to each in a browser profile of its own, so that two accounts never mix. You make each account yourself: Muse's terms forbid making them in bulk or by automated means.
- **Update:** see first what is new of the files that are on Muse's computer, then take the new version:
  ```bash
  git -C "$HOME/.agents/skills/muse-subagent" fetch
  git -C "$HOME/.agents/skills/muse-subagent" diff --stat HEAD origin/main -- muse-side
  git -C "$HOME/.agents/skills/muse-subagent" merge --ff-only origin/main
  ```
  When `hook.sh`, `charter.md` or `hook-message.md` is in the list, do step 7 again. When `gate`, `connect.sh` or `proxy_connect.py` is, send Muse that file, and ask it to replace its own but to keep the values that it filled in. The others need nothing.
- **A new Python on Windows:** the list of keys and your clients have the full path of the Python that you used. When you replace it with one in another folder, run `setup` and `allow` again with the new one, and change the entries in your clients.
- **Stop an account for a while:** make an empty file `STOP` in `~/muse-tasks/muse-1/`. Muse gets no task until you remove the file, and your agent hears it at once.
- **Remove an account:** let its tasks end. Then remove [its line](security.md#cut-muse-off) from the list of keys, its device from Tailscale, and its entry from your client. Delete the hook in Muse. The folder `~/muse-tasks/<account>/` holds the files that Muse made: keep what you need of it.
- **Remove the program:** remove its accounts. Then delete `~/.agents/skills/muse-subagent` and the link in `~/.claude/skills`, and turn the SSH server off if nothing else needs it.
