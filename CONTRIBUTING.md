# Contributing

Pull requests and setup reports are welcome.

## Help we want

- **Other setups.** If you try it on Windows or Linux, with several Muse accounts, or in a client that [the README](README.md#whats-tested) does not name, open a [setup report](https://github.com/joffreeai/muse-subagent/issues/new?template=setup-report.md): what worked, and what broke.
- **Fixes** for what you find.
- **Shorter and clearer texts.**

## Before you open a pull request

Read [AGENTS.md](AGENTS.md): the rules for code, security and texts. Run the tests with Python 3.9 and with a newer one, from the repository's folder:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

On Windows, it is `python` in the place of `python3`. The tests use a temporary home folder, touch none of your files, and open no network connection. For a pull request, GitHub runs them on a Mac, Windows and Linux. There it also does a task over the SSH server of each (`tests/over_ssh.py`).
