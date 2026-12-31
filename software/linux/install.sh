#!/bin/bash
# Sets up the sled's Linux computer (Raspberry Pi OS Lite, 64 bit). Run by push.sh from the Mac; may be run again at any time.
#     sudo bash /opt/sled/repo/software/linux/install.sh
# Everything downloaded is pinned: Debian's packages by Debian's signatures, all else by its SHA-256 or Git hash.
set -euo pipefail
R=/opt/sled/repo/software/linux
K=/opt/sled/krakensdr
S=/opt/sled/src
E=/opt/sled/env
[ "$(id -u)" = 0 ] || { echo "run it with sudo"; exit 1; }
[ "$(uname -m)" = aarch64 ] || { echo "this is for the 64-bit ARM computer in the sled, not for $(uname -m)"; exit 1; }
[ -e $R/environment.lock ] || { echo "the repo has to be in /opt/sled/repo; push.sh puts it there"; exit 1; }
step() { echo; echo "== $*"; }
mkdir -p $K $S
JOBS=$(( $(awk '/MemTotal/ { print int($2 / 700000) }' /proc/meminfo) )); [ "$JOBS" -ge 1 ] || JOBS=1; [ "$JOBS" -le 4 ] || JOBS=4

step "programs from the distribution"
export DEBIAN_FRONTEND=noninteractive
want="build-essential git cmake pkg-config libusb-1.0-0-dev libzmq3-dev lsof psmisc procps curl bzip2 ca-certificates sudo usbutils iw tcpdump gpsd python3"
# the Wi-Fi card's firmware has a package of its own on Raspberry Pi OS and Debian, but not on Ubuntu
grep -q '^ID=ubuntu' /etc/os-release || want="$want firmware-mediatek"
# shellcheck disable=SC2086
dpkg -s $want >/dev/null 2>&1 || { apt-get update -q; apt-get install -y -q --no-install-recommends $want; }

step "Python for the direction finder"
if [ "$(cat $E/lock 2>/dev/null)" != "$(cat $R/environment.lock $R/requirements.lock | sha256sum)" ]; then
    t=$(mktemp -d)
    curl -fsSL --retry 4 -o "$t/mm.tar.bz2" https://conda.anaconda.org/conda-forge/linux-aarch64/micromamba-2.10.0-1.tar.bz2
    echo "e36cb66243374ea21d98a635e5ed697f270e0b0d4007972512bab2a10bad2174  $t/mm.tar.bz2" | sha256sum -c --quiet
    tar -C "$t" -xjf "$t/mm.tar.bz2" bin/micromamba
    rm -rf $E
    MAMBA_ROOT_PREFIX="$t/root" "$t/bin/micromamba" create -y -q --no-rc -p $E -f $R/environment.lock
    $E/bin/python -m pip install -q --root-user-action=ignore --no-cache-dir --no-deps --no-build-isolation --require-hashes -r $R/requirements.lock
    cat $R/environment.lock $R/requirements.lock | sha256sum > $E/lock
    rm -rf "$t"
fi

# from FOLDER REPOSITORY COMMIT: that exact state of a KrakenRF repository. Succeeds if it was new
from() {
    [ "$(git -C "$1" rev-parse HEAD 2>/dev/null)" != "$3" ] || [ ! -e "$1/.built" ] || return 1
    echo "$2"
    rm -f "$1/.built"
    [ -d "$1/.git" ] || git init -q "$1"
    git -C "$1" fetch -q --depth 1 "https://github.com/krakenrf/$2" "$3"
    git -C "$1" checkout -q -f "$3"
}
git config --system --get-all safe.directory 2>/dev/null | grep -qx '/opt/sled/\*' || git config --system --add safe.directory '/opt/sled/*'

step "KrakenRF's programs"
new=
if from $S/librtlsdr librtlsdr ff2bb7bd7dfe2dcb407b66c80ed7b047e0ae7354; then
    cmake -S $S/librtlsdr -B $S/librtlsdr/build -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5 >/dev/null
    make -C $S/librtlsdr/build -j$JOBS rtlsdr_static >/dev/null
    install -m 644 $S/librtlsdr/rtl-sdr.rules /etc/udev/rules.d/60-sled-rtl-sdr.rules
    touch $S/librtlsdr/.built; new=1
fi
if from $S/Ne10 Ne10 23455937ce0216f07a3297ec6e4b47049818ec24; then
    cmake -S $S/Ne10 -B $S/Ne10/build -DNE10_LINUX_TARGET_ARCH=aarch64 -DGNULINUX_PLATFORM=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
        -DCMAKE_C_FLAGS="-mcpu=native -Ofast -funsafe-math-optimizations" >/dev/null
    make -C $S/Ne10/build -j$JOBS NE10 >/dev/null
    touch $S/Ne10/.built; new=1
fi
if from $K/heimdall_daq_fw heimdall_daq_fw 1efc252e24501a6bd091699c4f22f140ee71d901 || [ -n "$new" ]; then
    c=$K/heimdall_daq_fw/Firmware/_daq_core
    cp $S/Ne10/build/modules/libNE10.a $S/librtlsdr/build/src/librtlsdr.a $S/librtlsdr/include/rtl-sdr.h $S/librtlsdr/include/rtl-sdr_export.h $c/
    make -C $c clean >/dev/null; make -C $c >/dev/null
    touch $K/heimdall_daq_fw/.built
fi
if from $K/krakensdr_doa krakensdr_doa 2e1c4e6a918f649f62c1b7a5c4c98a8b1bdc7e59; then touch $K/krakensdr_doa/.built; fi

step "settings and services"
[ -e /etc/sled.conf ] || install -m 644 $R/sled.conf /etc/sled.conf
install -m 755 $R/sled-wifi $R/sled-tune /usr/local/bin/
install -m 644 $R/sled-doa.service $R/sled-gpsd.service $R/sled-heading.service /etc/systemd/system/
# the kernel's TV driver would take the KrakenSDR's receivers
echo "blacklist dvb_usb_rtl28xxu" > /etc/modprobe.d/sled.conf
rmmod dvb_usb_rtl28xxu 2>/dev/null || true
# the Wi-Fi card only ever listens: NetworkManager must not search or connect with it
mkdir -p /etc/NetworkManager/conf.d
printf '[keyfile]\nunmanaged-devices=type:wifi\n' > /etc/NetworkManager/conf.d/sled.conf
systemctl disable --now wpa_supplicant.service 2>/dev/null || true
# the distribution's own gpsd would hold port 2947
systemctl disable --now gpsd.socket gpsd.service 2>/dev/null || true
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=32M\n' > /etc/systemd/journald.conf.d/sled.conf
udevadm control --reload || true
systemctl daemon-reload
systemctl enable -q sled-gpsd sled-heading sled-doa

boot=/boot/firmware
if [ -e $boot/config.txt ]; then
    step "the Raspberry Pi's own settings"
    was=$(cat $boot/config.txt $boot/cmdline.txt | sha256sum)
    sed -i '/^# sled: begin/,/^# sled: end/d' $boot/config.txt
    cat >> $boot/config.txt <<'C'
# sled: begin
[all]
# the true-heading unit on GPIO14 and GPIO15
dtparam=uart0=on
# the dock pulls GPIO17 low and cuts the power 30 s later
dtoverlay=gpio-shutdown,gpio_pin=17,active_low=1,gpio_pull=up
# the sled's power and heat plan has 5 W for this computer
arm_freq=1500
# sled: end
C
    # no console on the heading unit's port: its messages would be taken for keystrokes
    sed -i -E 's/console=(serial0|ttyAMA0|ttyAMA10),[0-9]+ ?//' $boot/cmdline.txt
    systemctl disable --now serial-getty@ttyAMA0.service 2>/dev/null || true
    [ "$was" = "$(cat $boot/config.txt $boot/cmdline.txt | sha256sum)" ] || echo "RESTART NEEDED"
fi
systemctl restart sled-gpsd sled-heading sled-doa

step "check"
PATH=$E/bin:$PATH python3 - <<'P'
import dash, dash_bootstrap_components, dash_devices, gpsd, numba, numpy, pyargus, quart, scipy, skrf, zmq  # noqa
print("Python", numpy.__version__, scipy.__version__, numba.__version__)
P
for f in rtl_daq rebuffer decimate iq_server; do
    ldd $K/heimdall_daq_fw/Firmware/_daq_core/$f.out | grep "not found" && exit 1
done
systemctl is-active -q sled-gpsd sled-doa || { systemctl status --no-pager sled-gpsd sled-doa; exit 1; }
echo "$(lsusb -d 0bda:2838 | wc -l) of 5 KrakenSDR receivers are connected"
echo "SLED LINUX READY"
