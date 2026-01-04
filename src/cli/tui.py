"""Interactive Terminal User Interface for file recovery."""

from typing import List, Set

from textual import on
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Header, Label, Static

from src.recovery.carver import CarvedFile
from src.recovery.reconstructor import FileReconstructor
from src.utils.logger import logger


class RecoveryStats(Static):
    """Widget to display recovery statistics."""

    def __init__(self, total_files: int) -> None:
        """Initialize stats widget."""
        super().__init__()
        self.total_files = total_files
        self.selected_count = 0
        self.selected_size = 0

    def update_stats(self, selected_count: int, selected_size: int) -> None:
        """Update displayed statistics."""
        self.selected_count = selected_count
        self.selected_size = selected_size
        self.refresh()

    def render(self) -> str:
        """Render the statistics."""
        size_mb = self.selected_size / (1024 * 1024)
        return (
            f"Total files found: {self.total_files} | "
            f"Selected: {self.selected_count} files ({size_mb:.2f} MB)"
        )


class RecoveryTUI(App):
    """Interactive TUI for file selection and recovery."""

    CSS = """
    Screen {
        background: $surface;
    }

    #info-container {
        height: 3;
        background: $primary;
        padding: 1;
    }

    #table-container {
        height: 1fr;
        border: solid $primary;
    }

    #stats-container {
        height: 3;
        background: $surface-darken-1;
        padding: 1;
    }

    #button-container {
        height: 4;
        background: $surface;
        padding: 1;
        align: center middle;
    }

    DataTable {
        height: 1fr;
    }

    Button {
        margin: 0 1;
    }

    .success {
        color: $success;
    }

    .warning {
        color: $warning;
    }

    .error {
        color: $error;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("a", "select_all", "Select All"),
        ("d", "deselect_all", "Deselect All"),
        ("r", "recover", "Recover"),
    ]

    def __init__(
        self,
        recovered_files: List[CarvedFile],
        output_dir: str,
    ):
        """
        Initialize TUI.

        Args:
            recovered_files: List of recovered files to display
            output_dir: Directory to save recovered files
        """
        super().__init__()
        self.recovered_files = recovered_files
        self.output_dir = output_dir
        self.selected_indices: Set[int] = set()
        self.reconstructor = FileReconstructor(output_dir)

    def compose(self) -> ComposeResult:
        """Create child widgets for the app."""
        yield Header()

        # Info section
        with Container(id="info-container"):
            info_text = f"Scan complete: Found {len(self.recovered_files)} recoverable files"
            yield Label(info_text, classes="success")

        # Data table
        with Container(id="table-container"):
            table = DataTable(cursor_type="row")
            table.focus()
            yield table

        # Stats section
        with Container(id="stats-container"):
            yield RecoveryStats(len(self.recovered_files))

        # Buttons
        with Container(id="button-container"):
            with Horizontal():
                yield Button("Select All (a)", id="select-all", variant="primary")
                yield Button("Deselect All (d)", id="deselect-all")
                yield Button("Recover Selected (r)", id="recover", variant="success")
                yield Button("Cancel (q)", id="cancel", variant="error")

        yield Footer()

    def on_mount(self) -> None:
        """Set up the data table when app is mounted."""
        table = self.query_one(DataTable)

        # Add columns
        table.add_columns(
            ("Selected", "selected"),
            ("Filename", "filename"),
            ("Type", "type"),
            ("Size", "size"),
            ("Confidence", "confidence"),
            ("Offset", "offset"),
        )

        # Add rows
        for i, file in enumerate(self.recovered_files):
            size_kb = file.size / 1024
            size_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb / 1024:.1f} MB"

            table.add_row(
                "[ ]",  # Checkbox
                f"file_{i:04d}.{file.extension}",
                file.extension.upper(),
                size_str,
                f"{file.confidence:.0f}%",
                f"0x{file.offset:08x}",
                key=str(i),
            )

    @on(DataTable.RowSelected)
    def on_row_selected(self, event: DataTable.RowSelected) -> None:
        """Handle row selection (toggle checkbox)."""
        row_index = int(event.row_key.value)

        if row_index in self.selected_indices:
            self.selected_indices.remove(row_index)
            checkbox = "[ ]"
        else:
            self.selected_indices.add(row_index)
            checkbox = "[✓]"

        # Update checkbox in table
        table = self.query_one(DataTable)
        table.update_cell(str(row_index), "selected", checkbox)

        # Update stats
        self._update_stats()

    @on(Button.Pressed, "#select-all")
    def action_select_all(self) -> None:
        """Select all files."""
        table = self.query_one(DataTable)
        self.selected_indices = set(range(len(self.recovered_files)))

        # Update all checkboxes
        for i in range(len(self.recovered_files)):
            table.update_cell(str(i), "Selected", "[✓]")

        self._update_stats()

    @on(Button.Pressed, "#deselect-all")
    def action_deselect_all(self) -> None:
        """Deselect all files."""
        table = self.query_one(DataTable)
        self.selected_indices.clear()

        # Update all checkboxes
        for i in range(len(self.recovered_files)):
            table.update_cell(str(i), "Selected", "[ ]")

        self._update_stats()

    @on(Button.Pressed, "#recover")
    def action_recover(self) -> None:
        """Recover selected files."""
        if not self.selected_indices:
            logger.warning("No files selected for recovery")
            return

        # Get selected files
        selected_files = [self.recovered_files[i] for i in sorted(self.selected_indices)]

        logger.info(f"Recovering {len(selected_files)} file(s) to {self.output_dir}")

        # Perform recovery
        def progress_callback(current: int, total: int) -> None:
            logger.info(f"Progress: {current}/{total}")

        saved_paths = self.reconstructor.reconstruct_files(selected_files, progress_callback)

        logger.info(f"Recovery complete: {len(saved_paths)} files saved")

        # Exit app
        self.exit(return_code=0)

    @on(Button.Pressed, "#cancel")
    def action_quit(self) -> None:
        """Quit without recovering."""
        logger.info("Recovery cancelled")
        self.exit(return_code=1)

    def _update_stats(self) -> None:
        """Update the statistics display."""
        selected_count = len(self.selected_indices)
        selected_size = sum(
            self.recovered_files[i].size for i in self.selected_indices
        )

        stats_widget = self.query_one(RecoveryStats)
        stats_widget.update_stats(selected_count, selected_size)


def run_recovery_ui(recovered_files: List[CarvedFile], output_dir: str) -> int:
    """
    Run the interactive recovery UI.

    Args:
        recovered_files: List of recovered files
        output_dir: Output directory for recovered files

    Returns:
        Exit code (0 = success, 1 = cancelled)
    """
    if not recovered_files:
        logger.error("No files to recover")
        return 1

    app = RecoveryTUI(recovered_files, output_dir)
    return app.run()
