<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[English](README.md)

给中国成年人用的离线英语口语陪练：一只待在桌面角落的黑猫，也可以在终端里用。按词书学单词和句子，巩固后在聊天里用出来，聊完给出纠错。

![单词卡片和今天的计划，旁边是小猫](docs/images/app.png)

- **能说能听**：练习、翻译、聊天都可以开口说，不方便时改成打字。
- **离线**：语音识别和对话模型都在本机运行；录音只在内存里，不写入磁盘。除非你自己配置云端模型，否则你说的、写的都不会离开本机。
- **帮你安排复习**：认出、写出、说出分开记，用 FSRS 各自排期。
- **21 本词书**，约 2.1 万个词，有释义、音标和例句，从小学到 GRE。
- **读自己的文章**：逐段翻译，里面的生词可以加入学习。

词典的释义和例句由 AI 根据 [dictionary/LICENSE.md](dictionary/LICENSE.md) 列出的开放来源整理，经过程序校验，**还没有逐条人工确认**。发现有错，可以在卡片上点「内容有错」，也欢迎提 issue。

## 安装

| | |
|---|---|
| macOS | Apple 芯片；桌面和终端 |
| Windows | 64 位；桌面和终端。**还没有在 Windows 上试过** |
| Linux | Ubuntu 24.04、Debian 13、Fedora 40 或更新的版本；只有终端版，只打字 |

还没有发布下载包，现在从源码打包安装。要先有 [uv](https://docs.astral.sh/uv/)，macOS 还要 `brew install ffmpeg`，Linux 还要 libgomp 和 OpenSSL 3（`apt install libgomp1 libssl3`）：

```bash
git clone https://github.com/zz-big/english-speaking-pet
cd english-speaking-pet
sh packaging/install.sh
```

Windows 把最后一行换成 `powershell -ExecutionPolicy Bypass -File packaging\install.ps1`。

装好的是独立的 App，之后不再需要源码目录。第一次打开时下载模型，约 5 GB（Linux 约 3 GB），从 Hugging Face 下载，连不上时自动改用 ModelScope。以后在 `~/Applications`（macOS）或开始菜单（Windows）里打开 Taotao，或在终端运行 `talk`。

更新：退出 Taotao，再安装一次，学习记录和模型都保留。卸载：设置 → 卸载，或运行 `talk --uninstall`；学习记录默认一起删，想留就取消勾选。各样东西放在哪里见 [docs/packaging.md](docs/packaging.md)。

## 换成别的模型

想用其他本地模型、OpenAI 兼容服务或云端服务：把 [config.example.toml](config.example.toml) 复制到数据目录，改名为 `config.toml`，按注释填写。

## 参与

见 [CONTRIBUTING.md](CONTRIBUTING.md)。设计文档在 [docs/](docs/)。

## 许可

代码采用 [MIT](LICENSE)。词典 `dictionary/` 按来源分别许可，见 [dictionary/LICENSE.md](dictionary/LICENSE.md)，转发时请一起保留 `dictionary/licenses/`。打包后的 App 里还有哪些软件，见 [THIRD_PARTY.md](THIRD_PARTY.md)。
