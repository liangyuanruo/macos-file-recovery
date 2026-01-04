"""Tests for file signature matching."""

import pytest
from src.recovery.signatures import FileSignature, SignatureDatabase


class TestFileSignature:
    """Test FileSignature class."""

    def test_matches_header_simple(self):
        """Test simple header matching."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            max_size=1024,
        )

        # Valid JPEG header
        assert sig.matches_header(bytes.fromhex("FFD8FFE0001048"))

        # Invalid header
        assert not sig.matches_header(bytes.fromhex("89504E470D0A1A0A"))

    def test_matches_header_with_offset(self):
        """Test header matching with offset."""
        sig = FileSignature(
            name="test_mp4",
            extensions=["mp4"],
            mime_type="video/mp4",
            header="667479706D70",  # "ftypisom"
            offset=4,
            max_size=1024,
        )

        # Header at offset 4
        data = bytes.fromhex("00000020667479706D70")
        assert sig.matches_header(data)

        # Header at wrong offset
        data = bytes.fromhex("667479706D7000000000")
        assert not sig.matches_header(data)

    def test_matches_header_secondary(self):
        """Test secondary header matching."""
        sig = FileSignature(
            name="test_avi",
            extensions=["avi"],
            mime_type="video/x-msvideo",
            header="52494646",
            secondary_header="41564920",
            secondary_offset=8,
            max_size=1024,
        )

        # Both headers present
        data = bytes.fromhex("52494646" + "00000000" + "41564920")
        assert sig.matches_header(data)

        # Only primary header
        data = bytes.fromhex("52494646" + "00000000" + "00000000")
        assert not sig.matches_header(data)

    def test_find_footer_simple(self):
        """Test footer finding."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            footer="FFD9",
            max_size=1024,
        )

        data = bytes.fromhex("FFD8FFE0001048") + b"image data here" + bytes.fromhex("FFD9")
        footer_pos = sig.find_footer(data)

        assert footer_pos == len(data)

    def test_find_footer_not_found(self):
        """Test footer not found."""
        sig = FileSignature(
            name="test_jpeg",
            extensions=["jpg"],
            mime_type="image/jpeg",
            header="FFD8FF",
            footer="FFD9",
            max_size=1024,
        )

        data = bytes.fromhex("FFD8FFE0001048") + b"image data here without footer"
        footer_pos = sig.find_footer(data)

        assert footer_pos is None


class TestSignatureDatabase:
    """Test SignatureDatabase class."""

    def test_load_signatures(self):
        """Test loading signatures from JSON."""
        db = SignatureDatabase()

        # Should load from config/file_signatures.json
        assert len(db.signatures) > 0

        # Check that jpeg and png signatures are loaded
        sig_names = [sig.name for sig in db.signatures]
        assert "jpeg" in sig_names
        assert "png" in sig_names

    def test_get_signatures_for_extensions_single(self):
        """Test filtering signatures by extension."""
        db = SignatureDatabase()

        sigs = db.get_signatures_for_extensions(["jpg"])

        # Should get all JPEG-related signatures
        assert len(sigs) > 0
        assert all("jpg" in sig.extensions or "jpeg" in sig.extensions for sig in sigs)

    def test_get_signatures_for_extensions_multiple(self):
        """Test filtering signatures by multiple extensions."""
        db = SignatureDatabase()

        sigs = db.get_signatures_for_extensions(["jpg", "png"])

        # Should get both JPEG and PNG signatures
        extensions = set()
        for sig in sigs:
            extensions.update(sig.extensions)

        assert "jpg" in extensions or "jpeg" in extensions
        assert "png" in extensions

    def test_get_signatures_for_extensions_none(self):
        """Test getting all signatures when no filter provided."""
        db = SignatureDatabase()

        all_sigs = db.get_signatures_for_extensions(None)

        assert len(all_sigs) == len(db.signatures)

    def test_find_matches_simple(self):
        """Test finding signature matches in data."""
        db = SignatureDatabase()

        # Create data with JPEG header
        jpeg_header = bytes.fromhex("FFD8FFE0")
        data = b"\x00" * 100 + jpeg_header + b"\x00" * 100

        sigs = db.get_signatures_for_extensions(["jpg"])
        matches = db.find_matches(data, sigs)

        assert len(matches) > 0
        assert matches[0][0] == 100  # Offset where header was found

    def test_find_matches_multiple(self):
        """Test finding multiple signature matches."""
        db = SignatureDatabase()

        # Create data with multiple file headers
        jpeg_header = bytes.fromhex("FFD8FFE0")
        png_header = bytes.fromhex("89504E470D0A1A0A")

        data = jpeg_header + b"\x00" * 100 + png_header + b"\x00" * 100

        sigs = db.get_signatures_for_extensions(["jpg", "png"])
        matches = db.find_matches(data, sigs)

        # Should find both
        assert len(matches) >= 2

    def test_find_matches_no_matches(self):
        """Test no matches found."""
        db = SignatureDatabase()

        # Random data with no file signatures
        data = b"\x00" * 1000

        sigs = db.get_signatures_for_extensions(["jpg"])
        matches = db.find_matches(data, sigs)

        assert len(matches) == 0
