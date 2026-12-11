# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Placeholder for a make target whose milestone has not landed. Fails so no acceptance test passes early."""

import sys

target = sys.argv[1] if len(sys.argv) > 1 else "target"
milestone = sys.argv[2] if len(sys.argv) > 2 else "a later milestone"
print(f"{target}: not built yet ({milestone})")
sys.exit(1)
