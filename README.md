# muse-app-acp

Muse, Meta's agent app, as an agent in [T3 Code](https://t3.codes), or in any other client of the [Agent Client Protocol](https://agentclientprotocol.com) (ACP).

[![Tests](https://github.com/joffreeai/muse-app-acp/actions/workflows/test.yml/badge.svg)](https://github.com/joffreeai/muse-app-acp/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Choose Muse for a thread as you choose Claude or Codex, or let one of them hand Muse a part of its work. Muse works on its own cloud computer. Its report comes back as the reply, and the files that it made are on your computer, in `~/muse-acp/<account>/`.

```
T3 Code, or another ACP client
   │  starts `muse-acp serve muse-1`, and gives it your message
   ▼
~/muse-acp/muse-1/     a folder on your computer: the message becomes a task there
   ▲
   │  SSH over Tailscale, with a key that can start one program
Muse, on its cloud computer: looks for a task every minute, does it, sends the files back
```

**Why?** Muse makes voice and video with Meta's own models, which your coding agent can't. And Muse has a free weekly allowance, apart from your other plans.

**One account is one agent.** With more than one Muse account, each is an agent of its own in your client, with its own allowance.

This is for the Muse app (muse.ai). Muse Code, Meta's coding agent for the terminal, is another product, and T3 Code can run it without this.

## You need

- A Muse account.
- A Mac that stays awake while Muse works, or a Linux computer (not tested yet), with SSH (on a Mac: Remote Login) and [Tailscale](https://tailscale.com), whose free plan is enough.
- Python 3.9 or newer. The one of macOS's command line tools will do, and it needs no packages.
- T3 Code or another ACP client. If you use Claude Code alone, [acpx](https://github.com/openclaw/acpx) is the client, and needs Node.js.

## Set up

Tell your coding agent:

> Install https://github.com/joffreeai/muse-app-acp and set it up with me.

It does what it can, and asks you for what only you can do: turn on Remote Login, approve Muse's device in Tailscale, add Muse's key, and send Muse three messages. All the steps are in [Set up](docs/setup.md).

## Use

**In T3 Code,** start a thread with Muse, or ask another agent to delegate to it:

> Ask Muse to narrate [script.txt](script.txt) in a calm voice, as an MP3.

**In Claude Code,** without T3 Code, ask for the same: the setup installed a skill for it. Or run it yourself:

```bash
npx acpx --agent "$HOME/.claude/skills/muse-app-acp/bin/muse-acp serve muse-1" exec "Narrate [script.txt](script.txt) in a calm voice, as an MP3."
```

- **Link each file that Muse needs,** as in `[script.txt](script.txt)`, or attach it. Muse can't see your computer, and a path alone sends nothing.
- **Go on in the same thread.** Muse gets your next message with the earlier ones, their reports and their files.
- **Close the client when you like,** as long as your computer stays awake. Muse goes on, and the thread gets the report when you are back.

## Limits

- It is for jobs of minutes, not for quick chat. Muse looks for a task once a minute, and does one at a time.
- Muse stops its agent after 10 minutes. A longer task goes on by itself in the next run: six runs at most, so about an hour.
- 1 GiB of files to Muse and 2 GiB back, for each task.
- When Muse has used 95% of its weekly allowance, or can't be reached, the client gets an error that says so, and you or another agent can take over.
- macOS or Linux. Windows is not supported.

## What's tested

- **Tested:** T3 Code 0.1.17 on a Mac (macOS 27.2, Python 3.9) with one Muse account, in December 2026: tasks handed over by another agent, files both ways, the next message in a thread, a cancel, and T3 Code closed in the middle of a task. acpx 0.27.4 with a stand-in for Muse.
- **Not tested:** several accounts at once, Linux as your computer (only the test suite runs there), and other ACP clients, such as Zed. It may work. Tell us in a [setup report](https://github.com/joffreeai/muse-app-acp/issues/new?template=setup-report.md).

## Security

- **What you send goes to Meta's servers:** your message, the files that it links or attaches, and, when a thread is handed over to Muse, what was said in it before. The files must be in the project's folder, in a temporary folder, or attached. A hidden file, such as `.env` or a key in `.ssh`, never goes.
- **Muse can't browse your computer, or run commands on it.** Its SSH key starts one program, `bin/muse-gate`, which works inside that account's folder and knows six commands. Each call is logged.
- **Only what Muse offers by itself.** Muse comes to your computer with its hook, its Tailscale connector and SSH. This project uses no browser cookies and no private interface of Muse, which its terms would forbid.

More in [Security](docs/security.md).

## More

- [Set up](docs/setup.md): the steps, for you and your agent
- [How it works](docs/how-it-works.md): from a message to its reply
- [The gate](docs/gate.md): what Muse can do on your computer, and every limit
- [Security](docs/security.md): what can go wrong, and Muse's terms
- [Troubleshooting](docs/troubleshooting.md)
- [Contributing](CONTRIBUTING.md)

## License

[MIT](LICENSE). Not affiliated with or endorsed by Meta or T3 Code.

Made by [Joffree AI](https://joffree.ai).
