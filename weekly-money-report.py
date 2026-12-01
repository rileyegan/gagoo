#!/usr/bin/env python3
"""Run the weekly-money-report automation (convenience wrapper)."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from automations import AutomationError, AutomationsHub


def main(argv: Optional[List[str]] = None) -> int:
    # =============================================================================
    # COMMAND GLOSSARY — tools used in this script
    # -----
    # python3  Runs this CLI. Here: runs the weekly-money-report automation.
    # =============================================================================
    parser = argparse.ArgumentParser(
        description=(
            "Convenience wrapper for the in-app weekly-money-report automation. "
            "Same as: python3 run-automation.py run weekly-money-report"
        )
    )
    parser.add_argument(
        "--print",
        dest="do_print",
        action="store_true",
        help="Print the markdown report to stdout after writing files.",
    )
    args = parser.parse_args(argv)
    hub = AutomationsHub()
    try:
        result = hub.run("weekly-money-report")
    except AutomationError as exc:
        print("weekly-money-report error: {0}".format(exc), file=sys.stderr)
        return 1
    payload = result.get("result") or {}
    paths = payload.get("paths") or {}
    if paths.get("latest_markdown"):
        print("Wrote {0}".format(paths["latest_markdown"]))
    if paths.get("latest_json"):
        print("Wrote {0}".format(paths["latest_json"]))
    print(result["summary"])
    if args.do_print:
        markdown = payload.get("markdown") or ""
        if markdown:
            print()
            print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
