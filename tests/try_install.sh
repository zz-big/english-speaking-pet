#!/bin/sh
# Installs what packaging/build.py made the way a learner does, updates it, uninstalls it and looks for what is left.
# Everything goes to a home folder of its own; the models are left out, and so is this computer's microphone permission.
# Run: sh tests/try_install.sh <folder with the packages>
set -eu
release=$(cd "$1" && pwd -P)
HOME=$(cd "$(mktemp -d)" && pwd -P)
export HOME TAOTAO_DOWNLOAD="file://$release" TAOTAO_OPEN=no
unset XDG_DATA_HOME PET_DB PET_CONFIG 2>/dev/null || true
case $(uname -s) in
Darwin) home="$HOME/Library/Application Support/Taotao" app="$HOME/Applications/Taotao.app" ;;
*) home="$HOME/.local/share/taotao" app="$HOME/.local/share/taotao/app" ;;
esac
stand_ins=$(mktemp -d)
printf '#!/bin/sh\n' >"$stand_ins/tccutil"
chmod +x "$stand_ins/tccutil"
PATH="$stand_ins:$PATH"
wrong() { echo "WRONG: $*" >&2; exit 1; }
talk="$HOME/.local/bin/talk"
left() { find "$HOME" ! -type d ! -path "$HOME/Library/Caches/*" ! -path "$HOME/Library/Preferences/*" | sort; }

cd "$HOME"
sh <"$release/install.sh"
"$talk" --tech >/dev/null || wrong "talk does not start"
[ -f "$home/data/user.db" ] || wrong "no records"
inside=$(find "$app" -name llama-server | head -1)
"$inside" --version >/dev/null 2>&1 || LD_LIBRARY_PATH="$app/_internal" "$inside" --version >/dev/null 2>&1 ||
	wrong "llama-server does not start"

echo "# mine" >"$home/config.toml"
before=$(cksum <"$home/data/user.db")
sh <"$release/install.sh" >/dev/null
[ "$(cksum <"$home/data/user.db")" = "$before" ] && grep -q "# mine" "$home/config.toml" || wrong "an update lost something"

gone() { n=0; while [ -e "$app" ] || [ -e "$home" ]; do [ $n -lt 60 ] || wrong "left behind: $(left)"; sleep 0.5; n=$((n + 1)); done; sleep 0.5; }
echo y | "$talk" --uninstall --keep-records >/dev/null
gone
left | grep -q "^$HOME/Taotao/taotao-.*\.db$" && [ "$(left | wc -l)" -eq 2 ] || wrong "not only the copies: $(left)"
sh <"$release/install.sh" >/dev/null
echo y | "$talk" --uninstall >/dev/null
gone
[ -z "$(left)" ] || wrong "left behind: $(left)"
echo "installed, updated and uninstalled cleanly"
