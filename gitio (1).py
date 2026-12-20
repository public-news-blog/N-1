"""Stores edited images in the (public) repo and serves them through the jsDelivr CDN."""
import subprocess, time
import requests
from . import config
from .util import log

def _run(*a):
    return subprocess.run(a, capture_output=True, text=True)

def push(paths, message):
    """commit + push; returns commit sha or ''"""
    try:
        _run("git", "add", *paths)
        c = _run("git", "commit", "-m", message)
        if c.returncode != 0 and "nothing to commit" not in (c.stdout + c.stderr):
            log("git commit:", c.stderr[:200])
        for i in range(4):
            p = _run("git", "push")
            if p.returncode == 0:
                break
            _run("git", "pull", "--rebase", "--autostash")
            time.sleep(3)
        return _run("git", "rev-parse", "HEAD").stdout.strip()
    except Exception as e:
        log("git push failed:", e)
        return ""

def image_urls(path, sha):
    cdn = f"https://cdn.jsdelivr.net/gh/{config.REPO}@{sha}/{path}" if sha else ""
    raw = f"https://raw.githubusercontent.com/{config.REPO}/{config.BRANCH}/{path}"
    return cdn, raw

def pick_live(cdn, raw):
    for url in (cdn, raw):
        if not url:
            continue
        for _ in range(5):
            try:
                if requests.head(url, timeout=15, allow_redirects=True).status_code == 200:
                    return url
            except Exception:
                pass
            time.sleep(4)
    return raw
