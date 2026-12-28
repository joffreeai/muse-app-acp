# Set up

One Muse account becomes one agent in your client. These are the steps for you, your coding agent and Muse. Your agent can do most of them. What only you can do starts with **You:**.

`muse-acp` below is the program in this repository, by its full path: `~/.claude/skills/muse-app-acp/bin/muse-acp`.

## Before you start

- A computer that stays on: a Mac, or a Linux machine (not tested yet). It needs Python 3.9 or newer.
- [Tailscale](https://tailscale.com) on it, connected, with incoming connections allowed.
- A Muse account.

## The steps

1. **Get the program.** Your client and Muse's key both start it by its path, so clone it to a folder where it can stay:
   ```bash
   git clone https://github.com/joffreeai/muse-app-acp ~/.claude/skills/muse-app-acp
   ```
   In this folder Claude Code finds the skill too. For another agent, link the folder to where that agent looks for skills.

2. **Make the account's folder.** Choose a name for the account, such as `muse-1`: small letters, digits and `-`.
   ```bash
   muse-acp setup muse-1
   ```
   This makes `~/muse-acp/muse-1/`. A folder is all that an account is here: there is no settings file.

3. **You: turn on Remote Login,** for your own user only. On a Mac: System Settings, General, Sharing.

4. **You: send Muse the first message.** Sign in to the Muse account in a browser. Paste [setup-message.md](../muse-side/setup-message.md) into the chat, with `muse-1` in the place of `<account>`. Muse shows its public key and the key's fingerprint, and gives you a link. Open the link, and approve Muse's device in Tailscale.

5. **Add Muse's key.** Give the public key to `setup`:
   ```bash
   printf '%s\n' 'ssh-ed25519 AAAA... muse-1-2026-01-15' | muse-acp setup muse-1
   ```
   It prints the key's fingerprint, and one line that starts with `restrict,command=`. **You:** compare the fingerprint with the one that Muse showed, and add the line to `~/.ssh/authorized_keys`. The line lets the key start `bin/muse-gate` and nothing else.

6. **You: tell Muse where to connect.** Send it three things:
   - your user name: `whoami`
   - your computer's address in Tailscale: `tailscale ip -4`
   - the fingerprint of your computer's host key: `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`

   Muse writes three small helper files, checks the fingerprint, and connects. Approve the connection if Muse asks you to. Then it reports one line: `silent: ` and a reason, such as `silent: no task is waiting`.

7. **You: give Muse its hook.** Ask Muse to create one hook with exactly these settings:
   - **Name:** `muse-app-acp`
   - **Schedule:** every 60 seconds
   - **Script timeout:** 180 seconds
   - **Script:** all of [hook.sh](../muse-side/hook.sh)
   - **Prompt for the agent that it wakes:** all of [charter.md](../muse-side/charter.md)

   Muse's app can turn straight quotes into curly ones on the way. Ask Muse to use straight quotes, and to change no other character.

8. **Add Muse to your client.**
   - **T3 Code:** Settings, Providers, Add provider, **Local command** (in T3 Code 0.1.17: **Local ACP command**). The command is the full path of `bin/muse-acp`. The arguments are `serve` and `muse-1`, each in a row of its own. Name it `Muse`.
   - **Another ACP client:** the agent's command is `<full path>/bin/muse-acp serve muse-1`.

9. **Try it.** Within a minute or two, `muse-acp status` says that `muse-1` can take a task. Then send Muse this message in your client: "Write the word pong in a file pong.txt."

## Another Muse account

Do the steps again with another name, such as `muse-2`, from step 2. Each account has its own key, its own device in Tailscale and its own provider in your client. Sign in to each in a browser profile of its own, so that two accounts never mix. You make each account yourself: Muse's terms forbid making them in bulk or by automated means.

## Remove an account

Let its tasks end. Then remove its line from `~/.ssh/authorized_keys`, its device from Tailscale, and its provider from your client. Delete the hook in Muse. The folder `~/muse-acp/<account>/` holds the files that Muse made: keep what you need of it.

## Stop an account for a while

Make an empty file `STOP` in the account's folder: `touch ~/muse-acp/muse-1/STOP`. Muse gets no task until you remove it, and your client gets an error at once.
