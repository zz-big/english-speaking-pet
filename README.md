<p align="center"><img src="assets/icon.png" width="128" alt="Taotao icon"></p>

<h1 align="center">Taotao</h1>

<p align="center">English | <a href="README.zh-CN.md">简体中文</a></p>

Taotao is an offline English speaking partner for Chinese adult learners: a black cat in the corner of your desktop, or a command in the terminal. The app itself speaks Chinese.

![A word card and the day's plan, with the cat beside them](docs/images/app.png)

## Features

- Learn words from 21 word lists, primary school to GRE; practise them aloud, then use them in a chat that corrects you afterwards.
- Recognising, writing and saying a word are scheduled separately with FSRS.
- Translate your own articles paragraph by paragraph, and add any word in them to what you study.
- Every spoken exercise can be typed instead.
- Speech recognition and the conversation model run on your computer. Recordings are never written to disk, and nothing you say or write leaves it unless you set up a cloud model yourself.

## Platforms

| Platform | What you get |
|---|---|
| macOS 15+ (Apple silicon) | Desktop app and the `taotao` command |
| Windows (x64) | Desktop app (needs the Microsoft Edge WebView2 Runtime, part of Windows 11) and the `taotao` command |
| Linux (x64, arm64): Ubuntu 24.04, Debian 13, Fedora 40 or newer | The `taotao` command only, typed: no microphone or speech |

## Install

macOS and Linux:

```bash
curl -fsSL https://github.com/zz-big/english-speaking-pet/releases/latest/download/install.sh | sh
```

Windows, in PowerShell:

```powershell
irm https://github.com/zz-big/english-speaking-pet/releases/latest/download/install.ps1 | iex
```

The script downloads the latest release for your system, checks its SHA-256 and installs:

- **macOS**: the app in `~/Applications`, or over your existing copy if it is only in `/Applications`.
- **Windows**: the app in `%LOCALAPPDATA%\Programs\Taotao`, with a Start menu entry.
- **Linux**: the program in `~/.local/share/taotao/app`.

The `taotao` command goes in `~/.local/bin`. If your terminal cannot find it, add that folder to your `PATH`.

### Get started

Open Taotao, or run `taotao` on Linux, choose a word list and let it download its models: about 5 GB, or 3 GB on Linux. They come from Hugging Face, or from ModelScope where that cannot be reached, and a download that was cut off goes on where it stopped. After that it works offline.

On Windows, automatic mode in the desktop app benchmarks local devices for text and speech, which can take a few minutes. It waits until the home page has been open for eight seconds. Leaving home or using a model interrupts the benchmark and preserves completed measurements.

On macOS, allow the microphone when you first speak.

### Update

Taotao does not check for updates on its own. **设置 > 关于** (Settings > About) shows your version and links to the latest release; in a terminal, `taotao --version` prints it.

To update, quit Taotao and run the install command again. Your learning records, settings and models are kept.

### Uninstall

Choose **设置 > 卸载** (Settings > Uninstall), or run `taotao --uninstall`. This deletes the app, the models **and your learning records**. To keep a copy of the records in `~/.taotao/backups`, untick the box, or add `--keep-records`.

## Usage

```bash
taotao          # practise in the terminal
taotao --mute   # without reading aloud
taotao --app    # open the desktop window
```

See `taotao --help`.

### Models

| Built-in model | What it does | Download |
|---|---|---|
| [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) (Q4_K_M) | Chat, corrections, judging answers, translating articles | 2.7 GB |
| [Qwen3-ASR 1.7B](https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF) (Q8_0) | Speech recognition; not on Linux | 2.5 GB |

Both run on llama.cpp, which comes with the app. Reading aloud uses the system's own voice.

To use another local model, an OpenAI-compatible server or a cloud service, copy [config.example.toml](config.example.toml) to `~/.taotao/config.toml` and follow its comments.

### Your data

Everything is in `~/.taotao`, on every system: learning records in `data/`, their backups in `backups/`, `models/`, `logs/` and `config.toml`.

## The dictionary

About 21,000 words with meanings, pronunciation and example sentences, put together with AI from open sources and checked by program, but **not yet confirmed by a person**. If something is wrong, choose **内容有错** on its card, and please open an issue.

## Build from source

Requires [uv](https://docs.astral.sh/uv/), plus:

| Platform | Also needs | Build and install |
|---|---|---|
| macOS | `brew install ffmpeg` | `sh packaging/install.sh` |
| Windows | | `powershell -ExecutionPolicy Bypass -File packaging\install.ps1` |
| Linux | `apt install binutils libgomp1 libssl3`, or the same from your system | `sh packaging/install.sh` |

```bash
git clone https://github.com/zz-big/english-speaking-pet
cd english-speaking-pet
sh packaging/install.sh
```

The result is the same standalone app; the source folder is no longer needed. An app built on macOS runs on that version of macOS or newer.

## Development

```bash
./setup                                   # packages and the word library
./taotao --app                            # run from source
uv run python -m unittest discover tests  # no models or microphone needed
```

See [CONTRIBUTING.md](CONTRIBUTING.md) to take part, [docs/](docs/) (Chinese) for the design, and [AGENTS.md](AGENTS.md) for the rules of the codebase.

## License

Code: [MIT](LICENSE). The dictionary is licensed by source: see [dictionary/LICENSE.md](dictionary/LICENSE.md), and keep `dictionary/licenses/` with it when you pass it on. Third-party software in the app: [THIRD_PARTY.md](THIRD_PARTY.md). Security: [SECURITY.md](SECURITY.md).
