"""Leaves ONE label (the category) on every published post. Preview by default; set APPLY=true to change."""
import os, time
from brain import config
from brain.blogger import Blogger
from brain.memory import Memory

def pick(labels, remembered):
    if remembered in config.CATEGORIES and remembered in labels:
        return remembered
    found = [x for x in labels if x in config.CATEGORIES]
    return found[0] if len(found) == 1 else None      # none, or unclear: leave the post alone

def run(blog, known, apply):
    token, changed, skipped = None, 0, 0
    while True:
        params = {"maxResults": 100, "status": "live", "fetchBodies": "false",
                  "fields": "nextPageToken,items(id,title,url,labels)"}
        if token:
            params["pageToken"] = token
        j = blog._req("GET", "/posts", params=params)
        for p in j.get("items", []):
            labels = p.get("labels") or []
            cat = pick(labels, known.get(p.get("url")))
            if cat is None:
                skipped += 1
                print(f"SKIP (check by hand): {p['title']} {labels}")
            elif labels != [cat]:
                print(f"{'CHANGE' if apply else 'WOULD CHANGE'}: {p['title']} {labels} -> {[cat]}")
                if apply:
                    blog._req("PATCH", f"/posts/{p['id']}", json={"labels": [cat]})
                    time.sleep(3)
                changed += 1
        token = j.get("nextPageToken")
        if not token:
            break
    print(f"done: {changed} post(s) {'changed' if apply else 'to change'}, {skipped} skipped")

if __name__ == "__main__":
    mem = Memory.load()
    known = {p.get("url"): p.get("category") for p in mem.recent(100000)}
    run(Blogger(), known, os.getenv("APPLY", "").lower() == "true")
