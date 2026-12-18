"""Verify the configured Arch system inside the disposable Podman container."""

import grp
import os
from pathlib import Path
import pwd
import subprocess
import tomllib


def checked_output(*command: str) -> str:
    """Return stripped command output or raise CalledProcessError on a nonzero exit."""
    return subprocess.check_output(command, text=True).rstrip()


def main() -> None:
    """Check the installed packages, system settings, accounts, SSH keys, and services."""
    config = tomllib.loads(Path(os.environ["ARCH_INSTALLER_CONFIG"]).read_text())
    packages = tomllib.loads(Path("packages.toml").read_text())["packages"]
    system = config["system"]
    user = pwd.getpwnam(config["user"]["name"])
    home = Path(user.pw_dir)
    as_user = ("runuser", "-u", user.pw_name, "--")

    checked_output("pacman", "-Q", "base", "base-devel", "sudo", "linux", "linux-firmware",
           "grub", "efibootmgr", "ansible-core", "python")

    # compare timezone abbreviations and utc offsets in winter and summer
    for instant in ("2025-01-15T12:00:00Z", "2025-07-15T12:00:00Z"):
        date = ("date", "-d", instant, "+%Z %:z")
        assert checked_output(*date) == checked_output("env", f"TZ={system['timezone']}", *date), instant
    locale = system["default_locale"]
    assert checked_output("bash", "-ec", 'source /etc/locale.conf; printf "%s" "$LANG"') == locale
    assert checked_output("env", f"LC_ALL={locale}", "locale", "charmap") == "UTF-8"
    assert Path("/etc/hostname").read_text().rstrip() == system["hostname"]

    assert user.pw_shell == "/bin/bash"
    assert home == Path("/home") / user.pw_name and home.is_dir()
    assert home.stat().st_uid == user.pw_uid
    assert grp.getgrnam("wheel").gr_gid in os.getgrouplist(user.pw_name, user.pw_gid)
    for account, settings in (("root", config["root"]), (user.pw_name, config["user"])):
        assert checked_output("getent", "shadow", account).split(":")[1] == settings["password_hash"], account

    # -k discards cached credentials
    # -n fail if passowrd is required to run this command
    checked_output(*as_user, "sudo", "-kn", "/usr/bin/pacman", "-Q", "sudo")
    denied = subprocess.run(
        [*as_user, "sudo", "-kn", "/usr/bin/id", "-u"], capture_output=True, check=False,
    )
    assert denied.returncode != 0, "sudo allowed id without a password"
    authenticated = subprocess.run(
        # -S reads password from stdin
        [*as_user, "sudo", "-kS", "/usr/bin/id", "-u"],
        input="testpassword\n", capture_output=True, text=True, check=True,
    )
    assert authenticated.stdout.strip() == "0"

    checked_output("pacman", "-Q", "--", "yay", *packages["pacman"])
    checked_output(*as_user, "yay", "--version")
    checked_output("pacman", "-Qm", "--", *packages["yay"])

    ssh_dir = home / ".ssh"
    for name in ("id_ed25519", "id_ed25519.pub"):
        assert (ssh_dir / name).is_file(), f"missing SSH key file: {name}"

    for service in ("NetworkManager.service", "systemd-resolved.service", "systemd-timesyncd.service"):
        assert checked_output("systemctl", "--root=/", "is-enabled", service) == "enabled", service

    print("Podman verification passed")


if __name__ == "__main__":
    main()
