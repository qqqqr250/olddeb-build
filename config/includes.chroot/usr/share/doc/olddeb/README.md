# OldDeb 12 (bookworm)

Debian 12 based, command-line first, for old PCs. This medium also carries an
optional graphical desktop: Xorg + Openbox + the deshell shell.

## Live session

- user `user`, password `live`, autologin on tty1, passwordless `sudo`
- consoles: tty1 and tty2–6 (Ctrl+Alt+F2 … F6)
- desktop: run `startx` on tty1 (X + Openbox + deshell; 512 MB RAM recommended)

## Desktop

On an installed system with automatic login (the default), tty1 logs in as
`user` and starts the desktop automatically; Ctrl+Alt+F2 gives a console. The
live medium stays on the text console: log in and run

```sh
startx
```

`Super+Space` opens the deshell launcher, right-clicking the desktop opens the
Openbox menu. Programs found in the launcher include Terminal and, on the live
medium, "Install OldDeb to disk". Log out by closing deshell, or switch back to
a text console with Ctrl+Alt+F2.

The default browser is **Helium** on amd64 and **Firefox ESR** on i386. Helium
has no 32-bit build, so the i386 edition ships Debian's Firefox instead.
`xdg-open`, `x-www-browser` and `$BROWSER` all point at the right browser.
Links2 and w3m remain available for low-RAM or text-only use.

## Network

```sh
ip -br a
sudo wifi-connect "SSID" "password"
sudo systemctl start ssh        # SSH is installed but off by default
```

## Firewall

Inbound connections are denied by default by `olddeb-firewall` (nftables).
Loopback, replies to outgoing connections, ping and DHCP are allowed. SSH stays
closed even after `systemctl start ssh`; to allow it, uncomment the
`tcp dport 22 accept` line in `/etc/olddeb/firewall.nft`, then:

```sh
sudo systemctl reload olddeb-firewall
```

## Updates

OldDeb components come from the OldDeb apt repository, already configured:

```sh
sudo apt update && sudo apt upgrade
```

## Install to disk

```sh
sudo install-to-disk
```

The installer asks for the target disk, hostname, user and password, and
installs GRUB. Everything on the target disk is erased. By default the
installed system autologins `user` on tty1 and starts the desktop; say no to
that question to keep the text console. `sudo` always asks for the password.

## Persistence

Create an ext4 partition labelled `persistence` with `/ union` in
`persistence.conf`. The command line already contains `persistence`.

## Low-RAM machines

zram (50 %, zstd), earlyoom and volatile journald are enabled. Check with
`sudo zramctl ; free -h`.

## More

- https://qqqqr250.github.io/olddeb/
- https://github.com/qqqqr250/olddeb
