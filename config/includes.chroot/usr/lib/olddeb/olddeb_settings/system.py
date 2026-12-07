"""Small system probes used by olddeb-settings.

This module deliberately avoids GTK imports so the parsers can be tested or
reused from a plain Python shell.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

LOCALE_FILE = Path("/etc/default/locale")
KEYBOARD_FILE = Path("/etc/default/keyboard")


def run(args, timeout: int = 30, input_text: str | None = None):
    """Run a command and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input_text,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"{args[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{args[0]}: timed out"


def run_ok(args, timeout: int = 30, input_text: str | None = None):
    code, out, err = run(args, timeout, input_text)
    return code == 0, out, err


def pkexec(args, timeout: int = 120, input_text: str | None = None):
    """Run a command through pkexec, with a readable error for no agent."""
    code, out, err = run(["pkexec", *args], timeout=timeout, input_text=input_text)
    if code in (126, 127):
        err = (
            "Authentication was cancelled or no PolicyKit agent is running.\n"
            + err
        ).strip()
    return code, out, err


# --------------------------------------------------------------------------
# identity / about


def os_release() -> dict[str, str]:
    data: dict[str, str] = {}
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                data[key] = value.strip().strip('"')
    except OSError:
        pass
    return data


def package_version(name: str) -> str:
    ok, out, _ = run_ok(
        ["dpkg-query", "-W", "-f=${Version}", name], timeout=5
    )
    return out.strip() if ok else ""


def kernel() -> str:
    ok, out, _ = run_ok(["uname", "-r"], timeout=5)
    return out.strip() if ok else os.uname().release


def debian_version() -> str:
    try:
        return Path("/etc/debian_version").read_text().strip()
    except OSError:
        return "unknown"


def architecture() -> str:
    return os.uname().machine


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "Unknown"


def memory_total() -> str:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return f"{kb / 1024 / 1024:.1f} GiB"
    except (OSError, ValueError, IndexError):
        pass
    return "Unknown"


def disk_total() -> str:
    try:
        usage = os.statvfs("/")
        total = usage.f_frsize * usage.f_blocks
        free = usage.f_frsize * usage.f_bavail
        return f"{free / 1024**3:.1f} GiB free of {total / 1024**3:.1f} GiB"
    except OSError:
        return "Unknown"


# --------------------------------------------------------------------------
# language / keyboard


def current_locale() -> str:
    try:
        for line in LOCALE_FILE.read_text().splitlines():
            m = re.match(r'LANG="?([^"]*)"?$', line.strip())
            if m:
                return m.group(1)
    except OSError:
        pass
    return os.environ.get("LANG", "en_US.UTF-8")


def current_layout() -> str:
    try:
        for line in KEYBOARD_FILE.read_text().splitlines():
            m = re.match(r'XKBLAYOUT="?([^"]*)"?$', line.strip())
            if m:
                return m.group(1)
    except OSError:
        pass
    return "us"


def list_locales() -> list[str]:
    ok, out, _ = run_ok(["locale", "-a"], timeout=10)
    if not ok:
        return []
    names: set[str] = set()
    for line in out.splitlines():
        line = line.strip()
        if line.lower().endswith(".utf8"):
            names.add(line[:-5] + ".UTF-8")
        elif line.lower().endswith(".utf-8"):
            names.add(line[:-6] + ".UTF-8")
    return sorted(names)


def list_layouts() -> list[str]:
    ok, out, _ = run_ok(["localectl", "list-x11-keymap-layouts"], timeout=10)
    if ok and out.strip():
        return sorted({line.strip() for line in out.splitlines() if line.strip()})
    root = Path("/usr/share/X11/xkb/symbols")
    try:
        return sorted(p.name for p in root.iterdir() if p.is_file())
    except OSError:
        return []


# --------------------------------------------------------------------------
# display


def xrandr_outputs() -> list[dict]:
    """Parse ``xrandr --query`` into connected outputs and their modes."""
    ok, out, _ = run_ok(["xrandr", "--query"], timeout=10)
    if not ok:
        return []
    outputs: list[dict] = []
    current = None
    for line in out.splitlines():
        if not line.startswith((" ", "\t")):
            m = re.match(
                r"^(\S+)\s+connected\s*(primary)?\s*(\d+x\d+)\+?\d*\+?\d*",
                line,
            )
            if m:
                current = {
                    "name": m.group(1),
                    "primary": bool(m.group(2)),
                    "current": m.group(3),
                    "modes": [],
                    "rotations": ["normal"],
                }
                outputs.append(current)
            else:
                current = None
            continue
        if current is None:
            continue
        stripped = line.strip()
        mode = re.match(r"^(\d+x\d+)\s+", stripped)
        if mode:
            name = mode.group(1)
            if name not in current["modes"]:
                current["modes"].append(name)
            if "*" in stripped and name not in current["current"]:
                current["current"] = name
            rot = re.search(r"\((normal|left|inverted|right)", stripped)
            if rot and rot.group(1) not in current["rotations"]:
                current["rotations"].append(rot.group(1))
    return outputs


def display_state() -> dict[str, str]:
    """Read the saved per-user display choice, if any."""
    state: dict[str, str] = {}
    try:
        for line in (Path.home() / ".config/olddeb/display.conf").read_text().splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                state[key.strip()] = value.strip().strip("'\"")
    except OSError:
        pass
    return state


def save_display(output: str, mode: str, rotate: str) -> None:
    path = Path.home() / ".config/olddeb/display.conf"
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = lambda s: s.replace("'", "")
    path.write_text(
        f"OUTPUT='{clean(output)}'\n"
        f"MODE='{clean(mode)}'\n"
        f"ROTATE='{clean(rotate)}'\n"
    )


def clear_display() -> None:
    try:
        (Path.home() / ".config/olddeb/display.conf").unlink()
    except OSError:
        pass


# --------------------------------------------------------------------------
# time


def list_timezones() -> list[str]:
    ok, out, _ = run_ok(["timedatectl", "list-timezones"], timeout=10)
    return sorted({line.strip() for line in out.splitlines() if line.strip()}) if ok else []


def current_timezone() -> str:
    ok, out, _ = run_ok(["timedatectl", "show", "-p", "Timezone", "--value"], timeout=5)
    if ok and out.strip():
        return out.strip()
    try:
        return Path("/etc/timezone").read_text().strip()
    except OSError:
        return "UTC"


def ntp_enabled() -> bool:
    ok, out, _ = run_ok(["timedatectl", "show", "-p", "NTP", "--value"], timeout=5)
    return ok and out.strip() == "yes"


def local_time() -> str:
    ok, out, _ = run_ok(["date", "+%a %d %b %Y  %H:%M:%S %Z"], timeout=5)
    return out.strip() if ok else ""


# --------------------------------------------------------------------------
# network


def wifi_interface() -> str:
    ok, out, _ = run_ok(["iw", "dev"], timeout=5)
    if not ok:
        return ""
    m = re.search(r"Interface\s+(\S+)", out)
    return m.group(1) if m else ""


def interfaces() -> list[dict]:
    """Return non-loopback interfaces with their addresses and state."""
    ok, out, _ = run_ok(["ip", "-br", "addr"], timeout=5)
    result = []
    if not ok:
        return result
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] == "lo":
            continue
        result.append(
            {
                "name": parts[0],
                "state": parts[1],
                "addresses": " ".join(parts[2:]),
            }
        )
    return result


def wifi_status(iface: str) -> dict[str, str]:
    status: dict[str, str] = {}
    if not iface:
        return status
    ok, out, _ = run_ok(["iw", "dev", iface, "link"], timeout=5)
    if ok:
        m = re.search(r"SSID:\s*(.+)", out, re.M)
        if m:
            status["ssid"] = m.group(1).strip()
        m = re.search(r"signal:\s*(-?\d+)", out)
        if m:
            status["signal"] = m.group(1)
    return status


def parse_iw_scan(text: str) -> list[dict]:
    """Parse ``iw dev <iface> scan`` into one entry per visible SSID."""
    best: dict[str, dict] = {}
    ssid = ""
    signal = 0
    secured = False
    in_bss = False

    def finish():
        nonlocal ssid, signal, secured
        if in_bss and ssid:
            old = best.get(ssid)
            if old is None or signal > old["signal"]:
                best[ssid] = {
                    "ssid": ssid,
                    "signal": signal,
                    "secured": secured,
                }

    for line in text.splitlines():
        if re.match(r"^BSS\s", line):
            finish()
            ssid, signal, secured = "", 0, False
            in_bss = True
            continue
        if not in_bss:
            continue
        m = re.match(r"\s*SSID:\s*(.*)$", line)
        if m:
            ssid = m.group(1).strip()
            continue
        m = re.match(r"\s*signal:\s*(-?\d+)", line)
        if m:
            signal = int(m.group(1))
            continue
        if re.match(r"\s*(RSN|WPA):", line):
            secured = True
            continue
        if "Privacy" in line:
            secured = True
    finish()
    return sorted(best.values(), key=lambda item: item["signal"], reverse=True)


def scan_wifi() -> tuple[bool, list[dict] | str]:
    ok, out, err = pkexec(["/usr/lib/olddeb/olddeb-wifi-scan"], timeout=90)
    if not ok:
        return False, err.strip() or out.strip() or "scan failed"
    return True, parse_iw_scan(out)


def connect_wifi(ssid: str, password: str):
    # The helper reads the password from stdin so it never appears in ps.
    payload = f"{ssid}\n{password}\n"
    return pkexec(["/usr/lib/olddeb/olddeb-wifi-connect-ui"], timeout=120, input_text=payload)


# --------------------------------------------------------------------------
# deshell configuration (TOML)


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def update_deshell_config(updates: dict[str, dict]) -> Path:
    """Merge updates into ~/.config/deshell/config.toml and rewrite it.

    deshell uses tomllib to read the file and only defines the keys we keep,
    so a canonical rewrite is safe and keeps the writer dependency-free.
    """
    import tomllib

    path = Path.home() / ".config/deshell/config.toml"
    data: dict = {}
    if path.exists():
        try:
            with path.open("rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
    for section, values in updates.items():
        target = data.setdefault(section, {})
        if isinstance(target, dict):
            target.update(values)
    lines: list[str] = ["# deshell configuration", "# Written by olddeb-settings.", ""]
    for section in (
        "panel",
        "theme",
        "launcher",
        "desktop",
        "notifications",
    ):
        values = data.get(section)
        if not isinstance(values, dict):
            continue
        lines.append(f"[{section}]")
        for key, value in values.items():
            if isinstance(value, dict):
                continue
            lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def deshell_config() -> dict:
    import tomllib

    path = Path.home() / ".config/deshell/config.toml"
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return {}
