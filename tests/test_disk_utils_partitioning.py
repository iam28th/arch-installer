# test sfdisk input generation and partition table verification against the desired disk markup

from dataclasses import replace

import pytest

from scripts.disk_utils import (
    make_disk_markup,
    markup_to_sfdisk_script,
    read_disk_markup,
    verify_partitions,
)
from scripts.types import MIB, DiskMarkup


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
