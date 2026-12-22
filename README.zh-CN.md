<p align="center"><img src="assets/icon.png" width="128" alt="Taotao 图标"></p>

<h1 align="center">Taotao 淘淘</h1>

<p align="center"><a href="README.md">English</a> | 简体中文</p>

淘淘是给中国成年人用的离线英语口语陪练：一只待在桌面角落的黑猫，也可以在终端里用。

![单词卡片和今天的计划，旁边是小猫](docs/images/app.png)

## 功能

- 21 本词书，从小学到 GRE。先学单词，再开口练习，最后在聊天里用出来，聊完给出纠错。
- 认出、写出、说出分开记，用 FSRS 各自安排复习。
- 粘贴自己的文章，逐段翻译，里面的生词可以加入学习。
- 所有要开口的练习都可以改成打字。
- 语音识别和对话模型都在本机运行。录音不写入磁盘；除非你自己配置云端模型，否则你说的、写的都不会离开本机。

## 支持的系统

| 系统 | 有什么 |
|---|---|
| macOS 15 及以上（Apple 芯片） | 桌面 App 和 `taotao` 命令 |
| Windows（x64） | 桌面 App（需要 Microsoft Edge WebView2 Runtime，Windows 11 自带）和 `taotao` 命令 |
| Linux（x64、arm64）：Ubuntu 24.04、Debian 13、Fedora 40 或更新的版本 | 只有 `taotao` 命令，只打字，不录音、不朗读 |

## 安装

macOS 和 Linux：

```bash
curl -fsSL https://github.com/zz-big/english-speaking-pet/releases/latest/download/install.sh | sh
```

Windows，在 PowerShell 里：

```powershell
irm https://github.com/zz-big/english-speaking-pet/releases/latest/download/install.ps1 | iex
```

脚本会下载适合你系统的最新版本，核对 SHA-256，然后安装：

- **macOS**：App 装到 `~/Applications`；如果只有 `/Applications` 里有，就更新那一份。
- **Windows**：App 装到 `%LOCALAPPDATA%\Programs\Taotao`，并加入开始菜单。
- **Linux**：程序装到 `~/.local/share/taotao/app`。

`taotao` 命令放在 `~/.local/bin`。终端找不到它时，把这个目录加进 `PATH`。

### 开始使用

打开 Taotao（Linux 运行 `taotao`），选一本词书，等它下载模型：约 5 GB，Linux 约 3 GB。模型从 Hugging Face 下载，连不上时自动改用 ModelScope，中断后会接着下。之后就可以离线使用。

Windows 桌面版的自动模式会评测本地模型在文字和语音场景下的设备分配，可能需要几分钟，在首页停留 8 秒后才会开始。离开首页或开始使用模型会中断评测，已完成的结果会保留。

macOS 第一次开口说话时，请允许使用麦克风。

### 更新

Taotao 不会自己检查更新。**设置 > 关于** 里有当前版本和最新版本的链接，在终端里用 `taotao --version` 查看版本。

更新时先退出 Taotao，再运行一次安装命令。学习记录、设置和模型都会保留。

### 卸载

在 **设置 > 卸载** 里操作，或运行 `taotao --uninstall`。程序、模型**和学习记录**会一起删除。想在 `~/.taotao/backups` 留一份学习记录的备份，就取消勾选，或加上 `--keep-records`。

## 使用

```bash
taotao          # 在终端里练
taotao --mute   # 不朗读
taotao --app    # 打开桌面窗口
```

其他选项见 `taotao --help`。

### 模型

| 内置模型 | 用来做什么 | 下载大小 |
|---|---|---|
| [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF)（Q4_K_M） | 聊天、纠错、判分、翻译文章 | 2.7 GB |
| [Qwen3-ASR 1.7B](https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF)（Q8_0） | 语音识别；Linux 不用 | 2.5 GB |

两个模型都用 App 自带的 llama.cpp 运行。朗读用系统自带的语音。

想换成其他本地模型、OpenAI 兼容服务或云端服务，把 [config.example.toml](config.example.toml) 复制为 `~/.taotao/config.toml`，按注释填写。

### 数据放在哪里

三个系统都放在 `~/.taotao`：学习记录在 `data/`，备份在 `backups/`，另有 `models/`、`logs/` 和 `config.toml`。

## 词典

约 2.1 万个词，有释义、音标和例句，由 AI 根据开放来源整理，经过程序校验，**还没有逐条人工确认**。发现有错，可以在卡片上点 **内容有错**，也欢迎提 issue。

## 从源码安装

需要 [uv](https://docs.astral.sh/uv/)，以及：

| 系统 | 还需要 | 打包并安装 |
|---|---|---|
| macOS | `brew install ffmpeg` | `sh packaging/install.sh` |
| Windows | | `powershell -ExecutionPolicy Bypass -File packaging\install.ps1` |
| Linux | `apt install binutils libgomp1 libssl3`，或你的系统里对应的包 | `sh packaging/install.sh` |

```bash
git clone https://github.com/zz-big/english-speaking-pet
cd english-speaking-pet
sh packaging/install.sh
```

装好的同样是独立的 App，之后不再需要源码目录。在 macOS 上自己打包的 App，只能在相同或更新版本的 macOS 上运行。

## 开发

```bash
./setup                                   # 装依赖，生成词库
./taotao --app                            # 从源码运行
uv run python -m unittest discover tests  # 不需要模型和麦克风
```

参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)，设计文档在 [docs/](docs/)，代码规则见 [AGENTS.md](AGENTS.md)。

## 许可

代码采用 [MIT](LICENSE)。词典按来源分别许可，见 [dictionary/LICENSE.md](dictionary/LICENSE.md)，转发时请一起保留 `dictionary/licenses/`。App 里带的第三方软件见 [THIRD_PARTY.md](THIRD_PARTY.md)，安全问题见 [SECURITY.md](SECURITY.md)。
