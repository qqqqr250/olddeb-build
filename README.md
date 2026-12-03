# OldDeb build

Live-build source for [OldDeb 12](https://github.com/qqqqr250/olddeb): the ISO
configuration, chroot hooks, package lists and the scripts that turn them into
the released images.

| | |
|---|---|
| Distribution | Debian 12 "bookworm" |
| Architectures | i386 (`linux-image-686`, non-PAE) and amd64 |
| Boot | BIOS only — syslinux/isolinux, hybrid ISO |
| Session | CLI by default; `startx` starts Xorg + Openbox + deshell |
| Output | live ISO, raw disk image, rootfs tarball |

## Build

On a Debian 12 or Ubuntu host:

```sh
git clone https://github.com/qqqqr250/olddeb-build
cd olddeb-build
sudo ./scripts/setup-host.sh        # once
sudo ./scripts/build.sh i386        # or amd64
sudo ./scripts/make-disk-image.sh i386
sudo ./scripts/make-rootfs.sh i386
```

Builds run in `/var/tmp/olddeb-build/<arch>` (outside the source tree, to avoid
problems with spaces in paths); the ISO lands in `out/` as
`olddeb-<dist>-<arch>-desktop.iso`. The `v12` tag is the CLI source used for the
[v12 release](https://github.com/qqqqr250/olddeb/releases/tag/v12); `v12.1` adds
the desktop to the live ISOs, and `v12.2` rebuilds the raw disk images and rootfs
tarballs from the same desktop-enabled source.

## Layout

```
config/
  bootloaders/isolinux/   splash-free boot menu
  hooks/live/             chroot hooks: packages, branding, live user, cleanup
  includes.chroot/        installer, wifi-connect, services, sysctl/journald,
                          deshell (vendored 0.1.1), xinitrc, launcher entries
  package-lists/          installed package set
  preseed/
scripts/
  build.sh                ISO build (live-build wrapper)
  make-disk-image.sh      MBR/ext4 image with GRUB
  make-rootfs.sh          rootfs tarball
  setup-host.sh           host dependencies
  test-qemu.sh            boot an artifact in QEMU
  probe.sh                package/name validation
```

## What the build changes

- Renames the kernel/initrd to `/live/vmlinuz` and `/live/initrd.img`, rewrites
  the isolinux labels, and adds `persistence` to the default command line.
- Creates an isolated empty cpio `bootlogo` archive (live-build 3.0 workaround).
- Copies hooks from `config/hooks/live/*.chroot` into `config/hooks/*.chroot`,
  since the host live-build version only honours the latter.
- Enables `dhcpcd`, `zramswap`, `earlyoom`, volatile journald, and the live
  user with passwordless sudo and tty1 autologin.
- Installs deshell system-wide (`/usr/lib/deshell` + `/usr/bin/deshell`) because
  the upstream installer is per-user, and ships a default
  `/etc/X11/xinit/xinitrc` that starts Openbox and deshell for every user.
  The session is opt-in: `startx` on a text console.

Disk images remove autologin, require a password for `sudo`, rewrite the MOTD
for an installed system, and regenerate SSH host keys.

## License

MIT
