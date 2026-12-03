#!/usr/bin/env python3
"""Attach Playwright to an already-running Chromium over CDP.

Chromium must already be listening on a debugging port. For Chrome/Chromium
136+ the remote-debugging flag is ignored unless --user-data-dir points at a
NON-default profile directory.

Launch Chromium like this first:

    chromium --remote-debugging-port=9222 --remote-allow-origins='*' \
      --user-data-dir=/path/to/chromium-debug --no-first-run

Then:

    python chromium_cdp_connect.py --list
    python chromium_cdp_connect.py https://example.com --screenshot shot.png

This script does not close your browser.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("playwright is not installed. Run: pip install playwright")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", nargs="?", help="Navigate the first existing tab to this URL")
    ap.add_argument("--cdp", default=os.environ.get("CDP_URL", "http://127.0.0.1:9222"))
    ap.add_argument("--list", action="store_true", help="Only list contexts and pages")
    ap.add_argument("--screenshot", help="Screenshot the active page to this file")
    args = ap.parse_args()

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(args.cdp)
        except Exception as exc:
            sys.exit(
                f"Cannot connect to CDP at {args.cdp}: {exc}\n"
                "Check that Chromium was launched with --remote-debugging-port and "
                "--user-data-dir pointing at a non-default profile directory."
            )

        print(f"Connected: {browser.version}")
        for i, context in enumerate(browser.contexts):
            print(f"Context {i}: {len(context.pages)} page(s)")
            for page in context.pages:
                print(f"  - {page.title()!r}  {page.url}")

        if args.list:
            return 0

        context = next((c for c in browser.contexts if c.pages), None)
        if context is None:
            sys.exit("No open page found in the connected Chromium.")
        page = context.pages[0]

        if args.url:
            page.goto(args.url, wait_until="domcontentloaded", timeout=30000)
            print(f"Navigated to: {page.url}")

        if args.screenshot:
            out = Path(args.screenshot).resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(out), full_page=True)
            print(f"Screenshot: {out}")

        print(f"Active page: {page.title()!r} {page.url}")
        # Deliberately no browser.close(): that would shut down the user's browser.
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
