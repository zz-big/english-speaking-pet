#!/bin/sh
# Take the installed app off macOS or Linux. The app starts this (pet/installed.py) once the learner has said so there:
#   uninstall.sh <app> <home> <process to wait for> forget|keep
# <app> is the program, <home> the folder of the records, the models and config.toml. With keep, the app has just
# copied the records to ~/Taotao, where they stay; with forget those copies go too.
set -eu

fail() {
	if [ -d "$app" ] && [ "$(uname -s)" = Darwin ]; then
		osascript -e 'on run a' -e 'display alert (item 1 of a) message (item 2 of a)' -e 'end run' \
			"没有卸载 Taotao" "$*" >/dev/null 2>&1 || true
	fi
	echo "没有卸载：$*" >&2
	exit 1
}

# In a function, so that the shell has read all of it before the folder it is in goes.
main() {
	app=$1 home=$2 after=$3 records=$4
	copies="$HOME/Taotao"
	login="$HOME/Library/LaunchAgents/local.taotao.login.plist"
	talk="$HOME/.local/bin/talk"
	cd /
	[ -x "$app/talk" ] || [ -x "$app/Contents/MacOS/talk" ] || fail "$app 不是装好的 Taotao"

	n=0
	while kill -0 "$after" 2>/dev/null; do
		[ $n -lt 60 ] || fail "Taotao 还开着，请先退出它"
		sleep 0.5
		n=$((n + 1))
	done

	if [ "$records" = keep ] && [ -f "$home/config.toml" ]; then
		cp "$home/config.toml" "$copies/config.toml" || fail "config.toml 没有备份成功"
	fi
	if [ -f "$login" ] && grep -qF "$app" "$login"; then rm -f "${login:?}"; fi
	case $(readlink "$talk" 2>/dev/null || true) in "$app"/*) rm -f "${talk:?}" ;; esac
	for part in data models logs config.toml; do rm -rf "${home:?}/$part"; done
	if [ "$(uname -s)" = Darwin ]; then
		tccutil reset Microphone local.taotao >/dev/null 2>&1 || true  # knows the name only while the app is there
		rm -rf "${HOME:?}/Library/WebKit/local.taotao" "${HOME:?}/Library/Caches/local.taotao"
	fi
	rm -rf "${app:?}"
	rmdir "$home" 2>/dev/null || true
	if [ "$records" = forget ]; then
		rm -f "${copies:?}"/taotao-*.db "${copies:?}"/taotao-*.part "${copies:?}/config.toml"
		rmdir "$copies" 2>/dev/null || true
	fi
	exit 0
}

main "$@"
