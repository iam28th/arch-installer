#!/usr/bin/env python3
"""Target system configuration; runs in arch-chroot during installation, or in a container during podman tests"""

import argparse
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile
import tomllib


REPO = Path(__file__).resolve().parents[1]


def read_target_config() -> dict:
    """Read the TOML configuration selected for the installed system."""
    config_path = Path(os.environ.get("ARCH_INSTALLER_CONFIG") or REPO / "config.toml")
    with config_path.open("rb") as config_file:
        return tomllib.load(config_file)


def configure_locale(default_locale: str) -> None:
    """Select and generate the default locale."""
    locale_gen = Path("/etc/locale.gen")
    original = locale_gen.read_text()
    # remove the comment marker while preserving the character map supplied by arch
    commented_locale = (f"#{default_locale} ", f"#{default_locale}\t")
    enabled = "".join(
        line[1:] if line.startswith(commented_locale) else line
        for line in original.splitlines(keepends=True)
    )
    if enabled != original:
        locale_gen.write_text(enabled)

    # verify availability because locale-gen can succeed even if localedef fails
    probe = [sys.executable, "-c", "import locale, sys; locale.setlocale(locale.LC_ALL, sys.argv[1])",
             default_locale]
    if enabled != original or subprocess.run(probe, capture_output=True).returncode:
        subprocess.run(["locale-gen"], check=True)
        if subprocess.run(probe, capture_output=True).returncode:
            raise ValueError(f"Default locale is unavailable: {default_locale}")

    locale_conf = Path("/etc/locale.conf")
    lines = locale_conf.read_text().splitlines() if locale_conf.exists() else []
    settings = [line for line in lines if not line.startswith("LANG=")]
    settings.append(f"LANG={default_locale}")
    locale_conf.write_text("\n".join(settings) + "\n")
    locale_conf.chmod(0o644)


def configure_system_settings(timezone: str, default_locale: str, hostname: str) -> None:
    """Set the timezone, default locale, and static hostname inside the target."""
    zoneinfo = Path("/usr/share/zoneinfo")
    zone = zoneinfo / timezone
    if not zone.resolve().is_relative_to(zoneinfo) or not zone.is_file():
        raise ValueError(f"Unknown timezone: {timezone}")
    subprocess.run(["ln", "-sfnT", "--", str(zone), "/etc/localtime"], check=True)
    configure_locale(default_locale)

    hostname_file = Path("/etc/hostname")
    hostname_file.write_text(f"{hostname}\n")
    hostname_file.chmod(0o644)


def configure_accounts(username: str, root_hash: str, user_hash: str) -> None:
    """Create or update the regular user and apply both configured password hashes."""
    # the linux utmp username field holds up to 32 bytes
    if username == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", username):
        raise ValueError("Invalid regular username in user.name")
    # sha512crypt uses $6$, a salt of up to 16 characters, and an 86-character checksum
    for account, password_hash in (("root", root_hash), ("user", user_hash)):
        if not re.fullmatch(r"\$6\$[./a-zA-Z0-9]{1,16}\$[./a-zA-Z0-9]{86}", password_hash):
            raise ValueError(f"Invalid format for password hash")

    try:
        user = pwd.getpwnam(username)
    except KeyError:
        subprocess.run(["useradd", "-m", "-s", "/bin/bash", "-G", "wheel", "--", username], check=True)
    else:
        subprocess.run(["usermod", "-s", "/bin/bash", "-aG", "wheel", "--", username], check=True)
        if not Path(user.pw_dir).exists():
            subprocess.run(
                ["install", "-d", "-m", "0700", "-o", str(user.pw_uid), "-g", str(user.pw_gid),
                 "--", user.pw_dir],
                check=True,
            )

    subprocess.run(
        ["chpasswd", "-e"], input=f"root:{root_hash}\n{username}:{user_hash}\n", text=True, check=True,
    )


def configure_sudo(username: str) -> None:
    """Validate and install the wheel policy and the user's passwordless pacman rule."""
    destination = Path("/etc/sudoers.d/10-wheel")
    # the last matching rule determines whether sudo requires a password
    policy = f"%wheel ALL=(ALL:ALL) PASSWD: ALL\n{username} ALL=(root) NOPASSWD: /usr/bin/pacman\n"
    with tempfile.TemporaryDirectory(prefix=".10-wheel.", dir=destination.parent) as staging_dir:
        staged = Path(staging_dir) / destination.name
        staged.write_text(policy)
        staged.chmod(0o440)
        subprocess.run(["visudo", "-cf", str(staged)], check=True)
        staged.replace(destination)
    subprocess.run(["visudo", "-c"], check=True)


def install_packages(username: str) -> list[str]:
    """Install pacman, AUR, and pipx packages and return failed AUR package names."""
    with (REPO / "packages.toml").open("rb") as packages_file:
        packages = tomllib.load(packages_file)["packages"]

    pipx_packages = packages.get("pipx", [])
    official = ["git", "openssh", *packages["pacman"]]
    if pipx_packages:
        official.append("python-pipx")
    official = list(dict.fromkeys(official))
    subprocess.run(["pacman", "-S", "--needed", "--noconfirm", "--", *official], check=True)

    home = Path(pwd.getpwnam(username).pw_dir)
    as_user = ["runuser", "-u", username, "--"]
    failed = install_aur_packages(packages["yay"], as_user, home)
    for package in pipx_packages:
        subprocess.run([*as_user, "pipx", "install", "--", package], cwd=home, check=True)
    return failed


def install_aur_packages(packages: list[str], as_user: list[str], home: Path) -> list[str]:
    """Build yay if needed and return the names of any AUR packages that fail to install."""
    if not packages:
        return []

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
    for package in packages:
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


def install_dotfiles(username: str, settings: dict) -> None:
    """Clone the configured checkout and run its install command as the regular user."""
    repository = settings.get("repository", "").strip()
    if not repository:
        return

    home = Path(pwd.getpwnam(username).pw_dir)
    configured_path = settings["destination"]
    destination = home / configured_path.removeprefix("~/")
    as_user = ["runuser", "-u", username, "--"]
    subprocess.run(
        [*as_user, "git", "clone", "--no-recurse-submodules", "--", repository, str(destination)],
        cwd=home,
        check=True,
    )

    subprocess.run([*as_user, "bash", "-c", settings["install_command"]], cwd=destination, check=True)


def main() -> int:
    """Configure the system, install packages, and apply optional dotfiles."""
    parser = argparse.ArgumentParser(description=__doc__)
    package_mode = parser.add_mutually_exclusive_group()
    package_mode.add_argument("--install-packages", dest="install_packages", action="store_true")
    package_mode.add_argument("--skip-packages", dest="install_packages", action="store_false")
    parser.set_defaults(install_packages=True)
    args = parser.parse_args()

    try:
        config = read_target_config()
        system = config["system"]

        configure_system_settings(system["timezone"], system["default_locale"], system["hostname"])
        username = config["user"]["name"]

        configure_accounts(username, config["root"]["password_hash"], config["user"]["password_hash"])
        configure_sudo(username)

        failed_packages = []
        if args.install_packages:
            failed_packages = install_packages(username)

        try:
            configure_ssh_key(username)
            enable_boot_services()
            install_dotfiles(username, config.get("dotfiles", {}))
        finally:
            if failed_packages:
                print(f"AUR packages that failed to install: {', '.join(failed_packages)}", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        return error.returncode if error.returncode > 0 else 128 - error.returncode
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
