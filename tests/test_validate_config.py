# verify that invalid installer settings identify the field that needs correction

from pathlib import Path
import tomllib

import pytest

from scripts.validate_config import validate_config


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("disk", "device", "/dev/CHANGE_ME"),
        ("disk", "boot_size_mib", True),
        ("disk", "swap_size_mib", -1),
        ("system", "hostname", "a" * 64),
        ("system", "additional_locales", [" "]),
        ("user", "name", "root"),
        ("root", "password_hash", "CHANGE_ME"),
        ("dotfiles", "install_command", ""),
    ],
)
def test_rejects_invalid_config_field(section: str, field: str, value: object) -> None:
    """Reject a single invalid field in an otherwise valid installation config."""
    config_path = Path(__file__).parent / "assets/config.toml"
    config = tomllib.loads(config_path.read_text())
    validate_config(config)
    config[section][field] = value

    with pytest.raises(ValueError, match=rf"{section}\.{field}"):
        validate_config(config)
