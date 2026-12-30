# muse-subagent

Your coding agent hands a task to [Muse](https://muse.ai), Meta's agent app, and gets the finished files back. For Claude Code, Codex and T3 Code, on a Mac, Windows and Linux.

[![Tests](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml/badge.svg)](https://github.com/joffreeai/muse-subagent/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

![On your computer, Claude Code, Codex or T3 Code hands a request to muse-subagent, which puts a task into a folder. On Muse's computer, a small script asks your computer for work once a minute, and wakes Muse when a task waits. Muse gets the task and sends the results back.](docs/images/architecture.png)

You say to your agent:

> Have Muse read script.txt aloud in a calm voice, as an MP3.

A few minutes later the MP3 is on your computer, and your agent goes on from there.

**Why Muse?** It makes voice, pictures and short films with Meta's own models. It works on a computer in the cloud that comes with your Muse account, and what it does counts against Muse's weekly allowance, not your coding agent's.

This is for the Muse app (muse.ai). Muse Code, Meta's coding agent for the terminal, is another product.

## Set it up

You need:

- a Muse account. The free plan is enough;
- a computer with macOS, Windows 11 or Linux that is awake while Muse works;
- [Tailscale](https://tailscale.com), a private network between your devices, with a free account;
- Git, and Python 3.9 or newer. The program needs no packages.

Then tell your coding agent:

> Install https://github.com/joffreeai/muse-subagent and set it up with me.

It follows [Set up](docs/setup.md), and asks you for what only you can do: turn on this computer's SSH server, let Muse's computer into your Tailscale network, let Muse's SSH key in, and paste three messages into your chat with Muse. They tell Muse how to connect, which computer to connect to, and how to look for tasks.

What this leaves on your computer: a folder with the program, a link to it for Claude Code, a folder for the tasks, the SSH server, one line in its list of keys, an entry in your agent's settings for all your projects, and a setting that keeps the computer awake. Your Tailscale network has Muse's computer in it. [How to remove it all](docs/setup.md#later).

## Use it

Ask in your own words. Your agent writes the task, sends the files that Muse needs, and gets the result.

| In | What happens |
|---|---|
| **Claude Code** | Claude works on while Muse does the task, and the result comes by itself. In some sessions, Claude Code waits for it instead |
| **Codex** | The agent waits for the result, or does other work first and gets the result later |
| **T3 Code** | Muse is a provider, like Claude or Codex. Choose it for a thread, or ask another agent to delegate to it |

Any other client of MCP (Model Context Protocol) or ACP (Agent Client Protocol) can use this program too. None of those is tested yet.

- **Go on from a result.** Say "now the same in a warmer voice", and Muse gets the earlier task with its files.
- **Close your agent when you like.** Muse goes on, and your agent can get the result in a later session. Every file is in `~/muse-tasks/`. When your computer sleeps, a task waits until it wakes, for a day at most.

## Good to know

- It is for jobs of minutes to an hour, not for quick chat. Muse looks for a task once a minute, and does one at a time.
- Muse ends each of its runs after 10 minutes. A longer task goes on by itself in the next one: six runs at most.
- When a task fails, the files that were ready by then still come back.
- 1 GiB of files to Muse and 2 GiB back, for each task.
- When Muse has used 95% of its weekly allowance, your agent hears it at once, with the time of the reset. When Muse can't be reached, your agent hears it after a few minutes.

## Security

- **What goes to Muse goes to Meta's servers:** the task, and the files that go with it. The program sends only files from the project's folder or a temporary folder, and never a hidden one, such as `.env`.
- **Muse's key to your computer starts one small program of this project, `muse-gate`.** It hands out tasks and takes results, in one folder. The key's line in your SSH server's list (`restrict,command=`) opens no shell, so Muse can't look around on your computer or run a command there. Each call is logged.
- **A task from an agent may not use the accounts that you connected to Muse,** such as your email. [The charter](muse-side/charter.md), the rules that you give Muse, forbids it. In T3 Code, a request that you typed to Muse yourself may use them. In Claude Code and Codex, every task counts as the agent's. The charter is an instruction that Muse follows, not a technical wall.
- **Two doors stay wider open than Muse needs,** until you [close them](docs/security.md#close-two-more-doors). In a new Tailscale network, Muse's computer can reach your other devices too. And your SSH server takes your password from any device that reaches this computer.
- **It uses only what Muse offers:** its scheduled script, its Tailscale connector and SSH. It uses no browser cookies and no private interface of Muse, which its terms would forbid.

More in [Security](docs/security.md).

## What's tested

**With the real Muse,** in December 2026, on a Mac (macOS 27.2) with one account on the free plan: Claude Code 2.1.341 and T3 Code 0.1.17.

**With a stand-in for Muse:**

- Windows 11, Windows Server 2025, Ubuntu 24.04 and 26.04, and macOS 26: the setup, and whole tasks over the computer's own SSH server. GitHub runs this on every change. On Windows and Ubuntu, also once through the real Tailscale 1.102.4.
- Codex 0.180.0 on Windows and Linux, with OpenAI's open model `gpt-oss:20b`: also a task of seven minutes in one call.
- Claude Code 2.1.358 on Windows: only its connection to this program.
- The official MCP client library 2.6.0, with protocol versions 2025-11-25 and 2026-07-28.

Not tested: the real Muse with a Windows or Linux computer, T3 Code on these, several accounts at once, and other clients. It may work. Tell us in a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md).

## More

- [Set up](docs/setup.md): the steps, for your agent and you
- [How it works](docs/how-it-works.md): from a request to its result
- [The gate](docs/gate.md): what Muse can do on your computer, and every limit
- [Security](docs/security.md): what can go wrong, and Muse's terms
- [Troubleshooting](docs/troubleshooting.md)
- [Contributing](CONTRIBUTING.md)

## License

[MIT](LICENSE). Not affiliated with or endorsed by Meta, Anthropic, OpenAI or T3 Code.

Made by [Joffree AI](https://joffree.ai).
