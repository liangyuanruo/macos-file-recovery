# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A Python-based CLI tool for recovering deleted files from macOS using signature-based file carving. The tool scans disks for file signatures (magic bytes), identifies recoverable files, and presents them in an interactive TUI for selective recovery.

**Language**: Python 3.9+
**UI Framework**: Textual (for TUI)
**Key Dependencies**: pytsk3, pyobjc, click, rich

## Development Commands

### Setup
```bash
# Install system dependencies
brew install sleuthkit libmagic python@3.11

# Create virtual environment and install
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
pip install -e .
```

### Running the Tool
```bash
# Check permissions
macos-recovery check-perms

# Quick scan
macos-recovery scan --path ~/Desktop

# Deep scan with file type filter
macos-recovery scan --path ~/Documents --mode deep --types pdf,docx

# Non-interactive recovery
macos-recovery scan --path ~/Downloads --no-interactive --output ./recovered
```

### Development
```bash
make format        # Format code with black and isort
make lint          # Run flake8 and pylint
make type-check    # Run mypy type checking
make test          # Run pytest
make clean         # Remove build artifacts
```

## Architecture

### High-Level Design

The codebase follows a layered architecture:

1. **CLI Layer** (`src/cli/`): User interface and command handling
2. **Core Layer** (`src/core/`): Disk access, permissions, scanning orchestration
3. **Recovery Layer** (`src/recovery/`): File carving engine, signature matching, reconstruction
4. **Utility Layer** (`src/utils/`): Logging, progress tracking

### Key Components

#### Core Module (`src/core/`)

**permissions.py** - Permission checking and validation
- `check_full_disk_access()`: Verifies Full Disk Access is granted
- `check_admin_privileges()`: Checks if running as root
- `require_permissions()`: Enforces permission requirements
- `print_permission_instructions()`: Shows user how to grant FDA

**disk_access.py** - Low-level disk I/O operations
- `DiskInfo`: Dataclass for disk metadata (filesystem, size, TRIM status)
- `DiskAccessor`: Main class for reading disk data
  - `open_disk()`: Opens raw disk device for reading
  - `read_sectors()`: Reads specific disk sectors
  - `read_chunk()`: Reads arbitrary byte ranges
  - `get_raw_device_path()`: Converts `/dev/disk` to `/dev/rdisk` for faster I/O
- `list_disks()`: Enumerates available disks
- `get_disk_from_path()`: Maps filesystem path to disk device

**scanner.py** - Orchestrates scanning process
- `ScanMode`: Enum for QUICK vs DEEP scan modes
- `Scanner`: Main scanning coordinator
  - `scan()`: Executes scan based on mode
  - `_deep_scan()`: Full disk carving (signature-based)
  - `_quick_scan()`: Limited scan (first 10GB, max 100 files)

#### Recovery Module (`src/recovery/`)

**signatures.py** - File signature database
- `FileSignature`: Represents a file type signature
  - `matches_header()`: Checks if bytes match signature
  - `find_footer()`: Locates file footer (if defined)
- `SignatureDatabase`: Manages all signatures
  - `load_signatures()`: Loads from JSON file
  - `get_signatures_for_extensions()`: Filters by file type
  - `find_matches()`: Scans data for signature matches

**carver.py** - File carving engine
- `CarvedFile`: Dataclass for recovered file metadata
- `FileCarver`: Main carving engine
  - `carve()`: Scans disk for files
  - `_extract_file()`: Extracts single file data
  - `_extract_until_footer()`: Reads until footer found
  - `_extract_by_max_size()`: Reads up to max file size
  - `_calculate_confidence()`: Scores recovery confidence (0-100%)

**reconstructor.py** - File reconstruction and saving
- `FileReconstructor`: Handles saving recovered files
  - `reconstruct_file()`: Saves single carved file
  - `reconstruct_files()`: Batch saves multiple files
  - `_generate_filename()`: Creates unique filename with timestamp/offset
  - `_get_unique_path()`: Ensures no filename conflicts

#### CLI Module (`src/cli/`)

**main.py** - CLI entry point
- `cli()`: Main Click group
- `scan()`: Scan command with all options
- `check_perms()`: Permission checking command
- `check_disk()`: Disk info command
- `list_signatures()`: List supported file types

**tui.py** - Interactive TUI
- `RecoveryTUI`: Textual app for file selection
  - Row selection with checkboxes
  - Keyboard shortcuts (a=select all, d=deselect all, r=recover, q=quit)
  - Real-time statistics display
- `RecoveryStats`: Widget for showing selection stats
- `run_recovery_ui()`: Entry point for TUI

### Data Flow

1. **Initialization**: User runs `macos-recovery scan --path ~/Desktop --types jpg,png`
2. **Permission Check**: `require_permissions()` verifies Full Disk Access
3. **Disk Access**: `get_disk_from_path()` maps path to device, `DiskAccessor` opens device
4. **Signature Loading**: `SignatureDatabase` loads and filters signatures by type
5. **Scanning**: `Scanner.scan()` coordinates carving:
   - `FileCarver` reads disk in 1MB chunks
   - `SignatureDatabase.find_matches()` locates file headers
   - `FileCarver._extract_file()` extracts file data to footer/max size
   - Confidence score calculated per file
6. **Selection**: `RecoveryTUI` displays files, user selects which to recover
7. **Recovery**: `FileReconstructor` saves selected files to output directory

### File Signature Database

Located at `config/file_signatures.json`. Each signature includes:
- `extensions`: File extensions (e.g., `["jpg", "jpeg"]`)
- `header`: Hex string of file header/magic bytes
- `footer`: Optional hex string of file footer
- `max_size`: Maximum expected file size
- `offset`: Byte offset where header appears (usually 0)
- `secondary_header`: Optional additional validation header

## Important Technical Details

### TRIM and Recovery Success

Modern Macs have TRIM enabled on SSDs, which **permanently erases deleted data**. The tool checks TRIM status via `diskutil info` and warns users. Recovery success rates:
- SSD with TRIM (immediate scan): 30-50%
- SSD with TRIM (delayed scan): 5-15%
- HDD or TRIM disabled: 60-80%

### Full Disk Access Requirement

The tool MUST have Full Disk Access to read raw disk devices. Key checks:
1. `check_full_disk_access()` tries to access protected files
2. If denied, `print_permission_instructions()` shows detailed setup steps
3. User must add Terminal.app and Python interpreter to FDA list
4. Terminal must be restarted after granting

### Raw Device Access

For performance, the tool uses **raw device paths** (`/dev/rdisk` instead of `/dev/disk`):
- `get_raw_device_path()` converts device paths
- Opens with `buffering=0` for unbuffered I/O
- Significantly faster than buffered access

### Confidence Scoring

`FileCarver._calculate_confidence()` scores each recovered file:
- Base: 50%
- +20%: Header matches (always true if carved)
- +20%: Footer matches and at end of data
- +10%: Footer found but not at end
- +5%: Size within expected range
- +5%: Low null byte ratio (< 10%)
- -30%: High null byte ratio (> 90%, likely empty space)

## Common Development Patterns

### Adding a New File Type

1. Add signature to `config/file_signatures.json`:
```json
"newtype": {
  "extensions": ["ext"],
  "mime_type": "application/newtype",
  "header": "DEADBEEF",
  "footer": "CAFEBABE",
  "max_size": 10485760
}
```

2. Test with known file of that type

### Error Handling

- **IOError**: Disk read failures are caught and logged, scan continues
- **PermissionError**: Caught at disk open, user redirected to setup instructions
- **KeyboardInterrupt**: Handled gracefully in main.py, exits with code 130

### Type Hints

All code uses comprehensive type hints:
- Function parameters and return types annotated
- `Optional[T]` for nullable values
- `List[T]`, `Dict[K, V]`, etc. for collections
- Dataclasses use type annotations

### Logging

- `logger` from `src/utils/logger.py` used throughout
- Levels: DEBUG (verbose), INFO (default), WARNING, ERROR
- Console output formatted for readability
- Optional file logging available

## Testing Strategy

### Unit Tests (TODO)
- `test_signatures.py`: Signature matching accuracy
- `test_carver.py`: File extraction logic
- `test_permissions.py`: Permission checking

### Integration Tests (TODO)
- Create test disk images with known deleted files
- Verify recovery accuracy across file types
- Test APFS and HFS+ filesystems

### Manual Testing
```bash
# Create test disk image
hdiutil create -size 100m -fs APFS -volname TestDisk test.dmg
hdiutil attach test.dmg
cp test_files/* /Volumes/TestDisk/
rm /Volumes/TestDisk/*
hdiutil detach /Volumes/TestDisk

# Test recovery
macos-recovery scan --path test.dmg --mode deep
```

## Debugging Tips

### Enable Verbose Logging
```bash
macos-recovery -v scan --path ~/Desktop --mode deep
```

### Test Permission Check
```bash
macos-recovery check-perms
```

### Check Disk TRIM Status
```bash
macos-recovery check-disk /dev/disk2s1
```

### Python Debugger
Add breakpoint in code:
```python
import pdb; pdb.set_trace()
```

## Known Limitations

1. **FileVault Encryption (CRITICAL)**: Cannot scan FileVault-encrypted volumes
   - Raw disk access bypasses the decryption layer, reading encrypted gibberish
   - Detection added in `DiskAccessor._get_disk_info()` to check FileVault status and abort with clear error message
   - Users must disable FileVault temporarily or use external unencrypted drives
   - Most modern Macs have FileVault enabled by default on the boot drive
   - Checked via `diskutil info` parsing the "FileVault: Yes/No" field

2. **APFS Sealed System Volumes**: Cannot scan sealed system snapshots
   - macOS uses Signed System Volume (SSV) with read-only sealed snapshots (e.g., `/dev/disk3s1s1`)
   - Detection added in `_get_disk_info()` to identify sealed volumes via "Sealed: Yes" or snapshot device names
   - `get_disk_from_path()` improved to use `df` command which properly resolves firmlinks
   - Correctly maps user paths like `/Users/...` to the Data volume (`/dev/diskXs5`) not the system snapshot
   - Previous implementation used `psutil.disk_partitions()` which incorrectly returned the root mount `/` pointing to the sealed snapshot

3. **Root Privileges**: Raw disk access requires `sudo` even with Full Disk Access granted
   - Opening `/dev/rdisk*` devices requires effective UID 0 (root)
   - Updated error messages to clearly state "requires root privileges" instead of just "Full Disk Access"
   - Added upfront warning in `require_permissions()` when not running as root

4. **TRIM**: SSD TRIM permanently erases data, limiting recovery
   - Modern SSDs have TRIM enabled by default
   - Once TRIM runs, deleted data is zeroed out at the hardware level
   - Checked via `diskutil info` parsing "TRIM Support: Yes/No"

5. **File Fragmentation**: Assumes contiguous storage, fragmented files may fail
   - File carving expects files stored in sequential blocks
   - Fragmented files may result in partial or corrupted recovery

6. **Metadata Recovery**: Current "quick mode" is limited; full pytsk3 integration needed for proper metadata-based recovery

7. **Large Files**: Very large files (>2GB) may be slow to extract

## Code Style

- **Line Length**: 100 characters (enforced by black)
- **Imports**: Sorted with isort (stdlib, third-party, local)
- **Docstrings**: Google style with Args/Returns sections
- **Naming**: snake_case for functions/variables, PascalCase for classes
- **Type Hints**: Required on all function signatures

## Performance Considerations

- **Chunk Size**: Default 1MB balances memory and I/O efficiency
- **Overlap**: Chunks overlap by signature size to catch boundary matches
- **Memory Mapping**: Consider using `mmap` for very large files
- **Parallel Scanning**: Future enhancement could scan multiple regions in parallel

## Future Enhancements

1. **Full Metadata Recovery**: Complete pytsk3 integration for filesystem-level recovery
2. **Image Preview**: Show thumbnails in TUI
3. **Resume Capability**: Save scan progress and resume later
4. **Smart Filtering**: ML-based confidence scoring
5. **GUI Version**: Native macOS GUI with SwiftUI
6. **Network Recovery**: Scan remote disks via SSH
