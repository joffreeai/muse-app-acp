# Set up

One Muse account becomes one agent in your client. These are the steps for you, your coding agent and Muse. Your agent does what it can. What only you can do starts with **You:**.

## Before you start

- A computer that stays awake while Muse works: a Mac, or a Linux machine (not tested yet).
- Python 3.9 or newer on it. Check it with `/usr/bin/python3 --version`. On a Mac, `xcode-select --install` installs it. If yours is somewhere else, see [Troubleshooting](troubleshooting.md#the-programs-do-not-start).
- [Tailscale](https://tailscale.com) on it, connected, with incoming connections allowed. The free plan is enough.
- A Muse account.

## The steps

1. **Get the program.** Your client and Muse's key both start it by its path, so clone it to a folder where it can stay:
   ```bash
   git clone https://github.com/joffreeai/muse-app-acp ~/.claude/skills/muse-app-acp
   ```
   In this folder Claude Code finds the skill too. For another agent, link the folder to where that agent looks for skills.

2. **Make the account's folder.** Choose a name for the account, such as `muse-1`: small letters, digits and `-`.
   ```bash
   ~/.claude/skills/muse-app-acp/bin/muse-acp setup muse-1
   ```
   This makes `~/muse-acp/muse-1/`, and prints the agent's command for step 8. A folder is all that an account is here: there is no settings file.

3. **You: turn on SSH,** for your own user only. On a Mac: System Settings, General, Sharing, **Remote Login**. Click the ⓘ next to it, choose **Only these users**, and add yourself. On Linux: install and start an OpenSSH server.

4. **You: send Muse the first message.** Your agent takes [setup-message.md](../muse-side/setup-message.md), puts `muse-1` in the place of each `<account>`, and gives you the text. Sign in to the Muse account in a browser, and paste it into the chat. Muse's app can turn straight quotes into curly ones on the way, so ask Muse to use straight quotes in the files. Muse shows its public key and the key's fingerprint, and gives you a link. Open the link, approve Muse's device in Tailscale, and rename the device to `muse-1`. Give the key and the fingerprint to your agent.

5. **Add Muse's key.** Give the public key to `setup`:
   ```bash
   printf '%s\n' 'ssh-ed25519 AAAA... muse-1-2026-01-15' | ~/.claude/skills/muse-app-acp/bin/muse-acp setup muse-1
   ```
   It prints the key's fingerprint, and one line that starts with `restrict,command=`. The line lets the key start `bin/muse-gate` and nothing else. **You:** compare the fingerprint with the one that Muse showed. When they are the same, add the line, between the single quotes here:
   ```bash
   mkdir -p ~/.ssh && chmod 700 ~/.ssh
   printf '\n%s\n' 'restrict,command=...' >> ~/.ssh/authorized_keys
   chmod 600 ~/.ssh/authorized_keys
   ```

6. **Tell Muse where to connect.** Your agent looks up three things:
   - your user name: `whoami`
   - your computer's address in Tailscale: `tailscale ip -4`, or on a Mac with the Tailscale app: `/Applications/Tailscale.app/Contents/MacOS/Tailscale ip -4`
   - the fingerprint of your computer's host key: `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`

   **You:** send them to Muse. Muse writes three small helper files, compares the fingerprint, and connects. Approve the connection if Muse asks you to. Then it reports one line: `silent: ` and a reason, such as `silent: no task is waiting`.

7. **You: give Muse its hook.** Your agent writes the message for you. It asks Muse to create one hook with exactly these settings, to use straight quotes, and to change no other character:
   - **Name:** `muse-app-acp`
   - **Schedule:** every 60 seconds
   - **Script timeout:** 180 seconds
   - **Script:** all of [hook.sh](../muse-side/hook.sh)
   - **Prompt for the agent that it wakes:** all of [charter.md](../muse-side/charter.md)

   Send it, and approve the hook when Muse asks you to.

8. **You: add Muse to your client.**
   - **T3 Code:** Settings, Providers, Add provider, **Local command** (in T3 Code 0.1.17: **Local ACP command**). The command is the path of `bin/muse-acp` as `setup` printed it, from `/` on. The arguments are `serve` and `muse-1`, each in a row of its own. Name it `Muse`.
   - **Claude Code alone:** nothing to do. The skill reaches Muse through [acpx](https://github.com/openclaw/acpx), which needs Node.js.
   - **Another ACP client:** the agent's command is that path, and then `serve muse-1`.

9. **Try it.** Within a minute or two, this says that `muse-1` can take a task:
   ```bash
   ~/.claude/skills/muse-app-acp/bin/muse-acp status
   ```
   Then send Muse a first message: "Write the word pong in a file pong.txt." **You** start a thread with Muse for it in T3 Code. With Claude Code alone, your agent sends it, as the skill says.

## Another Muse account

Do the steps again with another name, such as `muse-2`, from step 2. Each account has its own key, its own device in Tailscale and its own provider in your client. Sign in to each in a browser profile of its own, so that two accounts never mix. You make each account yourself: Muse's terms forbid making them in bulk or by automated means.

## Remove an account

Let its tasks end. Then remove its line from `~/.ssh/authorized_keys`, its device from Tailscale, and its provider from your client. Delete the hook in Muse. The folder `~/muse-acp/<account>/` holds the files that Muse made: keep what you need of it.

## Stop an account for a while

Make an empty file `STOP` in the account's folder: `touch ~/muse-acp/muse-1/STOP`. Muse gets no task until you remove it, and your client gets an error at once.
