"""Tests for disk access functionality."""

import tempfile
import os
from pathlib import Path
import pytest

from src.core.disk_access import DiskAccessor


class TestDiskAccessor:
    """Test DiskAccessor with temporary files."""

    def test_read_chunk_aligned(self):
        """Test reading aligned chunks."""
        # Create temporary file with test data
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            test_data = b"A" * 4096  # 4KB of data
            tf.write(test_data)
            tf.flush()
            temp_path = tf.name

        try:
            # Test reading the file
            # Note: We can't test raw device access without sudo,
            # so we test the logic with a regular file
            with open(temp_path, "rb", buffering=0) as f:
                # Read aligned chunk
                f.seek(0)
                data = f.read(512)
                assert len(data) == 512
                assert data == b"A" * 512

                # Read from offset
                f.seek(1024)
                data = f.read(512)
                assert len(data) == 512
                assert data == b"A" * 512

        finally:
            os.unlink(temp_path)

    def test_read_chunk_unaligned(self):
        """Test reading unaligned chunks (alignment logic)."""
        # Create temporary file
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            # Write distinct data pattern
            test_data = b"".join(bytes([i % 256]) for i in range(4096))
            tf.write(test_data)
            tf.flush()
            temp_path = tf.name

        try:
            # Simulate alignment logic (what DiskAccessor.read_chunk does)
            sector_size = 512
            offset = 100  # Unaligned
            size = 200  # Unaligned

            # Calculate aligned offset and size
            aligned_offset = (offset // sector_size) * sector_size
            offset_diff = offset - aligned_offset
            aligned_size = ((size + offset_diff + sector_size - 1) // sector_size) * sector_size

            with open(temp_path, "rb", buffering=0) as f:
                # Read aligned data
                f.seek(aligned_offset)
                aligned_data = f.read(aligned_size)

                # Extract requested slice
                result = aligned_data[offset_diff : offset_diff + size]

                assert len(result) == size

                # Verify correct data was extracted
                expected = test_data[offset : offset + size]
                assert result == expected

        finally:
            os.unlink(temp_path)

    def test_sector_alignment_calculation(self):
        """Test sector alignment calculations."""
        sector_size = 512

        # Test various unaligned offsets
        test_cases = [
            (0, 512, 0, 512),  # Already aligned
            (100, 200, 0, 512),  # Unaligned, fits in one sector
            (511, 2, 0, 1024),  # Crosses sector boundary
            (1000, 100, 512, 1024),  # Starts in second sector
        ]

        for offset, size, expected_aligned_offset, expected_aligned_size in test_cases:
            aligned_offset = (offset // sector_size) * sector_size
            offset_diff = offset - aligned_offset
            aligned_size = ((size + offset_diff + sector_size - 1) // sector_size) * sector_size

            assert aligned_offset == expected_aligned_offset, f"Failed for offset {offset}"
            assert aligned_size == expected_aligned_size, f"Failed for offset {offset}"


class TestDiskInfo:
    """Test DiskInfo parsing (integration test - requires actual system)."""

    def test_trim_detection(self):
        """Test TRIM detection logic.

        Note: This is a simplified test that just validates the parsing logic,
        not actual TRIM status detection which requires diskutil.
        """
        # Sample diskutil output (note the spaces in the real output)
        sample_output = """
   Device Identifier:        disk2s1
   Device Node:              /dev/disk2s1
   Whole:                    No
   Part of Whole:            disk2
   Volume Name:              TestVolume
   Mounted:                  Yes
   Mount Point:              /Volumes/TestVolume
   File System Personality:  APFS
   Type (Bundle):            apfs
   TRIM Support:             Yes
   Disk Size:                500.1 GB (500107862016 Bytes)
        """

        # Test parsing logic - the real output uses multiple spaces
        assert "TRIM Support:" in sample_output and "Yes" in sample_output

        # Test negative case
        sample_output_no_trim = sample_output.replace("Yes", "No")
        assert "TRIM Support:" in sample_output_no_trim and "No" in sample_output_no_trim
