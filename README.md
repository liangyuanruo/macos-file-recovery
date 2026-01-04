# macOS File Recovery CLI Tool

A powerful command-line tool for recovering deleted files from macOS systems using advanced file carving techniques.

## Features

- **Deep Disk Scanning**: Recover files using signature-based carving
- **Multiple File Types**: Support for 35+ file formats (images, videos, documents, archives, etc.)
- **Interactive TUI**: User-friendly terminal interface for file selection
- **Flexible Scanning**: Quick and deep scan modes
- **Type Filtering**: Filter by specific file extensions
- **Batch Recovery**: Recover multiple files at once

## Supported File Types

### Images
jpg, jpeg, png, gif, tiff, tif, bmp, psd, ico, cr2, nef

### Videos
mp4, m4v, mov, avi, mkv

### Audio
mp3, wav, flac

### Documents
pdf, docx, xlsx, pptx, rtf

### Archives
zip, rar, 7z, gz, bz2, tar

### Databases
db, sqlite, sqlite3, plist

### Executables
exe, dll, class, dmg

And more! Run `macos-recovery list-signatures` to see all supported types.

## Installation

### Prerequisites

- macOS 10.14 (Mojave) or later
- Python 3.9 or higher
- Homebrew (for system dependencies)

### Step 1: Install System Dependencies

```bash
# Install Homebrew if not already installed
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install required libraries
brew install sleuthkit libmagic python@3.11
```

### Step 2: Install Python Package

```bash
# Clone the repository
git clone https://github.com/liangyuanruo/macos-file-recovery.git
cd macos-file-recovery

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install the package
pip install -e .
```

### Step 3: Grant Full Disk Access (CRITICAL)

This tool requires **Full Disk Access** to scan disks and recover files.

1. Open **System Settings** (System Preferences on older macOS)
2. Go to **Privacy & Security**
3. Select **Full Disk Access** from the left sidebar
4. Click the **+** button
5. Add the following applications:
   - `/Applications/Terminal.app` (or your terminal app)
   - Python interpreter (find path with `which python3`)

**To add Python interpreter:**
- In the file picker dialog, press **Cmd+Shift+G**
- Paste your Python path (from `which python3`)
- Click **Open**
- Toggle the switch to enable

6. **Restart Terminal** for changes to take effect

### Step 4: Verify Installation

```bash
# Check permissions
macos-recovery check-perms

# Should output:
# ✓ Full Disk Access: Granted
# ✓ Admin privileges: Available
```

## Usage

### Basic Scan

```bash
# Quick scan of Desktop
macos-recovery scan --path ~/Desktop

# Deep scan (more thorough, slower)
macos-recovery scan --path ~/Documents --mode deep
```

### Filter by File Type

```bash
# Recover only images
macos-recovery scan --path ~/Pictures --types jpg,png,gif

# Recover only videos
macos-recovery scan --path ~/Movies --types mp4,mov,avi

# Recover documents
macos-recovery scan --path ~/Documents --types pdf,docx,xlsx
```

### Advanced Options

```bash
# Specify output directory
macos-recovery scan --path ~/Downloads --output ~/recovered_files

# Limit number of files
macos-recovery scan --path ~/Desktop --max-files 50

# Non-interactive mode (auto-recover all)
macos-recovery scan --path ~/Documents --no-interactive

# Verbose logging
macos-recovery -v scan --path ~/Desktop --mode deep
```

### Utility Commands

```bash
# Check permissions
macos-recovery check-perms

# Check disk information and TRIM status
macos-recovery check-disk /dev/disk2s1

# List all supported file types
macos-recovery list-signatures
```

## Interactive Mode

By default, the tool launches an interactive TUI after scanning:

- **Arrow Keys**: Navigate through files
- **Click/Enter**: Toggle file selection
- **a**: Select all files
- **d**: Deselect all files
- **r**: Recover selected files
- **q**: Quit without recovering

## Testing the Tool

Since this tool requires unencrypted volumes and most modern Macs have FileVault enabled, you can create a test disk image to verify it works:

### Create Test Environment

```bash
# Run the test setup script
./create_test_disk.sh
```

This creates:
- An unencrypted 100MB HFS+ disk image
- Sample test files (JPEG, PNG, PDF, TXT, ZIP)
- Automatically mounts the disk image

### Run Recovery Test

```bash
# 1. Mount the test disk (if not already mounted)
hdiutil attach test_recovery.dmg

# 2. Delete test files to simulate data loss
rm /Volumes/TestRecovery/test.jpg
rm /Volumes/TestRecovery/test.png
rm /Volumes/TestRecovery/test.pdf

# 3. Find the device path
diskutil list | grep TestRecovery
# Note the device (e.g., /dev/disk4s1)

# 4. Check disk status (TRIM should be disabled)
macos-recovery check-disk /dev/disk4s1

# 5. Run recovery scan
sudo macos-recovery scan --path /Volumes/TestRecovery --mode deep

# 6. Select files in the interactive UI and recover them
```

### Cleanup Test Environment

```bash
# Remove all test artifacts
./cleanup_test_disk.sh
```

This removes:
- The disk image file
- Test files directory
- Optionally removes recovered files

**Note**: The disk image is 100MB and unencrypted with TRIM disabled, making it ideal for testing file recovery.

## Important Limitations

### FileVault Encryption (CRITICAL)

- **This tool CANNOT work on FileVault-encrypted volumes**
- Modern Macs have FileVault enabled by default on the boot drive
- Raw disk access to encrypted volumes only reads encrypted data (unreadable)
- **Disabling FileVault is NOT recommended for recovery:**
  - Decryption takes hours, during which TRIM may erase deleted files
  - On SSDs, TRIM typically runs within seconds/minutes of deletion
  - By the time decryption completes, deleted files are usually gone
  - Disabling FileVault is a significant security risk
- **RECOMMENDED**: Use this tool ONLY on:
  - External USB drives (unencrypted)
  - SD cards and memory cards
  - Disk images created without encryption
  - Secondary volumes that were never encrypted
- **For FileVault-encrypted drives**: Use commercial tools like Disk Drill that work at the filesystem layer instead of raw disk level

### TRIM on SSDs (CRITICAL)

- Modern Macs have **TRIM enabled by default** on SSDs
- Once TRIM executes, deleted data is **permanently erased**
- **Recovery success after TRIM: ~5-15%** (vs 60-80% before TRIM)
- **For best results**: Scan **immediately** after accidental deletion

### APFS Encryption

- Encrypted APFS volumes cannot be recovered without the password
- The tool will detect encryption and warn you

### File Fragmentation

- File carving assumes files are stored contiguously on disk
- Fragmented files may result in partial or corrupted recovery

### Permission Requirements

- **Full Disk Access** must be granted manually in System Settings
- Some operations may require `sudo` for disk-level access

## Development

### Install Development Dependencies

```bash
pip install -r requirements-dev.txt
```

### Code Quality Tools

```bash
# Format code
make format

# Run linters
make lint

# Type checking
make type-check

# Run tests
make test

# Clean build artifacts
make clean
```

### Project Structure

```
macos-file-recovery/
├── src/
│   ├── cli/          # CLI and TUI interfaces
│   ├── core/         # Core functionality (disk access, permissions)
│   ├── recovery/     # Recovery engine (carving, signatures)
│   ├── filters/      # Filtering utilities
│   └── utils/        # Common utilities
├── config/           # Configuration files (file signatures)
└── tests/            # Unit and integration tests
```

## How It Works

### File Carving

The tool uses **signature-based file carving**:

1. **Scan**: Read disk in chunks, searching for file signatures (magic bytes)
2. **Identify**: When a signature is found, identify the file type
3. **Extract**: Read data from signature to footer (or max size)
4. **Validate**: Calculate confidence score based on header/footer validity
5. **Present**: Show recovered files in interactive interface
6. **Recover**: Save selected files to output directory

### Scan Modes

- **Quick Mode**: Scans first 10GB of disk, limits to 100 files (faster)
- **Deep Mode**: Scans entire disk for maximum recovery (slower)

## Troubleshooting

### "Permission denied" errors

- Ensure Full Disk Access is granted in System Settings
- Restart Terminal after granting access
- Try running with `sudo` for system disks

### "No files found"

- TRIM may have already erased deleted data
- Try deep scan mode: `--mode deep`
- Check that file types are supported: `macos-recovery list-signatures`

### Low confidence scores

- Files may be fragmented or partially overwritten
- Try recovering anyway - some data may be salvageable
- Lower confidence files have higher chance of corruption

### Tool is very slow

- Deep scanning large disks can take hours
- Use quick mode for faster results
- Limit scan to specific directory instead of entire disk
- Use `--max-files` to stop after finding enough files

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes with proper type hints
4. Run linting and tests
5. Submit a pull request

## License

MIT License - see LICENSE file for details

## Disclaimer

This tool is provided "as is" without warranty of any kind. Always maintain proper backups of important data. File recovery success depends on many factors including:

- Time since deletion
- Disk activity since deletion
- TRIM status
- Filesystem encryption
- File fragmentation

**Recovery is never guaranteed.** Use this tool as a last resort after checking Trash and Time Machine backups.

## Acknowledgments

- Built with [Textual](https://textual.textualize.io/) for the TUI
- Uses [The Sleuth Kit](https://www.sleuthkit.org/) for filesystem analysis
- File signatures from [Gary Kessler's database](https://www.garykessler.net/library/file_sigs.html)

## Support

For issues, questions, or feature requests, please open an issue on [GitHub](https://github.com/liangyuanruo/macos-file-recovery/issues).
