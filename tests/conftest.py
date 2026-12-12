# share the simulated lsblk command across disk tests

import json
from subprocess import CompletedProcess

import pytest


@pytest.fixture
def lsblk(monkeypatch: pytest.MonkeyPatch) -> dict:
    """return a writable disk record for each device fixture to populate"""
    disk = {
        "type": "disk",
        "model": None,
        "serial": None,
        "ro": False,
        "mountpoints": [None],
        "fstype": None,
        "label": None,
    }

    def run(args, **kwargs) -> CompletedProcess[str]:
        """serialize the current disk state on each inspection"""
        assert args[0] == "lsblk"
        return CompletedProcess(args, 0, stdout=json.dumps({"blockdevices": [disk]}))

    monkeypatch.setattr("scripts.disk_utils.subprocess.run", run)
    return disk
