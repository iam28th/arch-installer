#!/usr/bin/env python3
"""Configure the target system and run package commands directly on the console."""

import argparse
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tomllib


REPO = Path(__file__).resolve().parents[1]


def read_username() -> str:
    """Read the regular user's name from the target configuration."""
    config_path = Path(os.environ.get("ARCH_INSTALLER_CONFIG") or REPO / "config.toml")
    with config_path.open("rb") as config_file:
        return tomllib.load(config_file)["user"]["name"]


def install_packages(username: str) -> list[str]:
    """Install official and AUR packages and return the names of failed AUR packages."""
    with (REPO / "packages.toml").open("rb") as packages_file:
        packages = tomllib.load(packages_file)["packages"]

    official = list(dict.fromkeys(["git", "openssh", *packages["pacman"]]))
    subprocess.run(["pacman", "-S", "--needed", "--noconfirm", "--", *official], check=True)

    if not packages["yay"]:
        return []

    home = Path(pwd.getpwnam(username).pw_dir)
    as_user = ["runuser", "-u", username, "--"]
    if not Path("/usr/bin/yay").exists():
        build_dir = home / ".cache/yay/yay"
        if not (build_dir / ".git").is_dir():
            subprocess.run(
                [*as_user, "git", "clone", "https://aur.archlinux.org/yay.git", str(build_dir)],
                cwd=home,
                check=True,
            )
        subprocess.run(
            [*as_user, "makepkg", "--syncdeps", "--install", "--needed", "--noconfirm"],
            cwd=build_dir,
            check=True,
        )

    failed = []
    for package in packages["yay"]:
        print(f"Installing AUR package {package}", flush=True)
        result = subprocess.run(
            [*as_user, "yay", "-S", "--aur", "--needed", "--noconfirm", "--", package],
            cwd=home,
            stdin=None if sys.stdin.isatty() else subprocess.DEVNULL,
        )
        if result.returncode:
            failed.append(package)
    return failed


def configure_ssh_key(username: str) -> None:
    """Create the user's Ed25519 key pair if absent and print the public key."""
    ssh_dir = Path(pwd.getpwnam(username).pw_dir) / ".ssh"
    private_key = ssh_dir / "id_ed25519"
    public_key = ssh_dir / "id_ed25519.pub"
    as_user = ["runuser", "-u", username, "--"]
    subprocess.run([*as_user, "mkdir", "-p", "-m", "0700", "--", str(ssh_dir)], check=True)
    subprocess.run([*as_user, "chmod", "0700", "--", str(ssh_dir)], check=True)
    private_exists = os.path.lexists(private_key)
    public_exists = os.path.lexists(public_key)
    if private_exists != public_exists:
        print(f"Incomplete SSH key pair in {ssh_dir}; preserving the existing file", file=sys.stderr)
        return
    if not private_exists:
        subprocess.run(
            [*as_user, "ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(private_key)],
            stdin=subprocess.DEVNULL,
            check=True,
        )
    print(f"SSH public key for {username}:", flush=True)
    subprocess.run([*as_user, "cat", "--", str(public_key)], check=True)


def enable_boot_services() -> None:
    """Enable networking, name resolution, and time synchronization for the next boot."""
    services = ["NetworkManager.service", "systemd-resolved.service", "systemd-timesyncd.service"]
    subprocess.run(["systemctl", "--root=/", "enable", *services], check=True)


def main() -> int:
    """Configure accounts, install packages, then enable services and create the SSH key."""
    parser = argparse.ArgumentParser(description=__doc__)
    package_mode = parser.add_mutually_exclusive_group()
    package_mode.add_argument("--install-packages", dest="install_packages", action="store_true")
    package_mode.add_argument("--skip-packages", dest="install_packages", action="store_false")
    parser.set_defaults(install_packages=True)
    args = parser.parse_args()

    ansible = ["ansible-playbook", "-i", "localhost,"]
    try:
        subprocess.run([*ansible, str(REPO / "playbooks/target.yaml")], check=True)
        username = read_username()

        failed_packages = []
        if args.install_packages:
            failed_packages = install_packages(username)

        try:
            configure_ssh_key(username)
            enable_boot_services()
        finally:
            if failed_packages:
                print(f"AUR packages that failed to install: {', '.join(failed_packages)}", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        return error.returncode if error.returncode > 0 else 128 - error.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
