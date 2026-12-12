#!/usr/bin/env bash
set -euo pipefail

readonly SCRIPT_NAME="$0"

# cd next to install script
cd -- "$(dirname -- "$SCRIPT_NAME")"

usage() {
    echo "Usage: $SCRIPT_NAME [--dry-run]" >&2
    exit 1
}

options=$(getopt --name "$SCRIPT_NAME" --options '' --longoptions dry-run -- "$@") || usage
eval set -- "$options"
ansible_args=()
if [[ $1 == --dry-run ]]; then
    ansible_args+=(--check)
    shift
fi
[[ $# == 1 && $1 == -- ]] || usage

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

exec ansible-playbook -i localhost, playbooks/livecd.yaml "${ansible_args[@]}"
