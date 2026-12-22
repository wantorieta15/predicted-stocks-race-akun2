#!/usr/bin/env python3
"""Sandbox entrypoint for the predicted-stocks-race-01 submission.

The Make Fun grader runs this file in a sandbox where the bound
PREDICTED.json receipt may live in one of a few places. This script
locates that receipt and copies it, byte for byte, into the output
directory the grader reads. It performs no network access and needs
no credentials: the live trading bot is bot.py, run separately
during the NYSE session.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

RECEIPT_NAME = "PREDICTED.json"


def candidate_sources() -> list[Path]:
    """Places the receipt may be mounted, in priority order."""
    candidates: list[Path] = []
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "").strip()
    if bot_dir:
        candidates.append(Path(bot_dir) / RECEIPT_NAME)
    candidates.append(Path("/bot") / RECEIPT_NAME)
    candidates.append(Path.cwd() / RECEIPT_NAME)
    # Also allow running straight from this repository checkout.
    candidates.append(Path(__file__).resolve().parent / RECEIPT_NAME)
    return candidates


def output_directory() -> Path:
    configured = os.environ.get("MAKEFUN_OUTPUT_DIR", "").strip()
    return Path(configured) if configured else Path("/output")


def find_receipt() -> Path:
    for candidate in candidate_sources():
        if candidate.is_file():
            return candidate
    searched = ", ".join(str(path) for path in candidate_sources())
    raise FileNotFoundError(f"{RECEIPT_NAME} not found; searched: {searched}")


def main() -> int:
    source = find_receipt()
    destination_dir = output_directory()
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / RECEIPT_NAME

    payload = source.read_bytes()
    if not payload.strip():
        raise ValueError(f"{source} is empty; refusing to emit a blank receipt")

    # Write directly to the final path (no temp-file rename dance) and
    # make the result world-readable so the grader, which may run as a
    # different user, can always open it.
    with open(destination, "wb") as handle:
        handle.write(payload)
    os.chmod(destination, 0o644)

    print(f"copied {source} -> {destination} ({len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (FileNotFoundError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
