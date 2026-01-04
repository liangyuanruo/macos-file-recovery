"""Progress tracking utilities."""

from typing import Optional
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn


class ProgressTracker:
    """Wrapper for rich progress bars."""

    def __init__(self, description: str = "Processing"):
        """
        Initialize progress tracker.

        Args:
            description: Description text for the progress bar
        """
        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
        )
        self.task_id: Optional[int] = None
        self.description = description

    def start(self, total: Optional[int] = None):
        """
        Start progress tracking.

        Args:
            total: Total number of items (None for indeterminate)
        """
        self.progress.start()
        self.task_id = self.progress.add_task(self.description, total=total)

    def update(self, advance: int = 1):
        """
        Update progress.

        Args:
            advance: Number of items completed
        """
        if self.task_id is not None:
            self.progress.update(self.task_id, advance=advance)

    def stop(self):
        """Stop progress tracking."""
        self.progress.stop()

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.stop()
