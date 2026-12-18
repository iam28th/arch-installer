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


def install_packages() -> list[str]:
    """Install official and AUR packages and return the names of failed AUR packages."""
    config_path = Path(os.environ.get("ARCH_INSTALLER_CONFIG") or REPO / "config.toml")
    with config_path.open("rb") as config_file:
        username = tomllib.load(config_file)["user"]["name"]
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

        failed_packages = []
        if args.install_packages:
            failed_packages = install_packages()

        try:
            subprocess.run([*ansible, str(REPO / "playbooks/finish_target.yaml")], check=True)
        finally:
            if failed_packages:
                print(f"AUR packages that failed to install: {', '.join(failed_packages)}", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        return error.returncode if error.returncode > 0 else 128 - error.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
