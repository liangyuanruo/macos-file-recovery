"""File reconstruction and output functionality."""

import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from typing import TYPE_CHECKING

from src.recovery.carver import CarvedFile
from src.utils.logger import logger

if TYPE_CHECKING:
    from src.recovery.carver import FileCarver


class FileReconstructor:
    """Handles reconstruction and saving of recovered files."""

    def __init__(self, output_dir: str):
        """
        Initialize file reconstructor.

        Args:
            output_dir: Directory to save recovered files
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.recovered_count = 0
        self.failed_count = 0

    def reconstruct_file(
        self, carved_file: CarvedFile, filename: Optional[str] = None
    ) -> Optional[str]:
        """
        Reconstruct and save a carved file.

        Args:
            carved_file: CarvedFile object to save
            filename: Optional filename (auto-generated if not provided)

        Returns:
            Path to saved file, or None if save failed
        """
        try:
            # Extract full data if not yet loaded (deferred extraction)
            if carved_file.data is None:
                logger.debug(f"Extracting deferred file at offset {carved_file.offset}")
                file_data = carved_file.extract_full_data()

                if file_data is None:
                    logger.error(f"Failed to extract file data at offset {carved_file.offset}")
                    self.failed_count += 1
                    return None
            else:
                file_data = carved_file.data

            # Generate filename if not provided
            if not filename:
                filename = self._generate_filename(carved_file)

            # Ensure unique filename
            output_path = self._get_unique_path(filename)

            # Write file data
            with open(output_path, "wb") as f:
                f.write(file_data)

            self.recovered_count += 1
            logger.info(f"Recovered file: {output_path}")
            return str(output_path)

        except Exception as e:
            self.failed_count += 1
            logger.error(f"Failed to reconstruct file: {e}")
            return None

    def reconstruct_files(
        self,
        carved_files: List[CarvedFile],
        progress_callback: Optional[callable] = None,
        carver: Optional["FileCarver"] = None,
    ) -> List[str]:
        """
        Reconstruct multiple files.

        Args:
            carved_files: List of CarvedFile objects
            progress_callback: Optional callback function(current, total)
            carver: Optional FileCarver instance for batch extraction optimization

        Returns:
            List of paths to successfully saved files
        """
        # Use batch extraction if carver is provided and files need extraction
        files_needing_extraction = [f for f in carved_files if f.data is None]
        if carver and files_needing_extraction:
            logger.info(
                f"Using batch extraction for {len(files_needing_extraction)} file(s) "
                f"(optimization to reduce disk seeks)"
            )
            try:
                extracted_count = carver.extract_files_batch(carved_files)
                logger.info(f"Batch extraction complete: {extracted_count} file(s) extracted")
            except Exception as e:
                logger.warning(f"Batch extraction failed, falling back to individual extraction: {e}")

        saved_paths: List[str] = []

        for i, carved_file in enumerate(carved_files):
            path = self.reconstruct_file(carved_file)
            if path:
                saved_paths.append(path)

            if progress_callback:
                progress_callback(i + 1, len(carved_files))

        logger.info(
            f"Recovery complete: {self.recovered_count} succeeded, {self.failed_count} failed"
        )
        return saved_paths

    def _generate_filename(self, carved_file: CarvedFile) -> str:
        """
        Generate a filename for a carved file.

        Args:
            carved_file: CarvedFile object

        Returns:
            Generated filename
        """
        # Use timestamp and offset for uniqueness
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        offset_hex = f"{carved_file.offset:08x}"

        # Get extension
        ext = carved_file.extension

        # Build filename
        filename = f"recovered_{ext}_{timestamp}_{offset_hex}.{ext}"

        return filename

    def _get_unique_path(self, filename: str) -> Path:
        """
        Get a unique file path, adding counter if file exists.

        Args:
            filename: Base filename

        Returns:
            Unique Path object
        """
        output_path = self.output_dir / filename

        if not output_path.exists():
            return output_path

        # File exists, add counter
        stem = output_path.stem
        suffix = output_path.suffix
        counter = 1

        while output_path.exists():
            new_name = f"{stem}_{counter}{suffix}"
            output_path = self.output_dir / new_name
            counter += 1

        return output_path

    def get_stats(self) -> dict:
        """
        Get recovery statistics.

        Returns:
            Dictionary with recovery stats
        """
        return {
            "recovered": self.recovered_count,
            "failed": self.failed_count,
            "output_dir": str(self.output_dir),
        }
