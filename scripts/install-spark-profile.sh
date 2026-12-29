#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
dir="$HOME/.config/mia4/profiles"
bin="$HOME/.local/bin"
mkdir -p "$dir" "$bin"
case "${1:-}" in
 coordinator)
   [[ $# == 4 && $2 == /* && $3 == /* && $4 == /* ]]
   test -s "$2/.run/clients.json"
   test -f "$2/agents/edge.py"
   test -x "$3/start-switchless.sh"
   test -f "$4"
   test ! -e "$dir/ssh-host"
   test -s "$HOME/.config/mia4/api-key"
   printf '%s\n' "$2" >"$dir/checkout"
   printf '%s\n' "$3" >"$dir/recipe"
   if [[ -L "$dir/pair-paused" ]]; then
      [[ $(readlink "$dir/pair-paused") == "$4" ]]
   else
      ln -s "$4" "$dir/pair-paused"
   fi
   install -m 700 backends/mia4.sh "$dir/mia4.sh"
   install -m 700 backends/mia4-profile.sh "$dir/coordinator"
   ;;
 client)
   [[ $# == 2 && $2 =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]
   test ! -e "$dir/coordinator"
   printf '%s\n' "$2" >"$dir/ssh-host"
   ;;
 guide)
   [[ $# == 1 ]]
   test ! -e "$dir/coordinator"
   test ! -e "$dir/ssh-host"
   ;;
 *) echo 'Usage: install-spark-profile.sh coordinator CHECKOUT RECIPE PAUSE_MARKER | client SSH_ALIAS | guide' >&2;exit 2;;
esac
install -m 700 beast-spark-profile "$bin/beast-spark-profile"
