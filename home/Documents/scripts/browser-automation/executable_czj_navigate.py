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

Passing --search-name searches the 已开票 list for that payer name instead of
opening the 新 增 form. It starts at the current business year and walks back
one year at a time until the name is found. Browser is left open on the final
page either way.

The browser is left open on the final page; this script only connects over CDP.
"""

from __future__ import annotations

import argparse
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

# The 已开票 list is also a SpreadJS canvas: read its rows through the same
# visible GovSpreadSheet component instead of looking for HTML table rows.
SHEET_ROWS_JS = """
() => {
  let sheet = null;
  function walk(v, d) {
    if (!v || d > 8 || sheet) return;
    if (v.$options && v.$options.name === 'GovSpreadSheet') {
      try {
        const r = v.$el && v.$el.getBoundingClientRect && v.$el.getBoundingClientRect();
        if (r && r.width > 0) sheet = v.getSheet();
      } catch (e) {}
    }
    (v.$children || []).forEach(c => walk(c, d + 1));
  }
  walk(document.querySelector('#app').__vue__, 0);
  if (!sheet) return null;
  const rows = [];
  for (let r = 0; r < sheet.getRowCount(); r++) {
    const cells = [];
    for (let c = 0; c < sheet.getColumnCount(); c++) {
      const v = sheet.getValue(r, c);
      if (v !== null && v !== undefined && String(v).trim()) cells.push(String(v).trim());
    }
    if (cells.length) rows.push(cells.join(' | '));
  }
  return rows;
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


def _first_visible(frame, locator):
    """Return the first visible element from a locator, or None."""
    for i in range(locator.count()):
        element = locator.nth(i)
        if element.is_visible():
            return element
    return None


def _by_text(frame, *texts):
    """Find the first visible element matching one of the given exact texts.

    Some labels in this portal are rendered with spaces between CJK characters
    (e.g. 搜 索), so callers can pass both spellings.
    """
    for text in texts:
        found = _first_visible(frame, frame.get_by_text(text, exact=True))
        if found is not None:
            return found
    return None


def _wait_for_by_text(frame, texts, timeout=30):
    """Wait until one of ``texts`` is visible, tolerating counts like 已开票(3)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            found = _by_text(frame, *texts)
            if found is None:
                for text in texts:
                    found = _first_visible(frame, frame.get_by_text(text, exact=False))
                    if found is not None:
                        break
            if found is not None:
                return found
        except PlaywrightError:
            pass  # iframe still loading / context replaced; retry
        frame.wait_for_timeout(500)
    return None


def _read_rows(frame, timeout=20):
    """Read the SpreadJS list rows, waiting for the grid to finish loading."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            rows = frame.evaluate(SHEET_ROWS_JS)
            if rows is not None and (rows or frame.get_by_text("暂无数据", exact=True).count()):
                return rows
        except PlaywrightError:
            pass  # execution context replaced by a late re-render; retry
        frame.wait_for_timeout(300)
    return []


def _set_page_size(frame, label="1000 条/页"):
    """Switch pagination to 1000 rows per page (Ant Design v3 markup)."""
    changer = _first_visible(frame, frame.locator(".ant-pagination-options-size-changer"))
    if changer is None:
        report("page size", "size changer not found; keeping default")
        return
    changer.click(force=True, timeout=10000)
    option = _first_visible(
        frame,
        frame.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) li.ant-select-dropdown-menu-item"
        ).filter(has_text="1000"),
    )
    if option is None:
        report("page size", "no 1000-row option; keeping default")
        frame.page.keyboard.press("Escape")
        return
    option.click(force=True, timeout=10000)
    report("page size", label)
    _read_rows(frame)


def _reveal_search_field(frame):
    """Click 搜索 so the keyword input is present, even while data is loading."""
    field = frame.locator('input[placeholder="请输入关键字搜索"]').first
    if field.count() and field.is_visible():
        return
    toggle = frame.locator(".spread-header-btn").filter(has_text="搜索").first
    if not toggle.count():
        raise RuntimeError("搜索 toggle is not visible")
    toggle.click(force=True, timeout=10000)
    field.wait_for(state="visible", timeout=10000)


def _apply_name_search(frame, name):
    """Type name into the revealed keyword field, click the icon, and return
    only the filtered rows.

    The icon click can be lost while the grid is still loading after a page
    turn, so retry until every visible row contains the name.
    """
    _reveal_search_field(frame)
    field = frame.locator('input[placeholder="请输入关键字搜索"]').first
    report("搜索 name", name)
    icon = frame.locator(".ant-input-search-icon").first
    if not icon.count():
        raise RuntimeError("search icon is not visible")

    rows = []
    for _ in range(3):
        field.fill(name, timeout=10000)
        icon.click(force=True, timeout=10000)
        frame.wait_for_timeout(1000)
        rows = _read_rows(frame, timeout=5)
        if rows and all(name in row for row in rows):
            break
        if not rows:
            break  # genuinely no match on this page
        report("search", f"filter not applied ({len(rows)} rows), retrying")
        frame.wait_for_timeout(500)
    report("filtered rows", str(len(rows)))
    return rows


def _wait_for_page_change(frame, before_rows, timeout=15):
    """Wait for new grid data after a page turn (the pager updates first)."""
    before = before_rows[0] if before_rows else ""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = _read_rows(frame, timeout=2)
        if rows and rows[0] != before:
            return rows
        frame.wait_for_timeout(200)
    return _read_rows(frame)


def _go_to_first_page(frame):
    """Return the list to page 1 so a search always scans from the start."""
    active = frame.locator(".ant-pagination-item-active").first
    if active.count() and active.get_attribute("title") == "1":
        return
    first = frame.locator(".ant-pagination-item-1").first
    if not first.count():
        return
    before = _read_rows(frame)
    first.click(force=True, timeout=10000)
    _wait_for_page_change(frame, before)


def _row_with_name(rows, name):
    """Return the first list row containing name, or None."""
    return next((row for row in rows if name in row), None)


def _search_in_collection(collection, name) -> bool:
    """Find a payer name on the 已开票 list of one business year.

    The keyword filter only applies to the current page, so it must be
    re-entered after turning a page.
    """
    frame = collection
    tab = _wait_for_by_text(frame, ("已开票", "已 开 票"))
    if tab is None:
        raise RuntimeError("已开票 tab did not appear after waiting for the page to load")
    tab.click(timeout=10000)
    report("已开票", "clicked")
    # Reveal the search field while the list is still loading; doing it after
    # the grid settles can leave the search toolbar in the wrong state.
    _reveal_search_field(frame)
    _read_rows(frame)

    _go_to_first_page(frame)
    _set_page_size(frame)
    rows = _apply_name_search(frame, name)

    page = 1
    while True:
        row = _row_with_name(rows, name)
        if row is not None:
            report("found", f"page {page}: {row}")
            return True

        next_btn = _first_visible(frame, frame.locator(".ant-pagination-next"))
        cls = (next_btn.get_attribute("class") or "") if next_btn is not None else ""
        if next_btn is None or "disabled" in cls:
            # The pager can briefly show a single page while data is loading.
            frame.wait_for_timeout(1000)
            next_btn = _first_visible(frame, frame.locator(".ant-pagination-next"))
            cls = (next_btn.get_attribute("class") or "") if next_btn is not None else ""
            if next_btn is None or "disabled" in cls:
                report("not found", f"{name} on {page} page(s)")
                return False

        next_btn.click(force=True, timeout=10000)
        _wait_for_page_change(frame, rows)
        report("page", str(page + 1))
        rows = _apply_name_search(frame, name)  # the filter does not carry over
        page += 1


def _biz_year(module) -> str:
    """Read the business year shown in the module's top bar."""
    year = module.locator("#bizYear").first
    return year.inner_text().strip() if year.count() else ""


def _available_years(module):
    """Years offered by the module's year dropdown, newest first."""
    years = []
    for text in module.locator("#bizDateCon li").all_inner_texts():
        text = text.strip()
        if text.isdigit():
            years.append(int(text))
    return sorted(set(years), reverse=True)


def _set_year(module, year) -> bool:
    """Switch the module to ``year`` and wait for its page to finish loading."""
    label = str(year)
    if _biz_year(module) == label:
        return True
    toggle = module.locator("a.userNameParent").first
    if not toggle.count():
        report("year", "year selector not found; keeping current year")
        return False
    toggle.click(force=True, timeout=10000)
    option = module.locator("#bizDateCon li").get_by_text(label, exact=True).first
    if not option.count():
        report("year", f"{label} not offered; keeping current year")
        module.page.keyboard.press("Escape")
        return False
    option.click(force=True, timeout=10000)

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and _biz_year(module) != label:
        module.wait_for_timeout(200)
    report("year", label)
    module.wait_for_timeout(1000)  # shell rebuilds and drops the old iframe
    return True


def search_name(module, name) -> bool:
    """Find a payer name, starting at the current year and walking backwards.

    The portal only lists one business year at a time, so each year is searched
    across all of its pages before moving to the previous year. Returns True
    and logs the matching row as soon as one is found.
    """
    current_year = datetime.now().year
    years = [y for y in _available_years(module) if y <= current_year]
    if not years:
        years = [current_year]

    for year in years:
        if not _set_year(module, year):
            report("year", f"cannot switch to {year}; stopping")
            break
        report("year search", str(year))
        collection = click_collection_page(module)
        if collection is None:
            continue
        if _search_in_collection(collection, name):
            return True

    report("not found", f"{name} in years {years[0]}-{years[-1]}")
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

        finance = open_or_reuse_tab(ctx, "/home/homepage", HOME_URL, "智慧财政")
        module = open_or_reuse_tab(ctx, "/ptp-page/index", MODULE_URL, "预算执行(外)")
        collection = click_collection_page(module)
        if collection is None:
            return 1
        if args.search_name:
            found = search_name(module, args.search_name)
            print("Done. Browser left open on the final page.", flush=True)
            return 0 if found else 1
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
