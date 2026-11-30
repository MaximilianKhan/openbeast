#!/usr/bin/env bash
# beast-diffusion on the rig: the same script as scripts/video.sh, under the
# product's name. video.sh keeps its name because installed rigs, the guide
# and the paths it manages (~/beast-video) already use it.
exec "$(cd "$(dirname "$0")" && pwd)/video.sh" "$@"
