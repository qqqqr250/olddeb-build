#!/bin/bash
# Export a completed build as a rootfs tarball. Usage: ./scripts/make-rootfs.sh [i386|amd64]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="${1:-i386}"
WORK="${WORK:-/var/tmp/olddeb-build}"

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -E -- "$0" "$@"
fi

CHROOT="$WORK/$ARCH/chroot"
[ -d "$CHROOT" ] || {
    echo "ERROR: $CHROOT not found. Build first: ./scripts/build.sh $ARCH" >&2
    exit 1
}

# dpkg needs start-stop-daemon. live-build moves it aside while it works, and an
# interrupted run can leave it missing; shipping that would break apt.
if [ ! -x "$CHROOT/sbin/start-stop-daemon" ] &&
   [ ! -x "$CHROOT/usr/sbin/start-stop-daemon" ]; then
    echo "ERROR: start-stop-daemon missing from $CHROOT" >&2
    exit 1
fi

# Package indexes and apt caches are rebuilt on first boot; keep them out of
# the tarball so releases do not carry a stale copy.
rm -rf "$CHROOT"/var/lib/apt/lists/*
rm -f "$CHROOT"/var/cache/apt/*.bin "$CHROOT"/var/cache/apt/archives/*.deb

mkdir -p "$ROOT/out"
OUT="$ROOT/out/olddeb-12-$ARCH-rootfs.tar.zst"

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

echo "==> Packing $CHROOT"
tar -C "$CHROOT" --xattrs --acls --numeric-owner \
    --exclude=./proc/* --exclude=./sys/* --exclude=./dev/* --exclude=./run/* \
    --exclude=./tmp/* --exclude=./var/tmp/* --exclude=./mnt/* --exclude=./media/* \
    --exclude=./etc/ssh/ssh_host_* \
    --exclude=./usr/share/applications/olddeb-install.desktop \
    --exclude=./etc/polkit-1/rules.d/50-olddeb-live-installer.rules \
    --exclude=./etc/sudoers.d/olddeb-live \
    -cf "$TMP" .

# Compress from a regular file so zstd can use all cores.
echo "==> Compressing"
zstd -19 -T0 -f "$TMP" -o "$OUT"
rm -f "$TMP"
trap - EXIT

sha256sum "$OUT" > "$OUT.sha256"
chmod 0644 "$OUT" "$OUT.sha256"
ls -lh "$OUT"
