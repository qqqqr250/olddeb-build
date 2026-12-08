"""apt and dpkg back end for the OldDeb Store.

The GUI runs as the desktop user.  Queries go through the normal apt and
dpkg command-line tools; anything that changes the system goes through
``/usr/lib/olddeb/olddeb-store-helper`` with pkexec.  Parsers use the C
locale so they do not depend on the user's language.
"""

from __future__ import annotations

import os
import re
import subprocess

HELPER = "/usr/lib/olddeb/olddeb-store-helper"
PROTECTED = {
    "apt",
    "apt-utils",
    "base-files",
    "bash",
    "dbus",
    "deshell",
    "dpkg",
    "libc6",
    "linux-image-686",
    "olddeb-base",
    "olddeb-browser",
    "olddeb-desktop",
    "olddeb-repo",
    "policykit-1",
    "sudo",
    "systemd",
    "systemd-sysv",
    "xinit",
    "xserver-xorg",
    "xserver-xorg-legacy",
}
PROTECTED_PREFIXES = ("linux-image-", "linux-headers-", "linux-modules-")

ENV = dict(os.environ)
ENV.update(
    {
        "LC_ALL": "C",
        "LANG": "C",
        "APT_LISTCHANGES_FRONTEND": "none",
    }
)

_installed_cache: dict[str, str] | None = None
_architecture_cache: str | None = None


class Error(Exception):
    """A query or helper command could not be completed."""


def run(args, timeout: int = 30):
    """Run a command and return (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=ENV,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"{args[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{args[0]}: timed out"


def architecture() -> str:
    global _architecture_cache
    if _architecture_cache:
        return _architecture_cache
    code, out, _ = run(["dpkg", "--print-architecture"], timeout=10)
    _architecture_cache = out.strip() if code == 0 else os.uname().machine
    return _architecture_cache


def invalidate() -> None:
    """Forget the installed-package cache after a package operation."""
    global _installed_cache
    _installed_cache = None


def installed() -> dict[str, str]:
    """Return ``{package: version}`` for installed native/all packages."""
    global _installed_cache
    if _installed_cache is not None:
        return dict(_installed_cache)

    code, out, err = run(
        [
            "dpkg-query",
            "-W",
            "-f=${Package}\t${Architecture}\t${Status}\t${Version}\n",
        ],
        timeout=30,
    )
    if code != 0:
        raise Error(err.strip() or "dpkg-query failed")

    native = architecture()
    data: dict[str, str] = {}
    for line in out.splitlines():
        fields = line.split("\t")
        if len(fields) != 4:
            continue
        package, arch, status, version = fields
        if "installed" not in status:
            continue
        if arch not in (native, "all"):
            continue
        data.setdefault(package, version)

    _installed_cache = data
    return dict(data)


def is_installed(package: str) -> bool:
    return package in installed()


def is_protected(package: str) -> bool:
    return package in PROTECTED or package.startswith(PROTECTED_PREFIXES)


def version_is_newer(candidate: str, current: str) -> bool:
    if not candidate or not current or candidate == current:
        return False
    code, _out, _err = run(
        ["dpkg", "--compare-versions", current, "lt", candidate], timeout=5
    )
    return code == 0


def _parse_stanzas(text: str) -> list[dict[str, str]]:
    stanzas: list[dict[str, str]] = []
    current: dict[str, str] = {}
    key = ""
    for line in text.splitlines():
        if not line.strip():
            if current:
                stanzas.append(current)
                current = {}
                key = ""
            continue
        if line[0] in " \t" and key:
            current[key] += "\n" + line.strip()
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip()
            current[key] = value.strip()
    if current:
        stanzas.append(current)
    return stanzas


def _description(fields: dict[str, str]) -> tuple[str, str]:
    raw = fields.get("Description") or fields.get("Description-en") or ""
    lines = raw.splitlines()
    if not lines:
        return "", ""
    short = lines[0].strip()
    paragraphs: list[str] = []
    words: list[str] = []
    for line in lines[1:]:
        text = line.strip()
        if text == ".":
            if words:
                paragraphs.append(" ".join(words))
                words = []
        elif text:
            words.append(text)
    if words:
        paragraphs.append(" ".join(words))
    return short, "\n\n".join(paragraphs)


def show(package: str) -> dict | None:
    """Return the candidate's metadata, or None when it is unknown."""
    code, out, err = run(
        ["apt-cache", "show", "--no-all-versions", package], timeout=20
    )
    if code != 0:
        if "Unable to locate package" in err or not out.strip():
            return None
        raise Error(err.strip() or "apt-cache show failed")
    stanzas = _parse_stanzas(out)
    if not stanzas:
        return None
    fields = stanzas[0]
    if not fields.get("Package"):
        return None
    short, long_text = _description(fields)
    try:
        download = int(fields.get("Size", "0") or 0)
    except ValueError:
        download = 0
    try:
        installed_kib = int(fields.get("Installed-Size", "0") or 0)
    except ValueError:
        installed_kib = 0
    return {
        "package": fields.get("Package", package),
        "version": fields.get("Version", ""),
        "architecture": fields.get("Architecture", ""),
        "section": fields.get("Section", ""),
        "homepage": fields.get("Homepage", ""),
        "download_size": download,
        "installed_size": installed_kib * 1024,
        "short": short,
        "description": long_text or short,
    }


_LIBRARY_PREFIXES = (
    "python3-",
    "python-",
    "gir1.2-",
    "fonts-",
    "xfonts-",
    "linux-",
    "firmware-",
    "ruby-",
    "perl-",
    "golang-",
    "node-",
    "php-",
    "texlive-",
    "r-cran-",
    "libqt5",
    "libqt6",
    "libgtk",
    "libgdk",
    "libglib",
    "libc6",
    "webext-",
    "xul-ext-",
)
_LIBRARY_SUFFIXES = (
    "-dev",
    "-dbg",
    "-dbgsym",
    "-doc",
    "-docs",
    "-common",
    "-data",
    "-examples",
    "-tests",
    "-dbg-sym",
)


def _looks_like_app(package: str) -> bool:
    if package.startswith("libreoffice"):
        return True
    if package.startswith("lib"):
        return False
    if package.startswith(_LIBRARY_PREFIXES):
        return False
    if package.endswith(_LIBRARY_SUFFIXES):
        return False
    if "-locale-" in package or package.endswith(("-l10n", "-i18n")):
        return False
    if package.endswith(("-geckodriver", "-mozsymbols")):
        return False
    return True


def search(query: str, limit: int = 200) -> list[dict]:
    """Search package names and descriptions, hiding libraries and -dev."""
    query = query.strip()
    if len(query) < 2 or query.startswith("-"):
        return []
    code, out, err = run(["apt-cache", "search", "--", query], timeout=45)
    if code != 0:
        raise Error(err.strip() or "apt-cache search failed")

    known = installed()
    found: dict[str, str] = {}
    for line in out.splitlines():
        if " - " not in line:
            continue
        package, short = line.split(" - ", 1)
        package = package.strip()
        if not package or package in found:
            continue
        if not _looks_like_app(package):
            continue
        found[package] = short.strip()

    folded = query.lower()

    def rank(item: tuple[str, str]):
        package, _short = item
        name = package.lower()
        if name == folded:
            where = 0
        elif name.startswith(folded):
            where = 1
        elif folded in name:
            where = 2
        else:
            where = 3
        return (where, 0 if package in known else 1, name)

    items = sorted(found.items(), key=rank)[:limit]
    return [
        {
            "package": package,
            "short": short,
            "installed": package in known,
        }
        for package, short in items
    ]


def upgradable() -> list[dict]:
    """Return installed packages with a newer candidate."""
    code, out, err = run(
        ["apt-get", "-s", "upgrade"], timeout=60
    )
    if code != 0:
        raise Error(err.strip() or "apt-get simulation failed")

    items = []
    seen: set[str] = set()
    for line in out.splitlines():
        match = re.match(
            r"^Inst\s+(\S+)\s+\[([^\]]+)\]\s+\((\S+)", line
        )
        if not match:
            continue
        package, current, candidate = match.groups()
        if package in seen:
            continue
        seen.add(package)
        items.append(
            {
                "package": package,
                "installed": current,
                "candidate": candidate,
            }
        )
    items.sort(key=lambda item: item["package"])
    return items


def sources_present() -> bool:
    """True when at least one deb source is configured."""
    paths = [os.path.join("/etc/apt", "sources.list")]
    directory = "/etc/apt/sources.list.d"
    try:
        for name in os.listdir(directory):
            if name.endswith((".list", ".sources")):
                paths.append(os.path.join(directory, name))
    except OSError:
        pass
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith(("deb ", "deb\t")):
                        return True
                    if line.startswith("Types:") and "deb" in line:
                        return True
        except OSError:
            continue
    return False


def format_bytes(size: int) -> str:
    if not size:
        return "unknown"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def helper_command(action: str, packages: tuple[str, ...] | list[str] = ()) -> list[str]:
    if action not in ("update", "install", "remove", "upgrade", "upgrade-one"):
        raise ValueError(f"unknown helper action: {action}")
    return ["pkexec", HELPER, action, *packages]


def run_privileged(action: str, packages, on_line) -> int:
    """Run the helper through pkexec, streaming its output line by line."""
    command = helper_command(action, packages)
    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=ENV,
        )
    except FileNotFoundError:
        on_line(f"{command[0]}: command not found")
        return 127

    assert proc.stdout is not None
    for line in proc.stdout:
        on_line(line.rstrip("\r\n"))
    return proc.wait()
