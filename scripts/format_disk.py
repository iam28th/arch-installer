"""Preview or prepare the configured disk from the Arch live ISO."""

import argparse
from pathlib import Path
import subprocess
import sys

from scripts.disk_utils import (
    format_partitions,
    make_disk_markup,
    mount_partitions,
    partition_disk,
    read_disk_markup,
)
from scripts.validate_config import load_validated_config


def main() -> None:
    """Load the disk settings and run in the requested mode."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dry-run", action="store_true", help="print the disk layout without modifying it")
    args = parser.parse_args()
    config, _ = load_validated_config()
    disk = config["disk"]
    format_disk(disk["device"], disk["boot_size_mib"], disk["swap_size_mib"], dry_run=args.dry_run)


def format_disk(device: str, boot_mib: int, swap_mib: int, *, dry_run: bool) -> None:
    """Print the disk plan and apply it unless dry_run is set."""
    current = read_disk_markup(device)
    desired = make_disk_markup(current.device, boot_mib, swap_mib, Path("/sys/firmware/efi").is_dir())
    print("Current disk layout")
    print(current)
    print("Proposed GPT layout for UEFI")
    print(desired)
    if not dry_run:
        partition_disk(desired)
        format_partitions(desired)
        mount_partitions(desired)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, NotImplementedError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
