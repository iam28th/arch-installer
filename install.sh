#!/usr/bin/env bash
set -euo pipefail

readonly SCRIPT_NAME="$0"

# cd next to install script
cd -- "$(dirname -- "$SCRIPT_NAME")"

usage() {
    cat <<EOF
Usage: $SCRIPT_NAME [OPTION]
  --help            Show this help (default)
  --full            Install and configure the system, then unmount it
  --bootable-system Install the base system and GRUB, leaving /mnt mounted for inspection
  --dry-run         Validate the configuration and preview the disk layout without erasing it
EOF
}

options=$(getopt --name "$SCRIPT_NAME" --options '' --longoptions help,full,bootable-system,dry-run -- "$@") || {
    usage >&2
    exit 1
}
eval set -- "$options"
ansible_args=()
mode=--help
case $1 in
    --help|--full|--bootable-system|--dry-run)
        mode=$1
        shift
        ;;
esac
if [[ $# != 1 || $1 != -- ]]; then
    usage >&2
    exit 1
fi
if [[ $mode == --help ]]; then
    usage
    exit 0
fi
if [[ $mode == --dry-run ]]; then
    ansible_args+=(--check)
fi

if [[ ! -f config.toml ]]; then
    echo "Copy config.example.toml to config.toml and edit it before running $SCRIPT_NAME." >&2
    exit 1
fi

if [[ $EUID != 0 ]]; then
    echo "Run $SCRIPT_NAME as root." >&2
    exit 1
fi

if ! pacman -Qq ansible >/dev/null 2>&1; then
    if [[ ! -d /run/archiso ]]; then
        echo 'This is not an Arch Linux live environment. Boot from the Arch Linux live ISO.' >&2
        exit 1
    fi
    pacman -Sy --needed --noconfirm ansible
fi

ansible-playbook -i localhost, playbooks/livecd.yaml "${ansible_args[@]}"

# --bootable-system leaves /mnt mounted for inspection before reboot
if [[ $mode != --full ]]; then
    exit 0
fi

# unmount the target even if configuration fails
cleanup() {
    local status=$?
    if ! umount -R /mnt && (( status == 0 )); then
        status=1
    fi
    exit "$status"
}
trap cleanup EXIT

# expose the repository inside the chroot without copying the configuration to disk
readonly TARGET_REPO=/root/installer
mkdir -p "/mnt$TARGET_REPO"
mount --bind "$PWD" "/mnt$TARGET_REPO"
arch-chroot /mnt ansible-playbook -i localhost, "$TARGET_REPO/playbooks/target.yaml"
