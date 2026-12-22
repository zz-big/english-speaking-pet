# 打包、安装和发布

## 独立 App

`packaging/build.py` 用 PyInstaller（只在打包时用，`package` 依赖组）把 Python、界面、`content.db`、llama.cpp 官方发布的 `llama-server`（版本和 SHA-256 写在脚本里）和 ffmpeg（macOS 用打包机上 Homebrew 的，Windows 下载固定版本）收进一个目录，用户的电脑上不用另装任何工具。macOS 得到 `Taotao.app`，里面有两个程序：`Taotao` 开窗口，`taotao-cli` 是终端里的 `taotao`（不能叫 `taotao`，这两个系统的文件名不分大小写）；Windows 是 `taotao\` 下的 `Taotao.exe`、`taotao-cli.exe`；Linux 只有 `taotao-cli`，不带 ffmpeg。每个系统要在自己上面打包。macOS 只有 Apple 芯片版，能用的最低系统版本就是打包机的系统版本；Linux 要 glibc 2.38 以上（Ubuntu 24.04、Debian 13）。入口 `packaging/start.py` 把带的工具放到 PATH 最前，窗口程序的输出写进 `logs/app.log`，打不开时弹窗说明原因。

各部分的许可见 [THIRD_PARTY.md](../THIRD_PARTY.md)，原文随 App 放在 `licenses/`。

Windows 默认包含 Vulkan。要构建同时支持 CUDA 的版本，打包前将 `TAOTAO_CUDA` 指向已校验的同版本 CUDA 版 llama-server 和运行库所在目录。打包时单独放在 `cuda` 子目录，启动时不替换 Vulkan 文件。从源码运行也可以把这套文件放在仓库根目录的 `cuda` 下。

## 程序和数据

程序和数据分开（`config.py` 的 `CODE`、`HOME`）：更新只换程序，从源码运行时两者都是源码目录。

数据在三个系统上都放在 `~/.taotao`：`data/user.db`（学习记录）、`backups/`（备份）、`models/`、`logs/` 和 `config.toml`。程序的位置：

| | 程序 |
|---|---|
| macOS | `~/Applications/Taotao.app`（放在 `/Applications` 也行） |
| Windows | `%LOCALAPPDATA%\Programs\Taotao` |
| Linux | `~/.local/share/taotao/app` |

## 模型

不在包里，第一次打开时由 App 或终端版下载（`llm/download.py`，实现 `ModelFiles`），只下当前设置要用的内置模型。先从 Hugging Face 下载，连不上就改从 ModelScope 下载相同的文件，中断后接着下；每个文件的 SHA-256 写在代码里，不符就不留。下完再启动 llama-server。

## 安装和更新

`packaging/install.sh`（macOS、Linux）和 `packaging/install.ps1` 下载这个系统的包，校验、试运行后换掉旧的程序，在 `~/.local/bin` 放 `taotao`，Windows 再建开始菜单项。App 正开着时不动；不覆盖不是自己的 `taotao`。在源码目录里运行同一个脚本，就先打包再安装。`install.ps1` 只用 ASCII，因为 Windows PowerShell 读下载来的脚本时用别的编码。

版本号和仓库地址只写在 `pyproject.toml`（`version`、`[project.urls] Repository`），App 和安装脚本都从这里取。「关于」里的检查更新在浏览器里打开最新的 Release，那里有更新内容和安装命令；退出 App 再运行一次就更新了。

## 卸载

在 App 的设置里，或运行 `taotao --uninstall`。`Installed.remove` 起一个独立的进程跑包里的 `packaging/uninstall.sh` 或 `uninstall.ps1`，自己退出，脚本等它结束再删。

| 安装或使用时留下的 | 卸载时 |
|---|---|
| 程序，`models/`、`logs/` | 删 |
| `user.db`、`config.toml` 和 `backups/` | 默认一起删；取消勾选（终端是 `--keep-records`）就先备份再删 `user.db`，留下 `backups/` 和 `config.toml`，备份失败就什么都不删 |
| `taotao`、开始菜单项、开机启动项 | 删，只删指向这份安装的 |
| 麦克风权限、窗口的网页缓存（macOS） | 撤掉权限（要在删程序之前，之后系统就认不出它了），删掉缓存 |
| 加进 PATH 的 `~/.local/bin`（Windows） | 目录空了才移出 |

## 发布

1. 改 `pyproject.toml` 的 `version`，提交并推送。
2. 推一个同名标签，如 `v0.2.0`。`.github/workflows/release.yml` 在各系统上检查、打包，再生成 Release 草稿；标签和版本不一致就停下。
3. 看过草稿、补上更新内容，再发布。发布后「检查更新」和安装命令才会指向它。
