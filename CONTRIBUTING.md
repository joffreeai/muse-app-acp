# Contributing

Pull requests and setup reports are welcome.

## Help we want

- **Other setups.** If you try it on Linux, with several Muse accounts, or in another ACP client than T3 Code, open a [setup report](https://github.com/joffreeai/muse-app-acp/issues/new?template=setup-report.md): what worked, and what broke.
- **Fixes** for what you find.
- **Shorter and clearer texts.**

## Before you open a pull request

Read [AGENTS.md](AGENTS.md): the rules for code, security and texts. Run the tests with Python 3.9 and with a newer one, from the repository's folder:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

They use a temporary home folder, touch none of your files, and open no network connection.
