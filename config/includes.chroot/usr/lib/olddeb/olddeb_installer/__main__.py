"""Entry point for ``python3 -m olddeb_installer``."""

import sys

from .app import main

if __name__ == "__main__":
    sys.exit(main())
