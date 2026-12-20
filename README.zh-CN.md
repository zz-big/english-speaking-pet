# english-speaking-pet 口语小精灵

[English](README.md)

给中国成年人用的离线英语口语陪练，在 macOS 终端里运行（Linux 也能用终端版，只打字）。按词书学单词和句子，巩固后在聊天里用出来，聊完给出纠错。
语音识别和对话模型默认都在本机运行，录音只在内存里，不写入磁盘。

## 安装

需要 macOS 和约 6 GB 磁盘空间。

```bash
brew install uv llama.cpp ffmpeg
./setup
```

`./setup` 会安装依赖、下载两个内置模型（约 5 GB）、用词典生成词库；中途断了重新运行即可。
第一次录音时，在「系统设置 → 隐私与安全性 → 麦克风」里允许终端使用麦克风。

Linux：只能打字，不录音、不朗读，约 3 GB。先装好 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 llama.cpp 的 `llama-server`（[官方发布页](https://github.com/ggml-org/llama.cpp/releases)有编译好的 Linux 版），再运行 `./setup`、`./talk`。

## 使用

```bash
./talk            # --mute 不朗读；--tech 只看技术数据
```

第一次运行先选词书和是否方便出声。主菜单：学习、巩固、翻译、聊天、文章、设置、统计；各页面底部会列出当前可用的键。

想换成自己的模型或 OpenAI 兼容服务、云端服务：把 `config.example.toml` 复制成 `config.toml`，按注释填写。

## 许可

代码采用 MIT，见 [LICENSE](LICENSE)。词典 `dictionary/` 按来源分别许可，见 [dictionary/LICENSE.md](dictionary/LICENSE.md)；转发时请一起保留 `dictionary/licenses/`。
