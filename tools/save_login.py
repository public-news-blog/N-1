"""Run ONCE inside GitHub Codespaces (works from a phone). Log in by hand in the desktop on port 6080:
   python tools/save_login.py
"""
import base64, gzip, json, subprocess, tempfile
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    chrome = p.chromium.executable_path
proc = subprocess.Popen([chrome, "--remote-debugging-port=9222", f"--user-data-dir={tempfile.mkdtemp()}",
                         "--no-sandbox", "--start-maximized", "https://www.blogger.com/"])
input("Log in to Blogger in the Chrome window, open your dashboard, then press Enter here... ")
with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    state = browser.contexts[0].storage_state()
    state["cookies"] = [c for c in state["cookies"] if "google" in c["domain"] or "blogger" in c["domain"]]
    state["origins"] = []
    out = base64.b64encode(gzip.compress(json.dumps(state).encode())).decode()
    with open("blogger_session.txt", "w") as f:
        f.write(out)
    browser.close()
proc.terminate()
print(f"Saved blogger_session.txt ({len(out)} chars). Paste it into the BLOGGER_SESSION secret, then DELETE the file.")
