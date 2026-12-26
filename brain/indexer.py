"""Instant indexing: tells Google, Bing and Yandex about a new post. A service without a key is skipped."""
import json, os
from urllib.parse import quote, urlsplit
import requests
from .util import log

def _env(k):
    return os.getenv(k, "").strip()

def google(url, site):
    """Re-submits the sitemap in Search Console."""
    key = _env("GSC_SERVICE_ACCOUNT")
    if not key:
        return None
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    cred = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/webmasters"])
    api = "https://www.googleapis.com/webmasters/v3/sites/{}/sitemaps/{}".format(
        quote(site, safe=""), quote(site + "sitemap.xml", safe=""))
    r = AuthorizedSession(cred).put(api, timeout=30)
    r.raise_for_status()
    return "sitemap submitted"

def google_url(url, site):
    """Asks Google to crawl the new post (Indexing API). Google officially supports only job and livestream pages."""
    key = _env("GSC_SERVICE_ACCOUNT")
    if not key:
        return None
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    cred = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/indexing"])
    r = AuthorizedSession(cred).post("https://indexing.googleapis.com/v3/urlNotifications:publish",
                                     json={"url": url, "type": "URL_UPDATED"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:200]}")
    return "indexing requested"

def bing(url, site):
    key = _env("BING_API_KEY")
    if not key:
        return None
    r = requests.post("https://ssl.bing.com/webmaster/api.svc/json/SubmitUrl",
                      params={"apikey": key}, json={"siteUrl": site, "url": url}, timeout=30)
    if r.status_code != 200:
        # never log the request address: it contains the API key
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:200]}")
    f = requests.post("https://ssl.bing.com/webmaster/api.svc/json/SubmitFeed",
                      params={"apikey": key}, json={"siteUrl": site, "feedUrl": site + "sitemap.xml"}, timeout=30)
    return "URL submitted, sitemap " + ("submitted" if f.status_code == 200 else f"failed (HTTP {f.status_code})")

def yandex(url, site):
    token = _env("YANDEX_TOKEN")
    if not token:
        return None
    api = "https://api.webmaster.yandex.net/v4/user"
    head = {"Authorization": f"OAuth {token}"}

    def get(path):
        r = requests.get(api + path, headers=head, timeout=30)
        r.raise_for_status()
        return r.json()

    uid = get("")["user_id"]
    host = urlsplit(site).netloc
    for h in get(f"/{uid}/hosts")["hosts"]:
        if urlsplit(h["ascii_host_url"]).netloc.split(":")[0] == host and h.get("verified"):
            base = f"{api}/{uid}/hosts/{quote(h['host_id'], safe='')}"
            m = requests.post(f"{base}/user-added-sitemaps", headers=head, json={"url": site + "sitemap.xml"}, timeout=30)
            # 409 means the sitemap was already added earlier
            sitemap = "added" if m.status_code in (201, 409) else f"failed (HTTP {m.status_code})"
            r = requests.post(f"{base}/recrawl/queue",
                              headers=head, json={"url": url}, timeout=30)
            if r.status_code != 202:
                raise RuntimeError(f"HTTP {r.status_code} {r.text[:200]}")
            return f"recrawl queued, sitemap {sitemap}"
    raise RuntimeError(f"{host} is not a verified site in this Yandex account")

def notify(url):
    """Never raises: an indexing problem must not break publishing."""
    if not url:
        return
    url = url.replace("http://", "https://", 1)
    site = f"https://{urlsplit(url).netloc}/"
    for name, fn in (("google-sitemap", google), ("google-url", google_url), ("bing", bing), ("yandex", yandex)):
        try:
            res = fn(url, site)
            log(f"index[{name}]: {res or 'skipped (not configured)'}")
        except Exception as e:
            msg = str(e)
            for secret in (_env("BING_API_KEY"), _env("YANDEX_TOKEN")):
                if secret:
                    msg = msg.replace(secret, "***")
            log(f"index[{name}] FAILED: {msg[:250]}")
