# verify partitioning, formatting and mounting against the desired disk layout

import subprocess
from dataclasses import replace
from unittest.mock import Mock, call

import pytest

from scripts.disk_utils import (
    format_partitions,
    make_disk_markup,
    markup_to_sfdisk_script,
    mount_partitions,
    read_disk_markup,
    verify_partitions,
)
from scripts.disk_types import MIB, DiskMarkup


@pytest.fixture
def markup(lsblk: dict) -> DiskMarkup:
    """calculate the layout before any partitions appear in lsblk"""
    lsblk.update(path="/dev/sda", size=4096 * MIB)
    return make_disk_markup(lsblk["path"], boot_mib=1024, swap_mib=0, uefi=True)


@pytest.fixture
def written_disk(markup: DiskMarkup, lsblk: dict) -> dict:
    """simulate the partition table reported after sfdisk completes"""
    # reverse the order to catch accidental reliance on lsblk output order
    lsblk["children"] = [
        dict(lsblk, type="part", path=part.name, size=part.size_bytes, partn=part.partn)
        for part in reversed(markup.partitions)
    ]
    return lsblk


def test_markup_to_sfdisk_script(markup: DiskMarkup) -> None:
    """verify the partition sizes and gpt type aliases passed to sfdisk"""
    assert [part.name for part in markup.partitions] == ["/dev/sda1", "/dev/sda2"]
    assert markup_to_sfdisk_script(markup) == (
        "label: gpt\n\nsize=1024MiB, type=uefi\nsize=3070MiB, type=linux\n"
    )


def test_matches_by_partition_number(markup: DiskMarkup, written_disk: dict) -> None:
    """accept unformatted partitions in reverse order after partitioning"""
    # note: 'written_disk' fixture has reverse order
    actual = read_disk_markup(markup.device)
    verify_partitions(
        actual.partitions, markup.partitions, check_filesystem=False, check_mount_point=False
    )


def test_rejects_size_mismatch(markup: DiskMarkup, written_disk: dict) -> None:
    """reject a size mismatch even if both sizes round down to the same mib"""
    written_disk["children"][0]["size"] += 512
    actual = read_disk_markup(markup.device)
    with pytest.raises(ValueError, match="Unexpected size for /dev/sda2"):
        verify_partitions(
            actual.partitions, markup.partitions, check_filesystem=False, check_mount_point=False
        )


def test_optional_checks(markup: DiskMarkup) -> None:
    """check filesystem and mount point independently of each other"""
    expected = markup.partitions
    unmounted = [replace(part, mount_point=None) for part in expected]
    verify_partitions(unmounted, expected, check_filesystem=True, check_mount_point=False)
    with pytest.raises(ValueError, match="Unexpected mount point"):
        verify_partitions(unmounted, expected, check_filesystem=False, check_mount_point=True)

    wrong_fs = [replace(part, filesystem="xfs") for part in expected]
    verify_partitions(wrong_fs, expected, check_filesystem=False, check_mount_point=True)
    with pytest.raises(ValueError, match="Unexpected filesystem"):
        verify_partitions(wrong_fs, expected, check_filesystem=True, check_mount_point=False)


@pytest.fixture
def commands(lsblk: dict, monkeypatch: pytest.MonkeyPatch) -> Mock:
    """record disk commands while letting the lsblk fixture report the simulated disk"""
    lsblk_run = subprocess.run

    def run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
        """return the simulated disk only for lsblk"""
        if args[0] == "lsblk":
            return lsblk_run(args, **kwargs)
        return subprocess.CompletedProcess(args, 0)

    mock = Mock(side_effect=run)
    monkeypatch.setattr(subprocess, "run", mock)
    return mock


def test_format_partitions(markup: DiskMarkup, written_disk: dict, commands: Mock) -> None:
    """format each device according to its filesystem and verify the result"""
    root, efi = written_disk["children"]
    efi.update(fstype="vfat", fsver="FAT32")
    root.update(fstype="ext4")

    format_partitions(markup)
    assert commands.call_args_list[:3] == [
        call(["mkfs.fat", "-F", "32", "/dev/sda1"], check=True),
        call(["mkfs.ext4", "/dev/sda2"], check=True),
        call(["udevadm", "settle"], check=True),
    ]

    # check case when mkfs.ext4 reports success but lsblk still sees no filesystem on /dev/sda2
    root.update(fstype=None)
    with pytest.raises(ValueError, match="Unexpected filesystem for /dev/sda2"):
        format_partitions(markup)


def test_mount_partitions(markup: DiskMarkup, written_disk: dict, commands: Mock) -> None:
    """mount root before efi and reject an unexpected mount path reported by lsblk"""
    root, efi = written_disk["children"]
    root.update(fstype="ext4", mountpoints=["/mnt"])
    efi.update(fstype="vfat", fsver="FAT32", mountpoints=["/mnt/boot/efi"])

    mount_partitions(markup)
    assert commands.call_args_list[:2] == [
        call(["mount", "--mkdir", "/dev/sda2", "/mnt"], check=True),
        call(["mount", "--mkdir", "/dev/sda1", "/mnt/boot/efi"], check=True),
    ]

    # check case when mount succeeds but lsblk shows /dev/sda1 at /boot/efi instead of /mnt/boot/efi
    efi.update(mountpoints=["/boot/efi"])
    with pytest.raises(ValueError, match="Unexpected mount point for /dev/sda1"):
        mount_partitions(markup)
