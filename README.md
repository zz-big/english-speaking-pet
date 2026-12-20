# english-speaking-pet

[中文](README.zh-CN.md)

An offline English speaking partner for Chinese adult learners, in the macOS terminal (on Linux too, typed only). Learn words and sentences from
a word list, practise them, then use them in a chat that corrects you afterwards. Speech recognition and the
conversation model run on your Mac by default; recordings stay in memory and are never written to disk.

The app itself speaks Chinese: it is made for learners whose first language is Chinese.

## Install

Needs macOS and about 6 GB of disk space.

```bash
brew install uv llama.cpp ffmpeg
./setup
```

`./setup` installs the dependencies, downloads the two built-in models (about 5 GB) and builds the word library from
the dictionary; if it stops halfway, run it again. The first time you record, allow the terminal to use the
microphone in System Settings → Privacy & Security → Microphone.

On Linux the app is typed only: no recording, no speech, about 3 GB. Install
[uv](https://docs.astral.sh/uv/getting-started/installation/) and llama.cpp's `llama-server` (prebuilt Linux builds are
on its [releases page](https://github.com/ggml-org/llama.cpp/releases)), then run `./setup` and `./talk`.

## Use

```bash
./talk            # --mute: no speech; --tech: technical data only
```

On first run, pick a word list and whether you can speak aloud while practising. The main menu has study, practice,
translation, chat, articles, settings and statistics; each screen lists the keys that work there.

To use another model, an OpenAI-compatible server or a cloud service, copy `config.example.toml` to `config.toml`
and follow its comments.

## License

Code: MIT, see [LICENSE](LICENSE). The dictionary in `dictionary/` is licensed by source, see
[dictionary/LICENSE.md](dictionary/LICENSE.md); keep `dictionary/licenses/` with it when you pass it on.
