# Contributing

Pull requests and setup reports are welcome.

## Help we want

- **Other setups.** If you try something that is [not tested yet](#what-is-tested), open a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md): what worked, and what broke.
- **Fixes** for what you find.
- **Shorter and clearer texts.** The README is there in English and in Traditional Chinese. If you can write only one of them, say so in the pull request.

## What is tested

**With the real Muse,** in December 2026, on a Mac (macOS 27.2) with one account on the free plan: Claude Code 2.1.341, the Claude Code 2.1.358 that comes with the Claude app (started without the app's window), and T3 Code 0.1.17.

**With a stand-in for Muse:**

- **On every change,** GitHub does the setup, and whole tasks over the computer's own SSH server, on Windows 11, Windows Server 2025, Ubuntu 24.04 and 26.04, and macOS 26.
- **Over the real Tailscale** (1.102.4), once: on Windows 11, Windows Server 2025, and Ubuntu 24.04 and 26.04.
- **Codex** 0.180.0 on Windows and Linux, once, with OpenAI's open model `gpt-oss:20b`: also a task of seven minutes in one call.
- **Claude Code** 2.1.358 on Windows: only its connection to this program.
- **Codex** 0.167 on a Mac: only its connection and its calls of the tools, without a model.
- **The official MCP client library** 2.6.0, with protocol versions 2025-11-25 and 2026-07-28.

**Not tested:** the real Muse with a Windows or Linux computer, T3 Code on these, Codex on a Mac with a model at work, Linux in WSL, several Muse accounts at once, and other clients.

## Before you open a pull request

Read [AGENTS.md](AGENTS.md): the rules for code, security and texts. Run the tests with Python 3.9 and with a newer one, from the repository's folder:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

On Windows, it is `python` in the place of `python3`. The tests use a temporary home folder, touch none of your files, and open no network connection. For a pull request, GitHub runs them on a Mac, Windows and Linux. There it also does a task over the SSH server of each (`tests/over_ssh.py`).
