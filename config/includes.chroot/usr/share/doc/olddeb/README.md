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
Openbox menu. Programs found in the launcher include Terminal, PCManFM and, on
the live medium, "Install OldDeb to disk". Log out by closing deshell, or switch
back to a text console with Ctrl+Alt+F2.

The default file manager is **PCManFM**: open it from the launcher or run
`pcmanfm`. It is a small GTK file manager that stays usable on 256–512 MB.
From 12.4.5 the desktop also installs the helpers PCManFM needs, so the usual
file-manager features work without extra packages:

- **Trash**: "Move to Trash" and the Trash view (GVFS).
- **Removable media**: USB sticks and external disks appear under Places,
  mount when opened and can be ejected (GVFS + udisks2).
- **Archives**: right-click an archive for "Extract Here"/"Extract To", or
  select files and use "Compress"; xarchiver handles zip, tar, 7z and more.
- **Network shares**: "Go > Network" and "Go > Connect to Server" browse
  Windows/SMB, SFTP/SSH and NFS shares (gvfs-backends).
- **Open Terminal Here**: in the Tools menu, using xterm.
- **Authorisation**: lxpolkit starts with the session, so mounting an
  internal disk or another privileged action can ask for a password.
- **Places**: Documents, Downloads, Music, Pictures and Videos are created
  on first login (xdg-user-dirs) and added to PCManFM's Places list once.

The default browser is **Helium** on amd64 and **Firefox ESR** on i386. Helium
has no 32-bit build, so the i386 edition ships Debian's Firefox instead.
`xdg-open`, `x-www-browser` and `$BROWSER` all point at the right browser.
Links2 and w3m remain available for low-RAM or text-only use.

## Languages

OldDeb installs every Debian locale (`locales-all`) and Noto fonts for Latin,
Greek, Cyrillic, Arabic, Hebrew, Armenian, Georgian, Indic, Southeast Asian and
other scripts, plus Noto CJK and colour emoji. IBus engines for Chinese,
Japanese, Korean, Indic and many other input methods start with the desktop.

Pick a language and keyboard layout:

```sh
sudo olddeb-language                 # menu of common languages
sudo olddeb-language de_DE.UTF-8 de  # or set both directly
olddeb-language --list               # every locale and XKB layout
olddeb-language --current
```

The installer asks for the language and keyboard too. Log out and log in again
(or reboot) after changing the locale; the keyboard layout applies immediately
inside a running X session. PCManFM, Openbox and the other GTK applications use
the translation shipped with their packages. Use `ibus-setup` to choose input
engines; Helium's own interface remains English.

## Settings

Start **Settings** from the launcher, or run `olddeb-settings` in a graphical
session. It has pages for:

- **Language** — every installed locale and XKB layout; same files as
  `olddeb-language`.
- **Appearance** — wallpaper, accent colour, panel position, height and font
  size. Saved to `~/.config/deshell/config.toml`; log out and back in to apply.
- **Display** — resolution and rotation for a connected screen, saved to
  `~/.config/olddeb/display.conf` and reapplied by the X session.
- **Network** — interface status, Wi-Fi scan and WPA/WPA2 or open connection.
  Passwords are passed to `wifi-connect` on stdin, not on the command line.
- **Date & Time** — time zone and automatic network time.
- **About** — OldDeb, Debian, kernel, CPU, memory, disk and project links.

System changes ask for authentication through PolicyKit (the lxpolkit agent).
A single page can be opened directly, for example `olddeb-settings display`.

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

`apt` installs new packages needed by an upgrade; `apt-get upgrade` does not,
so use `sudo apt upgrade` (not `apt-get upgrade`) if a release adds a package
such as PCManFM. If a newly installed application does not appear in the
launcher, restart the desktop session: deshell scans applications at startup.

Upgrading a live session runs in RAM: the 12.4.6 language packages install
about 750 MB, so give the live session about 2.5 GB. On an installed system the
packages go to disk, so 512 MB is still enough; install first if the live
upgrade runs out of space.

## Install to disk

On the live desktop, open **Install OldDeb to disk** from the launcher (or run
`olddeb-installer`). The graphical wizard asks for the target disk, computer
name, user password, language and keyboard layout, then shows a summary before
anything is written. It installs GRUB and shows the progress of each stage.
The same options — automatic desktop login, SSH and LUKS encryption — are
available in the wizard.

On the console, run:

```sh
sudo install-to-disk
```

The text installer asks the same questions in a terminal. Everything on the
target disk is erased. By default the installed system autologins `user` on
tty1 and starts the desktop; choose manual login to keep the text console.
`sudo` always asks for the password.

To encrypt the system, enable encryption in the wizard (or answer yes to the
LUKS question in the text installer). The installer creates a small
unencrypted `/boot` partition and puts the rest of the system in a LUKS2
container; GRUB loads the kernel from `/boot` and the initramfs asks for your
encryption passphrase at every boot. The passphrase is separate from the user
password. Encryption needs `cryptsetup` and `cryptsetup-initramfs`; the
installer offers to fetch them if the live medium does not already include
them, so this step needs network access on older media.

## Persistence

Create an ext4 partition labelled `persistence` with `/ union` in
`persistence.conf`. The command line already contains `persistence`.

## Fetch

`fetch` shows an animated 3D OldDeb logo with live system information. It is
included in `olddeb-base` 12.4.2, so a normal upgrade delivers it:

```sh
sudo apt update && sudo apt upgrade
fetch
```

`olddeb-fetch` is a small transitional package that keeps the old
`sudo apt install olddeb-fetch` command working; it just installs
`olddeb-base`. The logo is `/etc/fetch/logo.txt`; put your own ASCII art in
`~/.config/fetch/logo.txt` to override it. `fetch --help` lists the options
(`--frames`, `--duration`, `--size`, `--no-info`, ...).

## Low-RAM machines

zram (50 %, zstd), earlyoom and volatile journald are enabled. Check with
`sudo zramctl ; free -h`.

## More

- https://qqqqr250.github.io/olddeb/
- https://github.com/qqqqr250/olddeb
