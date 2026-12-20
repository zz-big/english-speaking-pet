#!/bin/sh
# Install or update the app on macOS or Linux, from the source folder this script is in: the tools it needs, a copy
# of the code in one fixed place, the models and the word library (./setup), and a way to open it (on macOS
# 小精灵.app, everywhere the `talk` command). Running it again updates the code and keeps the learner's data, the
# models and config.toml. PET_HOME, PET_APPS and PET_BIN change where it installs, for trying it out.
set -eu

name=english-speaking-pet
title=小精灵
fail() { echo "安装没有完成：$*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$1"; }

case $(uname -s) in
Darwin) os=mac; home="$HOME/Library/Application Support/$name" ;;
Linux) os=linux; home="${XDG_DATA_HOME:-$HOME/.local/share}/$name" ;;
*) fail "这个系统不支持；Windows 请运行 scripts\\windows\\install.ps1" ;;
esac
dest=${PET_HOME:-$home}
apps=${PET_APPS:-$HOME/Applications}
bin=${PET_BIN:-$HOME/.local/bin}
app=""

source=$(cd "$(dirname "$0")/.." 2>/dev/null && pwd -P || true)
[ -n "$source" ] && [ -f "$source/pet/app.py" ] && [ -x "$source/setup" ] ||
	fail "请在源码目录里运行：sh scripts/install.sh"  # a download from a release comes here, once there is one
mkdir -p "$dest"
dest=$(cd "$dest" && pwd -P)
[ "$dest" != "$source" ] || fail "安装位置就是源码目录，请换一个 PET_HOME"
if [ -n "$(ls -A "$dest")" ] && [ ! -f "$dest/pet/app.py" ]; then
	fail "$dest 里已有别的文件，不是这个软件装的；请清空它或换一个 PET_HOME"
fi
if pgrep -f "$dest/.venv/bin/python" >/dev/null 2>&1; then fail "$title 正在运行，请先退出它"; fi

step "检查系统工具"
if [ $os = mac ]; then
	missing=""
	for t in uv llama-server ffmpeg; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
	if [ -n "$missing" ]; then
		command -v brew >/dev/null 2>&1 || fail "缺少$missing；请先装 Homebrew（https://brew.sh），再运行一次"
		formulae=$(echo "$missing" | sed 's/llama-server/llama.cpp/')
		echo "用 Homebrew 安装：$formulae"
		# shellcheck disable=SC2086
		brew install $formulae
	fi
else
	for t in uv llama-server; do
		command -v "$t" >/dev/null 2>&1 && continue
		case $t in
		uv) fail "缺少 uv：https://docs.astral.sh/uv/getting-started/installation/" ;;
		*) fail "缺少 llama-server：https://github.com/ggml-org/llama.cpp/releases 下载编译好的 Linux 版，或 brew install llama.cpp" ;;
		esac
	done
fi
echo "工具都在。"

step "复制程序到 $dest"
stage="$dest.new"
rm -rf "$stage"
mkdir -p "$stage"
tar -C "$source" --exclude=./data --exclude=./models --exclude=./.venv --exclude=./logs --exclude=./.git \
	--exclude=./config.toml --exclude=./.claude --exclude=./.idea --exclude=./.ruff_cache --exclude='__pycache__' \
	--exclude=.DS_Store -cf - . | tar -C "$stage" -xf -
for kept in data models .venv logs config.toml; do
	if [ -e "$dest/$kept" ]; then mv "$dest/$kept" "$stage/$kept"; fi
done
rm -rf "$dest"
mv "$stage" "$dest"
if [ ! -e "$dest/models" ] && [ -d "$source/models" ]; then
	echo "复制源码目录里已下载的模型"
	cp -cR "$source/models" "$dest/models" 2>/dev/null || cp -R --reflink=auto "$source/models" "$dest/models" 2>/dev/null ||
		cp -R "$source/models" "$dest/models"
fi

step "安装依赖、模型和词库"
rm -f "$dest/data/content.db"  # built again from this version's dictionary; the learner's records are in user.db
(cd "$dest" && ./setup)

if [ ! -e "$dest/data/user.db" ] && [ -f "$source/data/user.db" ]; then
	step "带上源码目录里的学习记录"
	# SQLite's own backup, so a copy taken while the old one is open is still whole; the old one is left as it was.
	(cd "$dest" && .venv/bin/python -c 'import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as old, sqlite3.connect(sys.argv[2]) as new:
    old.backup(new)' "$source/data/user.db" data/user.db)
	echo "已复制 $source/data/user.db；以后用装好的这份，源码目录里那份不再更新。"
fi

step "建立入口"
ours="# $name"
mkdir -p "$bin"
if [ -e "$bin/talk" ] && ! grep -q "^$ours\$" "$bin/talk"; then
	echo "$bin/talk 已经有别的程序，没动它；可以直接运行 \"$dest/talk\""
else
	printf '#!/bin/sh\n%s\nexec "%s/talk" "$@"\n' "$ours" "$dest" >"$bin/talk"
	chmod 0755 "$bin/talk"
	echo "命令：talk（在 $bin）"
	case ":$PATH:" in *":$bin:"*) ;; *) echo "把 $bin 加进 PATH 才能直接用 talk 命令" ;; esac
fi

if [ $os = mac ]; then
	app="$apps/$title.app"
	if [ -e "$app" ] && ! grep -q "^$ours\$" "$app/Contents/MacOS/pet" 2>/dev/null; then
		fail "$app 已经有别的程序，没动它"
	fi
	# Opened from Finder the app gets a bare PATH, so the tools' folders are written in.
	tools=$(for t in llama-server ffmpeg uv; do dirname "$(command -v "$t")"; done | awk '!seen[$0]++' | paste -sd: -)
	rm -rf "$app"
	mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
	cp "$dest/assets/icon.icns" "$app/Contents/Resources/icon.icns"
	version=$(sed -n 's/^version = "\(.*\)"/\1/p' "$dest/pyproject.toml")
	cat >"$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key><string>$title</string>
	<key>CFBundleDisplayName</key><string>$title</string>
	<key>CFBundleIdentifier</key><string>local.$name</string>
	<key>CFBundleExecutable</key><string>pet</string>
	<key>CFBundleIconFile</key><string>icon</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleShortVersionString</key><string>$version</string>
	<key>LSUIElement</key><true/>
	<key>LSApplicationCategoryType</key><string>public.app-category.education</string>
	<key>NSMicrophoneUsageDescription</key><string>练口语时要听你说的英语；录音只在内存里，不存盘。</string>
	<key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF
	cat >"$app/Contents/MacOS/pet" <<EOF
#!/bin/sh
$ours
export PATH="$tools:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$dest" && mkdir -p logs && exec "$dest/.venv/bin/python" -m pet --app >>logs/app.log 2>&1
EOF
	chmod 0755 "$app/Contents/MacOS/pet"
	touch "$app"
	echo "App：$app"
fi

step "装好了"
if [ $os = mac ]; then
	echo "在启动台或「应用程序」里打开「$title」，或在终端运行 talk。"
else
	echo "在终端运行 talk。"
fi
echo "程序和学习记录在 $dest。卸载：删掉 $dest${app:+、$app}、$bin/talk。"
