#!/bin/bash
# Build the OldDeb .deb packages from config/includes.chroot.
#
# The image build keeps using includes.chroot directly; these packages carry
# the same files so existing installs can update in place through apt.
#
# Usage: ./scripts/make-packages.sh [VERSION]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-${VERSION:-12.5.0}}"
OUT="${OUT:-$ROOT/repo}"
INCLUDES="$ROOT/config/includes.chroot"
PKG="$ROOT/packaging"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# Never ship byte-code caches from local test runs.
find "$INCLUDES/usr/lib/olddeb" -type d -name __pycache__ -prune \
    -exec rm -rf {} + 2>/dev/null || true

mkdir -p "$OUT"
# The real fetch package from earlier builds is replaced by the transitional
# package below; drop stale copies so the repo only advertises the new one.
rm -f "$OUT"/olddeb-fetch_*.deb

# add PKG DIR_OR_FILE... -- copy paths from includes.chroot
add() {
    local pkg="$1"; shift
    local root="$STAGE/$pkg"
    local p
    for p in "$@"; do
        mkdir -p "$root/$(dirname "$p")"
        cp -a "$INCLUDES/$p" "$root/$p"
    done
}

# put PKG MODE SRC DEST
put() {
    local pkg="$1" mode="$2" src="$3" dest="$4"
    mkdir -p "$STAGE/$pkg/$(dirname "$dest")"
    install -m "$mode" "$src" "$STAGE/$pkg/$dest"
}

stage_common() {
    local pkg="$1"
    put "$pkg" 0644 "$PKG/olddeb-browser/copyright" \
        "usr/share/doc/$pkg/copyright"
}

build() {
    local pkg="$1" arch="$2" deps="$3" size="${4:-}" version="${5:-$VERSION}"
    local root="$STAGE/$pkg"
    local deb="$OUT/${pkg}_${version}_${arch}.deb"

    # Normalise modes: the source tree is checked out group-writable and some
    # scripts are not marked executable, while the image build chmods them.
    find "$root" -type d -exec chmod 0755 {} +
    find "$root" -type f -exec chmod 0644 {} +
    local f
    for f in usr/bin/deshell usr/bin/olddeb-enable-repo \
             usr/bin/fetch usr/lib/olddeb/fetch/fetch-amd64 \
             usr/lib/olddeb/fetch/fetch-i386 \
             usr/lib/olddeb/install-helium etc/X11/xinit/xinitrc \
             usr/lib/olddeb/write-live-motd \
             usr/bin/olddeb-language usr/bin/olddeb-settings \
             usr/bin/olddeb-installer \
             usr/lib/olddeb/live-installer-setup \
             usr/bin/olddeb-store usr/lib/olddeb/olddeb-store-helper \
             usr/lib/olddeb/olddeb-wifi-scan \
             usr/lib/olddeb/olddeb-wifi-connect-ui \
             usr/local/sbin/install-to-disk usr/local/sbin/wifi-connect; do
        [ -f "$root/$f" ] && chmod 0755 "$root/$f"
    done

    [ -n "$size" ] || size="$(du -sk --exclude=DEBIAN "$root" | cut -f1)"

    mkdir -p "$root/DEBIAN"
    sed -e "s|@VERSION@|$version|g" \
        -e "s|@ARCH@|$arch|g" \
        -e "s|@DEPENDS@|$deps|g" \
        -e "s|@SIZE@|$size|g" \
        "$PKG/$pkg/control.in" > "$root/DEBIAN/control"

    local script
    for script in preinst postinst prerm postrm; do
        [ -f "$PKG/$pkg/$script" ] &&
            install -m 0755 "$PKG/$pkg/$script" "$root/DEBIAN/$script"
    done

    if [ -f "$PKG/$pkg/conffiles" ]; then
        install -m 0644 "$PKG/$pkg/conffiles" "$root/DEBIAN/conffiles"
    fi

    dpkg-deb --build --root-owner-group "$root" "$deb" >/dev/null
    echo "built $deb"
}

# ---- olddeb-base ----------------------------------------------------------
# /etc/default/earlyoom, /etc/default/zramswap and /etc/dhcpcd.conf belong to
# other packages; olddeb-base's postinst edits them instead of shipping them.
add olddeb-base \
    etc/olddeb/firewall.nft \
    etc/sysctl.d/99-olddeb-lowram.conf \
    etc/systemd/journald.conf.d/olddeb.conf \
    etc/systemd/system/dhcpcd.service \
    etc/systemd/system/olddeb-resolv.service \
    usr/lib/systemd/system/olddeb-firewall.service \
    usr/lib/olddeb/write-live-motd \
    usr/bin/olddeb-language \
    usr/local/sbin/install-to-disk \
    usr/local/sbin/wifi-connect \
    usr/share/doc/olddeb/README.md
# fetch lives in olddeb-base so a normal `apt upgrade` delivers it. Both
# static builds are shipped and usr/bin/fetch selects the matching one.
BINOUT="$ROOT/.cache/fetch" "$ROOT/scripts/build-fetch.sh"
put olddeb-base 0755 "$PKG/olddeb-base/fetch" usr/bin/fetch
put olddeb-base 0755 "$ROOT/.cache/fetch/fetch-amd64" \
    usr/lib/olddeb/fetch/fetch-amd64
put olddeb-base 0755 "$ROOT/.cache/fetch/fetch-i386" \
    usr/lib/olddeb/fetch/fetch-i386
put olddeb-base 0644 "$PKG/olddeb-fetch/olddeb-logo.txt" etc/fetch/logo.txt
put olddeb-base 0644 "$PKG/olddeb-fetch/upstream/LICENSE" \
    usr/share/doc/olddeb-base/fetch/LICENSE
put olddeb-base 0644 "$PKG/olddeb-fetch/upstream/README.md" \
    usr/share/doc/olddeb-base/fetch/README.md
stage_common olddeb-base
build olddeb-base all \
    "zram-tools, earlyoom, dhcpcd-base, nftables, systemd, ca-certificates, whiptail, locales-all"

# ---- olddeb-desktop -------------------------------------------------------
add olddeb-desktop \
    etc/profile.d/olddeb-desktop-autostart.sh \
    usr/bin/deshell \
    usr/lib/deshell \
    usr/bin/olddeb-settings \
    usr/lib/olddeb/olddeb_settings \
    usr/bin/olddeb-installer \
    usr/lib/olddeb/olddeb_installer \
    usr/lib/olddeb/live-installer-setup \
    usr/bin/olddeb-store \
    usr/lib/olddeb/olddeb_store \
    usr/lib/olddeb/olddeb-store-helper \
    usr/lib/olddeb/olddeb-wifi-scan \
    usr/lib/olddeb/olddeb-wifi-connect-ui \
    usr/share/applications/deshell.desktop \
    usr/share/applications/olddeb-terminal.desktop \
    usr/share/applications/olddeb-settings.desktop \
    usr/share/applications/olddeb-store.desktop \
    usr/share/icons/hicolor/scalable/apps/olddeb-settings.svg \
    usr/share/icons/hicolor/scalable/apps/olddeb-store.svg \
    usr/share/doc/deshell
stage_common olddeb-desktop
# /etc/X11/xinit/xinitrc belongs to xinit; ship ours aside and install it in
# postinst, so dpkg does not refuse to overwrite another package's conffile.
# This must be staged before build: the desktop package carries the file.
put olddeb-desktop 0644 "$INCLUDES/etc/X11/xinit/xinitrc" \
    usr/share/olddeb/xinitrc
build olddeb-desktop all \
    "xserver-xorg, xserver-xorg-legacy, xinit, x11-xserver-utils, x11-utils, xterm, openbox, menu, desktop-file-utils, adwaita-icon-theme, librsvg2-common, fonts-dejavu-core, fonts-noto-core, fonts-noto-ui-core, fonts-noto-cjk, fonts-noto-color-emoji, fonts-noto-mono, xfonts-base, libgl1-mesa-dri, dbus-user-session, python3-gi, python3-cairo, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-wnck-3.0, gir1.2-pango-1.0, locales-all, ibus, ibus-gtk, ibus-gtk3, ibus-m17n, ibus-libpinyin, ibus-anthy, ibus-hangul, ibus-table, im-config, xdg-utils, pcmanfm, gvfs, gvfs-backends, gvfs-fuse, lxpolkit, policykit-1, xarchiver, p7zip-full, xdg-user-dirs, systemd-timesyncd"

# ---- olddeb-browser (amd64: Helium, i386: Firefox ESR) --------------------
add olddeb-browser usr/bin/helium
put olddeb-browser 0755 "$PKG/olddeb-browser/install-helium" \
    usr/lib/olddeb/install-helium
stage_common olddeb-browser
# Installed-Size includes the downloaded Helium tree so apt can check disk
# space before the postinst fetches it (~410 MB).
build olddeb-browser amd64 \
    "fonts-noto-mono, libatomic1, libnspr4, libnss3, libasound2, libatk1.0-0, libatk-bridge2.0-0, libcups2, libgbm1, libxkbcommon0, libatspi2.0-0, libavahi-client3, libgnutls30, libvulkan1, libxcomposite1, libxdamage1, libxfixes3, libxrandr2, libxshmfence1, libxcb-dri3-0, xdg-utils, curl, xz-utils" \
    420000

# Replace the amd64-only staging with the i386 payload.
rm -rf "$STAGE/olddeb-browser"
stage_common olddeb-browser
build olddeb-browser i386 "firefox-esr, xdg-utils"

# ---- olddeb-repo ----------------------------------------------------------
put olddeb-repo 0644 "$PKG/olddeb-repo/olddeb.list" \
    etc/apt/sources.list.d/olddeb.list
put olddeb-repo 0755 "$PKG/olddeb-repo/olddeb-enable-repo" \
    usr/bin/olddeb-enable-repo
put olddeb-repo 0644 "$PKG/olddeb-repo/README.md" \
    usr/share/doc/olddeb-repo/README.md
stage_common olddeb-repo
build olddeb-repo all "apt, ca-certificates"

# ---- olddeb-fetch (transitional) ------------------------------------------
# fetch now ships in olddeb-base; this keeps `apt install olddeb-fetch` valid
# without adding a new package that plain `apt upgrade` would refuse to pull.
stage_common olddeb-fetch
build olddeb-fetch all "olddeb-base (>= 12.4.2)" 1 "2.3.0+olddeb2"

echo
echo "Packages in $OUT"
ls -lh "$OUT"
