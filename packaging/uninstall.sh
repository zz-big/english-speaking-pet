#!/bin/sh
# Take the installed app off macOS or Linux. The app starts this (pet/installed.py) once the learner has said so there:
#   uninstall.sh <app> <home> <process to wait for> forget|keep
# <app> is the program, <home> the folder of the records, the models and config.toml. With keep, the app has just
# copied the records to <home>/backups, which stays with config.toml; with forget they go too.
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
	login="$HOME/Library/LaunchAgents/local.taotao.login.plist"
	cli="$HOME/.local/bin/taotao"
	cd /
	[ -x "$app/taotao-cli" ] || [ -x "$app/Contents/MacOS/taotao-cli" ] || fail "$app 不是装好的 Taotao"

	n=0
	while kill -0 "$after" 2>/dev/null; do
		[ $n -lt 60 ] || fail "Taotao 还开着，请先退出它"
		sleep 0.5
		n=$((n + 1))
	done

	if [ -f "$login" ] && grep -qF "$app" "$login"; then rm -f "${login:?}"; fi
	case $(readlink "$cli" 2>/dev/null || true) in "$app"/*) rm -f "${cli:?}" ;; esac
	for part in data models logs; do rm -rf "${home:?}/$part"; done
	rm -f "${home:?}/.DS_Store" "${home:?}/backups/.DS_Store" # the Finder's, in any folder it has shown
	if [ "$records" = forget ]; then
		rm -f "${home:?}"/backups/taotao-*.db "${home:?}"/backups/taotao-*.part "${home:?}/config.toml"
		rmdir "$home/backups" 2>/dev/null || true
	fi
	if [ "$(uname -s)" = Darwin ]; then
		tccutil reset Microphone local.taotao >/dev/null 2>&1 || true  # knows the name only while the app is there
		rm -rf "${HOME:?}/Library/WebKit/local.taotao" "${HOME:?}/Library/Caches/local.taotao"
	fi
	rm -rf "${app:?}"
	rmdir "$home" 2>/dev/null || true
	if [ "$(uname -s)" != Darwin ]; then rmdir "$(dirname "$app")" 2>/dev/null || true; fi
	exit 0
}

main "$@"
