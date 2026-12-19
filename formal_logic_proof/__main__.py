# SPDX-License-Identifier: Zlib
"""The same entry point works as an installed module or a direct MCP command."""

if not __package__:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from formal_logic_proof.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
