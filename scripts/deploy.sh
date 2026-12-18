#!/usr/bin/env bash
# Install or update Package Tracker on a Home Assistant host that runs Home Assistant in Docker. Safe to run again.
#
#   HA_HOST          SSH target, such as user@homeassistant.local
#   HA_CONFIG_DIR    Home Assistant config folder on that host
#   HA_CONTAINER     container name (default home-assistant)
#   HA_SSH_PASSWORD  optional; log in with a password instead of an SSH key (OpenSSH 8.4+)
#   NO_RESTART=1     copy and check only
#   NO_PACKAGE=1     do not install packages/package_tracker.yaml (the voice scripts)
#
# Keep these in scripts/deploy.local (ignored by git) to avoid typing them.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f scripts/deploy.local ] && . scripts/deploy.local

HOST="${HA_HOST:?set HA_HOST to the SSH target, such as user@homeassistant.local}"
CONFIG="${HA_CONFIG_DIR:?set HA_CONFIG_DIR to the Home Assistant config folder on that host}"
CONTAINER="${HA_CONTAINER:-home-assistant}"
STAMP="$(date +%Y%m%d-%H%M%S)"
VERSION="$(python3 -c 'import json;print(json.load(open("custom_components/package_tracker/manifest.json"))["version"])')"

SSH_OPTS=(-o ControlPath=none -o ConnectTimeout=20 -o ServerAliveInterval=15)
if [ -n "${HA_SSH_PASSWORD:-}" ]; then
  # OpenSSH's askpass hook: the helper prints the password from the environment, so it is never written to disk.
  # (sshpass cannot answer when ssh's stdin is a pipe, as it is for the upload.)
  ASKPASS="$(mktemp -t pt_askpass)"
  printf '#!/bin/sh\nprintf "%%s\\n" "$HA_SSH_PASSWORD"\n' >"$ASKPASS"
  chmod 700 "$ASKPASS"
  export HA_SSH_PASSWORD SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
  SSH_OPTS+=(-o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1)
fi
remote() { ssh "${SSH_OPTS[@]}" -T "$HOST" "$@"; }

echo "==> Package Tracker $VERSION -> $HOST:$CONFIG"
TMP="/tmp/package_tracker-$STAMP"
# Upload a file with scp, then unpack it on the host.
LOCAL_TGZ="$(mktemp -t package_tracker)"
trap 'rm -f "$LOCAL_TGZ" "${ASKPASS:-}"' EXIT
COPYFILE_DISABLE=1 tar --exclude='__pycache__' --exclude='.DS_Store' -czf "$LOCAL_TGZ" \
  custom_components/package_tracker packages/package_tracker.yaml
scp -q "${SSH_OPTS[@]}" "$LOCAL_TGZ" "$HOST:$TMP.tgz"
remote "mkdir -p '$TMP' && tar -xzf '$TMP.tgz' -C '$TMP' 2>/dev/null; rm -f '$TMP.tgz'"

remote "set -e
  C='$CONFIG'; T='$TMP'
  sudo -n mkdir -p \"\$C/custom_components\" \"\$C/packages\"
  # 1.x was called shop_packages: back it up and take it out (its scripts would clash with the new ones).
  if sudo -n test -d \"\$C/custom_components/shop_packages\"; then
    sudo -n tar -czf \"\$C/custom_components/shop_packages.bak-$STAMP.tgz\" -C \"\$C/custom_components\" shop_packages
    sudo -n rm -rf \"\$C/custom_components/shop_packages\"
    echo '    removed the old shop_packages integration (backup kept next to it)'
  fi
  if sudo -n test -f \"\$C/packages/shop_packages.yaml\"; then
    sudo -n mv \"\$C/packages/shop_packages.yaml\" \"\$C/packages/shop_packages.yaml.bak-$STAMP\"
  fi
  if sudo -n test -d \"\$C/custom_components/package_tracker\"; then
    sudo -n tar -czf \"\$C/custom_components/package_tracker.bak-$STAMP.tgz\" -C \"\$C/custom_components\" package_tracker
    sudo -n rm -rf \"\$C/custom_components/package_tracker\"
  fi
  sudo -n cp -r \"\$T/custom_components/package_tracker\" \"\$C/custom_components/\"
  if [ -z '${NO_PACKAGE:-}' ]; then
    if sudo -n grep -qE '^\s*packages:' \"\$C/configuration.yaml\"; then
      sudo -n test -f \"\$C/packages/package_tracker.yaml\" && sudo -n cp \"\$C/packages/package_tracker.yaml\" \"\$C/packages/package_tracker.yaml.bak-$STAMP\"
      sudo -n cp \"\$T/packages/package_tracker.yaml\" \"\$C/packages/\"
    else
      echo '    configuration.yaml has no homeassistant: packages: line; skipped the voice scripts (see README).'
    fi
  fi
  rm -rf \"\$T\"
  echo '==> Checking configuration'
  sudo -n docker exec '$CONTAINER' python -m homeassistant --script check_config --config /config >/tmp/pt_check.log 2>&1 || true
  # Other integrations may already report problems; only ours stop the install.
  if grep -iE 'package_tracker|package_update|package_held' /tmp/pt_check.log; then
    echo '==> Check failed: restoring the previous version'
    sudo -n rm -rf \"\$C/custom_components/package_tracker\"
    B=\$(sudo -n sh -c \"ls -t '\$C'/custom_components/package_tracker.bak-*.tgz 2>/dev/null\" | head -1 || true)
    [ -n \"\$B\" ] && sudo -n tar -xzf \"\$B\" -C \"\$C/custom_components\"
    if sudo -n test -f \"\$C/packages/package_tracker.yaml.bak-$STAMP\"; then
      sudo -n mv \"\$C/packages/package_tracker.yaml.bak-$STAMP\" \"\$C/packages/package_tracker.yaml\"
    else
      sudo -n rm -f \"\$C/packages/package_tracker.yaml\"
    fi
    # Put 1.x back too, if this run took it out.
    if sudo -n test -f \"\$C/custom_components/shop_packages.bak-$STAMP.tgz\"; then
      sudo -n tar -xzf \"\$C/custom_components/shop_packages.bak-$STAMP.tgz\" -C \"\$C/custom_components\"
    fi
    if sudo -n test -f \"\$C/packages/shop_packages.yaml.bak-$STAMP\"; then
      sudo -n mv \"\$C/packages/shop_packages.yaml.bak-$STAMP\" \"\$C/packages/shop_packages.yaml\"
    fi
    exit 1
  fi
  echo '    no configuration errors from Package Tracker'
"

if [ -z "${NO_RESTART:-}" ]; then
  echo "==> Restarting $CONTAINER"
  remote "sudo -n docker restart '$CONTAINER' >/dev/null"
fi
echo "==> Done. Add the integration: Settings > Devices & services > Add integration > Package Tracker"
