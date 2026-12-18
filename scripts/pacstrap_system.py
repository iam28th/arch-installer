"""Install a bootable Arch base system on the mounted target."""

from pathlib import Path
import subprocess
import sys

TARGET_ROOT = Path("/mnt")
BASE_PACKAGES = ("base", "base-devel", "linux", "linux-firmware", "grub", "efibootmgr", "python")


def install_base_system() -> None:
    """Install the base packages, write fstab, and configure GRUB."""
    target = str(TARGET_ROOT)
    # -K initializes a fresh keyring in the installed system
    subprocess.run(["pacstrap", "-K", target, *BASE_PACKAGES], check=True)
    # -U identifies the mounted filesystems by UUID
    fstab = subprocess.check_output(["genfstab", "-U", target], text=True)
    fstab_path = TARGET_ROOT / "etc/fstab"
    fstab_path.write_text(fstab)
    fstab_path.chmod(0o644)

    grub = ["arch-chroot", target, "grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi"]
    # --removable writes the fallback boot path without creating a firmware entry
    subprocess.run([*grub, "--removable"], check=True)
    subprocess.run([*grub, "--bootloader-id=GRUB"], check=True)
    subprocess.run(["arch-chroot", target, "grub-mkconfig", "-o", "/boot/grub/grub.cfg"], check=True)


if __name__ == "__main__":
    if not TARGET_ROOT.is_mount():
        sys.exit(f"The target filesystem must be mounted at {TARGET_ROOT}")
    try:
        install_base_system()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
