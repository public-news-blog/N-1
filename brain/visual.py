"""NEURON 10 - Video Scout: every post needs a matching YouTube video that can be embedded on our site."""
import time
import requests
from .util import tokens, log

def _embeddable(vid):
    try:
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, timeout=12)
        return r.status_code == 200
    except Exception:
        return False

def _poster(vid):
    """Largest thumbnail YouTube has for this video."""
    hd = f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg"
    try:
        if requests.head(hd, timeout=10).status_code == 200:
            return hd, 1280, 720
    except Exception:
        pass
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", 480, 360

def matches(cluster, pool=(), used=(), keyword=""):
    """Related videos, best first. A video from the story's own cluster needs 2 shared words,
    any other scouted video needs 3, so an unrelated video is never attached."""
    kset = set(cluster.keywords) | set(tokens(keyword))
    own = {v.video_id for v in cluster.videos}
    scored, seen = [], set(used)
    for v in list(cluster.videos) + list(pool):
        if v.video_id in seen or "/shorts/" in v.link:
            continue
        seen.add(v.video_id)
        ov = len(set(tokens(v.title)) & kset)
        if ov < (2 if v.video_id in own else 3):
            continue
        scored.append((ov + max(0, 1 - (time.time() - v.ts) / (5 * 86400)), v))
    return [v for _, v in sorted(scored, key=lambda x: -x[0])]

def pick(cluster, keyword="", pool=(), used=()):
    for v in matches(cluster, pool, used, keyword)[:6]:
        if not _embeddable(v.video_id):
            continue
        thumb, w, h = _poster(v.video_id)
        log(f"video-scout: {v.channel} - {v.title[:60]}")
        return {"id": v.video_id, "title": v.title, "channel": v.channel, "ts": v.ts, "thumb": thumb, "w": w, "h": h,
                "url": f"https://www.youtube.com/watch?v={v.video_id}"}
    return None
