#!/bin/bash
# Turn repo/*.deb into a flat apt repository (Packages + Release).
#
# Usage: ./scripts/make-repo.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO="${REPO:-$ROOT/repo}"

[ -d "$REPO" ] || {
    echo "ERROR: $REPO not found; run scripts/make-packages.sh first" >&2
    exit 1
}

cd "$REPO"
rm -f Packages Packages.gz Release InRelease Release.gpg

dpkg-scanpackages -m . /dev/null > Packages
gzip -9c Packages > Packages.gz
# Write to a temporary file: apt-ftparchive would otherwise hash the empty
# Release created by the shell redirection and list Release inside itself.
apt-ftparchive \
    -o APT::FTPArchive::Release::Origin="OldDeb" \
    -o APT::FTPArchive::Release::Label="OldDeb" \
    -o APT::FTPArchive::Release::Suite="olddeb" \
    -o APT::FTPArchive::Release::Codename="olddeb" \
    -o APT::FTPArchive::Release::Architectures="all amd64 i386" \
    release . > Release.tmp
mv Release.tmp Release

echo "Repository: $REPO"
grep -E '^(Package|Version|Architecture):' Packages | paste - - - | sed 's/^/  /'
echo
ls -lh Packages Packages.gz Release
