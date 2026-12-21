#!/bin/sh
# Install or update the app on macOS or Linux: curl -fsSL <release>/install.sh | sh
# scripts/package.py fills in the release this is attached to; run from the source folder, it makes the app first. TAOTAO_DOWNLOAD names another place to download from,
# TAOTAO_OPEN=no leaves the app closed. The app fetches its models itself, when it is first opened.
set -eu

fail() { echo "安装没有完成：$*" >&2; exit 1; }
running() { pgrep -f "$1" >/dev/null 2>&1; }

# In a function, so that nothing runs before the whole script has arrived.
main() {
	version=__VERSION__
	base=${TAOTAO_DOWNLOAD:-__REPO__/releases/download/v$version}
	command -v curl >/dev/null 2>&1 || fail "缺少 curl"
	case $(uname -s)-$(uname -m) in
	Darwin-arm64) kind=macos-arm64 ;;
	Linux-x86_64) kind=linux-x64 ;;
	Linux-aarch64 | Linux-arm64) kind=linux-arm64 ;;
	*) fail "没有适合 $(uname -s) $(uname -m) 的版本" ;;
	esac
	bin="$HOME/.local/bin"
	if [ $kind = macos-arm64 ]; then
		home="$HOME/Library/Application Support/Taotao"
		apps="$HOME/Applications"
		if [ -d /Applications/Taotao.app ] && [ ! -d "$apps/Taotao.app" ]; then apps=/Applications; fi
		app="$apps/Taotao.app" made=Taotao.app program=Contents/MacOS/talk
	else
		home="${XDG_DATA_HOME:-$HOME/.local/share}/taotao"
		app="$home/app" made=taotao program=talk
	fi
	if running "$app/" || running "$home/.venv/bin/python"; then fail "Taotao 正在运行，请先退出它"; fi
	case $version in _*) # run from the source folder: make the app here first
		here=$(cd "$(dirname "$0")/.." && pwd)
		[ -f "$here/scripts/package.py" ] || fail "请用发布页上的 install.sh"
		(cd "$here" && uv run --group package python scripts/package.py release) || fail "没有打包成功"
		TAOTAO_DOWNLOAD="file://$here/release" exec sh "$here/release/install.sh"
		;;
	esac

	tmp=$(mktemp -d "${TMPDIR:-/tmp}/taotao.XXXXXX")
	trap 'rm -rf "${tmp:?}"' EXIT
	trap 'exit 130' INT
	trap 'exit 143' TERM HUP
	name=taotao-$version-$kind.tar.gz
	echo "下载 Taotao $version"
	for f in "$name" "$name.sha256"; do
		curl -fsSL --retry 3 -o "$tmp/$f" "$base/$f" || fail "下载不了 $base/$f"
	done
	if command -v sha256sum >/dev/null 2>&1; then sum="sha256sum"; else sum="shasum -a 256"; fi
	(cd "$tmp" && $sum -c "$name.sha256" >/dev/null 2>&1) || fail "$name 校验不符，请再试一次"
	tar -xzf "$tmp/$name" -C "$tmp"
	said=$("$tmp/$made/$program" --help 2>&1) || case $said in
	*GLIBC*) fail "系统太旧：要 Ubuntu 24.04、Debian 13、Fedora 40 或更新的版本" ;;
	*) fail "在这个系统上打不开：$said" ;;
	esac

	# An earlier install had the program and its Python here, beside the records: they go, the records and models stay.
	if [ -f "$home/installed" ] && [ -f "$home/pet/app.py" ]; then
		for old in "$home"/* "$home"/.[!.]*; do
			case ${old##*/} in data | models | logs | config.toml) ;; *) rm -rf "${old:?}" ;; esac
		done
		rm -f "${home:?}/data/content.db"
	fi

	mkdir -p "$(dirname "$app")" "$bin"
	rm -rf "${app:?}.new"
	mv "$tmp/$made" "$app.new"
	rm -rf "${app:?}"
	mv "$app.new" "$app"

	talk="$bin/talk"
	if [ -L "$talk" ] || grep -q '^# taotao$' "$talk" 2>/dev/null; then rm -f "${talk:?}"; fi
	if [ -e "$talk" ]; then
		echo "$talk 是别的程序，没动它"
	else
		ln -s "$app/$program" "$talk"
	fi

	if [ $kind != macos-arm64 ]; then
		case ":$PATH:" in *":$bin:"*) how=talk ;; *) how=$talk ;; esac
		echo "装好了。在终端运行 $how"
	elif [ "${TAOTAO_OPEN:-}" != no ] && open "$app" 2>/dev/null; then
		echo "装好了，已经打开：小猫在主屏幕右下角。以后从 $apps 里打开 Taotao。"
	else
		echo "装好了。从 $apps 里打开 Taotao。"
	fi
	exit 0
}

main
