"""Print the configured system settings, users, and package lists."""

import sys

from scripts.validate_config import load_validated_config, verify_official_packages


def main() -> None:
    """Print the settings and packages selected for installation."""
    config, packages = load_validated_config()
    verify_official_packages(packages["pacman"])
    system = config["system"]
    print(f"Hostname: {system['hostname']}")
    print(f"Default locale: {system['default_locale']}")
    if (system['additional_locales']):
        print(f"Additional locales: {', '.join(system['additional_locales'])}")
    print(f"Timezone: {system['timezone']}")
    print(f"Users: root, {config['user']['name']}")
    for manager in ("pacman", "yay"):
        print(f"{manager} packages: {', '.join(packages[manager]) or '(none)'}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
