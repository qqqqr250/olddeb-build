#!/bin/bash
# Stage the pinned Helium browser build for the amd64 image.
#
# Helium publishes x86_64/arm64 builds only, so the i386 edition uses Firefox
# ESR instead. The tarball is not vendored in git; it is downloaded here and
# checked against a pinned SHA-256 so every build ships the same browser.
#
# Usage: ./scripts/fetch-helium.sh DESTDIR [CACHEDIR]
#   DESTDIR   includes.chroot-style tree (opt/helium, usr/share/...)
#   CACHEDIR  download cache, default /var/tmp/olddeb-build/cache
set -euo pipefail

VERSION="0.22.6.1"
ARCHIVE="helium-${VERSION}-x86_64_linux.tar.xz"
URL="https://github.com/imputnet/helium-linux/releases/download/${VERSION}/${ARCHIVE}"
SHA256="5a482e3c832389a4023b767d98d6711779aa5695fb3960148864a87205cc33b6"

DEST="${1:?usage: $0 DESTDIR [CACHEDIR]}"
CACHE="${2:-/var/tmp/olddeb-build/cache}"

mkdir -p "$CACHE" "$DEST"

FILE="$CACHE/$ARCHIVE"
if [ ! -f "$FILE" ] || ! printf '%s  %s\n' "$SHA256" "$FILE" | sha256sum -c --status -; then
    rm -f "$FILE" "$FILE.part"
    echo "==> Downloading Helium $VERSION"
    curl -fL --retry 3 --connect-timeout 20 -o "$FILE.part" "$URL"
    mv "$FILE.part" "$FILE"
fi

if ! printf '%s  %s\n' "$SHA256" "$FILE" | sha256sum -c --status -; then
    echo "ERROR: Helium archive checksum mismatch: $FILE" >&2
    exit 1
fi

echo "==> Staging Helium $VERSION"
rm -rf "$DEST/opt/helium"
mkdir -p "$DEST/opt/helium"
tar -xJf "$FILE" -C "$DEST/opt/helium" --strip-components=1

install -d "$DEST/usr/share/applications" \
           "$DEST/usr/share/icons/hicolor/256x256/apps" \
           "$DEST/usr/share/doc/helium"
install -m 0644 "$DEST/opt/helium/helium.desktop" \
    "$DEST/usr/share/applications/helium.desktop"
install -m 0644 "$DEST/opt/helium/product_logo_256.png" \
    "$DEST/usr/share/icons/hicolor/256x256/apps/helium.png"

chmod 0755 "$DEST/opt/helium/helium" \
           "$DEST/opt/helium/helium-wrapper" \
           "$DEST/opt/helium/helium_crashpad_handler"

printf 'Helium %s (Chromium-based). GPL-3.0; see /usr/share/doc/helium/.\n' \
    "$VERSION" > "$DEST/usr/share/doc/helium/version"
