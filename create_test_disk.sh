#!/bin/bash
# Create a test disk image for testing file recovery
# This creates an unencrypted APFS disk image that can be used to test the recovery tool

set -e  # Exit on error

# Configuration
IMAGE_NAME="test_recovery"
IMAGE_SIZE="100m"  # 100 MB - small enough for testing
VOLUME_NAME="TestRecovery"
TEST_DIR="./test_files"

echo "========================================================================"
echo "Creating Test Disk Image for File Recovery Testing"
echo "========================================================================"

# Step 1: Create test files directory with sample files
echo ""
echo "Step 1: Creating test files..."
mkdir -p "$TEST_DIR"

# Create a test JPEG (small valid JPEG with proper header/footer)
# JPEG header: FFD8FF, footer: FFD9
echo "  Creating test.jpg..."
printf '\xFF\xD8\xFF\xE0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00' > "$TEST_DIR/test.jpg"
# Add some random data
dd if=/dev/urandom bs=1024 count=10 >> "$TEST_DIR/test.jpg" 2>/dev/null
# Add JPEG footer
printf '\xFF\xD9' >> "$TEST_DIR/test.jpg"

# Create a test PNG
echo "  Creating test.png..."
printf '\x89PNG\r\n\x1a\n' > "$TEST_DIR/test.png"
dd if=/dev/urandom bs=1024 count=5 >> "$TEST_DIR/test.png" 2>/dev/null
printf 'IEND\xAE\x42\x60\x82' >> "$TEST_DIR/test.png"

# Create a test PDF
echo "  Creating test.pdf..."
cat > "$TEST_DIR/test.pdf" << 'EOF'
%PDF-1.4
1 0 obj
<<
/Type /Catalog
/Pages 2 0 R
>>
endobj
2 0 obj
<<
/Type /Pages
/Kids [3 0 R]
/Count 1
>>
endobj
3 0 obj
<<
/Type /Page
/Parent 2 0 R
/MediaBox [0 0 612 792]
/Contents 4 0 R
>>
endobj
4 0 obj
<<
/Length 44
>>
stream
BT
/F1 12 Tf
100 700 Td
(Test PDF) Tj
ET
endstream
endobj
xref
0 5
0000000000 65535 f
0000000009 00000 n
0000000058 00000 n
0000000115 00000 n
0000000214 00000 n
trailer
<<
/Size 5
/Root 1 0 R
>>
startxref
306
%%EOF
EOF

# Create a test text file
echo "  Creating test.txt..."
echo "This is a test file for recovery." > "$TEST_DIR/test.txt"
echo "It contains multiple lines of text." >> "$TEST_DIR/test.txt"
echo "We will delete it and try to recover it." >> "$TEST_DIR/test.txt"

# Create a test ZIP
echo "  Creating test.zip..."
cd "$TEST_DIR"
echo "Sample content" > sample.txt
zip -q test.zip sample.txt
rm sample.txt
cd ..

echo "  ✓ Created 5 test files (jpg, png, pdf, txt, zip)"

# Step 2: Create disk image
echo ""
echo "Step 2: Creating disk image..."
if [ -f "${IMAGE_NAME}.dmg" ]; then
    echo "  Removing existing ${IMAGE_NAME}.dmg..."
    rm "${IMAGE_NAME}.dmg"
fi

# Create a regular DMG with HFS+ (more compatible than APFS sparse images)
hdiutil create -size "$IMAGE_SIZE" -fs "HFS+" -volname "$VOLUME_NAME" \
    "${IMAGE_NAME}" > /dev/null

echo "  ✓ Created ${IMAGE_NAME}.dmg ($IMAGE_SIZE)"

# Step 3: Mount the disk image
echo ""
echo "Step 3: Mounting disk image..."
MOUNT_OUTPUT=$(hdiutil attach "${IMAGE_NAME}.dmg" | grep "/Volumes/$VOLUME_NAME")
DEVICE=$(echo "$MOUNT_OUTPUT" | awk '{print $1}')
MOUNT_POINT="/Volumes/$VOLUME_NAME"

echo "  ✓ Mounted at: $MOUNT_POINT"
echo "  ✓ Device: $DEVICE"

# Step 4: Copy test files to the disk image
echo ""
echo "Step 4: Copying test files to disk image..."
cp -v "$TEST_DIR"/* "$MOUNT_POINT/"

# Step 5: Show instructions
echo ""
echo "========================================================================"
echo "Test Environment Ready!"
echo "========================================================================"
echo ""
echo "Disk Image: ${IMAGE_NAME}.sparseimage"
echo "Mount Point: $MOUNT_POINT"
echo "Device: $DEVICE"
echo ""
echo "Files on test disk:"
ls -lh "$MOUNT_POINT"
echo ""
echo "========================================================================"
echo "TESTING INSTRUCTIONS"
echo "========================================================================"
echo ""
echo "To test file recovery:"
echo ""
echo "1. Delete test files from the mounted volume:"
echo "   rm $MOUNT_POINT/test.jpg"
echo "   rm $MOUNT_POINT/test.png"
echo "   rm $MOUNT_POINT/test.pdf"
echo "   # (or delete all: rm $MOUNT_POINT/*)"
echo ""
echo "2. Check TRIM status (should be disabled on disk images):"
echo "   macos-recovery check-disk $DEVICE"
echo ""
echo "3. Run recovery scan:"
echo "   sudo macos-recovery scan --path $MOUNT_POINT --mode deep"
echo ""
echo "4. When done testing, unmount the disk image:"
echo "   hdiutil detach $MOUNT_POINT"
echo ""
echo "5. To remount later:"
echo "   hdiutil attach ${IMAGE_NAME}.dmg"
echo ""
echo "6. To delete the test environment:"
echo "   ./cleanup_test_disk.sh"
echo ""
echo "NOTE: The disk image is unencrypted and TRIM is disabled,"
echo "      making it ideal for testing file recovery!"
echo "========================================================================"
