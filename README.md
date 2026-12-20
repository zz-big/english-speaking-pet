<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[中文](README.zh-CN.md)

Taotao is an offline English speaking partner for Chinese adult learners: a pixel cat that lives in the menu bar, or
in the terminal (Windows too; on Linux the terminal only, typed). Learn words and sentences from
a word list, practise them, then use them in a chat that corrects you afterwards. Speech recognition and the
conversation model run on your Mac by default; recordings stay in memory and are never written to disk.

The app itself speaks Chinese: it is made for learners whose first language is Chinese.

## Install

From the source folder, one command installs the tools, models and word library it needs and a way to open it:

```bash
sh scripts/install.sh                                              # macOS, Linux
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1   # Windows
```

- macOS: about 6 GB; missing uv, llama.cpp and ffmpeg come from Homebrew. Open Taotao from `~/Applications`: it lives
  in the menu bar. The first time you record, allow it to use the microphone.
- Windows: missing tools come from winget; open Taotao from the Start menu. Not yet tried on Windows.
- Linux: typed only, no recording or speech, about 3 GB. Install
  [uv](https://docs.astral.sh/uv/getting-started/installation/) and llama.cpp's `llama-server` first (prebuilt Linux
  builds are on its [releases page](https://github.com/ggml-org/llama.cpp/releases)).

The app goes to `~/Library/Application Support/Taotao` (Linux: `~/.local/share/taotao`, Windows:
`%LOCALAPPDATA%\Programs\Taotao`), with a `talk` command in `~/.local/bin`. To update, run it
again from newer source: learning records, models and `config.toml` are kept. Models and learning records already in
the source folder are copied over (the originals are left alone). To uninstall, delete the install folder, the app or
Start menu entry, and the `talk` command.

Or use it straight from the source folder: `./setup`, then `./talk` (Windows: `.\setup.cmd`, `.\talk.cmd`).

## Use

```bash
talk              # the terminal; --app: the desktop pet, --mute: no speech, --tech: technical data only
```

On first run, pick a word list and whether you can speak aloud while practising. The main menu has study, practice,
translation, chat, articles, settings and statistics; each screen lists the keys that work there.

To use another model, an OpenAI-compatible server or a cloud service, copy `config.example.toml` to `config.toml`
and follow its comments.

## License

Code: MIT, see [LICENSE](LICENSE). The dictionary in `dictionary/` is licensed by source, see
[dictionary/LICENSE.md](dictionary/LICENSE.md); keep `dictionary/licenses/` with it when you pass it on.
