# read, plan, write and verify disk layouts
# the proposed gpt layout assumes the entire disk is available
# root gets the remaining space with no minimum size check for the selected packages

import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from scripts.disk_types import MIB, DiskMarkup, Partition
from scripts.validators import NonNegativeInt, PositiveInt, validate_call

GPT_TYPES = {"FAT32": "uefi", "ext4": "linux"}
"""sfdisk type aliases for the efi system and linux filesystem partitions"""


def read_lsblk_disk_info(device: str) -> dict[str, Any]:
    """return the lsblk record for a whole disk

    :param device: device path or symlink such as /dev/disk/by-id/...
    :return: disk attributes with sizes in bytes and an optional children list
    :raises ValueError: if the path does not identify a whole disk

    example for a 32 gib disk with two unmounted partitions::

        disk = read_lsblk_disk_info("/dev/sda")
        disk["size"]  # 34359738368
        [p["path"] for p in disk.get("children", [])]  # ["/dev/sda1", "/dev/sda2"]
    """
    result = subprocess.run(
        [
            "lsblk",
            "--tree",
            "--json",
            "--bytes",
            "--output",
            "PATH,TYPE,SIZE,RO,MOUNTPOINTS,MODEL,SERIAL,FSTYPE,FSVER,LABEL,PARTN",
        ],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    path = str(Path(device).resolve())
    for disk in json.loads(result.stdout)["blockdevices"]:
        if disk["path"] == path and disk["type"] == "disk":
            return disk
    raise ValueError(f"{device} is not an available whole disk")


def ensure_disk_safe_to_repartition(disk: dict[str, Any]) -> None:
    """check whether a disk and its partitions are safe to repartition

    :param disk: a whole disk record from lsblk, possibly with child partitions
    :raises ValueError: if the disk or a partition is read-only, mounted, active
        swap, suspected installation media or has active device dependencies

    example of a mounted partition disqualifying the entire disk::

        disk = {
            "path": "/dev/sda", "ro": False, "mountpoints": [None],
            "fstype": None, "label": None,
            "children": [{"path": "/dev/sda1", "ro": False, "mountpoints": ["/"]}],
        }
        ensure_disk_safe_to_repartition(disk)  # raises ValueError for /dev/sda1
    """
    for node in [disk, *disk.get("children", [])]:
        path = node["path"]
        if node["ro"]:
            raise ValueError(f"{path} is read-only")
        if any(node["mountpoints"]):
            raise ValueError(f"{path} is mounted or active swap: {node['mountpoints']}")
        if node["fstype"] == "iso9660" or (node["label"] or "").startswith("ARCH_"):
            raise ValueError(f"{path} appears to contain installation media")
        if node is not disk and (node["type"] != "part" or node.get("children")):
            raise ValueError(f"{path} has active device dependencies")


def read_disk_markup(device: str) -> DiskMarkup:
    """read the current partition layout

    :param device: path or symlink to a whole disk, e.g. /dev/sda
    """
    return markup_from_lsblk(read_lsblk_disk_info(device))


def markup_from_lsblk(disk: dict[str, Any]) -> DiskMarkup:
    """convert a whole disk record from lsblk into DiskMarkup record"""
    partitions = []
    for child in disk.get("children", []):
        # lsblk also lists dependent devices such as dm-crypt mappings and lvm volumes
        if child["type"] != "part":
            continue
        filesystem = child["fstype"]
        if filesystem == "vfat" and child.get("fsver"):
            filesystem = child["fsver"]
        mount = None
        for path in child["mountpoints"]:
            if path and path != "[SWAP]":
                mount = path
                break
        partitions.append(
            Partition(
                name=child["path"],
                partn=child["partn"],
                size_bytes=child["size"],
                filesystem=filesystem,
                mount_point=mount,
            )
        )
    return DiskMarkup(
        device=disk["path"],
        size_mib=disk["size"] // MIB,
        model=disk["model"],
        serial=disk["serial"],
        partitions=partitions,
    )


@validate_call
def make_disk_markup(
    device: str,
    boot_mib: PositiveInt,
    swap_mib: NonNegativeInt,
    uefi: bool,
) -> DiskMarkup:
    """plan a replacement gpt layout using the resolved whole disk path"""
    if not uefi:
        raise NotImplementedError("BIOS installation is not supported yet")
    if swap_mib:
        raise NotImplementedError("Swap partitions are not supported yet")

    disk = read_lsblk_disk_info(device)
    path = disk["path"]
    size_mib = disk["size"] // MIB
    # reserve one mib at each end for gpt metadata and alignment
    root_mib = size_mib - boot_mib - 2
    if root_mib <= 0:
        raise ValueError("No space left for the root partition")

    # linux inserts a separator for names ending in a digit, e.g. nvme0n1p1
    prefix = path + ("p" if path[-1].isdigit() else "")
    return DiskMarkup(
        device=path,
        size_mib=size_mib,
        model=disk["model"],
        serial=disk["serial"],
        partitions=[
            Partition(f"{prefix}1", 1, boot_mib * MIB, "FAT32", "/boot/efi"),
            Partition(f"{prefix}2", 2, root_mib * MIB, "ext4", "/"),
        ],
    )


def markup_to_sfdisk_script(markup: DiskMarkup) -> str:
    """render the markup as sfdisk input ordered by partition number"""
    lines = ["label: gpt", ""]
    for part in markup.partitions:
        size_mib, remainder = divmod(part.size_bytes, MIB)
        if remainder:
            raise ValueError(f"Partition size must be a whole number of MiB for {part.name}")
        lines.append(f"size={size_mib}MiB, type={GPT_TYPES[part.filesystem]}")
    return "\n".join(lines) + "\n"


def verify_partitions(
    actual: list[Partition],
    expected: list[Partition],
    *,
    check_filesystem: bool,
    check_mount_point: bool,
) -> None:
    """compare partitions by number regardless of lsblk order

    :param check_filesystem: also compare filesystem types
    :param check_mount_point: also compare mount paths
    """
    if len(actual) != len(expected):
        raise ValueError("Unexpected partition count")

    devices = {part.partn: part for part in actual}
    for part in expected:
        if part.partn not in devices:
            raise ValueError(f"Missing partition {part.partn}")
        device = devices[part.partn]
        if device.name != part.name:
            raise ValueError(f"Expected {part.name}, found {device.name}")
        if device.size_bytes != part.size_bytes:
            raise ValueError(f"Unexpected size for {part.name}")
        if check_filesystem and device.filesystem != part.filesystem:
            raise ValueError(f"Unexpected filesystem for {part.name}")
        if check_mount_point and device.mount_point != part.mount_point:
            raise ValueError(f"Unexpected mount point for {part.name}")


def partition_disk(markup: DiskMarkup) -> None:
    """write the desired gpt and verify the partitions reported by the kernel"""
    if os.geteuid() != 0:
        raise PermissionError("Partitioning requires root privileges.")
    
    archiso = Path("/run/archiso")
    if not any((archiso / name).is_mount() for name in ("bootmnt", "airootfs")):
        raise PermissionError("Expected an Arch live mount at /run/archiso/bootmnt or /run/archiso/airootfs.")

    ensure_disk_safe_to_repartition(read_lsblk_disk_info(markup.device))

    subprocess.run(
        ["sfdisk", "--lock=nonblock", "--wipe=always", "--wipe-partitions=always", markup.device],
        input=markup_to_sfdisk_script(markup),
        stdout=sys.stderr,
        text=True,
        check=True,
    )
    subprocess.run(["udevadm", "settle"], check=True)
    disk = read_lsblk_disk_info(markup.device)
    ensure_disk_safe_to_repartition(disk)
    actual = markup_from_lsblk(disk)
    verify_partitions(
        actual.partitions, markup.partitions, check_filesystem=False, check_mount_point=False
    )


def format_partitions(markup: DiskMarkup) -> None:
    """format the verified partitions and check the filesystems reported by lsblk"""
    # force fat32 because mkfs.fat may select a smaller fat variant automatically
    commands = {"FAT32": ["mkfs.fat", "-F", "32"], "ext4": ["mkfs.ext4"]}
    for part in markup.partitions:
        subprocess.run([*commands[part.filesystem], part.name], check=True)

    # wait for udev to refresh the filesystem metadata used by lsblk
    subprocess.run(["udevadm", "settle"], check=True)
    actual = read_disk_markup(markup.device)
    verify_partitions(
        actual.partitions, markup.partitions, check_filesystem=True, check_mount_point=False
    )


def mount_partitions(markup: DiskMarkup) -> None:
    """mount the target system under /mnt and verify its live environment paths"""
    expected = []
    # mount parents first so --mkdir creates child directories on the target filesystem
    for part in sorted(markup.partitions, key=lambda part: part.mount_point or ""):
        if part.mount_point is None:
            expected.append(part)
            continue
        target = Path("/mnt") / Path(part.mount_point).relative_to("/")
        subprocess.run(["mount", "--mkdir", part.name, str(target)], check=True)
        expected.append(replace(part, mount_point=str(target)))

    actual = read_disk_markup(markup.device)
    verify_partitions(
        actual.partitions, expected, check_filesystem=True, check_mount_point=True
    )
