"""One-time setup: the service account verifies the blog itself, so 'Add user' in Search Console is not needed."""
import json, os, re, sys
from urllib.parse import quote
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

SITE = "https://ai-newsreporter.blogspot.com/"
API = "https://www.googleapis.com/siteVerification/v1"

def check(r):
    if r.status_code not in (200, 204):
        sys.exit(f"FAILED: HTTP {r.status_code}\n{r.text[:600]}")
    return r.json() if r.text.strip() else {}

def main():
    key = os.getenv("GSC_SERVICE_ACCOUNT", "").strip()
    if not key:
        sys.exit("FAILED: the GSC_SERVICE_ACCOUNT secret is empty")
    cred = service_account.Credentials.from_service_account_info(json.loads(key), scopes=[
        "https://www.googleapis.com/auth/siteverification", "https://www.googleapis.com/auth/webmasters"])
    s = AuthorizedSession(cred)
    site = {"type": "SITE", "identifier": SITE}
    if sys.argv[1] == "token":
        j = check(s.post(f"{API}/token", json={"site": site, "verificationMethod": "META"}, timeout=30))
        code = re.search(r'content="([^"]+)"', j["token"])
        code = code.group(1) if code else j["token"]
        print("Paste this line in Blogger, right below <head>:\n")
        print(f'<meta name="google-site-verification" content="{code}" />')
        return
    check(s.post(f"{API}/webResource", params={"verificationMethod": "META"}, json={"site": site}, timeout=30))
    print("Verified: the service account is now an owner of", SITE)
    url = "https://www.googleapis.com/webmasters/v3/sites/" + quote(SITE, safe="")
    check(s.put(url, timeout=30))
    print("Search Console permission:", check(s.get(url, timeout=30)).get("permissionLevel"))

if __name__ == "__main__":
    main()
