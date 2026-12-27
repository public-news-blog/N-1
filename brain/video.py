"""NEURON 10 - Video Scout: VIDEO FIRST. Popular YouTube videos choose the topics; RSS articles about the same
topic supply the facts. A story without a video does not exist, so every post has one."""
import hashlib, math, time
from collections import Counter
import requests
from .trend import Cluster, classify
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

def popularity(v):
    """Views per hour, so a fresh fast-rising video beats an old one with more total views."""
    return v.views / (max(0, time.time() - v.ts) / 3600 + 3)

def _related(words, rss):
    """RSS articles about the video's topic: 3 shared words, at least 2 of them in the article headline."""
    return [it for it, head, body in rss if len(words & head) >= 2 and len(words & body) >= 3]

def stories(items, videos, terms=(), used=()):
    """One story per popular video topic. Within a category the most popular comes first."""
    rss = [(i, set(tokens(i.title)), set(tokens(i.title + " " + i.summary[:300]))) for i in items]
    trends = [set(tokens(t)) for t in terms]
    out = []
    for v in sorted(videos, key=popularity, reverse=True):
        if v.video_id in used or "/shorts/" in v.link:
            continue
        words = set(tokens(v.title))
        found = _related(words, rss)
        pubs = {i.publisher for i in found}
        if len(pubs) < 2:
            continue
        links = {(i.publisher, i.title) for i in found}
        same = next((c for c in out if len(links & {(i.publisher, i.title) for i in c.items}) * 2 >= len(links)), None)
        if same:                                   # same story again: keep it as a spare video
            same.videos.append(v)
            continue
        count = Counter(t for i in found for t in set(tokens(i.title)))
        kws = sorted(count, key=lambda t: (t not in words, -count[t], t))[:6]
        hit = any((len(t) >= 2 and len(t & words) >= 2) or (len(t) == 1 and len(next(iter(t))) >= 5 and t <= words) for t in trends)
        score = math.log10(popularity(v) + 10) * 10 + len(pubs) * 3 + (25 if hit else 0)
        cid = hashlib.sha1(" ".join(sorted(kws[:4])).encode()).hexdigest()[:10]
        out.append(Cluster(cid, found, kws, score, pubs, [v], classify(found), hit))
    out.sort(key=lambda c: -c.score)
    return out

def pick(cluster, used=()):
    for v in [v for v in cluster.videos if v.video_id not in used][:6]:
        if not _embeddable(v.video_id):
            continue
        thumb, w, h = _poster(v.video_id)
        log(f"video-scout: {v.channel} - {v.title[:60]} ({v.views} views)")
        return {"id": v.video_id, "title": v.title, "channel": v.channel, "ts": v.ts, "thumb": thumb, "w": w, "h": h,
                "url": f"https://www.youtube.com/watch?v={v.video_id}"}
    return None
