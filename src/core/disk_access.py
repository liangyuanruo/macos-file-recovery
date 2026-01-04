"""Low-level disk I/O operations for macOS file recovery."""

import mmap
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from src.utils.logger import logger


class DiskInfo:
    """Information about a disk device."""

    def __init__(
        self,
        device_path: str,
        filesystem: str,
        volume_name: str,
        size_bytes: int,
        mount_point: Optional[str] = None,
    ):
        """
        Initialize disk information.

        Args:
            device_path: Device path (e.g., '/dev/disk2s1')
            filesystem: Filesystem type (e.g., 'APFS', 'HFS+')
            volume_name: Volume name
            size_bytes: Total size in bytes
            mount_point: Mount point if mounted
        """
        self.device_path = device_path
        self.filesystem = filesystem
        self.volume_name = volume_name
        self.size_bytes = size_bytes
        self.mount_point = mount_point
        self.trim_enabled = self._check_trim()

    def _check_trim(self) -> bool:
        """
        Check if TRIM is enabled on this disk.

        Returns:
            True if TRIM is enabled, False otherwise
        """
        try:
            result = subprocess.run(
                ["diskutil", "info", self.device_path],
                capture_output=True,
                text=True,
                check=False,
            )
            return "TRIM Support: Yes" in result.stdout
        except Exception as e:
            logger.warning(f"Could not check TRIM status: {e}")
            return False

    def __repr__(self) -> str:
        """String representation of disk info."""
        return (
            f"DiskInfo(device={self.device_path}, fs={self.filesystem}, "
            f"name={self.volume_name}, size={self.size_bytes}, trim={self.trim_enabled})"
        )


class DiskAccessor:
    """Handles low-level disk I/O operations."""

    def __init__(self, disk_path: str):
        """
        Initialize disk accessor.

        Args:
            disk_path: Path to the disk device or volume
        """
        self.disk_path = disk_path
        self.disk_info = self._get_disk_info()
        self._file_handle: Optional[object] = None
        self._mmap: Optional[mmap.mmap] = None

        if self.disk_info and self.disk_info.trim_enabled:
            logger.warning(
                f"TRIM is enabled on {disk_path}. "
                "Recovery success may be limited for recently deleted files."
            )

    def _get_disk_info(self) -> Optional[DiskInfo]:
        """
        Get detailed information about the disk.

        Returns:
            DiskInfo object or None if disk cannot be accessed
        """
        try:
            # Get disk info using diskutil
            result = subprocess.run(
                ["diskutil", "info", self.disk_path],
                capture_output=True,
                text=True,
                check=False,
            )

            if result.returncode != 0:
                logger.error(f"Cannot get info for disk {self.disk_path}")
                return None

            # Parse diskutil output
            info_lines = result.stdout.split("\n")
            info_dict: Dict[str, str] = {}

            for line in info_lines:
                if ":" in line:
                    key, value = line.split(":", 1)
                    info_dict[key.strip()] = value.strip()

            # Check for FileVault encryption
            filevault = info_dict.get("FileVault", "No").lower().strip()
            if filevault == "yes":
                logger.error(
                    f"\n{'=' * 70}\n"
                    "FILEVAULT ENCRYPTION DETECTED - CANNOT SCAN\n"
                    f"{'=' * 70}\n"
                    "This volume is encrypted with FileVault. Raw disk access to encrypted\n"
                    "volumes is not supported, as the tool would only read encrypted data.\n\n"
                    "This tool is designed for UNENCRYPTED volumes only:\n"
                    "  • External USB drives (without encryption)\n"
                    "  • SD cards and memory cards\n"
                    "  • Unencrypted disk images\n"
                    "  • Secondary volumes that were never encrypted\n\n"
                    "NOTE: Disabling FileVault is NOT recommended for recovery, because:\n"
                    "  • Decryption takes hours, during which TRIM may erase deleted files\n"
                    "  • On SSDs, deleted data is typically TRIMmed within seconds/minutes\n"
                    "  • Disabling FileVault creates significant security risks\n\n"
                    "For FileVault-encrypted volumes, use commercial tools (like Disk Drill)\n"
                    "that work at the filesystem layer instead of raw disk level.\n"
                    f"{'=' * 70}"
                )
                return None

            # Check if volume is sealed (read-only system snapshot)
            sealed = info_dict.get("Sealed", "No").lower().strip()
            readonly = "yes" in info_dict.get("Volume Read-Only", "No").lower()

            if sealed == "yes" or (readonly and "snapshot" in self.disk_path.lower()):
                logger.error(
                    f"\n{'=' * 70}\n"
                    "SEALED SYSTEM VOLUME DETECTED\n"
                    f"{'=' * 70}\n"
                    "This is a sealed macOS system snapshot that cannot be scanned.\n"
                    "System files are on the read-only system volume.\n\n"
                    "User data is stored on the separate Data volume.\n"
                    "The tool should automatically use the Data volume for user paths.\n"
                    f"{'=' * 70}"
                )
                return None

            # Extract relevant information
            filesystem = info_dict.get("Type (Bundle)", info_dict.get("File System Personality", "Unknown"))
            volume_name = info_dict.get("Volume Name", "Unnamed")
            size_str = info_dict.get("Disk Size", "0")
            mount_point = info_dict.get("Mount Point", None)

            # Parse size (format: "500.1 GB (500107862016 Bytes)")
            size_bytes = 0
            if "Bytes" in size_str:
                try:
                    size_bytes = int(size_str.split("(")[1].split()[0])
                except (IndexError, ValueError):
                    logger.warning(f"Could not parse disk size: {size_str}")

            return DiskInfo(
                device_path=self.disk_path,
                filesystem=filesystem,
                volume_name=volume_name,
                size_bytes=size_bytes,
                mount_point=mount_point,
            )

        except Exception as e:
            logger.error(f"Error getting disk info: {e}")
            return None

    def get_raw_device_path(self) -> str:
        """
        Get the raw device path for faster I/O.

        Converts /dev/diskXsY to /dev/rdiskXsY for unbuffered access.

        Returns:
            Raw device path
        """
        if self.disk_path.startswith("/dev/disk"):
            return self.disk_path.replace("/dev/disk", "/dev/rdisk")
        return self.disk_path

    def open_disk(self, readonly: bool = True) -> bool:
        """
        Open the disk for reading.

        Args:
            readonly: If True, open in read-only mode (default: True)

        Returns:
            True if successfully opened, False otherwise
        """
        try:
            raw_device = self.get_raw_device_path()

            # Check if device exists
            if not Path(raw_device).exists():
                logger.error(f"Device does not exist: {raw_device}")
                return False

            mode = "rb" if readonly else "rb+"
            self._file_handle = open(raw_device, mode, buffering=0)
            logger.info(f"Opened disk: {raw_device}")
            return True

        except PermissionError:
            logger.error(
                f"Permission denied accessing {raw_device}. "
                "Raw disk access requires root privileges. "
                "Try running with: sudo macos-recovery ..."
            )
            return False
        except Exception as e:
            logger.error(f"Error opening disk: {e}")
            return False

    def close_disk(self) -> None:
        """Close the disk file handle."""
        if self._mmap:
            self._mmap.close()
            self._mmap = None

        if self._file_handle:
            self._file_handle.close()  # type: ignore
            self._file_handle = None
            logger.info("Closed disk")

    def read_sectors(self, start_sector: int, sector_count: int, sector_size: int = 512) -> bytes:
        """
        Read raw sectors from the disk.

        Args:
            start_sector: Starting sector number
            sector_count: Number of sectors to read
            sector_size: Size of each sector in bytes (default: 512)

        Returns:
            Bytes read from the disk

        Raises:
            RuntimeError: If disk is not open
            IOError: If read operation fails
        """
        if not self._file_handle:
            raise RuntimeError("Disk not opened. Call open_disk() first.")

        try:
            offset = start_sector * sector_size
            size = sector_count * sector_size

            self._file_handle.seek(offset)  # type: ignore
            data = self._file_handle.read(size)  # type: ignore

            return data

        except Exception as e:
            raise IOError(f"Error reading sectors {start_sector}-{start_sector + sector_count}: {e}")

    def read_chunk(self, offset: int, size: int, sector_size: int = 512) -> bytes:
        """
        Read a chunk of data from disk at a specific offset.

        For raw devices, reads must be aligned to sector boundaries.
        This method handles alignment automatically.

        Args:
            offset: Byte offset to read from
            size: Number of bytes to read
            sector_size: Sector size for alignment (default: 512)

        Returns:
            Bytes read from the disk

        Raises:
            RuntimeError: If disk is not open
            IOError: If read operation fails
        """
        if not self._file_handle:
            raise RuntimeError("Disk not opened. Call open_disk() first.")

        try:
            # Calculate aligned offset and size for raw device
            aligned_offset = (offset // sector_size) * sector_size
            offset_diff = offset - aligned_offset
            aligned_size = ((size + offset_diff + sector_size - 1) // sector_size) * sector_size

            # Read aligned data
            self._file_handle.seek(aligned_offset)  # type: ignore
            aligned_data = self._file_handle.read(aligned_size)  # type: ignore

            # Return the requested slice
            return aligned_data[offset_diff:offset_diff + size]
        except Exception as e:
            raise IOError(f"Error reading chunk at offset {offset}: {e}")

    def get_size(self) -> int:
        """
        Get the total size of the disk in bytes.

        Returns:
            Disk size in bytes, or 0 if unknown
        """
        if self.disk_info:
            return self.disk_info.size_bytes
        return 0

    def __enter__(self) -> "DiskAccessor":
        """Context manager entry."""
        self.open_disk()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:  # type: ignore
        """Context manager exit."""
        self.close_disk()


def list_disks() -> List[DiskInfo]:
    """
    List all available disks on the system.

    Returns:
        List of DiskInfo objects for each disk
    """
    disks: List[DiskInfo] = []

    try:
        # Get all disk partitions using psutil
        partitions = psutil.disk_partitions(all=True)

        for partition in partitions:
            # Skip special filesystems
            if partition.fstype in ("devfs", "autofs", "mtmfs"):
                continue

            try:
                usage = psutil.disk_usage(partition.mountpoint)
                disk_info = DiskInfo(
                    device_path=partition.device,
                    filesystem=partition.fstype,
                    volume_name=partition.mountpoint.split("/")[-1] or "Root",
                    size_bytes=usage.total,
                    mount_point=partition.mountpoint,
                )
                disks.append(disk_info)
            except (PermissionError, OSError):
                # Skip disks we can't access
                continue

        logger.info(f"Found {len(disks)} accessible disk(s)")
        return disks

    except Exception as e:
        logger.error(f"Error listing disks: {e}")
        return []


def get_disk_from_path(path: str) -> Optional[Tuple[str, str]]:
    """
    Get the disk device and mount point for a given path.

    Args:
        path: File system path (e.g., '/Users/username/Desktop')

    Returns:
        Tuple of (device_path, mount_point) or None if not found
    """
    try:
        # Resolve to absolute path
        abs_path = Path(path).expanduser().resolve()

        # On modern macOS, use df to get the actual device for the path
        # This correctly handles firmlinks (e.g., /Users -> /System/Volumes/Data/Users)
        result = subprocess.run(
            ["df", str(abs_path)],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            if len(lines) >= 2:
                # Parse df output: Filesystem 512-blocks Used Available Capacity ... Mounted on
                parts = lines[1].split()
                if len(parts) >= 9:
                    device = parts[0]
                    mount_point = parts[-1]  # Last column is mount point
                    return (device, mount_point)

        # Fallback to psutil method
        partitions = psutil.disk_partitions(all=True)

        # Sort by mount point length (longest first) to get most specific mount
        partitions.sort(key=lambda p: len(p.mountpoint), reverse=True)

        for partition in partitions:
            mount_path = Path(partition.mountpoint)
            try:
                # Check if abs_path is relative to this mount point
                abs_path.relative_to(mount_path)
                return (partition.device, partition.mountpoint)
            except ValueError:
                # Path is not relative to this mount point
                continue

        logger.warning(f"Could not find disk for path: {path}")
        return None

    except Exception as e:
        logger.error(f"Error getting disk from path: {e}")
        return None
