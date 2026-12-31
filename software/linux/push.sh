#!/bin/bash
# From the Mac: puts the sled's software on its Linux computer and installs it there. May be run again at any time.
#     bash software/linux/push.sh [ssh destination, else sled-linux]
# The Linux computer needs no internet of its own: its downloads go through this ssh connection (-R 1080).
set -euo pipefail
cd "$(dirname "$0")/../.."
to=${1:-sled-linux}
config=${SLED_SSH_CONFIG:-$HOME/.sled/ssh_config}
go() { ssh -F "$config" "$@"; }
[ -e "$config" ] || config=/dev/null

echo "waiting for $to"
n=0
until go -o ConnectTimeout=5 "$to" true 2>/dev/null; do
    n=$((n + 1)); [ $n -lt 40 ] || { echo "it does not answer. Is it switched on, and its USB cable in?"; go -o ConnectTimeout=5 "$to" true; exit 1; }
    sleep 3
done
# it has no battery for its clock, and downloads fail with a wrong date
go "$to" "sudo date -u -s @$(date +%s) >/dev/null; sudo mkdir -p /opt/sled/repo"
COPYFILE_DISABLE=1 tar -czf - software/linux scripts/cover_bearing.py scripts/heading_bridge.py radios/spectrum.py sim/results/cover_table.npz |
    go "$to" "sudo tar -C /opt/sled/repo --no-same-owner -xzf -"
p=${SLED_PROXY:-socks5h://127.0.0.1:1080}
go -o ExitOnForwardFailure=yes -R "${SLED_FORWARD:-1080}" "$to" "sudo env ALL_PROXY=$p all_proxy=$p HTTPS_PROXY=$p https_proxy=$p HTTP_PROXY=$p http_proxy=$p bash /opt/sled/repo/software/linux/install.sh"
