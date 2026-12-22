# AGENTS.md

Offline English speaking partner for Chinese adults, in the terminal and a desktop window, on macOS and Windows;
on Linux the terminal only, typed (no microphone or speech).
Read `docs/` first: `product.md` (features, what each page does and why), `architecture.md` (layers, modules, data,
platforms; on Windows recording and speech are not yet tried), `agent.md` (the models' tasks, context and
memory), `pet.md` (the cat's poses and moves), `packaging.md` (the standalone app, installing, releases),
`dictionary.md` (its format).

## Commands

```bash
./setup                                   # first time: packages, data/content.db (the app fetches its models itself)
sh packaging/install.sh                   # make the standalone app and install or update it (Windows: packaging\install.ps1)
uv run --group package python packaging/build.py <folder>  # what a release holds, for this system only
sh tests/try_install.sh <folder>          # install, update and uninstall that, in a home folder of its own
taotao --uninstall                        # the installed app; also Uninstall in its settings
uv run python scripts/icon.py             # redraw assets/ (app icon, menu bar) from the cat's pose
./taotao                                  # run in the terminal (--mute: no speech; --tech: technical data only)
./taotao --app                            # run in a desktop window
uv run python -m unittest discover tests  # no models or mic; after every change
uv run --group dev ruff check .           # after every change
UPDATE_SNAPSHOTS=1 uv run python -m unittest discover tests -k test_screens -k test_desktop   # then review the diff
uv run python tests/e2e.py                # real models, takes minutes; after changing a prompt or the chat flow
uv run python tests/eval.py [task ...]    # each model task on its labelled cases; after changing a prompt or model
uv run python scripts/content/build.py    # check the dictionary and rebuild data/content.db
uv run python scripts/content/review.py   # confirm, edit or reject draft words
```

On Windows: `.\setup.cmd`, `.\taotao.cmd`, and `$env:PYTHONUTF8 = '1'` before running the tests or scripts.

`PET_DB` points at another user database (backups then go beside it), `PET_CONFIG` at another
config file, `PET_MIC` replaces the ffmpeg input (e.g. a wav file).

## Structure

- Layers (`tests/test_layers.py`): `core` (values, ports, rules) imports nothing else. `storage` (SQLite, FSRS),
  `llm` (the local model runtime) and `voice` (microphone, speech, recognition) implement core's ports and import
  only `core`. `agent` holds every prompt, schema and parse of a model's answer, over core's model ports only.
  `sessions` import only `core` and `agent`. Interfaces (`cli`, `desktop`) import only `sessions`, `core`,
  `texts` and `wording`, and get only `Sessions` (`sessions/factory.py`), which hands each session only the
  ports it uses (never the whole `Records`, `tests/test_layers.py`). Only `app.py` wires the layers; only
  `config.py` reads the environment, and says where the program (`CODE`) and the learner's files (`HOME`) are.
- A feature's flow (what to ask, how it grades, what is logged, what comes next, how a failure is undone) is written
  once, in `sessions/`. Long work reaches the interface as a generator of events (`chat.Event`,
  `articles.Rendered`); the interface shows them and turns keys into actions (e.g. `Objection.MISHEARD`), nothing more.
- One home each (`tests/test_layout.py`): SQL in `storage/sql.py` as named queries; prompts in `agent/`; wording
  in `texts.py`, and lines both interfaces fill in the same way in `wording.py`; terminal
  layout in `cli/screens.py`; terminal output in `cli/ui.py`; the window's views in `desktop/views.py` (the page in
  `desktop/web/` lays them out and holds no wording).
- Which system it runs on is asked in the few files `tests/test_layers.py` lists, each picking a whole implementation
  (`architecture.md` section 8); everything else is handed the one picked.
- Every model call can raise `ModelError`: degrade on the current screen, never exit. The prompts were measured on
  the built-in 4B; after changing one, try it on that model.

## Data

- `data/user.db` is the learner's and is never deleted or rebuilt; experiment with `PET_DB`. `data/content.db` is
  built from `dictionary/` and can be rebuilt at any time. Never commit `data/` or `models/`.
- `user.db` grows by `CREATE TABLE IF NOT EXISTS`. Changing an existing table is a step appended to
  `sql.MIGRATIONS` (never edit or reorder one) with `USER_SCHEMA` changed to match: ask first.
- `Progress.log` updates `skill` and appends to `review` in one transaction, so memory can be rebuilt from `review`.
- Entry ids (`w:<word>`, `s:<lowercase english>`, `m:<n>` for the learner's own) key the learning records; never
  change how they are made. An article's pasted text never changes; translating again replaces only translations.
- The dictionary is edited directly and checked by `scripts/content/check.py`. Keep `dictionary/LICENSE.md`,
  `dictionary/licenses/` and Tatoeba ids (drop them when a sentence's English is rewritten). Each deck selects its
  words on its own: never subtract another deck's words. The app's models never write dictionary entries.

## Code and tests

- The code is the truth about logic. Comments: none or few, only what the code cannot say (why a non-obvious choice,
  a constraint from a model, server or the terminal). No docstrings that restate a name, no module overviews (they
  belong in `docs/`), no lists of allowed values.
- States and enumerations (steps, grades, verdicts, objections, event kinds, settings, enum columns) are `StrEnum`s,
  shared ones in `core/rules.py`, and pinned by table tests in `tests/test_specs.py`; change a value and its table
  together. Compare with members, never with string literals.
- Time comes from `records.clock` (`core/clock.py`), the one home of the learning day; nothing else calls
  `datetime.now()`. Times are aware `datetime`s between layers and UTC ISO text only inside `storage`; tests
  inject a `FixedClock` instead of patching `now`.
- A session's flow is tested without an interface in `tests/test_sessions.py`; every screen is a snapshot in
  `tests/snapshots/`, and so is what each desktop page sends the window (`tests/test_desktop.py`).
- English in code, comments and commits. Chinese only in `texts.py`, `setup`, `README.zh-CN.md`, the dictionary,
  test data, issue forms and `docs/`.
- Ask before adding a dependency (`uv add`); prefer the standard library.
- Keep `docs/` current with the code: conclusions, not history; each topic in one file, linked from the others.
  No method signatures, table columns, sizes or drawings of pages there: the code and `tests/snapshots/` say those.
