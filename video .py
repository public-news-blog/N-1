"""NEURON 10 - Video Scout: finds a matching YouTube video and verifies it can be embedded on our site."""
import time
import requests
from .util import tokens, log

def _embeddable(vid):
    try:
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, timeout=12)
        return r.status_code == 200
    except Exception:
        return False

def pick(cluster, keyword):
    kset = set(cluster.keywords) | set(tokens(keyword))
    best, bs = None, 0.0
    for v in cluster.videos:
        vt = set(tokens(v.title))
        ov = len(vt & kset)
        if ov < 2:
            continue
        s = ov + max(0, 1 - (time.time() - v.ts) / (5 * 86400))
        if s > bs:
            best, bs = v, s
    if best and _embeddable(best.video_id):
        log(f"video-scout: {best.channel} - {best.title[:60]}")
        return {"id": best.video_id, "title": best.title, "channel": best.channel, "ts": best.ts, "thumb": best.image,
                "url": f"https://www.youtube.com/watch?v={best.video_id}"}
    return None
