# exercise disk selection with simulated lsblk output so tests never depend on host disks

import pytest

from scripts.disk_utils import (
    ensure_disk_safe_to_repartition,
    make_disk_markup,
    read_disk_markup,
    read_lsblk_disk_info,
)
from scripts.disk_types import MIB, Partition


@pytest.fixture
def nvme_disk(lsblk: dict) -> dict:
    """simulate an nvme disk with one unmounted partition"""
    lsblk.update(path="/dev/nvme0n1", size=32 * 1024**3, model="test", serial="1234")
    lsblk["children"] = [dict(lsblk, path="/dev/nvme0n1p1", type="part", size=1024**3, partn=1)]
    return lsblk


@pytest.fixture
def sata_disk(lsblk: dict) -> dict:
    """simulate a blank sata disk"""
    lsblk.update(path="/dev/sda", size=32 * 1024**3)
    return lsblk


def test_accepts_unused_disk_with_unmounted_partition(nvme_disk: dict) -> None:
    """read the existing unmounted partition without adding proposed partitions"""
    markup = read_disk_markup(nvme_disk["path"])
    assert markup.device == nvme_disk["path"]
    assert markup.size_mib == 32768
    assert markup.model == nvme_disk["model"]
    assert markup.serial == nvme_disk["serial"]
    assert markup.partitions == [Partition("/dev/nvme0n1p1", 1, 1024 * MIB, None, None)]


def test_read_mounted_efi_partition(nvme_disk: dict) -> None:
    """preview both layouts even when the efi partition is mounted"""
    nvme_disk["children"][0].update(fstype="vfat", fsver="FAT32", mountpoints=["/boot/efi"])
    markup = read_disk_markup(nvme_disk["path"])
    assert markup.partitions == [Partition("/dev/nvme0n1p1", 1, 1024 * MIB, "FAT32", "/boot/efi")]
    desired = make_disk_markup(nvme_disk["path"], 512, 0, True)
    assert "1. /boot/efi (FAT32) - 1024 MiB" in str(markup)
    assert "1. /boot/efi (FAT32) - 512 MiB" in str(desired)


@pytest.mark.usefixtures("nvme_disk")
@pytest.mark.parametrize("device", ["/dev/missing", "/dev/nvme0n1p1"])
def test_rejects_missing_disk_or_partition(device) -> None:
    with pytest.raises(ValueError, match="not an available whole disk"):
        read_lsblk_disk_info(device)


@pytest.mark.parametrize(
    ("attributes", "reason"),
    [
        ({"mountpoints": ["/mnt"]}, "is mounted"),
        ({"ro": True}, "read-only"),
    ],
)
def test_rejects_unsafe_disk(nvme_disk, attributes, reason) -> None:
    nvme_disk.update(attributes)
    with pytest.raises(ValueError, match=reason):
        ensure_disk_safe_to_repartition(nvme_disk)


@pytest.mark.parametrize(
    ("attributes", "reason"),
    [
        ({"mountpoints": ["/mnt"]}, "is mounted"),
        ({"mountpoints": ["[SWAP]"]}, "active swap"),
        ({"fstype": "iso9660"}, "installation media"),
        ({"label": "ARCH_202612"}, "installation media"),
        # an open dm-crypt mapping keeps the partition in use even when unmounted
        (
            {"children": [{"type": "crypt"}]},
            "active device dependencies",
        ),
    ],
)
def test_rejects_unsafe_partition(nvme_disk, attributes, reason) -> None:
    # an unsafe partition must disqualify the entire disk
    nvme_disk["children"][0].update(attributes)
    with pytest.raises(ValueError, match=reason):
        ensure_disk_safe_to_repartition(nvme_disk)


def test_rejects_layout_without_space_for_root(nvme_disk: dict) -> None:
    nvme_disk["size"] = 1026 * MIB
    with pytest.raises(ValueError, match="No space left"):
        make_disk_markup(nvme_disk["path"], boot_mib=1024, swap_mib=0, uefi=True)


def test_nvme_markup(nvme_disk: dict) -> None:
    nvme_disk.pop("children")
    markup = make_disk_markup(nvme_disk["path"], boot_mib=1024, swap_mib=0, uefi=True)
    assert markup.partitions == [
        Partition("/dev/nvme0n1p1", 1, 1024 * MIB, "FAT32", "/boot/efi"),
        Partition("/dev/nvme0n1p2", 2, 31742 * MIB, "ext4", "/"),
    ]


def test_sata_markup(sata_disk: dict) -> None:
    """verify that sata partition numbers follow the disk name directly"""
    markup = make_disk_markup(sata_disk["path"], boot_mib=1024, swap_mib=0, uefi=True)
    assert markup.partitions == [
        Partition("/dev/sda1", 1, 1024 * MIB, "FAT32", "/boot/efi"),
        Partition("/dev/sda2", 2, 31742 * MIB, "ext4", "/"),
    ]
