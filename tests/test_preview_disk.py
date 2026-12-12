# exercise disk selection with simulated lsblk output so tests never depend on host disks

import json
from dataclasses import asdict, replace
from subprocess import CompletedProcess

import pytest

from scripts.preview_disk import (
    BlockDevice,
    Partition,
    check_disk,
    inspect_disk,
    layout,
)


@pytest.fixture
def disk() -> BlockDevice:
    # each case gets a fresh disk with one unmounted partition
    partition = BlockDevice("/dev/nvme0n1p1", "part", 1024**3, False, [None])
    return BlockDevice(
        "/dev/nvme0n1", "disk", 32 * 1024**3, False, [None], children=[partition]
    )


@pytest.fixture
def lsblk(monkeypatch: pytest.MonkeyPatch, disk: BlockDevice) -> None:
    def run(args, **kwargs) -> CompletedProcess[str]:
        return CompletedProcess(
            args, 0, stdout=json.dumps({"blockdevices": [asdict(disk)]})
        )

    # inspect_disk receives the simulated json instead of querying the host
    # pytest restores subprocess.run after each test that uses this fixture
    monkeypatch.setattr("scripts.preview_disk.subprocess.run", run)

# 'usefixture' means run it, but don't use its return value as function argument
@pytest.mark.usefixtures("lsblk")
def test_accepts_unused_disk_with_unmounted_partition(disk: BlockDevice) -> None:
    target = inspect_disk(disk.path)
    assert target == disk
    check_disk(target)


@pytest.mark.usefixtures("lsblk")
@pytest.mark.parametrize("device", ["/dev/missing", "/dev/nvme0n1p1"])
def test_rejects_missing_disk_or_partition(device) -> None:
    with pytest.raises(ValueError, match="not an available whole disk"):
        inspect_disk(device)


# check_disk accepts the disk tree directly, so these cases need no lsblk fixture
@pytest.mark.parametrize(
    ("attributes", "reason"),
    [
        ({"mountpoints": ["/mnt"]}, "is mounted"),
        ({"ro": True}, "read-only"),
    ],
)
def test_rejects_unsafe_disk(disk, attributes, reason) -> None:
    with pytest.raises(ValueError, match=reason):
        check_disk(replace(disk, **attributes))


@pytest.mark.parametrize(
    ("attributes", "reason"),
    [
        ({"mountpoints": ["/mnt"]}, "is mounted"),
        ({"mountpoints": ["[SWAP]"]}, "active swap"),
        ({"fstype": "iso9660"}, "installation media"),
        ({"label": "ARCH_202612"}, "installation media"),
        (
            {"children": [BlockDevice("/dev/dm-0", "crypt", 1024**3, False, [None])]},
            "active device dependencies",
        ),
    ],
)
def test_rejects_unsafe_partition(disk, attributes, reason) -> None:
    # an unsafe partition must disqualify the entire disk
    disk.children[0] = replace(disk.children[0], **attributes)
    with pytest.raises(ValueError, match=reason):
        check_disk(disk)


# the first case leaves exactly zero after the esp and gpt reserves
# in the second case only the requested swap pushes the layout over capacity
@pytest.mark.parametrize(("size", "swap"), [(1026, 0), (2048, 1024)])
def test_rejects_layout_without_space_for_root(size, swap) -> None:
    with pytest.raises(ValueError, match="No space left"):
        layout(size, boot_mib=1024, swap_mib=swap, uefi=True)


def test_uefi_layout_with_swap() -> None:
    assert layout(32768, boot_mib=1024, swap_mib=2048, uefi=True) == [
        Partition("/boot/efi", "FAT32", 1024),
        Partition("swap", "swap", 2048),
        Partition("/", "ext4", 29694),
    ]
