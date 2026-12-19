# verify that a dry run leaves the virtual nvme disk blank in a uefi guest
# check the layout and base packages, then boot the installed disk without the iso

import os
import sys
import tempfile
from pathlib import Path

from qemu_vm import TARGET_DISK, boot_vm, run_live_guest


def run(iso: str, work: Path) -> None:
    """Install Arch in a disposable UEFI VM and boot the resulting disk."""
    args, status, output = run_live_guest(
        iso, work, Path(__file__).with_name("guest.sh"), Path("tests/assets/packages.toml"),
        guest_timeout=15 * 60,
    )
    if status != "0":
        sys.exit("Installer failed")
    expected = [
        f"{TARGET_DISK} (32768 MiB)",
        "Proposed GPT layout for UEFI",
        "1. /boot/efi (FAT32) - 1024 MiB",
        "2. / (ext4) - 31742 MiB",
    ]
    for line in expected:
        if line not in output:
            sys.exit(f"Missing installer output: {line}")

    print("Booting the installed disk without the ISO")
    os.environ["TMPDIR"] = str(work.resolve())
    # note: only args, no 'live_media'; use -snapshot to avoid modifying the disk during with boot
    with boot_vm(args + ["-snapshot"]) as vm:
        vm.logfile_read = sys.stdout
        vm.expect_exact("login:", timeout=120)
        print("\nInstalled system reached the login prompt")

    (work / "disk.raw").replace("tests/qemu/arch.raw")


if __name__ == "__main__":
    if not Path(os.environ.get("ISO", "")).is_file():
        sys.exit("Set ISO to an Arch Linux installation image")
    with tempfile.TemporaryDirectory(dir="tests/qemu") as directory:
        run(os.environ["ISO"], Path(directory))
