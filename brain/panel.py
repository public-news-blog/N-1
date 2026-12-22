"""Blogger editor automation: sets 'Search description' and 'Custom robots tags' (not available in the Blogger API)."""
import base64, gzip, json, os, re, sys
from .util import log

ALL_TAGS = ["all", "noindex", "nofollow", "none", "noarchive", "nosnippet",
            "noodp", "notranslate", "noimageindex", "unavailable_after"]

def short_description(text, limit=150):
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")

def wanted_tags():
    raw = os.getenv("ROBOTS_TAGS", "").strip() or "all"
    tags = [t.strip().lower() for t in raw.split(",") if t.strip()]
    bad = [t for t in tags if t not in ALL_TAGS or t == "unavailable_after"]
    if bad:
        raise ValueError(f"unsupported robots tag(s): {bad}")
    return tags

def _session():
    raw = os.getenv("BLOGGER_SESSION", "").strip()
    if not raw:
        raise RuntimeError("BLOGGER_SESSION secret is missing")
    return json.loads(gzip.decompress(base64.b64decode(raw)))

def _section(page, title):
    """Open a collapsed sidebar section by its heading."""
    head = page.locator(f"text=/^\\s*{title}\\s*$/i >> visible=true").first
    head.wait_for(timeout=30000)
    head.scroll_into_view_if_needed()
    head.click()
    page.wait_for_timeout(1000)

def _description_box(page):
    return page.locator('textarea[aria-label*="search description" i] >> visible=true').first

def _set_description(page, text):
    box = _description_box(page)
    if not box.count():
        _section(page, "Search description")
    box.wait_for(timeout=15000)
    box.fill(text)
    box.press("Tab")

def _set_robots(page, tags):
    _section(page, "Custom robots tags")
    # turn OFF the "default settings" switch, if the panel has one
    default = page.locator('[role="checkbox"][aria-label*="default" i], [role="switch"][aria-label*="default" i] >> visible=true').first
    if default.count() and default.get_attribute("aria-checked") == "true":
        default.click()
        page.wait_for_timeout(800)
    for tag in ALL_TAGS[:-1]:
        name = re.compile(rf"^\s*{tag}\s*$", re.I)
        box = page.get_by_role("checkbox", name=name).or_(page.get_by_role("switch", name=name))
        box = box.or_(page.get_by_role("option", name=name)).locator("visible=true").first
        if not box.count():
            if tag in tags:
                raise RuntimeError(f"robots tag '{tag}' not found in the editor")
            continue
        state = box.get_attribute("aria-checked") or box.get_attribute("aria-selected")
        on = state == "true" if state is not None else box.is_checked()
        if on != (tag in tags):
            box.click()
            page.wait_for_timeout(300)

def _debug(page):
    os.makedirs("panel_debug", exist_ok=True)
    try:
        page.screenshot(path="panel_debug/error.png")
        labels = page.eval_on_selector_all("[aria-label]", "els => els.filter(e => e.offsetParent).map(e => e.tagName + ' | ' + e.getAttribute('aria-label'))")
        log("panel visible labels:", [l for l in labels if "@" not in l][:60])
    except Exception as e:
        log("panel debug failed:", e)

def apply(post_id, description):
    from playwright.sync_api import sync_playwright
    blog = os.getenv("BLOG_ID", "").strip()
    url = f"https://www.blogger.com/blog/post/edit/{blog}/{post_id}?hl=en"
    text, tags = short_description(description), wanted_tags()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(storage_state=_session(), viewport={"width": 1440, "height": 1600}, locale="en-US").new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=90000)
            page.wait_for_timeout(6000)
            if "accounts.google.com" in page.url:
                raise RuntimeError("Google session expired or blocked: run tools/save_login.py again")
            _set_description(page, text)
            _set_robots(page, tags)
            page.get_by_role("button", name=re.compile(r"^\s*update\s*$", re.I)).locator("visible=true").first.click(timeout=30000)
            page.wait_for_timeout(8000)
            # verify that it was really saved
            page.goto(url, wait_until="domcontentloaded", timeout=90000)
            page.wait_for_timeout(6000)
            if not _description_box(page).count():
                _section(page, "Search description")
            if _description_box(page).input_value() != text:
                raise RuntimeError("search description was not saved")
            log(f"panel: saved description ({len(text)} chars), robots={tags}")
            return True
        except Exception:
            _debug(page)
            raise
        finally:
            browser.close()

if __name__ == "__main__":     # test: python -m brain.panel POST_ID "description"
    apply(sys.argv[1], sys.argv[2])
