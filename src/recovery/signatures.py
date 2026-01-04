"""File signature database and matching functionality."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Set

from src.utils.logger import logger


class FileSignature:
    """Represents a file signature for carving."""

    def __init__(
        self,
        name: str,
        extensions: List[str],
        header: str,
        footer: Optional[str] = None,
        mime_type: Optional[str] = None,
        description: Optional[str] = None,
        max_size: Optional[int] = None,
        offset: int = 0,
        secondary_header: Optional[str] = None,
        secondary_offset: int = 0,
    ):
        """
        Initialize file signature.

        Args:
            name: Signature identifier
            extensions: List of file extensions
            header: Hex string of file header/magic bytes
            footer: Optional hex string of file footer
            mime_type: MIME type of the file
            description: Human-readable description
            max_size: Maximum expected file size in bytes
            offset: Offset where header appears (default: 0)
            secondary_header: Optional secondary header for validation
            secondary_offset: Offset for secondary header
        """
        self.name = name
        self.extensions = extensions
        self.header = self._hex_to_bytes(header)
        self.footer = self._hex_to_bytes(footer) if footer else None
        self.mime_type = mime_type
        self.description = description
        self.max_size = max_size or 104857600  # Default 100MB
        self.offset = offset
        self.secondary_header = self._hex_to_bytes(secondary_header) if secondary_header else None
        self.secondary_offset = secondary_offset

    @staticmethod
    def _hex_to_bytes(hex_string: str) -> bytes:
        """
        Convert hex string to bytes.

        Args:
            hex_string: Hex string (e.g., 'FFD8FF')

        Returns:
            Bytes representation
        """
        return bytes.fromhex(hex_string)

    def matches_header(self, data: bytes, position: int = 0) -> bool:
        """
        Check if data at position matches this signature's header.

        Args:
            data: Bytes to check
            position: Position in data to check from

        Returns:
            True if header matches, False otherwise
        """
        # Check if we have enough data
        check_pos = position + self.offset
        if check_pos + len(self.header) > len(data):
            return False

        # Check primary header
        if data[check_pos : check_pos + len(self.header)] != self.header:
            return False

        # Check secondary header if present
        if self.secondary_header:
            sec_pos = position + self.secondary_offset
            if sec_pos + len(self.secondary_header) > len(data):
                return False
            if data[sec_pos : sec_pos + len(self.secondary_header)] != self.secondary_header:
                return False

        return True

    def find_footer(self, data: bytes, start_pos: int = 0) -> Optional[int]:
        """
        Find the footer position in data.

        Args:
            data: Bytes to search
            start_pos: Position to start searching from

        Returns:
            Position of footer end, or None if not found
        """
        if not self.footer:
            return None

        try:
            # Search for footer
            footer_start = data.find(self.footer, start_pos)
            if footer_start != -1:
                return footer_start + len(self.footer)
            return None
        except Exception as e:
            logger.debug(f"Error finding footer: {e}")
            return None

    def __repr__(self) -> str:
        """String representation."""
        return f"FileSignature(name={self.name}, ext={self.extensions}, desc={self.description})"


class SignatureDatabase:
    """Database of file signatures for carving."""

    def __init__(self, signatures_file: Optional[str] = None):
        """
        Initialize signature database.

        Args:
            signatures_file: Path to JSON signatures file (optional)
        """
        self.signatures: List[FileSignature] = []
        self.signatures_by_extension: Dict[str, List[FileSignature]] = {}

        if signatures_file:
            self.load_signatures(signatures_file)
        else:
            # Load from default location
            default_path = Path(__file__).parent.parent.parent / "config" / "file_signatures.json"
            if default_path.exists():
                self.load_signatures(str(default_path))
            else:
                logger.warning("No signature database found")

    def load_signatures(self, file_path: str) -> None:
        """
        Load signatures from JSON file.

        Args:
            file_path: Path to signatures JSON file
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            for name, sig_data in data.items():
                signature = FileSignature(
                    name=name,
                    extensions=sig_data.get("extensions", []),
                    header=sig_data["header"],
                    footer=sig_data.get("footer"),
                    mime_type=sig_data.get("mime_type"),
                    description=sig_data.get("description"),
                    max_size=sig_data.get("max_size"),
                    offset=sig_data.get("offset", 0),
                    secondary_header=sig_data.get("secondary_header"),
                    secondary_offset=sig_data.get("secondary_offset", 0),
                )
                self.signatures.append(signature)

                # Build extension index
                for ext in signature.extensions:
                    if ext not in self.signatures_by_extension:
                        self.signatures_by_extension[ext] = []
                    self.signatures_by_extension[ext].append(signature)

            logger.info(f"Loaded {len(self.signatures)} file signatures from {file_path}")

        except FileNotFoundError:
            logger.error(f"Signature file not found: {file_path}")
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in signature file: {e}")
        except Exception as e:
            logger.error(f"Error loading signatures: {e}")

    def get_signatures_for_extensions(self, extensions: Optional[List[str]]) -> List[FileSignature]:
        """
        Get signatures matching specific file extensions.

        Args:
            extensions: List of extensions to filter by (e.g., ['jpg', 'png'])
                       If None or empty, returns all signatures

        Returns:
            List of matching FileSignature objects
        """
        if not extensions:
            return self.signatures

        # Normalize extensions (lowercase, remove dots)
        normalized_exts = [ext.lower().lstrip(".") for ext in extensions]

        # Collect matching signatures (avoid duplicates)
        matching_sigs: Set[FileSignature] = set()

        for ext in normalized_exts:
            if ext in self.signatures_by_extension:
                matching_sigs.update(self.signatures_by_extension[ext])

        result = list(matching_sigs)
        logger.info(f"Filtered to {len(result)} signature(s) for extensions: {extensions}")
        return result

    def find_matches(self, data: bytes, signatures: Optional[List[FileSignature]] = None) -> List[tuple]:
        """
        Find all signature matches in a block of data.

        Args:
            data: Bytes to scan
            signatures: Optional list of signatures to check (defaults to all)

        Returns:
            List of (offset, FileSignature) tuples for each match found
        """
        matches: List[tuple] = []
        sigs_to_check = signatures if signatures is not None else self.signatures

        # Scan through data
        for i in range(len(data)):
            for signature in sigs_to_check:
                # Check if signature matches at this position
                if signature.matches_header(data, i):
                    matches.append((i, signature))

        return matches

    def get_all_extensions(self) -> List[str]:
        """
        Get all supported file extensions.

        Returns:
            Sorted list of all extensions
        """
        return sorted(self.signatures_by_extension.keys())

    def __len__(self) -> int:
        """Return number of signatures."""
        return len(self.signatures)


def scan_for_signature(
    data: bytes, signature: FileSignature, start_offset: int = 0
) -> List[int]:
    """
    Scan data for occurrences of a specific signature.

    Args:
        data: Bytes to scan
        signature: FileSignature to search for
        start_offset: Offset to start scanning from

    Returns:
        List of offsets where signature was found
    """
    matches: List[int] = []
    search_pos = start_offset

    while search_pos < len(data) - len(signature.header):
        if signature.matches_header(data, search_pos):
            matches.append(search_pos)
            # Move past this match
            search_pos += len(signature.header)
        else:
            search_pos += 1

    return matches
