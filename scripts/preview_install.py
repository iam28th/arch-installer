"""Print the host, disk layout, and package counts for an installation preview."""

import subprocess
import sys

from scripts.validate_config import load_validated_config


def main() -> int:
    config, packages = load_validated_config()
    disk = config["disk"]
    print(f"Hostname: {config['system']['hostname']}", flush=True)
    result = subprocess.run(
        [sys.executable, "-m", "scripts.prepare_disk", "--dry-run", "--", disk["device"],
         str(disk["boot_size_mib"]), str(disk["swap_size_mib"])],
        check=False,
    )
    if result.returncode:
        return result.returncode
    print(f"Packages: {len(packages['pacman'])} from pacman, {len(packages['yay'])} from yay")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
