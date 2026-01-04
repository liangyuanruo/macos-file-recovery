"""Permission checking and validation for macOS Full Disk Access."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Tuple

from src.utils.logger import logger


def check_full_disk_access() -> bool:
    """
    Check if the application has Full Disk Access permissions.

    This is done by attempting to access a protected system file that
    requires Full Disk Access on macOS.

    Returns:
        True if Full Disk Access is granted, False otherwise
    """
    # Try to access a protected file that requires Full Disk Access
    protected_paths = [
        Path("/Library/Application Support/com.apple.TCC/TCC.db"),
        Path.home() / "Library/Mail",
        Path("/private/var/db/diagnostics"),
    ]

    for path in protected_paths:
        try:
            test_path = path
            if test_path.exists():
                # Try to list contents (for directories) or read metadata
                if test_path.is_dir():
                    list(test_path.iterdir())
                else:
                    test_path.stat()
                return True
        except (PermissionError, OSError):
            continue

    return False


def check_admin_privileges() -> bool:
    """
    Check if the current process has admin/root privileges.

    Returns:
        True if running as root/admin, False otherwise
    """
    return os.geteuid() == 0


def get_python_path() -> str:
    """
    Get the current Python interpreter path.

    Returns:
        Full path to the Python interpreter
    """
    return sys.executable


def check_permissions() -> Tuple[bool, bool]:
    """
    Check all required permissions for file recovery.

    Returns:
        Tuple of (has_full_disk_access, has_admin_privileges)
    """
    fda = check_full_disk_access()
    admin = check_admin_privileges()

    logger.info("Permission check results:")
    logger.info(f"  Full Disk Access: {'✓ Granted' if fda else '✗ Denied'}")
    logger.info(f"  Admin privileges: {'✓ Available' if admin else '✗ Not running as root'}")

    return fda, admin


def print_permission_instructions() -> None:
    """Print detailed instructions for granting Full Disk Access."""
    python_path = get_python_path()

    print("\n" + "=" * 70)
    print("PERMISSION SETUP REQUIRED")
    print("=" * 70)
    print(
        "\nThis tool requires Full Disk Access to scan and recover deleted files."
        "\nPlease follow these steps to grant access:\n"
    )
    print("1. Open System Settings (System Preferences on older macOS)")
    print("2. Go to 'Privacy & Security'")
    print("3. Select 'Full Disk Access' from the left sidebar")
    print("4. Click the '+' button to add an application")
    print("5. Add the following:")
    print(f"   • /Applications/Terminal.app (if running from Terminal)")
    print(f"   • Python interpreter: {python_path}")
    print("\n   To add Python:")
    print("   - In the file picker, press Cmd+Shift+G")
    print(f"   - Paste this path: {python_path}")
    print("   - Click 'Open' and then toggle the switch to enable")
    print("\n6. Toggle the switches to enable access for both")
    print("7. IMPORTANT: Restart your Terminal for changes to take effect")
    print("\n" + "=" * 70)
    print("\nAfter completing these steps, run the command again.")
    print("=" * 70 + "\n")


def verify_disk_access(disk_path: str) -> bool:
    """
    Verify that we can access a specific disk device.

    Args:
        disk_path: Path to the disk device (e.g., '/dev/disk2s1')

    Returns:
        True if disk is accessible, False otherwise
    """
    try:
        # Check if device exists
        disk = Path(disk_path)
        if not disk.exists():
            logger.error(f"Disk device does not exist: {disk_path}")
            return False

        # Try to get disk info using diskutil
        result = subprocess.run(
            ["diskutil", "info", disk_path],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            logger.error(f"Cannot access disk {disk_path}: {result.stderr}")
            return False

        return True

    except Exception as e:
        logger.error(f"Error verifying disk access: {e}")
        return False


def require_permissions() -> bool:
    """
    Check permissions and exit if not granted.

    Returns:
        True if all required permissions are available, False otherwise
    """
    fda, admin = check_permissions()

    if not fda:
        logger.error("Full Disk Access is required to run this tool.")
        print_permission_instructions()
        return False

    if not admin:
        logger.warning(
            "Not running as root. Raw disk scanning requires sudo. "
            "Consider running: sudo macos-recovery scan ..."
        )

    return True
