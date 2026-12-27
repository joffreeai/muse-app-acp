# Contributing

Pull requests and setup reports are welcome.

## Help we want

- **Testing other setups.** If you try `muse-pool` with Codex, Gemini CLI, or another agent, with several Muse accounts, or on Linux or WSL, open a [setup report](https://github.com/joffreeai/muse-pool/issues/new?template=setup-report.md) with what worked and what broke.
- **Fixes** for Linux and other operating systems.
- **Documentation improvements** that keep setup short and clear.

## Running the tests

From the repository root:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

The tests use a temporary home folder and touch none of your real files. None opens a network connection.

## Before you open a pull request

Read [AGENTS.md](AGENTS.md) for the coding, security and documentation rules. Run the test suite on Python 3.9 and on a newer Python (such as 3.12) before opening a pull request.
