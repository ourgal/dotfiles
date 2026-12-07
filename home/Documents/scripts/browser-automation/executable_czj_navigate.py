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
        [--remark TEXT] [--check-one] [--revenue-item NAME] [--unit UNIT]
        [--quantity QTY] [--standard RATE] [--amount AMOUNT]
        [--search-name NAME]

Passing --search-name queries the portal's JSON API directly instead of
driving the list UI: it starts at the current business year and walks back one
year at a time until the name is found. No browser page navigation is needed.

The browser is left open on the final page; this script only connects over CDP.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("playwright is not installed. Run: make install")


HOME_URL = "https://dwzhcz.czj.ningbo.gov.cn/home/homepage"
MODULE_URL = "https://dwzhcz.czj.ningbo.gov.cn/ptp-page/index?id=undefined&userId=10028098"
DEFAULT_CDP = "http://127.0.0.1:9222"

# The charge-item grid is a SpreadJS canvas. Reach its sheet through the
# visible GovSpreadSheet Vue component and set cells by (row, column).
GRID_JS = """
(values) => {
  let sheet = null;
  function walk(v, d) {
    if (!v || d > 8 || sheet) return;
    if (v.$options && v.$options.name === 'GovSpreadSheet') {
      try {
        const rect = v.$el && v.$el.getBoundingClientRect && v.$el.getBoundingClientRect();
        if (rect && rect.width > 0) sheet = v.getSheet();
      } catch (e) {}
    }
    (v.$children || []).forEach(c => walk(c, d + 1));
  }
  walk(document.querySelector('#app').__vue__, 0);
  if (!sheet) return null;
  Object.keys(values).forEach(k => {
    const [r, c] = k.split(',').map(Number);
    sheet.setValue(r, c, values[k]);
  });
  return {
    checked: sheet.getValue(0, 0),
    item: sheet.getValue(0, 1),
    unit: sheet.getValue(0, 2),
    quantity: sheet.getValue(0, 3),
    standard: sheet.getValue(0, 4),
    amount: sheet.getValue(0, 5),
  };
}
"""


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
    if not frame.locator(".ant-select-dropdown:visible").count():
        # force avoids Playwright's stability wait on this repainting canvas page
        payer_type.click(force=True, timeout=10000)
    option = (
        frame.locator(".ant-select-dropdown:visible .ant-select-dropdown-menu-item")
        .filter(has_text="个人")
        .first
    )
    option.click(force=True, timeout=10000)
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


def _checked(value) -> bool:
    """SpreadJS checkbox cells read back as True, 'true', 1 or '1'."""
    return str(value).strip().lower() in ("true", "1")


def fill_charge_items(frame, values):
    """Set the first charge-item row in the SpreadJS grid via its sheet API.

    The 新增 form renders its SpreadJS grid asynchronously and re-renders after
    缴款人类型 is changed, so the grid can still be loading — or reload — while
    we write. Poll until the grid is usable and the checkbox actually took,
    instead of writing once into a half-loaded form where the value is dropped.
    """
    if not values:
        return

    deadline = time.monotonic() + 10
    result = None
    while time.monotonic() < deadline:
        try:
            result = frame.evaluate(GRID_JS, values)
        except PlaywrightError:
            result = None  # execution context destroyed by a late re-render; retry
        if result is not None and ("0,0" not in values or _checked(result["checked"])):
            break
        frame.wait_for_timeout(200)

    if result is None:
        raise RuntimeError("charge-item grid did not load in time")

    report(
        "charge item",
        f"checked={result['checked']} item={result['item']} unit={result['unit']} "
        f"quantity={result['quantity']} standard={result['standard']} amount={result['amount']}",
    )
    if "0,0" in values and not _checked(result["checked"]):
        raise RuntimeError("charge-item checkbox did not stay checked after the form loaded")


SEARCH_API = (
    "https://dwzhcz.czj.ningbo.gov.cn/df/nt/electronizationPayNotice/"
    "doSearchRedETCBill.do"
)
DETAIL_API = "https://dwzhcz.czj.ningbo.gov.cn/df/nt/collect/doSearchDetail.do"


def _fetch_year(ctx, year):
    """Fetch every 已开票 row for a business year in one JSON request."""
    resp = ctx.request.get(
        SEARCH_API,
        params={
            "svFiscalYear": year,
            "condition": "",
            "pageInfo": "100000,1",
            "status": "005",
            "notice_type": "0,2",
        },
        timeout=30000,
    )
    result = resp.json().get("result")
    if not isinstance(result, dict):
        raise RuntimeError(f"year {year}: {result}")
    return result.get("data") or []


def _fetch_amount(ctx, year, chr_id):
    """Sum the charge-item amounts from the bill's detail endpoint."""
    resp = ctx.request.get(
        DETAIL_API,
        params={"svFiscalYear": year, "chr_id": chr_id},
        timeout=30000,
    )
    result = resp.json().get("result")
    if not isinstance(result, list):
        raise RuntimeError(f"detail for {chr_id}: {result}")
    return sum(float(item.get("chargemoney") or 0) for item in result)


def search_name(ctx, name) -> bool:
    """Find a payer name across business years using the portal's JSON API.

    The grid's keyword filter is client-side and only sees the current page,
    so query the backing endpoint directly with a page size large enough to
    return a whole year. Starts at the current year and walks backwards.
    """
    current_year = datetime.now().year
    for year in range(current_year, current_year - 6, -1):
        rows = _fetch_year(ctx, year)
        matches = [row for row in rows if name in (row.get("payer") or "")]
        report("year search", f"{year}: {len(rows)} rows, {len(matches)} match(es)")
        if matches:
            for row in matches:
                summary = {key: row.get(key) for key in ("payer", "paydate", "payersfzno")}
                summary["amount"] = f"{_fetch_amount(ctx, year, row['chr_id']):.2f}"
                report("found", json.dumps(summary, ensure_ascii=False))
            return True
    report("not found", f"{name} in years {current_year}-{current_year - 5}")
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cdp", default=os.environ.get("CDP_URL", DEFAULT_CDP), help="CDP endpoint of the running Chromium")
    ap.add_argument("--payer-code", help="缴款人代码")
    ap.add_argument("--payer-name", help="缴款人全称")
    ap.add_argument("--payer-phone", help="缴款人手机号")
    ap.add_argument("--remark", help="备注")
    ap.add_argument("--check-one", action="store_true", help="check the first charge-item row checkbox")
    ap.add_argument("--revenue-item", default="120205 公共租赁住房租金收入", help="收入项目")
    ap.add_argument("--unit", help="计量单位")
    ap.add_argument("--quantity", help="数量")
    ap.add_argument("--standard", help="收缴标准")
    ap.add_argument("--amount", help="金额")
    ap.add_argument("--search-name", help="在已开票列表中搜索该缴款人全称")
    args = ap.parse_args()

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(args.cdp, timeout=10000)
        except PlaywrightError as exc:
            print(f"Cannot connect to CDP at {args.cdp}: {exc}\nRun: make launch-chromium", file=sys.stderr)
            return 1
        ctx = browser.contexts[0]

        if args.search_name:
            found = search_name(ctx, args.search_name)
            return 0 if found else 1

        finance = open_or_reuse_tab(ctx, "/home/homepage", HOME_URL, "智慧财政")
        module = open_or_reuse_tab(ctx, "/ptp-page/index", MODULE_URL, "预算执行(外)")
        collection = click_collection_page(module)
        if collection is None:
            return 1
        start_add_and_set_personal(collection, args)

        grid_values = {}
        if args.check_one:
            grid_values["0,0"] = "true"
        for key, value in (
            ("0,1", args.revenue_item),
            ("0,2", args.unit),
            ("0,3", args.quantity),
            ("0,4", args.standard),
            ("0,5", args.amount),
        ):
            if value:
                grid_values[key] = value
        fill_charge_items(collection, grid_values)

        print("Done. Browser left open on the final page.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
