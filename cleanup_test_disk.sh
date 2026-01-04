#!/bin/bash
# Cleanup test disk image and test files
# Run this script to remove all test artifacts created by create_test_disk.sh

set -e  # Exit on error

IMAGE_NAME="test_recovery"
VOLUME_NAME="TestRecovery"
TEST_DIR="./test_files"
MOUNT_POINT="/Volumes/$VOLUME_NAME"

echo "========================================================================"
echo "Cleaning Up Test Disk Image"
echo "========================================================================"

# Step 1: Unmount disk image if mounted
echo ""
echo "Step 1: Checking if disk image is mounted..."
if [ -d "$MOUNT_POINT" ]; then
    echo "  Unmounting $MOUNT_POINT..."
    hdiutil detach "$MOUNT_POINT" 2>/dev/null || echo "  (Already unmounted)"
    echo "  ✓ Unmounted"
else
    echo "  ✓ Disk image not mounted"
fi

# Step 2: Remove disk image file
echo ""
echo "Step 2: Removing disk image file..."
if [ -f "${IMAGE_NAME}.dmg" ]; then
    rm "${IMAGE_NAME}.dmg"
    echo "  ✓ Removed ${IMAGE_NAME}.dmg"
elif [ -f "${IMAGE_NAME}.sparseimage" ]; then
    rm "${IMAGE_NAME}.sparseimage"
    echo "  ✓ Removed ${IMAGE_NAME}.sparseimage"
else
    echo "  ✓ No disk image found"
fi

# Step 3: Remove test files directory
echo ""
echo "Step 3: Removing test files directory..."
if [ -d "$TEST_DIR" ]; then
    rm -rf "$TEST_DIR"
    echo "  ✓ Removed $TEST_DIR"
else
    echo "  ✓ No test files directory found"
fi

# Step 4: Remove recovered files if they exist
echo ""
echo "Step 4: Removing recovered files (if any)..."
if [ -d "./recovered" ]; then
    read -p "  Remove ./recovered directory? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        rm -rf "./recovered"
        echo "  ✓ Removed ./recovered"
    else
        echo "  ✓ Kept ./recovered"
    fi
else
    echo "  ✓ No recovered files found"
fi

echo ""
echo "========================================================================"
echo "Cleanup Complete!"
echo "========================================================================"
echo ""
echo "All test artifacts have been removed."
echo ""
