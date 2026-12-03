#!/usr/bin/env python3
"""Drive the Ningbo finance portal to the 电子缴款书（直接解缴）page.

Prerequisites: Chromium running with remote debugging on port 9222
(`make launch-chromium` in this directory).

The first two hops (智慧财政, 预算执行(外)) use their known URLs directly:
clicking those nav items opens duplicate tabs and makes repeat runs slow. The
final 电子缴款书（直接解缴） item is still clicked in the module UI.

Usage:
    python czj_navigate.py [--cdp http://127.0.0.1:9222]
        [--payer-code CODE] [--payer-name NAME] [--payer-phone PHONE]
        [--remark TEXT]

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


HOME_URL = "https://dwzhcz.czj.ningbo.gov.cn/home/homepage"
MODULE_URL = "https://dwzhcz.czj.ningbo.gov.cn/ptp-page/index?id=undefined&userId=10028098"
DEFAULT_CDP = "http://127.0.0.1:9222"


def report(label: str, url: str) -> None:
    print(f"[{label}] {url}", flush=True)


def find_tab(ctx, hint: str):
    """Return the most recent tab whose URL contains hint, if any."""
    for page in reversed(ctx.pages):
        if hint in page.url:
            return page
    return None


def open_or_reuse_tab(ctx, hint: str, url: str, label: str):
    """Reuse an existing destination tab, or open it directly without clicking."""
    existing = find_tab(ctx, hint)
    if existing is not None:
        report(f"{label} (already open)", existing.url)
        return existing
    page = ctx.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(800)
    report(label, page.url)
    return page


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
        module.wait_for_timeout(500)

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


def start_add_and_set_personal(frame, args):
    """Click 新 增 and set 缴款人类型 to 个人."""
    # A hidden copy of the form stays in the DOM after 关 闭; match visible only.
    def form_open():
        return frame.locator("#payer_type:visible").count() > 0

    if not form_open():
        # A freshly loaded iframe can render 新 增 before its handlers are bound.
        for _ in range(3):
            add = frame.get_by_text("新 增", exact=True).first
            try:
                add.wait_for(state="visible", timeout=3000)
                frame.wait_for_timeout(400)
                add.click(timeout=5000)
            except PlaywrightError:
                pass
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and not form_open():
                frame.wait_for_timeout(250)
            if form_open():
                break
        if not form_open():
            raise RuntimeError("新增 did not open the form")

    payer_type = frame.locator("#payer_type:visible").first
    payer_type.click(timeout=10000)
    option = (
        frame.locator(".ant-select-dropdown:visible .ant-select-dropdown-menu-item")
        .filter(has_text="个人")
        .first
    )
    option.click(timeout=10000)
    report("缴款人类型", "个人")

    fields = (
        ("缴款人代码", "#payersfz_no", args.payer_code),
        ("缴款人全称", "#table_payer", args.payer_name),
        ("缴款人手机号", "#payerphone", args.payer_phone),
    )
    for label, selector, value in fields:
        if value:
            frame.locator(f"{selector}:visible").first.fill(value, timeout=10000)
            report(label, value)
    if args.remark:
        frame.locator("textarea.ant-input:visible").first.fill(args.remark, timeout=10000)
        report("备注", args.remark)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cdp", default=os.environ.get("CDP_URL", DEFAULT_CDP), help="CDP endpoint of the running Chromium")
    ap.add_argument("--payer-code", help="缴款人代码")
    ap.add_argument("--payer-name", help="缴款人全称")
    ap.add_argument("--payer-phone", help="缴款人手机号")
    ap.add_argument("--remark", help="备注")
    args = ap.parse_args()

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(args.cdp, timeout=10000)
        except PlaywrightError as exc:
            print(f"Cannot connect to CDP at {args.cdp}: {exc}\nRun: make launch-chromium", file=sys.stderr)
            return 1
        ctx = browser.contexts[0]

        finance = open_or_reuse_tab(ctx, "/home/homepage", HOME_URL, "智慧财政")
        module = open_or_reuse_tab(ctx, "/ptp-page/index", MODULE_URL, "预算执行(外)")
        collection = click_collection_page(module)
        if collection is None:
            return 1
        start_add_and_set_personal(collection, args)
        print("Done. Browser left open on the final page.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
