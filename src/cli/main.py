"""Main CLI entry point for macOS file recovery tool."""

import sys
from pathlib import Path
from typing import Optional

import click

from src.cli.tui import run_recovery_ui
from src.core.permissions import check_permissions, print_permission_instructions, require_permissions
from src.core.scanner import ScanMode, Scanner
from src.recovery.reconstructor import FileReconstructor
from src.recovery.signatures import SignatureDatabase
from src.utils.logger import logger, setup_logger


@click.group(invoke_without_command=True)
@click.pass_context
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose logging")
def cli(ctx: click.Context, verbose: bool) -> None:
    """macOS File Recovery CLI Tool - Recover deleted files from macOS."""
    # Setup logging
    import logging
    log_level = logging.DEBUG if verbose else logging.INFO
    setup_logger(level=log_level)

    # If no subcommand, show help
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


@cli.command()
@click.option(
    "--path",
    default="~/",
    help="Path to scan for deleted files (e.g., ~/Desktop, ~/Documents)",
)
@click.option(
    "--types",
    help="Comma-separated list of file types to recover (e.g., jpg,png,mp4)",
)
@click.option(
    "--output",
    default="./recovered",
    help="Output directory for recovered files",
)
@click.option(
    "--mode",
    type=click.Choice(["quick", "deep"], case_sensitive=False),
    default="quick",
    help="Scan mode: quick (faster, limited) or deep (thorough, slower)",
)
@click.option(
    "--max-files",
    type=int,
    help="Maximum number of files to recover (default: unlimited)",
)
@click.option(
    "--no-interactive",
    is_flag=True,
    help="Skip interactive selection and recover all files automatically",
)
def scan(
    path: str,
    types: Optional[str],
    output: str,
    mode: str,
    max_files: Optional[int],
    no_interactive: bool,
) -> None:
    """Scan for and recover deleted files."""
    logger.info("macOS File Recovery Tool")
    logger.info("=" * 70)

    # Check permissions
    if not require_permissions():
        sys.exit(1)

    # Expand path
    target_path = str(Path(path).expanduser().resolve())
    logger.info(f"Target path: {target_path}")

    # Parse file types
    file_types = None
    if types:
        file_types = [t.strip().lower() for t in types.split(",")]
        logger.info(f"File types: {', '.join(file_types)}")

    # Create output directory
    output_path = Path(output).resolve()
    output_path.mkdir(parents=True, exist_ok=True)
    logger.info(f"Output directory: {output_path}")

    # Determine scan mode
    scan_mode = ScanMode.DEEP if mode.lower() == "deep" else ScanMode.QUICK
    logger.info(f"Scan mode: {scan_mode.value}")

    # Initialize scanner
    logger.info("Initializing scanner...")
    scanner = Scanner(target_path=target_path, file_types=file_types)

    # Perform scan
    logger.info("Starting scan...")
    logger.info("=" * 70)

    recovered_files = scanner.scan(mode=scan_mode, max_files=max_files)

    if not recovered_files:
        logger.warning("No files found for recovery")
        sys.exit(0)

    logger.info(f"\nScan complete: Found {len(recovered_files)} recoverable file(s)")

    # Show summary
    logger.info("\nFile Summary:")
    logger.info("-" * 70)

    # Count by type
    type_counts = {}
    for file in recovered_files:
        ext = file.extension
        type_counts[ext] = type_counts.get(ext, 0) + 1

    for ext, count in sorted(type_counts.items()):
        logger.info(f"  {ext.upper()}: {count} file(s)")

    logger.info("-" * 70)

    # Recovery phase
    if no_interactive:
        # Auto-recover all files
        logger.info("\nRecovering all files...")
        reconstructor = FileReconstructor(str(output_path))
        saved_paths = reconstructor.reconstruct_files(recovered_files)
        logger.info(f"\nRecovery complete: {len(saved_paths)} file(s) saved to {output_path}")
    else:
        # Interactive selection
        logger.info("\nLaunching interactive file selector...")
        exit_code = run_recovery_ui(recovered_files, str(output_path))
        sys.exit(exit_code)


@cli.command()
def check_perms() -> None:
    """Check if required permissions are granted."""
    logger.info("Checking permissions...")
    logger.info("=" * 70)

    fda, admin = check_permissions()

    if fda and admin:
        logger.info("\n✓ All required permissions are available")
        logger.info("You can now run file recovery scans")
    elif fda:
        logger.info("\n⚠ Full Disk Access is granted, but not running as admin")
        logger.info("Some disk operations may require sudo")
    else:
        logger.error("\n✗ Full Disk Access is NOT granted")
        print_permission_instructions()
        sys.exit(1)


@cli.command()
@click.argument("disk_path")
def check_disk(disk_path: str) -> None:
    """Check disk information and TRIM status."""
    from src.core.disk_access import DiskAccessor

    logger.info(f"Checking disk: {disk_path}")
    logger.info("=" * 70)

    disk = DiskAccessor(disk_path)

    if not disk.disk_info:
        logger.error("Failed to get disk information")
        sys.exit(1)

    info = disk.disk_info

    logger.info(f"Device: {info.device_path}")
    logger.info(f"Filesystem: {info.filesystem}")
    logger.info(f"Volume Name: {info.volume_name}")
    logger.info(f"Size: {info.size_bytes / (1024**3):.2f} GB")
    logger.info(f"Mount Point: {info.mount_point or 'Not mounted'}")

    if info.trim_enabled:
        logger.warning(
            "\n⚠ WARNING: TRIM is ENABLED on this disk"
            "\nDeleted data may be permanently erased. Recovery success will be limited."
            "\nFor best results, scan immediately after file deletion."
        )
    else:
        logger.info("\n✓ TRIM is disabled - better recovery chances")


@cli.command()
def list_signatures() -> None:
    """List all supported file types."""
    logger.info("Supported File Types:")
    logger.info("=" * 70)

    db = SignatureDatabase()
    extensions = db.get_all_extensions()

    logger.info(f"\nTotal: {len(extensions)} file type(s)\n")

    # Group by category
    categories = {
        "Images": ["jpg", "jpeg", "png", "gif", "bmp", "tiff", "tif", "psd", "ico", "cr2", "nef"],
        "Videos": ["mp4", "mov", "avi", "mkv", "m4v"],
        "Audio": ["mp3", "wav", "flac"],
        "Documents": ["pdf", "docx", "xlsx", "pptx", "rtf"],
        "Archives": ["zip", "rar", "7z", "gz", "bz2", "tar"],
        "Databases": ["db", "sqlite", "sqlite3"],
        "Other": [],
    }

    categorized = set()
    for category, exts in categories.items():
        matches = [ext for ext in extensions if ext in exts]
        if matches:
            logger.info(f"{category}:")
            logger.info(f"  {', '.join(matches)}")
            categorized.update(matches)

    # List uncategorized
    uncategorized = [ext for ext in extensions if ext not in categorized and ext]
    if uncategorized:
        logger.info(f"\nOther:")
        logger.info(f"  {', '.join(uncategorized)}")


def main() -> None:
    """Main entry point."""
    try:
        cli()
    except KeyboardInterrupt:
        logger.info("\n\nOperation cancelled by user")
        sys.exit(130)
    except Exception as e:
        logger.error(f"\nFatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
