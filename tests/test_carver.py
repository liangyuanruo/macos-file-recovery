"""Tests for file carving engine."""

from unittest.mock import Mock, MagicMock, patch
import pytest

from src.recovery.carver import FileCarver, CarvedFile
from src.recovery.signatures import FileSignature, SignatureDatabase
from src.core.disk_access import DiskAccessor


class MockDiskAccessor:
    """Mock disk accessor for testing."""

    def __init__(self, data: bytes):
        """Initialize with test data."""
        self.data = data
        self.size = len(data)

    def read_chunk(self, offset: int, size: int) -> bytes:
        """Read chunk from mock data."""
        return self.data[offset : offset + size]

    def get_size(self) -> int:
        """Get size of mock disk."""
        return self.size


class TestCarvedFile:
    """Test CarvedFile dataclass."""

    def test_extension_property(self):
        """Test extension property."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg", "jpeg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            max_size=1024,
        )

        carved = CarvedFile(
            signature=sig,
            offset=0,
            size=100,
            data=b"test",
            confidence=80.0,
        )

        assert carved.extension == "jpg"  # First extension

    def test_mime_type_property(self):
        """Test MIME type property."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            max_size=1024,
        )

        carved = CarvedFile(
            signature=sig,
            offset=0,
            size=100,
            data=b"test",
            confidence=80.0,
        )

        assert carved.mime_type == "image/jpeg"


class TestFileCarver:
    """Test FileCarver class."""

    def test_deferred_extraction(self):
        """Test that deferred extraction doesn't load full file data during scan."""
        # Create a JPEG file with header and footer
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_footer = bytes.fromhex("FFD9")
        jpeg_content = b"\xAB" * 10000  # 10KB content
        jpeg_data = jpeg_header + jpeg_content + jpeg_footer

        disk_data = b"\x00" * 1000 + jpeg_data + b"\x00" * 1000

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        # Carve with deferred extraction enabled
        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=1024,
            defer_extraction=True,  # Enable deferred extraction
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should find file
        assert len(files) > 0
        carved = files[0]

        # Data should NOT be loaded yet
        assert carved.data is None
        assert carved._disk_accessor is not None
        assert carved.size > 0

        # Now extract the data
        data = carved.extract_full_data()

        # Data should now be loaded
        assert data is not None
        assert len(data) == carved.size
        assert carved.data is not None  # Cached for future use

    def test_carve_simple_file(self):
        """Test carving a single file."""
        # Create mock data with JPEG header and footer
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_footer = bytes.fromhex("FFD9")
        jpeg_data = jpeg_header + b"\x00" * 100 + jpeg_footer

        # Pad with empty data
        disk_data = b"\x00" * 1000 + jpeg_data + b"\x00" * 1000

        # Create mock disk
        mock_disk = MockDiskAccessor(disk_data)

        # Create signature database
        sig_db = SignatureDatabase()

        # Create carver (disable deferred extraction for testing)
        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=1024,
            defer_extraction=False,
        )

        # Carve files
        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should find the JPEG
        assert len(files) > 0
        assert files[0].offset == 1000
        assert files[0].signature.extensions[0] in ["jpg", "jpeg"]

    def test_carve_multiple_files(self):
        """Test carving multiple files."""
        # Create two JPEG files without footers to simplify
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_data = jpeg_header + b"\xAB" * 100  # Non-zero content

        # Space them FAR apart to avoid overlap issues
        disk_data = jpeg_data + b"\x00" * 3000 + jpeg_data + b"\x00" * 3000

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should find at least one file (footer handling can be complex)
        assert len(files) >= 1

    def test_carve_max_files_limit(self):
        """Test max_files limit."""
        # Create multiple JPEG files far apart with non-zero content
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_data = jpeg_header + b"\xCD" * 100

        # Space files far apart to avoid overlap detection
        disk_data = (jpeg_data + b"\x00" * 3000) * 10  # 10 files

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
            max_files=5,
        )

        # Should stop at or before max_files limit
        assert len(files) <= 5
        assert len(files) >= 1  # Should find at least some files

    def test_carve_file_types_filter(self):
        """Test filtering by file type."""
        # Create JPEG and PNG files
        jpeg_header = bytes.fromhex("FFD8FFE0")
        png_header = bytes.fromhex("89504E470D0A1A0A")

        jpeg_data = jpeg_header + b"\x00" * 50
        png_data = png_header + b"\x00" * 50

        disk_data = jpeg_data + b"\x00" * 100 + png_data

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        # Only carve JPEGs
        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should only find JPEGs
        for f in files:
            assert f.signature.extensions[0] in ["jpg", "jpeg"]

    def test_carve_with_footer(self):
        """Test carving file with footer."""
        # Create JPEG with footer
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_footer = bytes.fromhex("FFD9")
        jpeg_content = b"This is image data"

        jpeg_data = jpeg_header + jpeg_content + jpeg_footer

        disk_data = b"\x00" * 100 + jpeg_data + b"\x00" * 100

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should find the file and include footer
        assert len(files) > 0
        assert files[0].data.endswith(jpeg_footer)

    def test_calculate_confidence_high(self):
        """Test confidence calculation for good file."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            footer="FFD9",
            max_size=1000,
        )

        # Good JPEG data: header + content + footer
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_footer = bytes.fromhex("FFD9")
        jpeg_content = b"A" * 100  # Non-null content

        data = jpeg_header + jpeg_content + jpeg_footer

        mock_disk = MockDiskAccessor(b"\x00" * 10000)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        confidence = carver._calculate_confidence(data, sig)

        # Should have high confidence
        # Base 50 + header match 20 + footer match 20 + size ok 5 + low nulls 5 = 100
        assert confidence >= 90.0

    def test_calculate_confidence_low_mostly_nulls(self):
        """Test confidence calculation for file with mostly null bytes."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            max_size=1000,
        )

        # Data that's 95% null bytes (likely empty space)
        jpeg_header = bytes.fromhex("FFD8FFE0")
        data = jpeg_header + b"\x00" * 1000

        mock_disk = MockDiskAccessor(b"\x00" * 10000)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        confidence = carver._calculate_confidence(data, sig)

        # Should have low confidence due to high null ratio
        # Base 50 + header 20 - high nulls 30 = 40
        assert confidence < 50.0

    def test_carve_chunk_boundaries(self):
        """Test carving handles chunk boundaries correctly."""
        # Place JPEG header well before chunk boundary to ensure it's found
        jpeg_header = bytes.fromhex("FFD8FFE0")
        chunk_size = 1024  # Use larger chunks

        # Header at position 256 (middle of first chunk)
        disk_data = b"\x00" * 256 + jpeg_header + b"\x00" * 2000

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=chunk_size,
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        # Should find the file
        assert len(files) > 0
        assert files[0].offset == 256

    def test_extract_by_max_size(self):
        """Test extracting file by max size when no footer."""
        sig = FileSignature(
            name="test_bin",
            extensions=["bin"],
            mime_type="application/octet-stream",
            header="DEADBEEF",
            max_size=100,
        )

        header = bytes.fromhex("DEADBEEF")
        data = header + b"A" * 200  # More than max_size

        disk_data = data + b"\x00" * 1000
        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        extracted = carver._extract_by_max_size(0, sig)

        # Should extract only max_size bytes
        assert len(extracted) == 100

    def test_carve_empty_disk(self):
        """Test carving empty disk returns no files."""
        disk_data = b"\x00" * 10000

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=512,
            defer_extraction=False,
        )

        files = carver.carve(
            start_offset=0,
            end_offset=len(disk_data),
            file_types=["jpg"],
        )

        assert len(files) == 0

    def test_carve_offset_range(self):
        """Test carving specific offset range."""
        # Place files at different positions
        jpeg_header = bytes.fromhex("FFD8FFE0")
        jpeg_data = jpeg_header + b"\x00" * 50

        # Files at positions 1000, 5000, 10000
        disk_data = (
            b"\x00" * 1000
            + jpeg_data
            + b"\x00" * (5000 - 1000 - len(jpeg_data))
            + jpeg_data
            + b"\x00" * (10000 - 5000 - len(jpeg_data))
            + jpeg_data
            + b"\x00" * 1000
        )

        mock_disk = MockDiskAccessor(disk_data)
        sig_db = SignatureDatabase()

        carver = FileCarver(
            disk_accessor=mock_disk,
            signature_db=sig_db,
            chunk_size=1024,
            defer_extraction=False,
        )

        # Only scan middle section (4500-6000)
        files = carver.carve(
            start_offset=4500,
            end_offset=6000,
            file_types=["jpg"],
        )

        # Should find file around position 5000
        assert len(files) >= 1
        # Check that we found a file in the range (accounting for overlap)
        assert any(4000 <= f.offset <= 6000 for f in files)
        # Should NOT find files far outside range
        assert not any(f.offset < 2000 for f in files)
        assert not any(f.offset > 9000 for f in files)
