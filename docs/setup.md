# Set up

For a coding agent that sets this up with its user. Do the steps in their order, one at a time, and say what each is for. What starts with **User:** only the user may do: ask for it, and wait until it is done. What starts with **Agent:** is yours.

There are three parts: [connect Muse to this computer](#1-connect-muse), [add it to the agent](#2-add-muse-to-your-agent), and [try it](#3-try-it).

## Before you start

| Needed | How to check, and what to do |
|---|---|
| A Mac that is awake while Muse works. Linux is not tested yet | **User:** on a Mac laptop, turn on System Settings, Battery, Options, **Prevent automatic sleeping on power adapter when the display is off**. On a desktop Mac, it is in System Settings, Energy. A laptop sleeps when its lid is closed |
| Python 3.9 or newer | **Agent:** `/usr/bin/python3 --version`. A Mac may open a window that asks to install the command line developer tools: the user clicks **Install**, and you check again when that is done. If Python is somewhere else, see [Troubleshooting](troubleshooting.md#the-programs-do-not-start) |
| [Tailscale](https://tailscale.com), connected | **Agent:** `tailscale status`. With the Mac app there may be no such command: then it is `/Applications/Tailscale.app/Contents/MacOS/Tailscale`, here and below. When it says that Tailscale is stopped or logged out, the user opens Tailscale and signs in. **User:** on a Mac, turn on **Allow incoming connections**: the Tailscale icon in the menu bar, Settings |
| A Muse account | **Agent:** ask the user. Never make one for them |

## 1. Connect Muse

Once for each Muse account. The steps call the account `muse-1`: use that name, unless the user has more than one.

1. **Agent: get the program.** It stays in this folder, because your client and Muse start it by its path:
   ```bash
   git clone https://github.com/joffreeai/muse-subagent ~/.agents/skills/muse-subagent
   ```
   If you cloned it somewhere else already, run `mkdir -p ~/.agents/skills`, and move that clone here instead. Codex and other agents find the skill here. For Claude Code, link it:
   ```bash
   mkdir -p ~/.claude/skills && ln -sfn ~/.agents/skills/muse-subagent ~/.claude/skills/muse-subagent
   ```

2. **Agent: make the account's folder,** `~/muse-tasks/muse-1/`:
   ```bash
   ~/.agents/skills/muse-subagent/bin/muse-subagent setup muse-1 < /dev/null
   ```
   There is no settings file: a folder is all that an account is here. The command also prints what part 2 needs.

3. **User: turn on Remote Login,** for yourself only, so that Muse can connect. On a Mac: System Settings, General, Sharing, and the ⓘ next to **Remote Login**. Turn it on, and at **Allow access for** choose **Only these users**, with only you in the list. On Linux: install and start an OpenSSH server.

   **Agent:** check it. This prints the fingerprint of this computer's host key. When it prints none, Remote Login is off:
   ```bash
   ssh-keyscan -t ed25519 127.0.0.1 2>/dev/null | ssh-keygen -lf -
   ```

4. **Agent: write the first message to Muse.** It tells Muse how to connect. This puts it on the clipboard, with the account's name in it:
   ```bash
   sed 's/<account>/muse-1/g' ~/.agents/skills/muse-subagent/muse-side/setup-message.md | pbcopy
   ```
   On Linux, use `wl-copy` or `xclip -selection clipboard` in the place of `pbcopy`, here and in steps 6 and 7.

   **User:**
   1. Sign in to [Muse](https://muse.ai) in a browser, paste the message into the chat, and send it. Muse shows its public key with the key's fingerprint, and gives a link.
   2. Open the link, and approve Muse's device in Tailscale.
   3. In [Tailscale's list of machines](https://login.tailscale.com/admin/machines), open the menu at the right of the new device, and rename it to `muse-1` with **Edit machine name**. Then choose **Disable key expiry** in the same menu, and in the one of this computer: else the connection ends when a key expires, after 180 days.
   4. Tell Muse that its device is approved. Give the public key and the fingerprint to your agent.

   **Agent:** check that `tailscale status` lists `muse-1`.

5. **Agent: save Muse's public key.** It is the line that starts with `ssh-ed25519`, and nothing else of Muse's message. Then give it to `setup`:
   ```bash
   printf '%s\n' 'ssh-ed25519 AAAA... muse-1-2026-01-15' > ~/muse-tasks/muse-1/key.pub
   ~/.agents/skills/muse-subagent/bin/muse-subagent setup muse-1 < ~/muse-tasks/muse-1/key.pub
   ```
   To standard output it prints one line, which starts with `from=`. It lets the key start `bin/muse-gate` and nothing else, over Tailscale only. All the rest goes to standard error, and holds the key's fingerprint. Show the user both.

   **User:** compare the fingerprint with the one that Muse showed. When they are the same, add the line in a terminal:
   ```bash
   mkdir -p ~/.ssh && chmod 700 ~/.ssh && echo >> ~/.ssh/authorized_keys
   ~/.agents/skills/muse-subagent/bin/muse-subagent setup muse-1 < ~/muse-tasks/muse-1/key.pub >> ~/.ssh/authorized_keys
   chmod 600 ~/.ssh/authorized_keys
   ```
   The second command prints its notes again. The line itself goes into the file.

6. **Agent: write the second message to Muse.** It tells Muse which computer to connect to. This puts it on the clipboard:
   ```bash
   echo "Here is what you need to connect to my computer:
   - user name: $(whoami)
   - tailnet address: $(tailscale ip -4 2>/dev/null || /Applications/Tailscale.app/Contents/MacOS/Tailscale ip -4)
   - fingerprint of its host key: $(ssh-keyscan -t ed25519 127.0.0.1 2>/dev/null | ssh-keygen -lf - | cut -d' ' -f2)" | pbcopy
   ```
   Look at it with `pbpaste`: none of the three may be empty.

   **User:** send it to Muse, and approve the connection if Muse asks you to. Muse writes three small helper files, compares the fingerprint, and connects. Then it reports one line, such as `silent: no task is waiting`.

7. **Agent: show the user [the charter](../muse-side/charter.md),** the whole text. It says what a task may have Muse do.

   **User:** read it, and say whether it suits you. [Security](security.md#what-a-task-may-have-muse-do) says how to allow a task more.

   **Agent:** then put the third message on the clipboard. It gives Muse the charter and its hook, the small script that looks for tasks:
   ```bash
   pbcopy < ~/.agents/skills/muse-subagent/muse-side/hook-message.md
   ```

   **User:** send it to Muse, and approve the hook when Muse asks you to.

8. **Agent: check it.** Within a minute or two, this says `yes` under CAN TAKE A TASK. While it says `no`, wait a minute and run it again. If that lasts for five minutes, see [Troubleshooting](troubleshooting.md):
   ```bash
   ~/.agents/skills/muse-subagent/bin/muse-subagent status
   ```

## 2. Add Muse to your agent

Do this for each client that the user has: they can share one account. When you run in one of them yourself, do that one last, because it must be started again to see the new tools.

`setup` prints the same as below, with the full paths filled in: run it again as in step 2 to see them. In a command, the shell fills in what `~` stands for. A client's own settings need the full path.

### Claude Code

**Agent:** run this:

```bash
claude mcp add --scope user muse-1 -- ~/.agents/skills/muse-subagent/bin/muse-subagent mcp muse-1 --wait 3600
```

In a folder that Claude Code trusts, `claude mcp get muse-1` then says that it is connected. A session that is open already gets no new tools. If you are that session, the user closes you, and goes on with `claude --continue`.

### Codex

**Agent:** add this to `~/.codex/config.toml`, with the full path that `setup` printed:

```toml
[mcp_servers.muse-1]
command = "/full/path/to/muse-subagent/bin/muse-subagent"
args = ["mcp", "muse-1", "--wait", "3600"]
tool_timeout_sec = 3900
```

`tool_timeout_sec` matters: Codex gives up on a call after 60 seconds without it. Codex asks the user before it sends a task to Muse. `default_tools_approval_mode = "approve"` stops that, if the user wants it. A session that is open already gets the tools after a restart.

### T3 Code

**User:** Settings, Providers, Add provider, **Local command** (in T3 Code 0.1.17: **Local ACP command**). The command is the path that `setup` printed. The arguments are `acp` and `muse-1`, each in a row of its own. Name it `Muse`.

### Another client

- **It speaks MCP:** the command is that path, with `mcp muse-1`. A call then takes 50 seconds at most, and the agent calls `muse_result` until Muse is done. When the client allows longer calls, add `--wait` and a number of seconds below its limit.
- **It speaks ACP:** the command is that path, with `acp muse-1`.

## 3. Try it

**User:** in each client that you added, start a new session, and ask: "Have Muse write the word pong into a file pong.txt." In T3 Code, start a thread with Muse, and write: "Write the word pong into a file pong.txt."

Done when the answer links a file `pong.txt`, and the file holds `pong`. It is in `~/muse-tasks/muse-1/done/<task>/out/`. If something fails, see [Troubleshooting](troubleshooting.md).

## Later

- **Another Muse account:** do the steps again from step 2 of part 1, with another name, such as `muse-2`. Each account has its own key, its own device in Tailscale, and its own entry in your client. Sign in to each in a browser profile of its own, so that two accounts never mix. You make each account yourself: Muse's terms forbid making them in bulk or by automated means.
- **Update:** see first what is new of the files that are on Muse's computer, then take the new version:
  ```bash
  git -C ~/.agents/skills/muse-subagent fetch
  git -C ~/.agents/skills/muse-subagent diff --stat HEAD origin/main -- muse-side
  git -C ~/.agents/skills/muse-subagent merge --ff-only origin/main
  ```
  When `hook.sh`, `charter.md` or `hook-message.md` is in the list, do step 7 again. When `gate`, `mac-ssh.sh` or `proxy_connect.py` is, send Muse that file, and ask it to replace its own but to keep the values that it filled in. The others need nothing.
- **Stop an account for a while:** `touch ~/muse-tasks/muse-1/STOP`. Muse gets no task until you remove the file, and your agent hears it at once.
- **Remove an account:** let its tasks end. Then remove its line from `~/.ssh/authorized_keys`, its device from Tailscale, and its entry from your client. Delete the hook in Muse. The folder `~/muse-tasks/<account>/` holds the files that Muse made: keep what you need of it.
- **Remove the program:** remove its accounts. Then delete `~/.agents/skills/muse-subagent` and the link in `~/.claude/skills`, and turn Remote Login off if nothing else needs it.
