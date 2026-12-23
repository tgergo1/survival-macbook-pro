#!/bin/sh
# What runs on the sled's Linux computer from switching it on.
cd /root/sled || exit 1
run() { n=$1; shift; systemd-run --quiet --unit="sled-$n" --working-directory=/root/sled -p Restart=always -p RestartSec=2 "$@"; }

# heading: the UM982's messages through the repo's bridge into the real gpsd
gpsd -n -S 2947 udp://127.0.0.1:2950
run heading python3 scripts/heading_bridge.py --serial /dev/ttyUSB0

# direction finding on the KrakenSDR's five receivers
run doa python3 emulator/linux/doa.py --mhz 446.00625

# Wi-Fi: Linux's own simulated radios. The driver of the real card (mt76) is not exercised
modprobe mac80211_hwsim radios=2
run wifi python3 emulator/linux/wifi_air.py
