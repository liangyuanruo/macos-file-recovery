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
    data: Optional[bytes]  # Now optional - can be None if not yet extracted
    confidence: float
    estimated_path: Optional[str] = None
    _disk_accessor: Optional[DiskAccessor] = None  # For deferred extraction

    @property
    def extension(self) -> str:
        """Get the primary file extension."""
        return self.signature.extensions[0] if self.signature.extensions else "dat"

    @property
    def mime_type(self) -> str:
        """Get the MIME type."""
        return self.signature.mime_type or "application/octet-stream"

    def extract_full_data(self) -> Optional[bytes]:
        """
        Extract full file data if not already loaded.

        This is used for deferred extraction - during scanning we only store
        metadata and a small sample. This method extracts the full file when needed.

        Returns:
            Full file data, or None if extraction fails
        """
        if self.data is not None:
            return self.data  # Already extracted

        if self._disk_accessor is None:
            logger.warning(f"Cannot extract file at offset {self.offset}: no disk accessor")
            return None

        try:
            # If signature has footer, search for it to get exact size
            if self.signature.footer:
                # Read up to max_size looking for footer
                max_search = min(10 * 1024 * 1024, self.signature.max_size)
                search_data = self._disk_accessor.read_chunk(self.offset, max_search)

                footer_pos = self.signature.find_footer(search_data)
                if footer_pos:
                    # Footer found - extract up to footer
                    self.data = search_data[:footer_pos]
                    self.size = footer_pos  # Update with actual size
                else:
                    # No footer found - use max_size
                    self.data = self._disk_accessor.read_chunk(self.offset, self.signature.max_size)
                    self.size = len(self.data)
            else:
                # No footer - read up to max_size
                self.data = self._disk_accessor.read_chunk(self.offset, self.size)

            return self.data
        except Exception as e:
            logger.error(f"Error extracting file at offset {self.offset}: {e}")
            return None

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"CarvedFile(ext={self.extension}, offset={self.offset}, "
            f"size={self.size}, confidence={self.confidence:.1f}%)"
        )


class FileCarver:
    """Carves files from raw disk data using signature matching."""

    # Size of validation sample to read during scanning (for confidence calculation)
    VALIDATION_SAMPLE_SIZE = 8192  # 8KB

    def __init__(
        self,
        disk_accessor: DiskAccessor,
        signature_db: SignatureDatabase,
        chunk_size: int = 1024 * 1024,  # 1MB default
        defer_extraction: bool = True,  # NEW: Enable deferred extraction by default
    ):
        """
        Initialize file carver.

        Args:
            disk_accessor: DiskAccessor for reading disk data
            signature_db: SignatureDatabase with file signatures
            chunk_size: Size of chunks to read at once (bytes)
            defer_extraction: If True, only extract validation samples during scan
        """
        self.disk = disk_accessor
        self.signature_db = signature_db
        self.chunk_size = chunk_size
        self.defer_extraction = defer_extraction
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

        With deferred extraction, this only reads a small validation sample
        and records the file location. Full data is extracted later.

        Args:
            offset: Absolute offset on disk where file starts
            signature: FileSignature that matched
            chunk: Current chunk of data being processed
            chunk_offset: Offset within chunk where file starts

        Returns:
            CarvedFile object or None if extraction fails
        """
        try:
            # Determine file size (same logic as before, but don't always read full data)
            file_size = self._determine_file_size(offset, signature, chunk, chunk_offset)

            if file_size == 0:
                return None

            # Now decide whether to extract full data or just validation sample
            if self.defer_extraction:
                # OPTIMIZATION: Use data already in chunk for confidence calculation
                # No additional disk read needed!
                sample_size = min(self.VALIDATION_SAMPLE_SIZE, file_size)
                available_in_chunk = len(chunk) - chunk_offset

                if available_in_chunk >= sample_size:
                    # We have enough data in the chunk already
                    validation_sample = chunk[chunk_offset:chunk_offset + sample_size]
                else:
                    # Not enough data in chunk, use what we have
                    validation_sample = chunk[chunk_offset:]

                # Calculate confidence from sample
                confidence = self._calculate_confidence(validation_sample, signature)

                # Create CarvedFile with deferred extraction
                carved_file = CarvedFile(
                    signature=signature,
                    offset=offset,
                    size=file_size,
                    data=None,  # Data not extracted yet!
                    confidence=confidence,
                    _disk_accessor=self.disk,  # For later extraction
                )
            else:
                # Legacy mode: Extract full file immediately
                file_data = self.disk.read_chunk(offset, file_size)
                confidence = self._calculate_confidence(file_data, signature)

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

    def _determine_file_size(
        self,
        offset: int,
        signature: FileSignature,
        chunk: bytes,
        chunk_offset: int,
    ) -> int:
        """
        Determine file size WITHOUT additional disk reads.

        During scanning, we only use data already in the chunk to avoid I/O.
        The exact size will be determined during extraction if needed.

        Args:
            offset: Absolute offset on disk where file starts
            signature: FileSignature that matched
            chunk: Current chunk of data being processed
            chunk_offset: Offset within chunk where file starts

        Returns:
            File size in bytes (may be an estimate using max_size)
        """
        try:
            # Try to find footer if signature has one - but ONLY in current chunk
            if signature.footer:
                footer_pos = signature.find_footer(chunk, chunk_offset)

                if footer_pos:
                    # Footer found in current chunk - we know exact size
                    return footer_pos - chunk_offset
                else:
                    # Footer not in current chunk - use max_size as estimate
                    # The actual size will be determined during extraction
                    return signature.max_size
            else:
                # No footer defined - use max size
                return signature.max_size

        except Exception as e:
            logger.debug(f"Error determining file size at offset {offset}: {e}")
            return 0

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

    def extract_files_batch(
        self,
        carved_files: Optional[List[CarvedFile]] = None,
        max_batch_size: int = 16 * 1024 * 1024,  # 16MB default batch size
        max_gap: int = 1024 * 1024,  # 1MB max gap between files to include in same batch
    ) -> int:
        """
        Extract multiple files efficiently by batching reads.

        Groups files by proximity and reads them in batches to minimize disk seeks.
        This is much faster than extracting files one-by-one.

        Args:
            carved_files: List of CarvedFile objects to extract. If None, uses
                         self.carved_files from last carving operation.
            max_batch_size: Maximum size of a single batch read (default: 16MB)
            max_gap: Maximum gap between files to include in same batch (default: 1MB)

        Returns:
            Number of files successfully extracted
        """
        files_to_extract = carved_files if carved_files is not None else self.carved_files

        if not files_to_extract:
            logger.info("No files to extract")
            return 0

        # Filter to only files that need extraction (data is None)
        files_needing_extraction = [f for f in files_to_extract if f.data is None]
        if not files_needing_extraction:
            logger.info("All files already extracted")
            return len(files_to_extract)

        logger.info(f"Batch extracting {len(files_needing_extraction)} file(s)")

        # Sort by offset for sequential access
        sorted_files = sorted(files_needing_extraction, key=lambda f: f.offset)

        # Group files into batches
        batches = self._group_files_into_batches(sorted_files, max_batch_size, max_gap)

        logger.info(f"Grouped {len(files_needing_extraction)} files into {len(batches)} batch(es)")

        # Extract each batch
        extracted_count = 0
        for batch_idx, batch in enumerate(batches):
            try:
                batch_extracted = self._extract_batch(batch)
                extracted_count += batch_extracted

                if (batch_idx + 1) % 10 == 0 or batch_idx == len(batches) - 1:
                    logger.info(
                        f"Batch extraction progress: {batch_idx + 1}/{len(batches)} "
                        f"batches, {extracted_count}/{len(files_needing_extraction)} files"
                    )
            except Exception as e:
                logger.error(f"Error extracting batch {batch_idx + 1}: {e}")
                # Continue with next batch
                continue

        logger.info(f"Batch extraction complete: {extracted_count}/{len(files_needing_extraction)} files extracted")
        return extracted_count

    def _group_files_into_batches(
        self,
        sorted_files: List[CarvedFile],
        max_batch_size: int,
        max_gap: int,
    ) -> List[List[CarvedFile]]:
        """
        Group files into batches based on proximity and size constraints.

        Args:
            sorted_files: Files sorted by offset
            max_batch_size: Maximum size of a single batch
            max_gap: Maximum gap between files to include in same batch

        Returns:
            List of batches, where each batch is a list of CarvedFile objects
        """
        if not sorted_files:
            return []

        batches: List[List[CarvedFile]] = []
        current_batch: List[CarvedFile] = [sorted_files[0]]
        current_batch_start = sorted_files[0].offset
        current_batch_end = sorted_files[0].offset + sorted_files[0].size

        for file in sorted_files[1:]:
            file_start = file.offset
            file_end = file.offset + file.size

            # Calculate gap from previous file
            gap = file_start - current_batch_end

            # Calculate new batch size if we add this file
            new_batch_start = min(current_batch_start, file_start)
            new_batch_end = max(current_batch_end, file_end)
            new_batch_size = new_batch_end - new_batch_start

            # Decide if file should be added to current batch
            if gap <= max_gap and new_batch_size <= max_batch_size:
                # Add to current batch
                current_batch.append(file)
                current_batch_start = new_batch_start
                current_batch_end = new_batch_end
            else:
                # Start new batch
                batches.append(current_batch)
                current_batch = [file]
                current_batch_start = file_start
                current_batch_end = file_end

        # Add final batch
        if current_batch:
            batches.append(current_batch)

        return batches

    def _extract_batch(self, batch: List[CarvedFile]) -> int:
        """
        Extract all files in a batch with minimal disk I/O.

        Reads the entire batch region once, then extracts individual files
        from the in-memory data.

        Args:
            batch: List of CarvedFile objects in the batch (must be sorted by offset)

        Returns:
            Number of files successfully extracted
        """
        if not batch:
            return 0

        # Calculate batch region
        batch_start = min(f.offset for f in batch)
        batch_end = max(f.offset + f.size for f in batch)
        batch_size = batch_end - batch_start

        # Handle files with footers that might extend beyond estimated size
        # For files with footers, we may need to read more to find the footer
        max_footer_search = 10 * 1024 * 1024  # 10MB max footer search
        files_with_footers = [f for f in batch if f.signature.footer]

        if files_with_footers:
            # Extend batch end to accommodate footer searches
            for file in files_with_footers:
                file_estimated_end = file.offset + file.size
                file_max_end = file.offset + min(max_footer_search, file.signature.max_size)
                batch_end = max(batch_end, file_max_end)

            batch_size = batch_end - batch_start

        try:
            # Read entire batch region in one operation
            logger.debug(
                f"Reading batch region: offset={batch_start}, size={batch_size} "
                f"({batch_size / (1024**2):.2f} MB) for {len(batch)} file(s)"
            )
            batch_data = self.disk.read_chunk(batch_start, batch_size)

            # Extract each file from the batch data
            extracted_count = 0
            for file in batch:
                try:
                    file_offset_in_batch = file.offset - batch_start

                    # Handle files with footers
                    if file.signature.footer:
                        # Search for footer in the batch data
                        footer_pos = file.signature.find_footer(batch_data, file_offset_in_batch)

                        if footer_pos:
                            # Footer found - extract up to footer
                            file_size = footer_pos - file_offset_in_batch
                            file.data = batch_data[file_offset_in_batch:footer_pos]
                            file.size = file_size
                        else:
                            # Footer not found in batch - might be beyond batch
                            # Use estimated size (will be less accurate but avoids extra read)
                            estimated_size = min(
                                file.size,
                                len(batch_data) - file_offset_in_batch
                            )
                            file.data = batch_data[
                                file_offset_in_batch:file_offset_in_batch + estimated_size
                            ]
                            # Note: size might not be exact, but we avoid another disk read
                            logger.debug(
                                f"Footer not found for file at {file.offset}, "
                                f"using estimated size {len(file.data)}"
                            )
                    else:
                        # No footer - extract up to estimated size
                        file_size = min(file.size, len(batch_data) - file_offset_in_batch)
                        file.data = batch_data[file_offset_in_batch:file_offset_in_batch + file_size]

                    if file.data:
                        extracted_count += 1
                        logger.debug(
                            f"Extracted file at offset {file.offset}: "
                            f"{len(file.data)} bytes ({file.extension})"
                        )

                except Exception as e:
                    logger.warning(f"Error extracting file at offset {file.offset} from batch: {e}")
                    # Continue with next file
                    continue

            return extracted_count

        except Exception as e:
            logger.error(f"Error reading batch region at offset {batch_start}: {e}")
            # Fallback: extract files individually
            logger.info("Falling back to individual file extraction for this batch")
            return self._extract_batch_fallback(batch)

    def _extract_batch_fallback(self, batch: List[CarvedFile]) -> int:
        """
        Fallback method to extract files individually if batch extraction fails.

        Args:
            batch: List of CarvedFile objects to extract

        Returns:
            Number of files successfully extracted
        """
        extracted_count = 0
        for file in batch:
            try:
                if file.extract_full_data():
                    extracted_count += 1
            except Exception as e:
                logger.warning(f"Error extracting file at offset {file.offset}: {e}")
                continue

        return extracted_count
