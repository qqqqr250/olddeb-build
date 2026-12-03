"""Entry point: ``python3 -m deshell``."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from .app import Shell
from .config import DEFAULT_PATH, load_config

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deshell", description="A small GTK3 desktop shell for X11."
    )
    parser.add_argument(
        "--config",
        default=None,
        help=f"config file to load (default: {DEFAULT_PATH})",
    )
    parser.add_argument(
        "--debug", action="store_true", help="enable verbose logging"
    )
    parser.add_argument(
        "--version", action="version", version=f"deshell {__version__}"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    cfg = load_config(args.config)
    try:
        shell = Shell(cfg)
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1
    shell.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
