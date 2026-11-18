#!/usr/bin/env python3
"""Build the household weekly money report (for launchd or on demand)."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from money_report import MoneyReportError, run_weekly_money_report


def main(argv: Optional[List[str]] = None) -> int:
    # =============================================================================
    # COMMAND GLOSSARY — tools used in this script
    # -----
    # python3  Runs this CLI. Here: builds the weekly money report from local data.
    # =============================================================================
    parser = argparse.ArgumentParser(
        description=(
            "Write a weekly household spend report under .gagoo/reports/. "
            "Uses statement aggregates via datastuff; never stores card numbers."
        )
    )
    parser.add_argument(
        "--print",
        dest="do_print",
        action="store_true",
        help="Print the markdown report to stdout after writing files.",
    )
    args = parser.parse_args(argv)
    try:
        result = run_weekly_money_report()
    except MoneyReportError as exc:
        print("weekly-money-report error: {0}".format(exc), file=sys.stderr)
        return 1
    paths = result["paths"]
    print("Wrote {0}".format(paths["latest_markdown"]))
    print("Wrote {0}".format(paths["latest_json"]))
    if args.do_print:
        print()
        print(result["markdown"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
