"""Scanner orchestration for file recovery."""

from enum import Enum
from typing import List, Optional

from src.core.disk_access import DiskAccessor, get_disk_from_path
from src.recovery.carver import CarvedFile, FileCarver
from src.recovery.signatures import SignatureDatabase
from src.utils.logger import logger


class ScanMode(Enum):
    """Scan mode enumeration."""

    QUICK = "quick"  # Metadata-based recovery (faster but less thorough)
    DEEP = "deep"  # Full disk carving (slower but more thorough)


class Scanner:
    """Orchestrates the file recovery scanning process."""

    def __init__(
        self,
        target_path: str,
        file_types: Optional[List[str]] = None,
        signature_db: Optional[SignatureDatabase] = None,
    ):
        """
        Initialize scanner.

        Args:
            target_path: Path to scan (can be directory path or device path)
            file_types: Optional list of file extensions to recover
            signature_db: Optional SignatureDatabase (created if not provided)
        """
        self.target_path = target_path
        self.file_types = file_types
        self.signature_db = signature_db or SignatureDatabase()
        self.disk_accessor: Optional[DiskAccessor] = None
        self.recovered_files: List[CarvedFile] = []

    def scan(
        self,
        mode: ScanMode = ScanMode.QUICK,
        max_files: Optional[int] = None,
    ) -> List[CarvedFile]:
        """
        Execute scan for deleted files.

        Args:
            mode: Scan mode (quick or deep)
            max_files: Maximum number of files to recover

        Returns:
            List of CarvedFile objects
        """
        logger.info(f"Starting {mode.value} scan of: {self.target_path}")

        try:
            # Get disk device for target path
            disk_info = get_disk_from_path(self.target_path)

            if not disk_info:
                logger.error(f"Could not find disk for path: {self.target_path}")
                return []

            device_path, mount_point = disk_info
            logger.info(f"Target disk: {device_path} (mounted at {mount_point})")

            # Open disk for reading
            self.disk_accessor = DiskAccessor(device_path)

            if not self.disk_accessor.open_disk():
                logger.error("Failed to open disk for reading")
                return []

            # Execute scan based on mode
            if mode == ScanMode.DEEP:
                self.recovered_files = self._deep_scan(max_files)
            else:
                self.recovered_files = self._quick_scan(max_files)

            return self.recovered_files

        except Exception as e:
            logger.error(f"Error during scan: {e}")
            return []

        finally:
            if self.disk_accessor:
                self.disk_accessor.close_disk()

    def _deep_scan(self, max_files: Optional[int]) -> List[CarvedFile]:
        """
        Perform deep scan using file carving.

        Args:
            max_files: Maximum number of files to recover

        Returns:
            List of CarvedFile objects
        """
        logger.info("Performing deep scan (file carving)...")

        if not self.disk_accessor:
            return []

        # Create file carver with optimized chunk size for deep scan
        # 16MB chunks provide excellent sequential I/O performance while
        # keeping memory usage reasonable
        carver = FileCarver(
            disk_accessor=self.disk_accessor,
            signature_db=self.signature_db,
            chunk_size=16 * 1024 * 1024,  # 16MB chunks (optimized for sequential I/O)
        )

        # Carve files from disk
        carved_files = carver.carve(
            start_offset=0,
            end_offset=None,  # Scan entire disk
            file_types=self.file_types,
            max_files=max_files,
        )

        logger.info(f"Deep scan complete: Found {len(carved_files)} file(s)")
        return carved_files

    def _quick_scan(self, max_files: Optional[int]) -> List[CarvedFile]:
        """
        Perform quick scan using filesystem metadata.

        Note: This is a simplified implementation. Full metadata-based
        recovery would require pytsk3 integration to parse filesystem
        structures and enumerate deleted inodes.

        Args:
            max_files: Maximum number of files to recover

        Returns:
            List of CarvedFile objects
        """
        logger.info("Performing quick scan (metadata-based)...")
        logger.warning(
            "Quick scan is currently limited. "
            "For best results, use deep scan mode (--mode deep)"
        )

        # For now, quick scan falls back to a limited carve
        # In a full implementation, this would:
        # 1. Use pytsk3 to parse filesystem metadata
        # 2. Enumerate deleted inodes
        # 3. Recover files based on inode information
        # 4. Be much faster than deep scan

        if not self.disk_accessor:
            return []

        # Create file carver with smaller scan window
        # 4MB chunks for quick scan - smaller than deep scan since we're
        # only scanning a limited region (10GB)
        carver = FileCarver(
            disk_accessor=self.disk_accessor,
            signature_db=self.signature_db,
            chunk_size=4 * 1024 * 1024,  # 4MB chunks (smaller for quick scan)
        )

        # Scan first 10GB only for quick scan
        max_scan_size = 10 * 1024 * 1024 * 1024  # 10 GB
        disk_size = self.disk_accessor.get_size()
        scan_size = min(max_scan_size, disk_size)

        carved_files = carver.carve(
            start_offset=0,
            end_offset=scan_size,
            file_types=self.file_types,
            max_files=max_files or 100,  # Limit to 100 files in quick mode
        )

        logger.info(f"Quick scan complete: Found {len(carved_files)} file(s)")
        return carved_files

    def get_recovered_files(self) -> List[CarvedFile]:
        """
        Get list of recovered files from last scan.

        Returns:
            List of CarvedFile objects
        """
        return self.recovered_files
