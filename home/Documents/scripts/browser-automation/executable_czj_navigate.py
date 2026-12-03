#!/usr/bin/env python3
"""Drive the Ningbo finance portal to the 电子缴款书（直接解缴）page.

Prerequisites: Chromium running with remote debugging on port 9222
(`make launch-chromium` in this directory).

Flow:
    1. Open the portal home and dismiss its startup dialogs.
    2. Click 智慧财政 in the top nav (opens a new browser tab).
    3. In the new tab, hover the 预算执行(外) tile and click 进入模块.
    4. In the module shell, open the sidebar, expand 非税管理, and click
       电子缴款书（直接解缴）. The app opens this as an internal tab/iframe.

Usage:
    python czj_navigate.py [--cdp http://127.0.0.1:9222] [--url URL]

The browser is left open on the final page; this script only connects over CDP.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("playwright is not installed. Run: make install")


START_URL = "https://dwfw.czj.ningbo.gov.cn/home/compreWork"
HOME_URL = "https://dwzhcz.czj.ningbo.gov.cn/home/homepage"
MODULE_URL = "https://dwzhcz.czj.ningbo.gov.cn/ptp-page/index?id=undefined&userId=10028098"
DEFAULT_CDP = "http://127.0.0.1:9222"


def report(label: str, url: str) -> None:
    print(f"[{label}] {url}", flush=True)


def dismiss_dialogs(page) -> None:
    """Close startup prompts: phone verification, weak-password notice, etc.

    Depending on account state the portal shows different dialogs, and their
    dismiss controls are sometimes <button> and sometimes styled <a>/<span>,
    so match by visible text rather than role.
    """
    for _ in range(5):
        dialogs = page.locator(".el-dialog__wrapper:visible")
        if not dialogs.count():
            break
        dismissed = False
        for label in ("关闭", "我已知晓"):
            matches = page.get_by_text(label, exact=True)
            for i in range(matches.count()):
                el = matches.nth(i)
                if not el.is_visible():
                    continue
                try:
                    el.click(timeout=3000)
                    page.wait_for_timeout(500)
                    print(f"[dismissed] {label}", flush=True)
                    dismissed = True
                    break
                except PlaywrightError:
                    pass
            if dismissed:
                break
        if dismissed:
            continue
        header = dialogs.first.locator(".el-dialog__headerbtn")
        if header.count():
            try:
                header.first.click(timeout=3000)
                page.wait_for_timeout(400)
                continue
            except PlaywrightError:
                pass
        break


def find_tab(ctx, hint: str):
    """Return the most recent tab whose URL contains hint, if any."""
    for page in reversed(ctx.pages):
        if hint in page.url:
            return page
    return None


def click_and_wait_for_tab(
    ctx, action, label: str, wait_ms: int = 8000, existing_hint: str | None = None, fallback_url: str | None = None
):
    """Run a click; return the new tab, a focused existing one, or a direct fallback."""
    before_urls = {p.url for p in ctx.pages}
    if existing_hint:
        reused = [p for p in ctx.pages if existing_hint in p.url]
        if reused:
            report(f"{label} (already open)", reused[-1].url)
            return reused[-1]
    opened = []
    listener = lambda page: opened.append(page)
    ctx.on("page", listener)
    try:
        action()
        deadline = time.monotonic() + wait_ms / 1000
        while time.monotonic() < deadline and not opened:
            # Some CDP sessions do not surface a page event; fall back to URLs.
            added = [p for p in ctx.pages if p.url and p.url not in before_urls]
            if added:
                opened.extend(added)
                break
            time.sleep(0.2)
        if not opened and existing_hint:
            # The portal focuses an already-open module tab on repeat visits.
            reused = [p for p in ctx.pages if existing_hint in p.url]
            if reused:
                report(f"{label} (reused tab)", reused[-1].url)
                return reused[-1]
        if not opened and fallback_url:
            # The portal marks this nav item active on repeat visits and the
            # click becomes a no-op; open the destination directly instead.
            print(f"[fallback] {label} -> {fallback_url}", flush=True)
            page = ctx.new_page()
            page.goto(fallback_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            return page
        if not opened:
            print(f"[no new browser tab] {label}", flush=True)
            return None
        page = opened[0]
        try:
            page.wait_for_load_state("domcontentloaded", timeout=60000)
        except PlaywrightError:
            pass
        page.wait_for_timeout(500)
        report(label, page.url)
        return page
    finally:
        ctx.remove_listener("page", listener)


def open_start_page(ctx, url: str):
    page = ctx.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    dismiss_dialogs(page)
    if "/login" in page.url:
        raise RuntimeError("Portal redirected to /login; log in to Chromium first")
    page.wait_for_selector("text=智慧财政", timeout=10000)
    report("portal", page.url)
    return page


def click_smart_finance(ctx, portal):
    nav = portal.get_by_text("智慧财政", exact=True).first

    def click():
        try:
            nav.click(timeout=10000)
        except PlaywrightError:
            # A startup dialog may have reappeared between dismiss and click.
            dismiss_dialogs(portal)
            nav.click(timeout=10000)

    return click_and_wait_for_tab(
        ctx, click, "智慧财政", existing_hint="/home/homepage", fallback_url=HOME_URL
    )


def click_budget_execution(ctx, finance):
    """The tile exposes its real link only as an '进入模块' overlay on hover."""
    finance.wait_for_selector("span.wonName", timeout=30000)
    tile = finance.locator("span.wonName").filter(has_text="预算执行(外)").first.locator("xpath=..")
    tile.hover()
    finance.wait_for_timeout(300)
    enter = tile.locator(".enterMK").first
    return click_and_wait_for_tab(
        ctx,
        lambda: enter.click(timeout=10000),
        "预算执行(外)",
        wait_ms=12000,
        existing_hint="/ptp-page/index",
        fallback_url=MODULE_URL,
    )


def collection_frame(module):
    """The app opens the item as an iframe tab inside the module shell."""
    for frame in module.frames:
        if "/fnt-nt-fe/elecCollection/collection" in frame.url:
            return frame
    return None


def click_collection_page(module):
    """Expand the sidebar/group as needed, then click 电子缴款书（直接解缴）."""
    already = collection_frame(module)
    if already is not None:
        report("电子缴款书（直接解缴） (already open)", already.url)
        return already

    toggle = module.locator("#sidebar-btn")
    if toggle.count() and not module.locator("aside.main-sidebar").first.is_visible():
        toggle.first.click(timeout=5000)
        module.wait_for_timeout(600)

    item = module.locator('a[title="电子缴款书（直接解缴）"]:visible').first
    group = module.locator("aside.main-sidebar").get_by_text("非税管理", exact=True).first
    # Clicking the group toggles it; a reused tab may already have it expanded.
    for _ in range(2):
        if item.count():
            break
        if group.count() and group.is_visible():
            group.click(timeout=5000)
            module.wait_for_timeout(500)

    if not item.count():
        raise RuntimeError("电子缴款书（直接解缴） menu item is not visible")

    item.click(timeout=10000)
    opened = None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        opened = collection_frame(module)
        if opened is not None:
            break
        module.wait_for_timeout(200)
    if opened is not None:
        report("电子缴款书（直接解缴）", opened.url)
        return opened
    report("电子缴款书（直接解缴） (no matching iframe)", module.url)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cdp", default=os.environ.get("CDP_URL", DEFAULT_CDP), help="CDP endpoint of the running Chromium")
    ap.add_argument("--url", default=START_URL, help="Portal home URL")
    args = ap.parse_args()

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(args.cdp, timeout=10000)
        except PlaywrightError as exc:
            print(f"Cannot connect to CDP at {args.cdp}: {exc}\nRun: make launch-chromium", file=sys.stderr)
            return 1
        ctx = browser.contexts[0]

        # Skip clicks entirely when a previous run already opened the page.
        finance = find_tab(ctx, "/home/homepage")
        if finance is None:
            try:
                portal = open_start_page(ctx, args.url)
            except RuntimeError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            finance = click_smart_finance(ctx, portal)
            if finance is None:
                print("智慧财政 did not open a new tab", file=sys.stderr)
                return 1
        else:
            report("智慧财政 (already open)", finance.url)

        module = find_tab(ctx, "/ptp-page/index")
        if module is None:
            module = click_budget_execution(ctx, finance)
            if module is None:
                print("预算执行(外) did not open a new tab", file=sys.stderr)
                return 1
        else:
            report("预算执行(外) (already open)", module.url)
        if click_collection_page(module) is None:
            return 1
        print("Done. Browser left open on the final page.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
