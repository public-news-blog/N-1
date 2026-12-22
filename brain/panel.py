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

def _from_cookie_editor(raw):
    """One or more Cookie-Editor JSON exports pasted one after another -> Playwright storage state."""
    items, pos, dec = [], 0, json.JSONDecoder()
    while pos < len(raw):
        part, end = dec.raw_decode(raw, pos)
        items += part
        pos = len(raw) - len(raw[end:].lstrip())
    same = {"no_restriction": "None", "none": "None", "strict": "Strict", "lax": "Lax"}
    cookies = {}
    for c in items:
        cookies[(c["name"], c["domain"], c.get("path", "/"))] = {
            "name": c["name"], "value": c["value"], "domain": c["domain"], "path": c.get("path", "/"),
            "expires": c.get("expirationDate") or -1, "httpOnly": bool(c.get("httpOnly")),
            "secure": bool(c.get("secure")),
            "sameSite": same.get(str(c.get("sameSite")).lower(), "Lax")}
    return {"cookies": list(cookies.values()), "origins": []}

def _session():
    raw = os.getenv("BLOGGER_SESSION", "").strip()
    if not raw:
        raise RuntimeError("BLOGGER_SESSION secret is missing")
    if raw.startswith("["):                       # pasted from Cookie-Editor
        return _from_cookie_editor(raw)
    return json.loads(gzip.decompress(base64.b64decode(raw)))

def _section(page, title):
    """Open a collapsed sidebar section by its heading."""
    head = page.locator(f"text=/^\\s*{title}\\s*$/i >> visible=true").first
    head.wait_for(timeout=30000)
    head.scroll_into_view_if_needed()
    head.click()
    page.wait_for_timeout(1000)

def _description_box(page):
    return page.locator(
        'textarea[aria-label*="search description" i], textarea[placeholder*="search description" i], '
        'input[aria-label*="search description" i], input[placeholder*="search description" i]').locator("visible=true").first

def _set_description(page, text):
    box = _description_box(page)
    if not box.count():
        _section(page, "Search description")
    box.wait_for(timeout=15000)
    box.fill(text)
    box.press("Tab")

# finds the checkbox that sits in the same row as a visible text such as "noindex"
FIND_BOX = """name => {
  const sel = 'input[type=checkbox], [role=checkbox]';
  const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  document.querySelectorAll(`[data-ycy="${name}"]`).forEach(e => e.removeAttribute('data-ycy'));
  for (const el of document.querySelectorAll('body *')) {
    if (!seen(el) || el.children.length || el.textContent.trim().toLowerCase() !== name) continue;
    for (let row = el, i = 0; row && i < 5; row = row.parentElement, i++) {
      const boxes = row.querySelectorAll(sel);
      if (boxes.length > 1) break;
      if (boxes.length === 1) { boxes[0].setAttribute('data-ycy', name); return true; }
    }
  }
  const b = [...document.querySelectorAll(sel)].find(e => seen(e) && (e.getAttribute('aria-label') || '').trim().toLowerCase() === name);
  if (b) { b.setAttribute('data-ycy', name); return true; }
  return false;
}"""

def _checkbox(page, name):
    return page.locator(f'[data-ycy="{name}"]').first if page.evaluate(FIND_BOX, name) else None

def _checked(box):
    return box.evaluate("e => e.getAttribute('aria-checked') === 'true' || e.checked === true")

def _tick(page, name, on):
    box = _checkbox(page, name)
    if box is None:
        if on:
            raise RuntimeError(f"robots checkbox '{name}' not found")
        return
    if _checked(box) != on:
        box.click(force=True)
        page.wait_for_timeout(500)
        if _checked(box) != on:
            raise RuntimeError(f"robots checkbox '{name}' did not change")

def _open_robots(page):
    if _checkbox(page, "noindex") is None:
        _section(page, "Custom robots? tags")

def _set_robots(page, tags):
    _open_robots(page)
    _tick(page, "default", False)
    for tag in ALL_TAGS[:-1]:
        _tick(page, tag, tag in tags)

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
            robots_error = None
            try:
                _set_robots(page, tags)
            except Exception as e:          # still save the description
                robots_error = e
            page.get_by_role("button", name=re.compile(r"^\s*update\s*$", re.I)).locator("visible=true").first.click(timeout=30000)
            page.wait_for_timeout(8000)
            # verify that it was really saved
            page.goto(url, wait_until="domcontentloaded", timeout=90000)
            page.wait_for_timeout(6000)
            if not _description_box(page).count():
                _section(page, "Search description")
            if _description_box(page).input_value() != text:
                raise RuntimeError("search description was not saved")
            if robots_error:
                raise RuntimeError(f"description saved, but robots tags failed: {robots_error}")
            _open_robots(page)
            missing = [t for t in tags if _checkbox(page, t) is None or not _checked(_checkbox(page, t))]
            if missing:
                raise RuntimeError(f"robots tags were not saved: {missing}")
            log(f"panel: saved description ({len(text)} chars), robots={tags}")
            return True
        except Exception:
            _debug(page)
            raise
        finally:
            browser.close()

if __name__ == "__main__":     # test: python -m brain.panel POST_ID "description"
    apply(sys.argv[1], sys.argv[2])
