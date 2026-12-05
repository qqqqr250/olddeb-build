#!/bin/bash
# Build the static fetch binaries from the vendored upstream source.
#
# Both binaries are statically linked, so they run on bookworm (and on old
# i386 machines) without depending on the build host's glibc version. The
# i386 build uses a small sysroot prepared by scripts/setup-i386-sysroot.sh.
#
# The binaries are staged into olddeb-base by scripts/make-packages.sh. The
# wrapper in packaging/olddeb-base/fetch selects the right one at run time,
# which keeps olddeb-base Architecture: all and lets `apt upgrade` deliver
# fetch without adding a new package.
#
# Usage: ./scripts/build-fetch.sh [OUTPUT_DIR]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/packaging/olddeb-fetch/upstream"
BINOUT="${1:-${BINOUT:-$ROOT/.cache/fetch}}"
SYSROOT="${I386_SYSROOT:-$ROOT/.cache/i386-sysroot}"
UPSTREAM_VERSION="$(cat "$SRC/VERSION")"

mkdir -p "$BINOUT"

CFLAGS="-O2 -static"
DEFS=(
    -DFETCH_VERSION="\"$UPSTREAM_VERSION\""
    -DFETCH_CODENAME="\"Overclocked ASCII\""
    -DFETCH_OS="\"Linux\""
)

echo "==> building fetch $UPSTREAM_VERSION (amd64)"
gcc $CFLAGS "${DEFS[@]}" -DFETCH_ARCH='"x86_64"' \
    -o "$BINOUT/fetch-amd64" "$SRC/fetch.c" -lm
strip --strip-all "$BINOUT/fetch-amd64"

if [ ! -f "$SYSROOT/.olddeb-ready" ]; then
    "$ROOT/scripts/setup-i386-sysroot.sh" "$SYSROOT"
fi

GCC_LIBDIR="$(find "$SYSROOT/usr/lib/gcc" -maxdepth 2 -type d -name '[0-9]*' | head -n1)"
[ -n "$GCC_LIBDIR" ] || {
    echo "ERROR: no gcc runtime directory in $SYSROOT" >&2
    exit 1
}

echo "==> building fetch $UPSTREAM_VERSION (i386)"
gcc -m32 $CFLAGS --sysroot="$SYSROOT" -B"$GCC_LIBDIR/" -L"$GCC_LIBDIR" \
    "${DEFS[@]}" -DFETCH_ARCH='"i686"' \
    -o "$BINOUT/fetch-i386" "$SRC/fetch.c" -lm
strip --strip-all "$BINOUT/fetch-i386"

# Smoke-test both binaries on this host. The i386 one runs directly on an
# x86_64 kernel with IA32 emulation, which the build host has.
"$BINOUT/fetch-amd64" --benchmark --frames 3 >/dev/null
"$BINOUT/fetch-i386" --benchmark --frames 3 >/dev/null

echo "built $BINOUT/fetch-amd64"
echo "built $BINOUT/fetch-i386"
