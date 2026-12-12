# read-only check of the target disk before installation
# the proposed gpt layout assumes the entire disk is available
# root gets the remaining space with no minimum size check for the selected packages

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Self

MIB = 1024**2


@dataclass
class BlockDevice:
    path: str
    type: str
    size: int
    ro: bool
    mountpoints: list[str | None]
    model: str | None = None
    serial: str | None = None
    fstype: str | None = None
    label: str | None = None
    children: list[Self] = field(default_factory=list)

    @classmethod
    def from_lsblk(cls, data: dict[str, Any]) -> Self:
        fields = data.copy()
        children = fields.pop("children", [])
        return cls(**fields, children=[cls.from_lsblk(child) for child in children])


@dataclass(frozen=True)
class Partition:
    name: str
    filesystem: Literal["FAT32", "ext4", "swap", "unformatted"]
    size_mib: int


def inspect_disk(device: str) -> BlockDevice:
    result = subprocess.run(
        [
            "lsblk",
            "--tree",
            "--json",
            "--bytes",
            "--output",
            "PATH,TYPE,SIZE,RO,MOUNTPOINTS,MODEL,SERIAL,FSTYPE,LABEL",
        ],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    path = str(Path(device).resolve())
    for disk in json.loads(result.stdout)["blockdevices"]:
        if disk["path"] == path and disk["type"] == "disk":
            return BlockDevice.from_lsblk(disk)
    raise ValueError(f"{device} is not an available whole disk")


def check_disk(disk: BlockDevice) -> None:
    for node in [disk, *disk.children]:
        path = node.path
        if node.ro:
            raise ValueError(f"{path} is read-only")
        if any(node.mountpoints):
            raise ValueError(f"{path} is mounted or active swap: {node.mountpoints}")
        if node.fstype == "iso9660" or (node.label or "").startswith("ARCH_"):
            raise ValueError(f"{path} appears to contain installation media")
        if node is not disk and (node.type != "part" or node.children):
            raise ValueError(f"{path} has active device dependencies")


def layout(size_mib: int, boot_mib: int, swap_mib: int, uefi: bool) -> list[Partition]:
    partitions = []
    if uefi:
        partitions.append(Partition("/boot/efi", "FAT32", boot_mib))
    else:
        partitions.append(Partition("BIOS boot", "unformatted", 1))
        partitions.append(Partition("/boot", "ext4", boot_mib))
    if swap_mib:
        partitions.append(Partition("swap", "swap", swap_mib))

    # reserve one mib at each end for gpt metadata and alignment
    root_mib = size_mib - 2 - sum(part.size_mib for part in partitions)
    if root_mib <= 0:
        raise ValueError("No space left for the root partition")
    return partitions + [Partition("/", "ext4", root_mib)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("device")
    parser.add_argument("boot_mib", type=int)
    parser.add_argument("swap_mib", type=int)
    args = parser.parse_args()

    disk = inspect_disk(args.device)
    check_disk(disk)
    uefi = Path("/sys/firmware/efi").is_dir()
    size = disk.size // MIB
    partitions = layout(size, args.boot_mib, args.swap_mib, uefi)

    print(f"{disk.path} ({size} MiB), model {disk.model}, serial {disk.serial}")
    for part in disk.children:
        print(f"Existing {part.path} ({part.size // MIB} MiB)")
    print(f"Proposed GPT layout for {'UEFI' if uefi else 'BIOS'}")
    for number, partition in enumerate(partitions, 1):
        fs = partition.filesystem
        label = partition.name if fs == "swap" else f"{partition.name} ({fs})"
        print(f"{number}. {label} - {partition.size_mib} MiB")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
