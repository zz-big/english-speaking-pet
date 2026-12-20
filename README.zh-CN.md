<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[English](README.md)

Taotao 是给中国成年人用的离线英语口语陪练：一只住在菜单栏里的像素猫，也可以在终端里用（Windows 同样；Linux 只有终端版，只打字）。按词书学单词和句子，巩固后在聊天里用出来，聊完给出纠错。
语音识别和对话模型默认都在本机运行，录音只在内存里，不写入磁盘。

## 安装

在源码目录里运行一条命令，装好需要的工具、模型和词库，再建好打开它的入口：

```bash
sh scripts/install.sh                                              # macOS、Linux
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1   # Windows
```

- macOS：约 6 GB，缺的 uv、llama.cpp、ffmpeg 用 Homebrew 装。装好后在「应用程序」（`~/Applications`）里打开 Taotao，它住在菜单栏；第一次录音时允许 Taotao 使用麦克风。
- Windows：缺的工具用 winget 装；装好后在开始菜单里打开 Taotao。还没在 Windows 上试过。
- Linux：只能打字，不录音、不朗读，约 3 GB。先装好 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 llama.cpp 的 `llama-server`（[官方发布页](https://github.com/ggml-org/llama.cpp/releases)有编译好的 Linux 版）。

程序装在 `~/Library/Application Support/Taotao`（Linux：`~/.local/share/taotao`，Windows：`%LOCALAPPDATA%\Programs\Taotao`），还有一个 `talk` 命令放在 `~/.local/bin`。更新：拿到新的源码后再运行一次，学习记录、模型和 `config.toml` 都保留。源码目录里已有的模型和学习记录会被复制过去（原来那份不动）。卸载：删掉安装目录、App 或开始菜单项，以及 `talk` 命令。

也可以不安装，直接在源码目录里用：`./setup`，然后 `./talk`（Windows：`.\setup.cmd`、`.\talk.cmd`）。

## 使用

```bash
talk              # 终端版；--app 桌面版，--mute 不朗读，--tech 只看技术数据
```

第一次运行先选词书和是否方便出声。主菜单：学习、巩固、翻译、聊天、文章、设置、统计；各页面底部会列出当前可用的键。

想换成自己的模型或 OpenAI 兼容服务、云端服务：把 `config.example.toml` 复制成 `config.toml`，按注释填写。

## 许可

代码采用 MIT，见 [LICENSE](LICENSE)。词典 `dictionary/` 按来源分别许可，见 [dictionary/LICENSE.md](dictionary/LICENSE.md)；转发时请一起保留 `dictionary/licenses/`。
