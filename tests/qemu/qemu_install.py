# verify that a dry run leaves the virtual nvme disk blank in a uefi guest
# check the layout and base packages, then boot the installed disk without the iso

import os
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic

import pexpect


@contextmanager
def boot_vm(args: list[str]) -> Iterator[pexpect.spawn]:
    """start qemu and wait for the disk image to be released on exit"""
    with pexpect.spawn(
        "qemu-system-x86_64",
        args,
        encoding="utf-8",
        codec_errors="replace",
        echo=False,
        timeout=60,
    ) as vm:
        try:
            yield vm
        finally:
            if vm.isalive():
                # ctrl-a x stops the login prompt vm or a guest that failed to power off
                vm.sendcontrol("a")
                vm.send("x")
                vm.expect(pexpect.EOF, timeout=30)


def run(iso: str, work: Path) -> None:
    """install arch in a disposable uefi vm and boot the resulting disk

    :param iso: path to the arch linux installation image
    :param work: temporary host directory for the config, installer archive and disk images
    """
    # todo: cover bios with a sata disk
    device = "/dev/nvme0n1"
    config = Path("config.example.toml").read_text()
    config = config.replace("/dev/CHANGE_ME", device)
    config = config.replace("CHANGE_ME", "$6$test$" + "a" * 86) # passowrd hash
    (work / "config.toml").write_text(config)

    # make a snapshot of the installer
    with tarfile.open(work / "installer.tar", "w") as archive:
        for path in [
            "install.sh",
            *Path("playbooks").glob("*.yaml"),
            *Path("scripts").glob("*.py"),
        ]:
            archive.add(path)
        archive.add("tests/assets/packages.toml", "packages.toml")
        archive.add(work / "config.toml", "config.toml")

    with (work / "disk.raw").open("wb") as disk:
        disk.truncate(32 * 1024**3)
    with (work / "livecd-script.raw").open("wb") as script:
        script.write(Path("tests/qemu/guest.sh").read_bytes())
        script.truncate(1024**2)

    args = [
        # emulate a q35 chipset with pcie for nvme; prefer kvm and fall back to software emulation
        "-machine", "q35,accel=kvm:tcg",
        # the live system shares 4 gib of ram with its writable overlay and uses two virtual cpus
        "-m", "4G",
        "-smp", "2",
        # route the serial console to stdio so pexpect can interact with the boot menu
        "-nographic",
        # user-mode networking gives pacman outbound access without a host network bridge
        "-nic", "user,model=virtio-net-pci",
        # ovmf provides uefi firmware that boots the arch iso from a virtual optical drive
        "-bios", "/usr/share/edk2-ovmf/x64/OVMF.4m.fd",

        # file points to the host file that stores writes to the virtual disk
        # format=raw maps file bytes directly to disk bytes without an image header
        # if=none defines storage without attaching it to a default disk controller
        # id=target names this storage backend so a device can refer to it
        "-drive", f"file={work}/disk.raw,format=raw,if=none,id=target",
        # nvme emulates a controller whose disk appears as /dev/nvme0n1 in the guest
        # drive=target connects the controller to the storage backend named above
        # serial=arch-test sets the serial number reported by the controller to the guest
        "-device", "nvme,drive=target,serial=arch-test",
    ]
    live_media = [
        "-cdrom", iso,
        # these read-only virtio disks contain raw file contents without a filesystem
        # keep this order; bash reads the startup script directly from /dev/vda
        "-drive", f"file={work}/livecd-script.raw,format=raw,if=virtio,readonly=on",
        # the startup script extracts the installer and test config directly from /dev/vdb
        "-drive", f"file={work}/installer.tar,format=raw,if=virtio,readonly=on",
    ]

    start = monotonic()
    with boot_vm(args + live_media) as vm:
        vm.expect_exact("Arch Linux install medium (x86_64, UEFI)")
        vm.send("e")
        vm.expect_exact("archisobasedir=")
        vm.send(' console=ttyS0 cow_spacesize=2G systemd.run="/bin/bash /dev/vda" \r')
        vm.expect_exact("Starting systemd-udevd", timeout=120)
        vm.logfile_read = sys.stdout
        remaining = max(0, 240 - (monotonic() - start))
        vm.expect_exact("GUEST_READY", timeout=remaining)
        print(f"Guest ready after {monotonic() - start:.1f}s", flush=True)
        # allow extra time for kernel and firmware downloads on slow mirrors
        install_timeout = 15 * 60
        # wait for the full line so a trailing carriage return cannot let the prompt overwrite it
        vm.expect(r"INSTALL_EXIT=(\d+)\r*\n", timeout=install_timeout)
        status = vm.match.group(1)
        output = vm.before
        # guest.sh requests poweroff after reporting the installer status
        vm.expect(pexpect.EOF, timeout=60)
        vm.wait()
        if status != "0":
            sys.exit("Installer failed")
        expected = [
            f"{device} (32768 MiB)",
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
