"""Verify that a missing official package stops installation before disk preparation."""

import os
from pathlib import Path
import sys
import tempfile
import tomllib

from qemu_vm import run_live_guest


def run(iso: str, work: Path) -> None:
    """Require the missing package diagnostic and a successful blank disk check."""
    package_list = Path("tests/assets/packages_no_existent_package.toml")
    package, = tomllib.loads(package_list.read_text())["packages"]["pacman"]
    _, status, output = run_live_guest(
        iso, work, Path(__file__).with_name("guest.sh"), package_list, guest_timeout=180,
    )
    if status != "0":
        sys.exit(f"Missing package test failed in the guest (exit {status})")
    expected = (f"Not found in pacman repositories: {package}", "Target disk is still blank")
    for line in expected:
        if line not in output:
            sys.exit(f"Missing guest output: {line}")
    print("Missing official package rejected before disk preparation")


if __name__ == "__main__":
    if not Path(os.environ.get("ISO", "")).is_file():
        sys.exit("Set ISO to an Arch Linux installation image")
    with tempfile.TemporaryDirectory(dir="tests/qemu") as directory:
        run(os.environ["ISO"], Path(directory))
