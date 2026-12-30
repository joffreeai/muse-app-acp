# Set up

For a coding agent that sets this up with its user, on a Mac, Windows or Linux. There are three parts: [connect Muse to this computer](#1-connect-muse), [add it to the agent](#2-add-muse-to-your-agent), and [try it](#3-try-it).

- **Do the steps in their order, one at a time.** Say in a sentence what each is for. A step is over when what stands behind **Done when** is true: check it yourself where you can, before you begin the next one.
- **Agent:** marks what you do. **User:** marks what only the user may do: ask for it, and wait until it is done. When one of your commands needs `sudo` or an administrator, the user runs it.
- **Speak the user's language.** What this program prints is in English, so say what it means. The three messages for Muse stay in English, word for word. The settings on the user's screen have names in their language: [here they are in Traditional Chinese](#names-in-traditional-chinese).
- **After a restart, or in a new session,** see [where to go on](#where-to-go-on).

Two commands stand for longer ones:

| In these steps | Type |
|---|---|
| `muse-subagent` | On a Mac or Linux, `~/.agents/skills/muse-subagent/bin/muse-subagent`. On Windows, in PowerShell or Git Bash, `python "$HOME/.agents/skills/muse-subagent/bin/muse-subagent"` |
| `tailscale` | The same. On a Mac that has no such command, `/Applications/Tailscale.app/Contents/MacOS/Tailscale` |

## Can it work here?

**Agent:** find out before you install anything. In these cases, stop, and tell the user why:

- **You run in the cloud or in a container,** and not on the user's own computer. Muse connects to the computer that has the files. The user needs an agent there. In the Claude app, that is a session in **Local**, not in **Cloud**.
- **You run in WSL,** the Linux inside Windows (`uname -r` says `microsoft`). It is not tested, and WSL ends when nobody uses it, even when a service runs in it. The user needs an agent in Windows itself.
- **Nobody may turn on an SSH server here.** Ask the user whether they are an administrator of this computer, or have one who helps them, and whether their company allows it.

And two things may be in the way:

- **Your sandbox.** Codex, for one, runs your commands without the network, and lets them write only inside the project. These steps need the network and programs of the system, such as `tailscale`, and they write into `.agents`, `.claude`, `.codex` and `muse-tasks` in the user's home folder. Ask the user to approve these commands.
- **A Tailscale network that somebody else manages,** such as a company's. The user must be allowed to approve a device in it, and its rules must let that device reach port 22 of this computer.

## Where to go on

Take the first line from the top that is true. Each step can be done twice without harm, so when in doubt, do it again.

| What you find | Go on with |
|---|---|
| You have the tool `muse_delegate` | [Part 3](#3-try-it) |
| `muse-subagent status` says that Muse asked for work under 2 minutes ago, and says so again two minutes later | [Part 2](#2-add-muse-to-your-agent) |
| It says a longer time, but not `never` | Step 7. If Muse has its hook already, [Troubleshooting](troubleshooting.md) |
| `tailscale status` lists `muse-1` | Step 5 |
| `muse-subagent status` lists `muse-1` | Step 3 |
| None of these, or there is no `muse-subagent` yet | [Before you start](#before-you-start) |

## Before you start

**Agent:** check what is there, and install the rest, but for what the table gives to the **User**. When an installer asks something, the user answers.

| Needed | On a Mac | On Windows 11 | On Debian and Ubuntu |
|---|---|---|---|
| **Git.** `git --version` | It comes with Python, below | `winget install Git.Git` | `sudo apt install git` |
| **Python 3.9** or newer. `/usr/bin/python3 --version`, on Windows `python --version` | **User:** a window asks to install the command line developer tools. Click **Install** | `winget install Python.Python.3.14`. A `python` that only opens the Microsoft Store is none | `sudo apt install python3` |
| **[Tailscale](https://tailscale.com/download).** `tailscale status` lists this computer when the user is signed in | **User:** install the app from its site | `winget install Tailscale.Tailscale` | **User:** install it as [its site](https://tailscale.com/download/linux) says |
| **A computer that stays awake** while Muse works. A laptop is plugged in, with its lid open | **User:** System Settings, Battery, Options, and turn on **Prevent automatic sleeping on power adapter when the display is off**. On a desktop Mac, it is in System Settings, Energy | `powercfg /change standby-timeout-ac 0` | **User:** turn off automatic suspend in the power settings |

On Windows, only a new terminal finds a program that was just installed. If you run in a terminal, the user closes it, opens one in the same folder, and goes on with you there: `claude --continue`, or `codex resume --last`. In the Claude app, they quit the whole app, not only its window, open it again, and go on in the same session.

**User:**
1. Sign in to Tailscale. A new account is free. On a Mac and on Windows, open the app. On Linux, run `sudo tailscale up`, and open the link that it prints.
2. Have a Muse account. Your agent never makes one for you.

**Done when** `git --version` answers, Python says 3.9 or newer, `tailscale status` lists this computer, and it stays awake.

## 1. Connect Muse

Once for each Muse account. The steps call the account `muse-1`: use that name, unless the user has more than one.

1. **Agent: get the program.** It stays in this folder, because your client and Muse start it by its path:
   ```bash
   git clone https://github.com/joffreeai/muse-subagent "$HOME/.agents/skills/muse-subagent"
   ```
   If you cloned it somewhere else already, move that clone here instead. Codex and other agents find the skill here. If the user has Claude Code, link it for that one. On a Mac or Linux:
   ```bash
   mkdir -p ~/.claude/skills && ln -sfn ~/.agents/skills/muse-subagent ~/.claude/skills/muse-subagent
   ```
   On Windows, in PowerShell:
   ```powershell
   New-Item -ItemType Directory -Force "$HOME/.claude/skills"
   New-Item -ItemType Junction "$HOME/.claude/skills/muse-subagent" -Target "$HOME/.agents/skills/muse-subagent"
   ```

   **Done when** `muse-subagent status` answers. It says that no account is set up here. For Claude Code, `~/.claude/skills/muse-subagent/SKILL.md` is there too.

2. **Agent: make the account's folder,** `~/muse-tasks/muse-1/`, with `muse-subagent setup muse-1`. A folder is all that an account is here: there is no settings file. The command also prints what [part 2](#2-add-muse-to-your-agent) needs.

   **Done when** `muse-subagent status` lists `muse-1`. It can't take a task yet.

3. **User: turn on the SSH server** of this computer, so that Muse can connect.
   - **Mac:** System Settings, General, Sharing, and the ⓘ next to **Remote Login**. Turn it on, and at **Allow access for** choose **Only these users**, with only you in the list.
   - **Windows:** press Windows+X, choose **Terminal (Admin)**, and click **Yes** when Windows asks. This is PowerShell when its line starts with `PS`. Run these lines there. The first one takes some minutes:
     ```powershell
     Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
     Set-Service sshd -StartupType Automatic
     Start-Service sshd
     ```
   - **Linux:** install OpenSSH's server, and start it. On Debian and Ubuntu, run `sudo apt install openssh-server`, and then `sudo systemctl enable --now ssh`, in case it was there but off. On others, the service is often called `sshd`.

   **Done when** `ssh-keyscan -t ed25519 127.0.0.1` prints a line with `ssh-ed25519`.

4. **Agent: write the first message to Muse.** It tells Muse how to connect. `muse-subagent message muse-1 setup` puts it on the clipboard. When there is no clipboard, it prints the message. When the user reads you on another device, get the text with `--print`, and give it to them there.

   **User:**
   1. Sign in to [Muse](https://muse.ai) in a browser, paste the message into the chat, and send it. Muse shows its public key with the key's fingerprint, and gives a link.
   2. Open the link, and approve Muse's device in Tailscale.
   3. In [Tailscale's list of machines](https://login.tailscale.com/admin/machines), the new device is called `muse`. Open the menu at its right, and rename it to `muse-1` with **Edit machine name**. Then choose **Disable key expiry** in the same menu, and in the one of this computer: else the connection ends when a key expires, after 180 days. Where the menu says **Enable key expiry**, it is off already: leave it so.
   4. Tell Muse that its device is approved. Copy the public key and the fingerprint into the chat with your agent.

   **Done when** `tailscale status` lists `muse-1`, and you have the key and its fingerprint.

5. **Agent: save Muse's public key** as `~/muse-tasks/muse-1/key.pub`. It is the one line that starts with `ssh-ed25519`, and nothing else of Muse's message. In a new session, the file may be there already: keep it. If it is not, have the user copy the key and the fingerprint from the chat with Muse again. Then give the user the next command in full, so that they can paste it, and tell them in their language what it shows and asks.

   **User: let the key in.** Open a terminal, and run `muse-subagent allow muse-1`. On Windows, open **Terminal (Admin)** as in step 3, or a plain one if your account is no administrator's. The command shows the key's fingerprint, which starts with `SHA256:`, and the line that lets the key in. Compare the fingerprint with the one that Muse showed. When they are the same, type `yes`. When they differ, type `no`, and tell your agent.

   The line goes into the list of keys that this computer's SSH server takes. With it, Muse's key can start one small program here, `bin/muse-gate`, over Tailscale only, and nothing else. [Security](security.md#what-muse-can-do-on-your-computer) shows the line.

   **Done when** the user tells you that the command said `Muse's key is in the list now.`, or that the key was there already.

6. **Agent: write the second message to Muse,** with `muse-subagent message muse-1 address`. It has this computer's user name, its address in Tailscale, and the fingerprint of its host key. The command also shows it to you. When something here would keep Muse out, such as Tailscale that is off, it gives no message, and says what to change.

   **User:** send it to Muse, and approve the connection if Muse asks you to. Muse writes three small helper files, compares the fingerprint, and connects. Then it reports one line, such as `silent: no task is waiting`. If it reports something else, tell your agent.

   **Done when** `muse-subagent status` shows a time, and not `never`, under MUSE ASKED FOR WORK.

7. **Agent: show the user [the charter](../muse-side/charter.md),** the whole text, or a faithful translation. It says what a task may have Muse do.

   **User:** read it, and say whether it suits you. [Security](security.md#what-a-task-may-have-muse-do) says how to allow a task more.

   **Agent:** if it does, put the third message on the clipboard, with `muse-subagent message muse-1 hook`. It gives Muse the charter and its hook, the small script that looks for tasks. If the user wants to allow a task more, or less, get the message with `--print` instead, change the charter in it, and give the user the whole text to copy.

   **User:** send it to Muse, and approve the hook when Muse asks you to.

   **Done when** the user tells you that Muse has turned the hook on. The next step checks it.

8. **Agent: check it** with `muse-subagent status`. Run it again two minutes later.

   **Done when** it says `yes` under CAN TAKE A TASK both times, and Muse asked for work under 2 minutes ago both times. If that is not so after five minutes, see [Troubleshooting](troubleshooting.md).

## 2. Add Muse to your agent

**Agent:** ask the user which of Claude Code, Codex and T3 Code they use, and add Muse to each: they can share one account. When you run in one of them yourself, do that one last, because it must be started again to see the new tools.

Run `muse-subagent setup muse-1` again. It prints what stands below, with the full paths of this computer and the quotes that they need. Take it as it is. On Windows, a Python stands in front of the program.

### Claude Code

**Agent:** run the command that `setup` printed. On a Mac, for example:

```bash
claude mcp add --scope user muse-1 -- /full/path/to/muse-subagent/bin/muse-subagent mcp muse-1 --wait 3600
```

If there is an older entry, remove it first: `claude mcp remove muse-1`. A session that is open already gets no new tools. If you are that session, the user closes you, and goes on with `claude --continue` in the same folder.

**In the Claude app,** where Claude Code is the **Code** tab, there is no `claude` command, unless the user installed Claude Code on its own too. The app has a copy of it, and the variable `CLAUDE_CODE_EXECPATH` holds its path. In each command here, put that in the place of `claude`: `"$CLAUDE_CODE_EXECPATH"`, or in PowerShell `& $env:CLAUDE_CODE_EXECPATH`. If the variable is empty, the user installs [Claude Code](https://code.claude.com/docs/en/setup). Then they start a new session in **Local**, in the same folder, and tell you there to go on with the setup.

**Done when** `claude mcp get muse-1` says that it is connected, in a folder that Claude Code trusts. If you are in Claude Code, you also have the tool `muse_delegate` after the restart.

### Codex

**Agent:** add the lines that `setup` printed to `config.toml` in the folder `.codex` of the user's home folder. Make the file if it is not there. If it has a part `[mcp_servers.muse-1]` already, replace that. On a Mac, for example:

```toml
[mcp_servers.muse-1]
command = "/full/path/to/muse-subagent/bin/muse-subagent"
args = ["mcp", "muse-1", "--wait", "3600"]
tool_timeout_sec = 3900
```

`tool_timeout_sec` matters: without it, Codex gives up on a call after 5 minutes (after 60 seconds, says its documentation). A session that is open already gets the tools after a restart: `codex resume --last`.

Codex asks the user before it sends a task to Muse. If they want it to send tasks and their files without asking, add `default_tools_approval_mode = "approve"` to these lines.

**Done when** `codex mcp get muse-1` shows the entry. If you are in Codex, you also have the tool `muse_delegate` after the restart.

### T3 Code

**User:** Settings, Providers, Add provider, **Local command** (in T3 Code 0.1.17: **Local ACP command**). `setup` printed the command and its arguments. Put each argument in a row of its own. Name it `Muse`.

**Done when** Muse is in the list of providers for a new thread.

### Another client

- **It speaks MCP:** use the command and arguments that `setup` printed for Codex. With `--wait 3600`, a call takes up to an hour. When the client allows no such calls, use a number of seconds below its limit, or leave `--wait` out: a call then takes 50 seconds at most, and the agent calls `muse_result` until Muse is done.
- **It speaks ACP:** use the ones that `setup` printed for T3 Code.

## 3. Try it

**User:** ask in each client that you added, in a session that was started after that: "Have Muse write the word pong into a file pong.txt." In T3 Code, start a thread with Muse, and write: "Write the word pong into a file pong.txt."

**Done when** the answer links a file `pong.txt`, and the file holds `pong`. It is in `~/muse-tasks/muse-1/done/<task>/out/`. If something fails, see [Troubleshooting](troubleshooting.md).

**Agent:** then tell the user three things: how to ask for a task in their own words, that what goes to Muse goes to Meta's servers, and [the two doors](security.md#close-two-more-doors) that they can close now.

## Names in Traditional Chinese

For a user whose computer is set to 繁體中文. Tailscale's pages are in English.

| In these steps | On the user's screen |
|---|---|
| System Settings, General, Sharing, **Remote Login** | 「系統設定」>「一般」>「共享」>「遠端登入」 |
| **Allow access for**, **Only these users** | 「允許下列使用者存取」、「僅以下使用者」 |
| System Settings, Battery, Options, **Prevent automatic sleeping on power adapter when the display is off** | 「系統設定」>「電池」>「選項」>「在使用電源轉接器時，避免在顯示器關閉時自動進入睡眠」 |
| System Settings, Energy, on a desktop Mac | 「系統設定」>「能源」>「避免在顯示器關閉時自動進入睡眠」 |
| **Terminal (Admin)**, after Windows+X | 「終端機 (系統管理員)」. The words differ a little between versions of Windows |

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
- **Remove an account:** let its tasks end. Then remove [its line](security.md#cut-muse-off) from the list of keys, its device from Tailscale, and its entry from your client. Ask Muse to delete its hook `muse-subagent`. The folder `~/muse-tasks/<account>/` holds the files that Muse made: keep what you need of it.
- **Remove the program:** remove its accounts. Then delete `~/.agents/skills/muse-subagent` and the link in `~/.claude/skills`. If nothing else needs them, turn the SSH server off, remove Tailscale, and let the computer sleep again.
