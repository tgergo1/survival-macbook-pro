#!/bin/bash
# KrakenRF's receiver chain (Heimdall) and its direction finder, as one service. systemd starts it again when either ends.
set -u
K=${KRAKEN:-/opt/sled/krakensdr}
HERE=$(cd "$(dirname "$0")" && pwd)
export PATH=${ENVIRONMENT:-/opt/sled/env}/bin:$PATH NUMBA_CACHE_DIR=${NUMBA_CACHE_DIR:-/var/cache/sled}
export MPLCONFIGDIR=$NUMBA_CACHE_DIR/matplotlib

daq() { (cd "$K/heimdall_daq_fw/Firmware" && bash "$1") >/dev/null 2>&1; }
# KILL: the finder's web server does not end on TERM while its receiving thread lives, and then keeps the chain's ports
trap '[ -z "${finder:-}" ] || kill -KILL "$finder" 2>/dev/null; daq daq_stop.sh' EXIT
trap 'exit 0' TERM INT

# KrakenSDR not there (switched off, or handed to the Mac): wait, do not fail
receivers() { lsusb -d 0bda:2838 | wc -l; }
if [ -z "${NO_USB_CHECK:-}" ]; then
    while [ "$(receivers)" -lt 5 ]; do sleep 2; done
fi

daq daq_stop.sh
sleep 1
daq daq_start_sm.sh
python3 "$HERE/direction_finder.py" "$K/krakensdr_doa" &
finder=$!

# a KrakenSDR that was pulled, or a chain that died: end, so that everything starts afresh
while sleep 5 & wait $!; do
    jobs -rp | grep -qx "$finder" || { echo "the direction finder ended"; exit 1; }
    pgrep -f _daq_core/delay_sync.py >/dev/null && pgrep -x rtl_daq.out >/dev/null || { echo "the receiver chain ended"; exit 1; }
    [ -n "${NO_USB_CHECK:-}" ] || [ "$(receivers)" -ge 5 ] || { echo "the KrakenSDR is gone"; exit 1; }
done
