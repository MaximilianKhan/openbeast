#!/usr/bin/env bash
# spark-unit-guard: one model at a time, at the systemd level. Every unit that
# beast-recipe renders runs this as ExecStartPre with its own name (%n):
#
#   ExecStartPre=/usr/bin/bash %h/openbeast/scripts/backends/spark-unit-guard.sh %n
#
# It refuses (exit 1, the unit does not start) while any OTHER inference unit
# is active or on its way: the three legacy units and every beast-recipe-*.service
# systemd has loaded, including recipe units committed or adopted after this
# unit was rendered. The rendered unit's Conflicts= already stops the units known
# at render time (systemd stops those, and After= orders the stop first, so they
# are inactive by the time this runs); this guard is for the ones Conflicts=
# could not name. A unit never counts against itself. beast-spark stops the
# serving model before it starts another, so a switch through it always passes.
# docs/BEAST_RECIPE.md, the `up` subcommand (the rendered unit).
#
#   spark-unit-guard.sh <this unit>      exit 0: nothing else serves; 1: refused
set -uo pipefail

self="${1:-}"
if [[ -z "$self" ]]; then
  echo "usage: spark-unit-guard.sh <this unit's name, e.g. %n>" >&2
  exit 2
fi
units=(deepseek-v41-inference.service spark-hydra-inference.service hy4-vllm-inference.service)
while read -r u _; do
  [[ "$u" == beast-recipe-*.service ]] && units+=("$u")
done < <(systemctl --user list-units --all --plain --no-legend 'beast-recipe-*.service' 2>/dev/null)

busy=()
seen=" "
for u in "${units[@]}"; do
  [[ "$u" == "$self" || "$seen" == *" $u "* ]] && continue
  seen+="$u "
  s=$(systemctl --user is-active "$u" 2>/dev/null)
  case "$s" in
    active | activating | reloading | deactivating) busy+=("$u ($s)") ;;
  esac
done
if ((${#busy[@]})); then
  echo "spark-unit-guard: refusing to start $self: ${busy[*]} also serves (one model at a time; switch with beast-spark <name>, which stops it first)" >&2
  exit 1
fi
exit 0
