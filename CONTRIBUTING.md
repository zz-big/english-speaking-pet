# Contributing

Issues and pull requests are welcome, in English or Chinese. For a larger change, please open an issue first.

## Run from source

macOS needs `brew install uv llama.cpp ffmpeg`; on Windows `setup.cmd` says what is missing; Linux needs only uv and
`llama-server`.

```bash
./setup        # packages and the word library
./taotao --app   # the desktop app; ./taotao for the terminal
```

On Windows: `.\setup.cmd`, then `.\taotao.cmd --app`. Set `PET_DB=/some/other/user.db` to try things without touching
your own learning records.

## Before a pull request

```bash
uv run python -m unittest discover tests
uv run --group dev ruff check .
```

The tests need no models and no microphone. A changed screen changes a file in `tests/snapshots/`; how to renew those,
the project's structure and its rules are in [AGENTS.md](AGENTS.md), and the design is in [docs/](docs/). After
changing a prompt, also run `uv run python tests/eval.py`, which uses the real model.

## The dictionary

Fixing a meaning or a sentence is a good first contribution: every entry is a line in `dictionary/words/`, in the
format of [docs/dictionary.md](docs/dictionary.md), checked by `uv run python scripts/content/check.py`. Please do not
copy from commercial dictionaries, textbooks or exam papers.

## Most wanted

Trying the app on a real Windows computer: CI runs the tests there and installs, updates and uninstalls the app, but
recording, speech and the window have not been tried yet.
