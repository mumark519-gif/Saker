"""Trusted pytest entry point: load pytest before adding untrusted source to sys.path."""

import os
import sys

import pytest


def main() -> int:
    # The launcher lives outside the imported repository. Python -I ignores
    # PYTHONPATH and the current directory until the trusted package is loaded.
    sys.path.insert(0, os.getcwd())
    return int(pytest.main(sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
