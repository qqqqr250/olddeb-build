#!/bin/bash
# Prepare a minimal i386 sysroot for building static 32-bit binaries on a
# 64-bit host. The packages are downloaded, not installed, so no root is
# needed. The resulting binaries are statically linked and therefore do not
# depend on the host's (or the target's) glibc version.
#
# Usage: ./scripts/setup-i386-sysroot.sh [SYSDIR]
# Default: <repo>/.cache/i386-sysroot
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SYSROOT="${1:-$ROOT/.cache/i386-sysroot}"
STAMP="$SYSROOT/.olddeb-ready"

if [ -f "$STAMP" ]; then
    echo "i386 sysroot already prepared: $SYSROOT"
    exit 0
fi

command -v gcc >/dev/null 2>&1 || {
    echo "ERROR: gcc is not installed" >&2
    exit 1
}

if ! dpkg --print-foreign-architectures | grep -qx i386; then
    echo "ERROR: the i386 architecture is not enabled." >&2
    echo "Run: sudo dpkg --add-architecture i386 && sudo apt-get update" >&2
    exit 1
fi

GCC_MAJOR="$(gcc -dumpversion | cut -d. -f1)"
PKGS=(
    "libc6:i386"
    "libc6-dev:i386"
    "libgcc-s1:i386"
    "libgcc-${GCC_MAJOR}-dev:i386"
    "linux-libc-dev:i386"
)

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "==> downloading i386 build packages"
( cd "$TMP" && apt-get download "${PKGS[@]}" )

mkdir -p "$SYSROOT"
for deb in "$TMP"/*.deb; do
    dpkg-deb -x "$deb" "$SYSROOT"
done

# Debian/Ubuntu merged-usr packages install into /usr/lib/i386-linux-gnu,
# while the linker scripts still name /lib/... paths. Provide the aliases.
mkdir -p "$SYSROOT/lib"
ln -sfn ../usr/lib/i386-linux-gnu "$SYSROOT/lib/i386-linux-gnu"
ln -sfn ../usr/lib/ld-linux.so.2 "$SYSROOT/lib/ld-linux.so.2"

touch "$STAMP"
echo "i386 sysroot ready: $SYSROOT"
