#!/bin/bash
# Installs everything the sled needs on the Mac. May be run again at any time.
#     bash software/mac/install.sh            the programs that use the sled
#     bash software/mac/install.sh --bench    also what you need to build and repair it
# Goes into Homebrew and ~/.sled. Nothing starts by itself until you say `sled start`. No sudo, except that --bench's compiler asks for your password.
set -euo pipefail
cd "$(dirname "$0")/../.."
REPO=$PWD
S=$HOME/.sled
step() { echo; echo "== $*"; }

[ "$(uname -s)" = Darwin ] || { echo "this is for the Mac; the Linux computer has software/linux/install.sh"; exit 1; }
[ "$(uname -m)" = arm64 ] || { echo "this is for Macs with Apple silicon"; exit 1; }
PATH=/opt/homebrew/bin:$PATH
command -v brew >/dev/null || { echo "Homebrew is missing. Install it from https://brew.sh and run this again."; exit 1; }
xcode-select -p >/dev/null 2>&1 || { echo "Apple's command line tools are missing. Run: xcode-select --install"; exit 1; }
case $REPO/ in "$HOME"/Documents/*|"$HOME"/Desktop/*|"$HOME"/Downloads/*)
    echo "macOS keeps background programs out of Documents, Desktop and Downloads. Move this folder, for example to ~/Work."; exit 1;; esac
umask 077
mkdir -p "$S"/{log,run,tools,src}

step "programs from Homebrew"
# --no-upgrade leaves programs that you have as they are. Homebrew may still renew libraries that they share with the new ones
export HOMEBREW_NO_AUTO_UPDATE=${HOMEBREW_NO_AUTO_UPDATE:-} HOMEBREW_NO_ENV_HINTS=1
before=$(brew list -1 | sort)
failed=
brew bundle install --no-upgrade --file software/mac/Brewfile || failed=1
if [ -z "$failed" ] && [ "${1:-}" = --bench ]; then brew bundle install --no-upgrade --file software/mac/Brewfile.bench || failed=1; fi
# what was not there before, for removing the sled's software later. Written down even if a package failed
comm -13 <(echo "$before") <(brew list -1 | sort) >> "$S/homebrew-added"
[ -z "$failed" ] || { echo "Homebrew could not install everything; see above. Run this again."; exit 1; }

step "Python"
py=$(brew --prefix python@3.13)/bin/python3.13
[ -x "$S/venv/bin/python" ] && "$S/venv/bin/python" -c '' 2>/dev/null || { rm -rf "$S/venv"; "$py" -m venv "$S/venv"; }
"$S/venv/bin/python" -m pip install -q --disable-pip-version-check --require-hashes --only-binary :all: -r software/mac/requirements.lock

step "multimon-ng"
commit=0722194b7739748e49f18ac1fc76f236d4ca390d         # release 1.6.2
if [ "$(cat "$S/tools/multimon-ng.commit" 2>/dev/null)" != $commit ] || ! [ -x "$S/tools/multimon-ng" ]; then
    m=$S/src/multimon-ng
    [ -d "$m/.git" ] || git init -q "$m"
    git -C "$m" fetch -q --depth 1 https://github.com/EliasOenal/multimon-ng $commit
    git -C "$m" checkout -q -f $commit
    cmake -S "$m" -B "$m/build" -DCMAKE_BUILD_TYPE=Release >/dev/null
    cmake --build "$m/build" -j4 >/dev/null
    cp "$m/build/multimon-ng" "$S/tools/"
    echo $commit > "$S/tools/multimon-ng.commit"
fi

step "Nordic's Bluetooth sniffer"
# its plug-in goes where tshark looks for it. Nordic's tool by itself only knows the Wireshark app. Without it only Bluetooth is missing
extcap=$(tshark -G folders 2>/dev/null | sed -n 's/^Personal Extcap path:[[:space:]]*//p')
[ -n "$extcap" ] || extcap=$HOME/.local/lib/wireshark/extcap
mkdir -p "$extcap"
{ nrfutil install ble-sniffer || nrfutil upgrade ble-sniffer; } >/dev/null 2>&1 && nrfutil ble-sniffer bootstrap --extcap-dir "$extcap" >"$S/log/nrfutil.log" 2>&1 ||
    echo "not installed: see $S/log/nrfutil.log. Run this again later"

step "the sled command"
[ -e "$S/sled.toml" ] || cp software/mac/sled.toml "$S/sled.toml"
[ -e "$S/ssh_key" ] || ssh-keygen -q -t ed25519 -N "" -C sled -f "$S/ssh_key"
cat > "$S/ssh_config" <<C
Host sled-linux
  HostName sled-linux.local
  HostKeyAlias sled-linux
  User sled
  IdentityFile "$S/ssh_key"
  IdentitiesOnly yes
  UserKnownHostsFile "$S/known_hosts"
  StrictHostKeyChecking accept-new
  ServerAliveInterval 5
  ServerAliveCountMax 3
C
printf '#!/bin/bash\nexec "%s/venv/bin/python" "%s/software/mac/sled.py" "$@"\n' "$S" "$REPO" > "$S/tools/sled"
chmod 755 "$S/tools/sled"
ln -sf "$S/tools/sled" "$(brew --prefix)/bin/sled"

step "check"
"$S/tools/sled" doctor || true
echo
echo "Done. Next: sled start. The Linux computer: see software/README.md."
