# muse-subagent

**English** · [繁體中文](README.zh-TW.md)

Your coding agent hands a task to [Muse](https://muse.ai), Meta's agent app, and gets the finished files back. For Claude Code, Codex and T3 Code, on a Mac, Windows and Linux. With the real Muse, only the Mac is tested so far: see [what's tested](#whats-tested).

[![Tests](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml/badge.svg)](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

![On your computer, Claude Code, Codex or T3 Code hands a request to muse-subagent, which puts a task into a folder. On Muse's computer, a small script asks your computer for work once a minute, and wakes Muse when a task waits. Muse gets the task and sends the results back.](docs/images/architecture.png)

You say to your agent:

> Have Muse read script.txt aloud in a calm voice, as an MP3.

A few minutes later the MP3 is on your computer, and your agent goes on from there.

**How it works.** Once a minute, Muse's computer connects to yours by SSH, over your Tailscale network, and asks for a task. All that it can start there is one small program, `muse-gate` ([Security](#security)).

**Why Muse?** It makes voice and pictures with Meta's own models, and short films out of them. It works on a computer in the cloud that comes with your Muse account, and uses Muse's weekly allowance, not your coding agent's.

This is for the Muse app (muse.ai). Muse Code, Meta's coding agent for the terminal, is another product.

## Set it up

You need:

- a Muse account. The free plan is enough for everything but [Meta's video model](#good-to-know);
- a computer with macOS, Windows 11 or Linux (not WSL), where you are an administrator;
- a coding agent on that computer. If you have none, install the [Claude app](https://claude.com/download) and open its **Code** tab. It needs a paid Claude plan;
- [Tailscale](https://tailscale.com), a private network between your devices. A free account is enough;
- Git, and Python 3.9 or newer. Your agent installs what is missing with you.

Tell your coding agent:

> Install https://github.com/joffreeai/muse-subagent and set it up with me.

It goes through [the setup](docs/setup.md) with you, and asks you for what only you can do:

1. Turn on this computer's SSH server, so that Muse can connect.
2. Let Muse's computer into your Tailscale network.
3. Add Muse's public SSH key to this computer.
4. Paste three messages into your chat with Muse. They tell Muse how to connect, which computer to connect to, how to look for tasks, and which rules to follow.

You can also do it all by hand: each step is on that page.

**What this leaves on your computer:** the program, a folder for the tasks, an SSH server that is on, one line in its list of keys, an entry in your agent's settings, and automatic sleep turned off while it is plugged in. [How to remove it all](docs/setup.md#later).

## Use it

Ask in your own words. Your agent writes the task, sends the files that Muse needs, and gets the result.

| In | What happens |
|---|---|
| **Claude Code** | Claude usually goes on with other work, and the result comes by itself |
| **Codex** | Codex waits for the result, or does other work first and gets the result later |
| **T3 Code** | Muse is a provider, like Claude or Codex. Choose it for a thread, or have another agent delegate to it |

- **Go on from a result.** Say "now the same in a warmer voice", and Muse gets the earlier task with its files.
- **Close your agent when you like.** Muse goes on, and your agent can get the result in a later session.
- **Find every file** in `~/muse-tasks/`.

Other clients of MCP (Model Context Protocol) and ACP (Agent Client Protocol) should work too, but none is tested yet.

## Good to know

- It is for jobs of minutes to an hour, not for quick chat. Muse looks for a task once a minute, and does one at a time.
- Muse ends each of its runs after 10 minutes. A longer task goes on by itself in the next one: six runs at most.
- When a task fails, the files that were ready by then still come back.
- On the free plan, a task can't use Meta's video model: that needs a Muse subscription (tested at the end of 2026). Muse can still make a short film from pictures with a slow camera move, voice and captions.
- One task can send 1 GB of files to Muse and 2 GB back.
- At 95% of its weekly allowance, Muse gets no new task. Then, and when Muse can't be reached, your agent hears why, and can do the work in another way.
- While your computer sleeps, for example a laptop with its lid closed, the task waits. A task that is not done a day after it was handed over has failed.

## Security

- **What goes to Muse goes to Meta's servers:** the task and its files. The program sends only files from the project's folder or a temporary folder, and never a hidden one, such as `.env`.
- **Muse's key starts one small program on your computer, and nothing else.** `muse-gate` hands out tasks and takes results, in one folder. It opens no shell, so Muse can't look around on your computer. Your computer logs each call.
- **A task from an agent may not use the accounts that you connected to Muse,** such as your email. Only a message that you typed to Muse yourself, in T3 Code, may. This is a rule, and no technical wall: it is in [the charter](muse-side/charter.md), which you give Muse in the setup.
- **Two doors are still open after the setup, and you should close them.** By Tailscale's default, Muse's computer can reach your other devices too. And any device that reaches your SSH server can try to sign in with this computer's password. Your agent [closes both with you](docs/security.md#close-two-more-doors).
- **It uses only what Muse offers:** its scheduled script, its Tailscale connector and SSH. It uses no browser cookies and no private API of Muse, which its terms would forbid.

More in [Security](docs/security.md).

## What's tested

| | Mac | Windows | Linux |
|---|---|---|---|
| **With the real Muse** | Claude Code 2.1.341 and 2.1.358, T3 Code 0.1.17 | Not yet | Not yet |
| **With a stand-in for Muse** | The setup and whole tasks, on every change | The same, and Codex 0.180.0 | The same, and Codex 0.180.0 |

The tests with the real Muse were in December 2026, with one account on the free plan. With Codex on a Mac, only the connection is tested. Not tested at all: T3 Code on Windows and Linux, several accounts at once, and other clients. They may work: tell us in a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md). [All the details](CONTRIBUTING.md#what-is-tested).

## For coding agents

- **To install it,** follow [docs/setup.md](docs/setup.md) from the top. It says which steps are yours, and which only your user may do.
- **To use it,** read [SKILL.md](SKILL.md): when to give Muse a task, how to write one that it can finish, and how to get the result.
- **To change this repository,** read [AGENTS.md](AGENTS.md).

## More

- [Troubleshooting](docs/troubleshooting.md): each message, and what to do
- [How it works](docs/how-it-works.md): from a request to its result
- [The gate](docs/gate.md): what Muse can do on your computer, and every limit
- [Contributing](CONTRIBUTING.md)

## License

[MIT](LICENSE). Not affiliated with or endorsed by Meta, Anthropic, OpenAI or T3 Code.

Made by [Joffree AI](https://joffree.ai).
