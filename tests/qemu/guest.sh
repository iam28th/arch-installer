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

./install.sh --dry-run
disk=/dev/nvme0n1
# the disposable disk starts blank; a dry run must leave it without a partition table
table=$(lsblk -dnro PTTYPE "$disk")
[[ -z $table ]]

# standard partition type guids from `sfdisk --label gpt --list-types`
# all partitions of the same type share a guid in the lsblk parttype column
readonly efi_type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
readonly linux_type=0fc63daf-8483-4772-8e79-3d69d8477de4

# lsblk reports bytes; reserve one mib at each end for gpt and alignment
readonly mib=$((1024 * 1024))
readonly disk_bytes=$((32 * 1024 * mib))
readonly reserved_bytes=$((2 * mib))
readonly efi_bytes=$((1024 * mib))
readonly root_bytes=$((disk_bytes - reserved_bytes - efi_bytes))

check_layout() {
    # wait for udev to process partition changes before reading sizes and type ids
    udevadm settle
    [[ $(lsblk -dnro PTTYPE "$disk") == gpt ]]
    lsblk -bnro TYPE,SIZE,PARTTYPE "$disk" | awk '$1 == "part" {print $2, tolower($3)}' > actual
    diff -u - actual
}

./install.sh
check_layout <<EOF_LAYOUT
$efi_bytes $efi_type
$root_bytes $linux_type
EOF_LAYOUT
exit 0
