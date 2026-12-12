#!/usr/bin/env bash
#
# runs inside the disposable guest with the installer archive on the second virtio disk

# note: exec without command applies redirection to current process
exec >/dev/ttyS0 2>&1

set -eo pipefail
trap 'echo "INSTALL_EXIT=$?"' EXIT

# notify the script that we started
echo GUEST_READY

# extract installer
mkdir /root/installer
cd /root/installer
tar xf /dev/vdb

systemctl start systemd-networkd.service systemd-resolved.service pacman-init.service
/usr/lib/systemd/systemd-networkd-wait-online --any --timeout=30

./install --dry-run
exit 0
