# prepare the disk from a single plan shared by the preview and all write operations

import argparse
import sys
from pathlib import Path

from scripts.disk_utils import (
    format_partitions,
    make_disk_markup,
    mount_partitions,
    partition_disk,
    read_disk_markup,
)


def main() -> None:
    """preview both disk states and write only when explicitly requested"""
    parser = argparse.ArgumentParser(allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("device")
    parser.add_argument("boot_mib", type=int)
    parser.add_argument("swap_mib", type=int)
    args = parser.parse_args()

    current = read_disk_markup(args.device)
    desired = make_disk_markup(
        current.device, args.boot_mib, args.swap_mib, Path("/sys/firmware/efi").is_dir()
    )
    print("Current disk layout")
    print(current)
    print("Proposed GPT layout for UEFI")
    print(desired)
    if args.apply:
        partition_disk(desired)
        format_partitions(desired)
        mount_partitions(desired)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, NotImplementedError, PermissionError) as error:
        sys.exit(str(error))
