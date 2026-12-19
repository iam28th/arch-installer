#!/usr/bin/env bash
# check that the installer rejects a missing package before touching the target disk

exec >/dev/ttyS0 2>&1
set -eo pipefail
trap 'echo "INSTALL_EXIT=$?"; systemctl poweroff' EXIT
echo GUEST_READY

mkdir /root/installer
cd /root/installer
tar xf /dev/vdb

systemctl start systemd-networkd.service systemd-resolved.service pacman-init.service
/usr/lib/systemd/systemd-networkd-wait-online --any --timeout=30

if ./install.sh --bootable-system; then
    echo 'Installer unexpectedly succeeded' >&2
    exit 1
fi

disk=/dev/nvme0n1
udevadm settle
if [[ $(lsblk -nro TYPE "$disk") != disk || -n $(lsblk -dnro PTTYPE,FSTYPE "$disk" | tr -d '[:space:]') ]]; then
    echo "Installer modified $disk after receiving an invalid package list" >&2
    exit 1
fi
echo 'Target disk is still blank'
