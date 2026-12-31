"""The sled's Linux computer as a virtual machine: Ubuntu 24.04 for ARM on an emulated four-core Cortex-A76, the core of the CM5.

    python -m emulator.linuxbox build        once, about 10 minutes: downloads Ubuntu (200 MB) and installs what the sled needs
    python -m emulator.linuxbox shell        a root shell on the running one

QEMU has no Raspberry Pi 5 board, so the machine around the cores is QEMU's own ("virt"). USB is real USB: the emulated radios
are plugged into an xHCI controller, and Linux finds them with its own drivers (emulator/usb/usbredir.py)."""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = Path(os.environ.get("SLED_RUN", HERE / "run"))
VM = Path(os.environ.get("SLED_VM", RUN / "vm"))
URL = "https://cloud-images.ubuntu.com/minimal/releases/noble/release/ubuntu-24.04-minimal-cloudimg-arm64.img"
PACKAGES = "rtl-sdr python3-numpy gpsd tcpdump iw usbutils socat"
SSH, WEB, WIFI = 2222, 8081, 3022
SSH_OPTS = ["-i", str(VM / "key"), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=5"]
USER_DATA = """#cloud-config
hostname: sled-linux
disable_root: false
ssh_pwauth: false
users: [{name: root, ssh_authorized_keys: ["%KEY%"]}]
package_update: true
growpart: {mode: auto, devices: ["/"]}
write_files:
  - {path: /etc/modprobe.d/sled.conf, content: "blacklist dvb_usb_rtl28xxu\\noptions mac80211_hwsim radios=0\\n"}
  - {path: /etc/default/gpsd, content: "START_DAEMON=false\\nUSBAUTO=false\\n"}
runcmd:
  - [sh, -c, "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends -o Dpkg::Options::=--force-confold linux-modules-extra-$(uname -r) %PACKAGES% && touch /root/ready"]
  - [sh, -c, "for u in gpsd.socket gpsd.service unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer snapd.service multipathd.service; do systemctl disable --now $u; done"]
  - [touch, /etc/cloud/cloud-init.disabled]
  - [poweroff]
"""


def qemu(*more, disk="linux.qcow2", net="", log="qemu.log", direct=False):
    cmd = ["qemu-system-aarch64", "-M", "virt", "-cpu", "cortex-a76", "-smp", "4", "-m", "2048", "-accel", "tcg,thread=multi", "-nographic", "-monitor", f"unix:{VM / 'monitor'},server=on,wait=off",
           *(["-kernel", str(VM / "vmlinuz"), "-append", "root=/dev/vda1 rw console=ttyAMA0 loglevel=7"] if direct else
             ["-bios", "/usr/share/qemu-efi-aarch64/QEMU_EFI.fd"]), "-drive", f"if=virtio,file={VM / disk},format=qcow2,cache=unsafe",
           "-netdev", f"user,id=n0{net}", "-device", "virtio-net-pci,netdev=n0,romfile=", "-serial", f"file:{VM / log}", *more]
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=open(VM / "qemu.out", "w"), stderr=subprocess.STDOUT)


def build():
    VM.mkdir(parents=True, exist_ok=True)
    base = VM / "ubuntu.img"
    if not base.exists():
        print("downloading Ubuntu ...")
        urllib.request.urlretrieve(os.environ.get("SLED_IMAGE", URL), base)
    if not (VM / "key").exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "sled", "-f", str(VM / "key")], check=True)
    disk = VM / "building.qcow2"
    disk.unlink(missing_ok=True)
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", str(base), "-F", "qcow2", str(disk), "6G"], check=True)
    (VM / "user-data").write_text(USER_DATA.replace("%KEY%", (VM / "key.pub").read_text().strip()).replace("%PACKAGES%", PACKAGES))
    (VM / "meta-data").write_text("instance-id: sled\nlocal-hostname: sled-linux\n")
    subprocess.run(["genisoimage", "-quiet", "-output", str(VM / "seed.iso"), "-volid", "cidata", "-joliet", "-rock", str(VM / "user-data"), str(VM / "meta-data")], check=True)
    t = time.time()
    p = qemu("-drive", f"if=virtio,format=raw,readonly=on,file={VM / 'seed.iso'}", disk="building.qcow2", net=f",hostfwd=tcp:127.0.0.1:{SSH}-:22", log="build.log")
    try:
        p.wait(2400)
    except subprocess.TimeoutExpired:
        p.kill()
        raise SystemExit(f"the installation did not finish; see {VM / 'build.log'}") from None
    if "Errors were encountered while processing" in (VM / "build.log").read_text(errors="replace"):
        raise SystemExit(f"a package was not installed; see {VM / 'build.log'}")
    disk.rename(VM / "linux.qcow2")
    print(f"built in {(time.time() - t) / 60:.0f} minutes")


def ssh(cmd, **k):
    return subprocess.run(["ssh", *SSH_OPTS, "-p", str(SSH), "root@127.0.0.1", cmd], capture_output=True, text=True, **k)


INIT = """[Unit]
Description=The programs of the sled's Linux computer
[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/root/sled
ExecStart=/bin/sh /root/sled/emulator/linux/start.sh
[Install]
WantedBy=multi-user.target
"""


# not needed on the sled, and slow to start on an emulated processor. Ubuntu's own start of gpsd would take the port from the one that start.sh starts
IDLE = ("gpsd.socket gpsd.service apparmor unattended-upgrades grub-common grub-initrd-fallback e2scrub_reap snapd.service snapd.socket snapd.seeded snapd.apparmor ModemManager udisks2 polkit rsyslog cron multipathd "
        "systemd-networkd-wait-online apt-daily.timer apt-daily-upgrade.timer motd-news.timer man-db.timer fstrim.timer getty@tty1 serial-getty@ttyAMA0 systemd-journal-flush networkd-dispatcher keyboard-setup console-setup")


def install():
    """Put the repo's programs on the Linux computer, to start at every boot. Done once, on the finished disk."""
    p = qemu(net=f",hostfwd=tcp:127.0.0.1:{SSH}-:22", log="install.log")
    try:
        ready()
        tar = subprocess.run(["tar", "-C", str(HERE.parent), "-czf", "-", "emulator/linux", "scripts/heading_bridge.py", "radios/spectrum.py"], stdout=subprocess.PIPE, check=True).stdout
        subprocess.run(["ssh", *SSH_OPTS, "-p", str(SSH), "root@127.0.0.1", "mkdir -p sled && tar -C sled -xzf -"], input=tar, check=True)
        with open(VM / "vmlinuz", "wb") as out:              # started directly, which saves the 18 s of firmware and boot menu
            subprocess.run(["ssh", *SSH_OPTS, "-p", str(SSH), "root@127.0.0.1", "cat /boot/vmlinuz"], stdout=out, check=True)
        r = subprocess.run(["ssh", *SSH_OPTS, "-p", str(SSH), "root@127.0.0.1", "cat > /etc/systemd/system/sled.service && systemctl enable sled ; "
                            f"systemctl mask {IDLE}; sync; poweroff"],
                           input=INIT.encode(), capture_output=True)
        if r.returncode not in (0, 255):
            raise SystemExit(r.stderr.decode())
        p.wait(60)
    finally:
        p.kill()


def ready(limit=240):
    t = time.time()
    while time.time() - t < limit:
        if ssh("true").returncode == 0:
            return time.time() - t
        time.sleep(1)
    raise SystemExit("the Linux computer does not answer")


def start(redir, serial):
    """Switch the Linux computer on. redir: socket names for the five receivers; serial: a socket for the heading unit's port.
    Changes to the disk are thrown away, so that every start is the same."""
    more = ["-device", "qemu-xhci,id=x,p2=8,p3=4", "-snapshot"]
    for i in range(5):
        more += ["-chardev", f"socket,id=r{i},path={redir}{i},server=on,wait=off", "-device", f"usb-redir,chardev=r{i},bus=x.0,port={i + 1}"]
    more += ["-chardev", f"socket,id=um,path={serial},server=on,wait=off", "-device", "usb-serial,chardev=um,bus=x.0,port=6,always-plugged=on"]
    return qemu(*more, net=f",hostfwd=tcp:127.0.0.1:{SSH}-:22,hostfwd=tcp:127.0.0.1:{WEB}-:8081,hostfwd=tcp:127.0.0.1:{WIFI}-:3022", log="run.log", direct=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
        install()
    elif sys.argv[1:] == ["install"]:
        install()
    elif sys.argv[1:] == ["shell"]:
        os.execvp("ssh", ["ssh", *SSH_OPTS, "-p", str(SSH), "root@127.0.0.1"])
    else:
        raise SystemExit(__doc__)
