#!/usr/bin/env python3
"""List or run gagoo in-app automations (including the weekly money report)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from automations import AutomationError, AutomationsHub


def main(argv: Optional[List[str]] = None) -> int:
    # =============================================================================
    # COMMAND GLOSSARY — tools used in this script
    # -----
    # python3  Runs this CLI. Here: lists or runs gagoo automations.
    # =============================================================================
    parser = argparse.ArgumentParser(
        description=(
            "Gagoo Automations feature. List, enable/disable, or run built-in jobs "
            "such as weekly-money-report."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    list_p = sub.add_parser("list", help="Show registered automations and last-run state.")
    list_p.add_argument("--category", default="", help="Optional category filter (money).")
    list_p.add_argument("--json", action="store_true", help="Print JSON instead of text.")

    run_p = sub.add_parser("run", help="Run one automation by id.")
    run_p.add_argument("id", help="Automation id, e.g. weekly-money-report")
    run_p.add_argument(
        "--print",
        dest="do_print",
        action="store_true",
        help="Print markdown/summary from the result when present.",
    )

    due_p = sub.add_parser(
        "due",
        help="Run every enabled automation (for launchd / schedule).",
    )
    due_p.add_argument(
        "--print",
        dest="do_print",
        action="store_true",
        help="Print each result summary.",
    )

    set_p = sub.add_parser("set", help="Enable or disable an automation.")
    set_p.add_argument("id", help="Automation id")
    set_p.add_argument(
        "enabled",
        choices=("on", "off"),
        help="on = enabled, off = disabled",
    )

    args = parser.parse_args(argv)
    hub = AutomationsHub()

    try:
        if args.command == "list":
            rows = hub.list_automations(category=args.category)
            if args.json:
                print(json.dumps({"automations": rows}, indent=2))
            else:
                print(hub.format_list(category=args.category))
            return 0

        if args.command == "set":
            row = hub.set_enabled(args.id, args.enabled == "on")
            print(
                "{0}: enabled={1}".format(row["id"], "on" if row["enabled"] else "off")
            )
            return 0

        if args.command == "run":
            result = hub.run(args.id)
            print("{0}: {1}".format(result["id"], result["summary"]))
            if args.do_print:
                payload = result.get("result") or {}
                markdown = payload.get("markdown")
                if markdown:
                    print()
                    print(markdown)
            return 0

        if args.command == "due":
            results = hub.run_due()
            if not results:
                print("No enabled automations to run.")
                return 0
            for result in results:
                print("{0}: {1}".format(result["id"], result["summary"]))
                if args.do_print:
                    payload = result.get("result") or {}
                    markdown = payload.get("markdown")
                    if markdown:
                        print()
                        print(markdown)
            return 0
    except AutomationError as exc:
        print("run-automation error: {0}".format(exc), file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
