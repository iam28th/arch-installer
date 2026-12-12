# describe current and proposed disk layouts

from dataclasses import dataclass

MIB = 1024**2


@dataclass(frozen=True)
class Partition:
    name: str
    partn: int
    size_bytes: int
    # None when lsblk detects no filesystem
    filesystem: str | None
    # None for unmounted partitions and swap
    mount_point: str | None


@dataclass(frozen=True)
class DiskMarkup:
    device: str
    size_mib: int
    # model and serial can each be None if the device does not report them
    model: str | None
    serial: str | None
    partitions: list[Partition]

    def __str__(self) -> str:
        """describe one disk state, including unformatted or unmounted partitions"""
        lines = [
            f"{self.device} ({self.size_mib} MiB), model {self.model}, serial {self.serial}"
        ]
        for part in self.partitions:
            location = part.mount_point or part.name
            filesystem = part.filesystem or "unformatted"
            mib, remainder = divmod(part.size_bytes, MIB)
            size = f"{part.size_bytes} bytes" if remainder else f"{mib} MiB"
            lines.append(f"{part.partn}. {location} ({filesystem}) - {size}")
        return "\n".join(lines)
