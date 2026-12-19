# SPDX-License-Identifier: Zlib
"""Bounded child-process reader; no external document references are resolved."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from formal_logic_proof.reading import worker

    worker(int(sys.argv[1]), int(sys.argv[2]))
