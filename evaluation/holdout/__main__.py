"""Rescore a complete holdout batch offline without a model or MCP server."""

import argparse
import json
from pathlib import Path

from .inputs import load
from .score import RECORDING, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", nargs="?", type=Path, default=RECORDING)
    parser.add_argument("--details", action="store_true", help="Include all per-case evidence and scores")
    args = parser.parse_args()
    try:
        report = score(load(args.batch))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(report if args.details else report["metrics"], indent=2))
    return int(report["metrics"]["errors"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
