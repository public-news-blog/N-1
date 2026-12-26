"""NEURON 12 - Publisher: posts to Blogger with the OAuth refresh token (never expires if the app is 'In production')."""
import os, time
import requests
from . import indexer
from .util import log

API = "https://www.googleapis.com/blogger/v3"

class AuthError(Exception):
    pass

class Blogger:
    def __init__(self):
        self.blog = os.getenv("BLOG_ID", "").strip()
        self.cid = os.getenv("CLIENT_ID", "").strip()
        self.secret = os.getenv("CLIENT_SECRET", "").strip()
        self.refresh = os.getenv("REFRESH_TOKEN", "").strip()
        self._tok, self._exp = None, 0

    @property
    def ready(self):
        return all([self.blog, self.cid, self.secret, self.refresh])

    def token(self):
        if self._tok and time.time() < self._exp - 60:
            return self._tok
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": self.cid, "client_secret": self.secret, "refresh_token": self.refresh, "grant_type": "refresh_token"}, timeout=30)
        if r.status_code != 200:
            raise AuthError(f"token refresh failed: {r.status_code} {r.text[:200]}")
        j = r.json()
        self._tok, self._exp = j["access_token"], time.time() + int(j.get("expires_in", 3000))
        return self._tok

    def _req(self, method, path, **kw):
        last = None
        for i in range(4):
            try:
                r = requests.request(method, f"{API}/blogs/{self.blog}{path}", headers={"Authorization": f"Bearer {self.token()}"}, timeout=60, **kw)
                if r.status_code in (200, 201):
                    return r.json()
                if r.status_code == 401:
                    self._tok = None
                last = f"{r.status_code} {r.text[:200]}"
                if r.status_code in (400, 403, 404) and "rateLimit" not in r.text:
                    break
            except AuthError:
                raise
            except Exception as e:
                last = str(e)
            time.sleep(4 * (i + 1) ** 2)
        raise RuntimeError(f"Blogger API {method} {path}: {last}")

    def recent_posts(self, n=60):
        j = self._req("GET", "/posts", params={"maxResults": n, "fetchBodies": "false", "status": "live", "orderBy": "published",
                                               "fields": "items(id,title,url,labels)"})
        return j.get("items", [])

    def insert(self, title, content, labels):
        j = self._req("POST", "/posts", params={"isDraft": "false"}, json={"kind": "blogger#post", "title": title, "content": content, "labels": labels})
        log("blogger: published", j.get("url"))
        indexer.notify(j.get("url"))
        return j

    def get(self, post_id):
        return self._req("GET", f"/posts/{post_id}", params={"fields": "id,url,status,title"})
