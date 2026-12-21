<img src="assets/icon.png" width="96" align="right" alt="">

# Taotao

[English](README.md)

Taotao 是给中国成年人用的离线英语口语陪练：一只住在菜单栏里的黑猫，也可以在终端里用（Windows 同样；Linux 只有终端版，只打字）。按词书学单词和句子，巩固后在聊天里用出来，聊完给出纠错。
语音识别和对话模型默认都在本机运行，录音只在内存里，不写入磁盘。

## 安装

还没有发布下载包。现在从源码打包并安装，打包要先有 [uv](https://docs.astral.sh/uv/) 和 ffmpeg（Linux 只要 uv）：

```bash
sh scripts/install.sh                                              # macOS、Linux
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1   # Windows
```

装好的是独立的 App，不依赖源码和其他工具。第一次打开时下载模型，约 5 GB（Linux 约 3 GB），从 Hugging Face 下载，连不上时自动改用 ModelScope。

- macOS（Apple 芯片）：在 `~/Applications` 里打开 Taotao。小猫在主屏幕右下角，菜单栏里也有一只；第一次录音时允许 Taotao 使用麦克风。
- Windows：在开始菜单里打开 Taotao。还没在 Windows 上试过。
- Linux：在终端运行 `talk`，只能打字，不录音、不朗读。要 Ubuntu 24.04、Debian 13、Fedora 40 或更新的版本。

学习记录、模型和 `config.toml` 单独放在 `~/Library/Application Support/Taotao`（Windows：`%LOCALAPPDATA%\Taotao`，Linux：`~/.local/share/taotao`），更新时不动。更新：退出 Taotao，再运行一次安装命令。

卸载：设置 → 卸载，或在终端运行 `talk --uninstall`。学习记录和 `~/Taotao` 里的备份默认一起删；想留一份，取消勾选，或加 `--keep-records`。

也可以不安装，直接在源码目录里用：`./setup`，然后 `./talk`（Windows：`.\setup.cmd`、`.\talk.cmd`）。

## 使用

```bash
talk              # 终端版；--app 桌面版，--mute 不朗读，--tech 只看技术数据
```

学习记录可以在「设置 → 备份学习记录」里备份到用户目录的 `Taotao` 文件夹，换电脑时拷过去恢复。

第一次运行先选词书和是否方便出声。主菜单：学习、巩固、翻译、聊天、文章、设置、统计；各页面底部会列出当前可用的键。

想换成自己的模型或 OpenAI 兼容服务、云端服务：把 `config.example.toml` 复制到上面的数据目录（从源码运行时是源码目录），改名为 `config.toml`，按注释填写。

## 许可

代码采用 MIT，见 [LICENSE](LICENSE)。词典 `dictionary/` 按来源分别许可，见 [dictionary/LICENSE.md](dictionary/LICENSE.md)；转发时请一起保留 `dictionary/licenses/`。
