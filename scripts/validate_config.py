"""Validate the installer TOML files."""

from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib


def is_nonempty_string(value: object) -> bool:
    """Check that a value is a string with at least one non-whitespace character."""
    return isinstance(value, str) and bool(value.strip())


def read_table(document: dict, name: str) -> dict:
    """Return a required TOML table or identify the missing or invalid section."""
    table = document.get(name)
    if not isinstance(table, dict):
        raise ValueError(f"[{name}] must be a TOML table")
    return table


def validate_config(config: dict) -> None:
    """Check the machine settings before using them to prepare the target disk."""
    disk = read_table(config, "disk")
    device = disk.get("device")
    if not isinstance(device, str) or not re.fullmatch(r"/dev/\S+", device) or "CHANGE_ME" in device:
        raise ValueError("disk.device must name a whole device under /dev/")
    boot_size = disk.get("boot_size_mib")
    if type(boot_size) is not int or boot_size <= 0:
        raise ValueError("disk.boot_size_mib must be a positive integer")
    swap_size = disk.get("swap_size_mib")
    if type(swap_size) is not int or swap_size < 0:
        raise ValueError("disk.swap_size_mib must be a nonnegative integer")

    system = read_table(config, "system")
    hostname = system.get("hostname")
    # rfc 1035 section 2.3.4 limits dns labels to 63 bytes; hyphens may only appear inside the label
    if not isinstance(hostname, str) or not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?", hostname):
        raise ValueError("system.hostname must be a valid DNS label of at most 63 characters")
    for field in ("default_locale", "timezone"):
        if not is_nonempty_string(system.get(field)):
            raise ValueError(f"system.{field} must be a nonempty string")
    additional = system.get("additional_locales")
    if not isinstance(additional, list) or not all(map(is_nonempty_string, additional)):
        raise ValueError("system.additional_locales must be a list of nonempty strings")

    user = read_table(config, "user")
    username = user.get("name")
    # the linux utmp username field holds up to 32 bytes
    if not isinstance(username, str) or username == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", username):
        raise ValueError("user.name must be a valid regular username of at most 32 characters")
    # sha512crypt uses $6$, a salt of up to 16 characters, and an 86-character checksum
    for account in ("root", "user"):
        password_hash = read_table(config, account).get("password_hash")
        if not isinstance(password_hash, str) or not re.fullmatch(r"\$6\$[./a-zA-Z0-9]{1,16}\$[./a-zA-Z0-9]{86}", password_hash):
            raise ValueError(f"Set {account}.password_hash to the output of openssl passwd -6")

    dotfiles = read_table(config, "dotfiles")
    repository = dotfiles.get("repository")
    if not isinstance(repository, str):
        raise ValueError("dotfiles.repository must be a string; leave it empty to skip dotfiles")
    if not repository.strip():
        return
    if not is_nonempty_string(dotfiles.get("destination")):
        raise ValueError("dotfiles.destination must be a nonempty string")


def load_validated_config() -> tuple[dict, dict[str, list[str]]]:
    """Load and validate machine settings and package lists from the repository root."""
    config = tomllib.loads(Path("config.toml").read_text())
    validate_config(config)
    packages = read_table(tomllib.loads(Path("packages.toml").read_text()), "packages")
    for manager in ("pacman", "yay", "pipx"):
        if manager == "pipx" and manager not in packages:
            continue
        names = packages.get(manager)
        if not isinstance(names, list) or not all(map(is_nonempty_string, names)):
            raise ValueError(f"packages.{manager} must be a list of nonempty strings")
    return config, packages


def verify_official_packages(names: list[str]) -> None:
    """Check package and group names against fresh pacman repository metadata."""
    if not names:
        return

    # refresh repository metadata without changing the live system's package database
    with TemporaryDirectory(prefix="arch-package-check-", dir="/run") as db_path:
        # let pacman's unprivileged download user reach the sync subdirectory
        Path(db_path).chmod(0o755)
        pacman = ["pacman", "--dbpath", db_path, "--logfile", "/dev/null"]
        try:
            # sync packages; downloads master package database for each repository,
            # i.e. these files: /var/lib/pacman/sync/{core,extra}.db
            subprocess.run([*pacman, "-Sy"], check=True)

            # list packages (-l) and groups (-g) in these databases
            packages = subprocess.check_output([*pacman, "-Sl"], text=True)
            groups = subprocess.check_output([*pacman, "-Sg"], text=True)
        except subprocess.CalledProcessError as error:
            raise ValueError("Could not read pacman repository metadata to verify official packages") from error

    available = set(groups.splitlines())
    for line in packages.splitlines():
        _, name, *_ = line.split()
        available.add(name)
    missing = sorted(set(names) - available)
    if missing:
        raise ValueError(f"Not found in pacman repositories: {', '.join(missing)}")


if __name__ == "__main__":
    try:
        load_validated_config()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
