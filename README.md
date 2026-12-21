<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[中文](README.zh-CN.md)

An offline English speaking partner for Chinese adult learners: a black cat in the corner of the desktop, or a command
in the terminal. Learn words and sentences from a word list, practise them, then use them in a chat that corrects you
afterwards. The app itself speaks Chinese.

![A word card and the day's plan, with the cat beside them](docs/images/app.png)

- **Speaks and listens**: practise aloud, translate aloud, chat aloud, or type instead.
- **Offline**: speech recognition and the conversation model run on your computer. Recordings stay in memory and are
  never written to disk. Nothing you say or write leaves it unless you set up a cloud
  model yourself.
- **Remembers for you**: each word's recognition, spelling and speaking are scheduled separately with FSRS.
- **21 word lists**, 21,000 words with meanings, pronunciation and example sentences, from primary school to GRE.
- **Your own articles**, translated paragraph by paragraph; any word in them can be added to what you study.

The meanings and sentences were put together with AI from the open sources listed in
[dictionary/LICENSE.md](dictionary/LICENSE.md) and checked by program, but **not yet confirmed by a person**: use "内容有错"
on a card for a mistake, and please report it.

## Install

| | |
|---|---|
| macOS | Apple silicon; desktop and terminal |
| Windows | 64-bit; desktop and terminal. **Not yet tried on Windows** |
| Linux | Ubuntu 24.04, Debian 13, Fedora 40 or newer; the terminal only, typed |

There is no release to download yet, so the app is made from source. That needs [uv](https://docs.astral.sh/uv/), and
on macOS also `brew install ffmpeg`, on Linux `libgomp` and OpenSSL 3 (`apt install libgomp1 libssl3`):

```bash
git clone https://github.com/zz-big/english-speaking-pet
cd english-speaking-pet
sh packaging/install.sh
```

On Windows, run `powershell -ExecutionPolicy Bypass -File packaging\install.ps1` instead of the last line.

This installs a standalone app; the source folder is no longer needed. It downloads its models when first opened, about
5 GB (Linux: 3 GB), from Hugging Face, or from ModelScope where that cannot be reached. Then open Taotao from
`~/Applications` (macOS) or the Start menu (Windows), or run `talk` in a terminal.

To update, quit Taotao and install again: learning records and models are kept. To uninstall, use Uninstall in the
settings, or `talk --uninstall`; the learning records go too unless you untick that. Where everything is kept:
[docs/packaging.md](docs/packaging.md) (Chinese).

## Other models

To use another local model, an OpenAI-compatible server or a cloud service, copy
[config.example.toml](config.example.toml) to `config.toml` in the app's data folder and follow its comments.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The design is described in [docs/](docs/) (Chinese).

## Licence

Code: [MIT](LICENSE). The dictionary in `dictionary/` is licensed by source, see
[dictionary/LICENSE.md](dictionary/LICENSE.md); keep `dictionary/licenses/` with it when you pass it on. What the
packaged app also holds: [THIRD_PARTY.md](THIRD_PARTY.md).
