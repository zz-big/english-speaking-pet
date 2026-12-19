# AGENTS.md

Offline English speaking partner for Chinese adults, in the macOS terminal. Read `docs/` first:
`product.md` (features and page designs for the CLI and the planned macOS app), `architecture.md` (layers,
modules, data, extension points; modules marked not yet built are agreed design), `dictionary.md` (the dictionary
format).

## Commands

```bash
./setup                                   # first time: packages, the built-in models, data/content.db
./talk                                    # run (--mute: no speech; --tech: technical data only)
uv run python -m unittest discover tests  # unit tests, no models or mic; after every change
uv run --group dev ruff check .           # lint; after every change
UPDATE_SNAPSHOTS=1 uv run python -m unittest tests.test_screens   # after an intended screen change; review the diff
uv run python tests/e2e.py                # end to end with the real models, takes minutes
uv run python scripts/content/build.py    # check the dictionary and rebuild data/content.db
```

`PET_DB` points at another user database (use one for experiments), `PET_CONFIG` at another config file, `PET_MIC`
replaces the ffmpeg input (e.g. a wav file).

## Rules

- Layers (`tests/test_layers.py` checks them): `pet/core` imports nothing else; `pet/adapters` only `core`;
  `pet/services` only `core`; `pet/sessions` only `core` and `services`; the interfaces (`pet/cli`, later `pet/mac`)
  only `sessions`, `core` and `texts`, and are given `Sessions` (`pet/sessions/factory.py`), never the records or
  models. Only `pet/app.py` builds and wires adapters, only `pet/config.py` reads the environment.
- A feature's flow (what to ask, how it grades, what is logged, what comes next) is written once, in
  `pet/sessions/`; an interface only shows it and reads input.
- SQL only in `pet/adapters/sql.py` (both schemas, every query), as named queries; features call `Records`.
- Wording only in `pet/texts.py`, terminal layout only in `pet/cli/screens.py`, terminal output only in `pet/cli/ui.py`
  (`tests/test_layout.py` checks it). Code, comments and commits are English; Chinese only in `texts.py`, `setup`,
  `README.zh-CN.md`, the dictionary, test data and `docs/`.
- The code is the truth about logic. Write no comments, or very few: only what the code cannot say, such as why a
  non-obvious choice was made or a constraint from outside (a model, a server, the terminal). No docstring that
  restates a name, no module overviews (they belong in `docs/`), no lists of allowed values.
- Complex states and enumerations (learning steps, grades, verdicts, objections, event kinds, setting values, stored
  enum columns) are pinned by table-driven spec tests in `tests/test_specs.py`, not by comments. Change a value and
  its table together.
- Every model call can fail: catch `ModelError` and degrade on the current screen, never exit. The judging and
  correction prompts were measured on the built-in 4B; change them with care.
- `Progress.log` changes `skill` and appends to `review` in one transaction; keep it so.
- Entry ids (`w:agree`, `s:<lowercase english>`) are stable keys for learning records; never change how they are made.
- The dictionary is edited directly and checked by `scripts/content/check.py`. Keep `dictionary/LICENSE.md`,
  `dictionary/licenses/` and Tatoeba ids (drop them when a sentence's English is rewritten). Each deck selects its
  words on its own: never subtract another deck's words. The app's models never write entries.
- Ask before adding a dependency (`uv add`); prefer the standard library.
- Keep `docs/` current with the code: conclusions, not history; each topic in one file.
- Never commit `models/` or `data/`.
