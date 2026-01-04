"""File carving engine for recovering deleted files."""

from dataclasses import dataclass
from typing import List, Optional

from src.core.disk_access import DiskAccessor
from src.recovery.signatures import FileSignature, SignatureDatabase
from src.utils.logger import logger


@dataclass
class CarvedFile:
    """Represents a file recovered through carving."""

    signature: FileSignature
    offset: int
    size: int
    data: bytes
    confidence: float
    estimated_path: Optional[str] = None

    @property
    def extension(self) -> str:
        """Get the primary file extension."""
        return self.signature.extensions[0] if self.signature.extensions else "dat"

    @property
    def mime_type(self) -> str:
        """Get the MIME type."""
        return self.signature.mime_type or "application/octet-stream"

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"CarvedFile(ext={self.extension}, offset={self.offset}, "
            f"size={self.size}, confidence={self.confidence:.1f}%)"
        )


class FileCarver:
    """Carves files from raw disk data using signature matching."""

    def __init__(
        self,
        disk_accessor: DiskAccessor,
        signature_db: SignatureDatabase,
        chunk_size: int = 1024 * 1024,  # 1MB default
    ):
        """
        Initialize file carver.

        Args:
            disk_accessor: DiskAccessor for reading disk data
            signature_db: SignatureDatabase with file signatures
            chunk_size: Size of chunks to read at once (bytes)
        """
        self.disk = disk_accessor
        self.signature_db = signature_db
        self.chunk_size = chunk_size
        self.carved_files: List[CarvedFile] = []

    def carve(
        self,
        start_offset: int = 0,
        end_offset: Optional[int] = None,
        file_types: Optional[List[str]] = None,
        max_files: Optional[int] = None,
    ) -> List[CarvedFile]:
        """
        Carve files from disk.

        Args:
            start_offset: Byte offset to start carving from
            end_offset: Byte offset to stop carving at (None = end of disk)
            file_types: List of file extensions to recover (None = all types)
            max_files: Maximum number of files to recover (None = unlimited)

        Returns:
            List of CarvedFile objects
        """
        self.carved_files = []

        # Get signatures to search for
        signatures = self.signature_db.get_signatures_for_extensions(file_types)
        if not signatures:
            logger.warning("No signatures to search for")
            return self.carved_files

        logger.info(f"Carving with {len(signatures)} signature(s)")

        # Determine end offset
        disk_size = self.disk.get_size()
        actual_end = end_offset if end_offset else disk_size

        if actual_end > disk_size:
            logger.warning(f"End offset {actual_end} exceeds disk size {disk_size}")
            actual_end = disk_size

        # Calculate total sectors to scan
        total_bytes = actual_end - start_offset
        logger.info(
            f"Scanning from offset {start_offset} to {actual_end} "
            f"({total_bytes / (1024**3):.2f} GB)"
        )

        # Carve in chunks
        current_offset = start_offset
        overlap_size = max(len(sig.header) for sig in signatures) + 1024  # Buffer for headers

        while current_offset < actual_end:
            # Check if we've hit max files limit
            if max_files and len(self.carved_files) >= max_files:
                logger.info(f"Reached maximum file limit: {max_files}")
                break

            # Calculate chunk size (smaller at the end)
            bytes_remaining = actual_end - current_offset
            read_size = min(self.chunk_size, bytes_remaining)

            # Read chunk with overlap to catch signatures spanning chunk boundaries
            if current_offset > start_offset:
                read_offset = current_offset - overlap_size
                read_size += overlap_size
            else:
                read_offset = current_offset

            try:
                chunk = self.disk.read_chunk(read_offset, read_size)

                if not chunk:
                    logger.warning(f"No data read at offset {read_offset}")
                    break

                # Find matches in this chunk
                matches = self.signature_db.find_matches(chunk, signatures)

                for match_offset, signature in matches:
                    absolute_offset = read_offset + match_offset

                    # Skip if we already processed this offset
                    if absolute_offset < current_offset:
                        continue

                    # Extract the file
                    carved_file = self._extract_file(absolute_offset, signature, chunk, match_offset)

                    if carved_file:
                        self.carved_files.append(carved_file)
                        logger.debug(f"Carved file at offset {absolute_offset}: {carved_file}")

                        # Check max files again
                        if max_files and len(self.carved_files) >= max_files:
                            break

            except IOError as e:
                logger.error(f"Error reading chunk at offset {current_offset}: {e}")
                # Continue with next chunk
                pass

            # Move to next chunk
            current_offset += self.chunk_size

            # Progress logging
            progress = ((current_offset - start_offset) / total_bytes) * 100
            if int(progress) % 10 == 0:  # Log every 10%
                logger.info(
                    f"Progress: {progress:.1f}% ({len(self.carved_files)} files found)"
                )

        logger.info(f"Carving complete: Found {len(self.carved_files)} file(s)")
        return self.carved_files

    def _extract_file(
        self,
        offset: int,
        signature: FileSignature,
        chunk: bytes,
        chunk_offset: int,
    ) -> Optional[CarvedFile]:
        """
        Extract a single file from disk.

        Args:
            offset: Absolute offset on disk where file starts
            signature: FileSignature that matched
            chunk: Current chunk of data being processed
            chunk_offset: Offset within chunk where file starts

        Returns:
            CarvedFile object or None if extraction fails
        """
        try:
            # Try to find footer if signature has one
            if signature.footer:
                footer_pos = signature.find_footer(chunk, chunk_offset)

                if footer_pos:
                    # Footer found in current chunk
                    file_size = footer_pos - chunk_offset
                    file_data = chunk[chunk_offset : footer_pos]
                else:
                    # Footer not in current chunk, read more data
                    file_data = self._extract_until_footer(offset, signature)
                    file_size = len(file_data) if file_data else 0

                    if not file_data:
                        # Couldn't find footer, use max size
                        file_data = self._extract_by_max_size(offset, signature)
                        file_size = len(file_data)
            else:
                # No footer, extract by max size
                file_data = self._extract_by_max_size(offset, signature)
                file_size = len(file_data)

            if not file_data or file_size == 0:
                return None

            # Calculate confidence score
            confidence = self._calculate_confidence(file_data, signature)

            # Create CarvedFile object
            carved_file = CarvedFile(
                signature=signature,
                offset=offset,
                size=file_size,
                data=file_data,
                confidence=confidence,
            )

            return carved_file

        except Exception as e:
            logger.debug(f"Error extracting file at offset {offset}: {e}")
            return None

    def _extract_until_footer(
        self, offset: int, signature: FileSignature, max_search: int = 10 * 1024 * 1024
    ) -> Optional[bytes]:
        """
        Extract file data until footer is found.

        Args:
            offset: Offset where file starts
            signature: FileSignature with footer
            max_search: Maximum bytes to search (default: 10MB)

        Returns:
            File data including footer, or None if not found
        """
        if not signature.footer:
            return None

        try:
            # Read in chunks looking for footer
            search_size = min(max_search, signature.max_size)
            data = self.disk.read_chunk(offset, search_size)

            # Find footer
            footer_pos = signature.find_footer(data)
            if footer_pos:
                return data[:footer_pos]

            return None

        except Exception as e:
            logger.debug(f"Error extracting until footer: {e}")
            return None

    def _extract_by_max_size(self, offset: int, signature: FileSignature) -> bytes:
        """
        Extract file data using maximum expected size.

        Args:
            offset: Offset where file starts
            signature: FileSignature with max_size

        Returns:
            File data (up to max_size bytes)
        """
        try:
            # Read up to max size
            data = self.disk.read_chunk(offset, signature.max_size)
            return data

        except Exception as e:
            logger.debug(f"Error extracting by max size: {e}")
            return b""

    def _calculate_confidence(self, data: bytes, signature: FileSignature) -> float:
        """
        Calculate confidence score for a carved file.

        Args:
            data: File data
            signature: FileSignature that matched

        Returns:
            Confidence score (0-100)
        """
        confidence = 50.0  # Base confidence

        # Check header match (should always match if we got here)
        if signature.matches_header(data):
            confidence += 20.0

        # Check footer match
        if signature.footer:
            footer_pos = signature.find_footer(data)
            if footer_pos == len(data):  # Footer at end
                confidence += 20.0
            elif footer_pos:  # Footer found but not at end
                confidence += 10.0

        # Check file size is reasonable
        if len(data) < signature.max_size:
            confidence += 5.0

        # Check for null bytes (too many suggests empty space)
        null_ratio = data.count(b"\x00") / len(data) if data else 0
        if null_ratio < 0.1:  # Less than 10% null bytes
            confidence += 5.0
        elif null_ratio > 0.9:  # More than 90% null bytes (likely empty)
            confidence -= 30.0

        # Clamp to 0-100
        return max(0.0, min(100.0, confidence))

    def get_carved_files(self) -> List[CarvedFile]:
        """
        Get list of carved files from last carving operation.

        Returns:
            List of CarvedFile objects
        """
        return self.carved_files
