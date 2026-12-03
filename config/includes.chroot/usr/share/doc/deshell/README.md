# deshell

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/qqqqr250/deshell)](https://github.com/qqqqr250/deshell/releases/latest)

deshell is a small **desktop shell for X11**. It adds a panel, application
launcher, notifications, system controls and a system tray on top of an
existing window manager.

It is **not** a window manager. It runs next to Xfwm4, Mutter, i3, Openbox or
another WM and only needs an X11 session.

![deshell panel, taskbar and tray](docs/screenshots/desktop.png)

## Features

| | |
|---|---|
| **Panel** | Top or bottom bar with workspaces, a taskbar, a clock and modules |
| **Launcher** | Opens on `Super+Space` with ranked search |
| **System controls** | Volume, battery and a power menu through logind |
| **Notifications** | `org.freedesktop.Notifications` with actions, markup and urgency |
| **Tray** | XEmbed, works with nm-applet and blueman |
| **Wallpaper** | An image or a generated gradient |

Python 3 + GTK3, configured with one TOML file.

## Install

No sudo and no pip:

```sh
curl -fsSL https://raw.githubusercontent.com/qqqqr250/deshell/v0.1.1/install.sh | bash
deshell
```

Stop `xfce4-panel` first if it is running. If `deshell` is not found, run
`~/.local/bin/deshell` or add `~/.local/bin` to `PATH`.

<details>
<summary>Autostart, uninstall, other branches</summary>

```sh
INSTALL=https://raw.githubusercontent.com/qqqqr250/deshell/v0.1.1/install.sh

# start at login
curl -fsSL "$INSTALL" | bash -s -- --autostart

# remove (config is kept)
curl -fsSL "$INSTALL" | bash -s -- --uninstall

# install another tag or branch
curl -fsSL "$INSTALL" | DESHELL_REF=main bash
```

From a checkout, `./install.sh` does the same without downloading.

</details>

## Requirements

An **X11** session (Wayland is not supported) and:

- Python 3.11+
- GTK 3 with PyGObject (`python3-gi`, `gir1.2-gtk-3.0`)
- libwnck 3 (`gir1.2-wnck-3.0`)

The installer checks these and names the packages to install if missing.

## Screenshots

| Desktop | Launcher |
|---|---|
| <img src="docs/screenshots/desktop.png" width="480" alt="Panel, taskbar and tray"> | <img src="docs/screenshots/launcher.png" width="480" alt="Launcher"> |
| Panel, taskbar, tray icons and a normal window | `Super+Space` launcher with ranked results |

| Volume | Power menu | Notifications |
|---|---|---|
| <img src="docs/screenshots/volume.png" width="320" alt="Volume popup"> | <img src="docs/screenshots/power.png" width="220" alt="Power menu"> | <img src="docs/screenshots/notifications.png" width="320" alt="Notification toasts"> |
| Slider and mute | Suspend, restart, shut down | Actions, markup, three at a time |

## Configuration

Settings live in `~/.config/deshell/config.toml`, created on first run.

| Section | Controls |
|---|---|
| `[panel]` | Position, height, margin and which modules go left/center/right |
| `[theme]` | Accent colour, background, text colours and font |
| `[launcher]` | Global hotkey and window size |
| `[desktop]` | Wallpaper image, or the gradient's top/bottom colours |
| `[notifications]` | Timeout and maximum number of visible toasts |

## License

MIT — see [LICENSE](LICENSE).
