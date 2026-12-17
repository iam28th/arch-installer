#!/usr/bin/env bash
#
# runs inside the disposable guest with the installer archive on the second virtio disk

# note: exec without command applies redirection to current process
exec >/dev/ttyS0 2>&1

set -eo pipefail

# to run on script exit (kinda like std::atexit())
trap 'echo "INSTALL_EXIT=$?"; systemctl poweroff' EXIT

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
    # wait for udev to process partition changes before reading filesystem metadata
    udevadm settle
    [[ $(lsblk -dnro PTTYPE "$disk") == gpt ]]
    # lsblk reports fat variants as vfat with the specific variant in fsver
    lsblk -bnro TYPE,SIZE,PARTTYPE,FSTYPE,MOUNTPOINT,FSVER "$disk" |
        awk '$1 == "part" {print $2, tolower($3), ($4 == "vfat" ? $6 : $4), $5}' > actual
    diff -u - actual
}

./install.sh --bootable-system
check_layout <<EOF_LAYOUT
$efi_bytes $efi_type FAT32 /mnt/boot/efi
$root_bytes $linux_type ext4 /mnt
EOF_LAYOUT

# query the target package database instead of the live iso's
pacman --root /mnt -Q base base-devel sudo linux linux-firmware grub ansible-core python

# compare the target mount paths and uuids with the filesystems on the virtual disk
awk '$1 ~ /^UUID=/ {print $1, $2}' /mnt/etc/fstab | sort > actual
printf 'UUID=%s /\nUUID=%s /boot/efi\n' \
    "$(lsblk -dnro UUID "${disk}p2")" "$(lsblk -dnro UUID "${disk}p1")" | sort | diff -u - actual

# expose a login prompt on the test vm's serial port without changing the kernel command line
systemctl --root=/mnt enable serial-getty@ttyS0.service
exit 0
