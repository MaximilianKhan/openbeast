#!/usr/bin/env bash
# qwen-code next to OpenCode on an OpenBeast client: install | configure | run |
# oneshot | verify | phone-home. See scripts/frontends/frontend.sh, docs/FRONTENDS.md.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/frontend.sh" qwen-code "$@"
