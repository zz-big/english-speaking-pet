<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[中文](README.zh-CN.md)

Taotao is an offline English speaking partner for Chinese adult learners: a black cat that lives in the menu bar, or
in the terminal (Windows too; on Linux the terminal only, typed). Learn words and sentences from
a word list, practise them, then use them in a chat that corrects you afterwards. Speech recognition and the
conversation model run on your Mac by default; recordings stay in memory and are never written to disk.

The app itself speaks Chinese: it is made for learners whose first language is Chinese.

## Install

There is no release to download yet. From the source folder, this makes the app and installs it; making it needs
[uv](https://docs.astral.sh/uv/) and ffmpeg (on Linux only uv):

```bash
sh scripts/install.sh                                              # macOS, Linux
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1   # Windows
```

What it installs is a standalone app that needs neither the source nor other tools. It fetches its models when first
opened, about 5 GB (Linux: 3 GB), from Hugging Face, or from ModelScope where that cannot be reached.

- macOS (Apple silicon): open Taotao from `~/Applications`. The cat sits at the bottom right of the main screen, and
  in the menu bar. The first time you record, allow it to use the microphone.
- Windows: open Taotao from the Start menu. Not yet tried on Windows.
- Linux: run `talk` in a terminal; typed only, no recording or speech. Needs Ubuntu 24.04, Debian 13, Fedora 40 or
  newer.

Learning records, models and `config.toml` are kept apart, in `~/Library/Application Support/Taotao` (Windows:
`%LOCALAPPDATA%\Taotao`, Linux: `~/.local/share/taotao`), and an update leaves them alone. To update, quit Taotao and
run the install command again.

To uninstall, use Uninstall in the settings, or `talk --uninstall`. The learning records and their copies in
`~/Taotao` go too, unless you untick that, or add `--keep-records`.

Or use it straight from the source folder: `./setup`, then `./talk` (Windows: `.\setup.cmd`, `.\talk.cmd`).

## Use

```bash
talk              # the terminal; --app: the desktop pet, --mute: no speech, --tech: technical data only
```

On first run, pick a word list and whether you can speak aloud while practising. The main menu has study, practice,
translation, chat, articles, settings and statistics; each screen lists the keys that work there.

To use another model, an OpenAI-compatible server or a cloud service, copy `config.example.toml` to `config.toml`
in the folder above (the source folder when run from there) and follow its comments.

## License

Code: MIT, see [LICENSE](LICENSE). The dictionary in `dictionary/` is licensed by source, see
[dictionary/LICENSE.md](dictionary/LICENSE.md); keep `dictionary/licenses/` with it when you pass it on.
