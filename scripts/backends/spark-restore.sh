#!/bin/bash
# spark-restore: put an OpenBeast backup onto a Spark of the pair (spark-hydra:
# two DGX Sparks on one QSFP cable). The OS comes first, from the golden base
# image (spark-backup.sh golden-image --plan); then this. docs/SPARK_BACKUP_RESTORE.md
#
#   scripts/backends/spark-restore.sh --from GEN --index N            # DRY RUN: the plan (N: 0 = spark-1, 1 = spark-2)
#   scripts/backends/spark-restore.sh --from GEN --index N --apply    # asks for the node name, then restores
#   scripts/backends/spark-restore.sh rebuild [--apply]               # head, after both: DeepSeek-V4.1-Flash-1017's rank files
#        # (the rollback), offline (~35 min); prints each adopted recipe's own offline prepare (the default's: ~1 h)
#   scripts/backends/spark-restore.sh identity --target /mnt/target --bundle F [--apply]
#        # live USB, root: write ONE node's identity into a restored golden image (or --fresh --hostname H)
#
#   GEN     a generation: /media/$USER/obbackup/openbeast-backup/spark-aaaa/latest,
#           or the same path on the head over ssh: <user>@<head fabric IPv4>:/media/...
#   --fleet FILE  default ~/.config/openbeast/fleet.env (private, per host: a filled-in copy
#           of scripts/backends/fleet.env.example, whose placeholder addresses are refused)
#   --skip-weights  --skip-rank-caches  --skip-images  --force-volumes  --yes
#   --no-units (enable nothing: a scratch-home restore drill)
#   --inference-unit U (the boot selection to restore instead of the backup's: a unit or an adopted recipe's name)
#
# WHAT IT WRITES, and nothing else: (1) the backup's files for this node's ROLE,
# rsync -aHAX --numeric-ids, never --delete; per-node files are never copied,
# head-only files never reach the worker. (2) per-node files from the fleet
# file: spark.env, cluster.env, the recipes' WORKER / FABRIC_PEER, ssh peers, the worker's
# opencode-model-link unit (old copies kept as <file>.pre-restore). (3) docker
# load of the role's images, compose pins rewritten to the loaded IDs, the
# WebUI volume into an empty volume. (4) enables (never starts) the role's
# units; on the head exactly one inference unit is selected: the backup's
# (a recipe's default.target.wants link, as beast-spark dsd makes it).
# It prints what the backup left out on purpose (`rebuild` items).
#
# NEVER (this mode): root, hostname, machine-id, ssh host keys, Tailscale
# state, netplan, docker's engine ID. Those are the `identity` mode's, run as
# root from the live USB against the restored disk, never against /.
# OFFLINE: the network is used only for an ssh source.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
case "${1:-}" in
  -h|--help|"") sed -n '2,35p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  rebuild|identity) exec python3 "$HERE/pylib/spark_backup.py" "$@" ;;
esac
exec python3 "$HERE/pylib/spark_backup.py" restore "$@"
