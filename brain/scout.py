"""NEURON 1 - Scout: senses the outside world (RSS feeds, YouTube channels, Google Trends)."""
import re, time, calendar
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import feedparser
from bs4 import BeautifulSoup
from . import config
from .util import http_get, log

@dataclass
class Item:
    title: str
    link: str
    summary: str
    ts: float
    publisher: str
    kind: str = "rss"          # rss | video
    category: str = ""
    image: str = ""
    video_id: str = ""
    channel: str = ""
    views: int = 0

def _ts(e):
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k):
            try:
                return calendar.timegm(e[k])
            except Exception:
                pass
    return time.time()

def _clean(html):
    try:
        return re.sub(r"\s+", " ", BeautifulSoup(html or "", "lxml").get_text(" ")).strip()
    except Exception:
        return re.sub(r"<[^>]+>", " ", html or "")

def _image(e):
    best, bw = "", -1
    for m in list(e.get("media_content", []) or []) + list(e.get("media_thumbnail", []) or []):
        u = m.get("url", "")
        try:
            w = int(m.get("width") or 0)
        except Exception:
            w = 0
        if u and (m.get("medium", "image") == "image" or u.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp"))) and w > bw:
            best, bw = u, w
    if best:
        return best
    for l in e.get("links", []) or []:
        if l.get("rel") == "enclosure" and "image" in (l.get("type") or ""):
            return l.get("href", "")
    html = " ".join([(e.get("summary") or "")] + [c.get("value", "") for c in e.get("content", []) or []])
    m = re.search(r'<img[^>]+src=["\']([^"\']+)', html)
    return m.group(1) if m else ""

def _fetch_feed(url):
    r = http_get(url, timeout=20, retries=1)
    if not r:
        return None
    return feedparser.parse(r.content)

def _one_rss(cfg):
    pub, url, cat = cfg
    d = _fetch_feed(url)
    out = []
    if not d or not d.entries:
        log(f"scout: empty or broken feed: {url}")
        return out
    for e in d.entries[:40]:
        t = _clean(e.get("title", ""))
        if len(t) < 15:
            continue
        out.append(Item(t, "", _clean(e.get("summary", ""))[:600], _ts(e), pub, "rss", cat, _image(e)))
    return out

def scout_rss():
    items = []
    with ThreadPoolExecutor(max_workers=14) as ex:
        for res in ex.map(_one_rss, config.RSS_FEEDS):
            items += res
    cutoff = time.time() - config.MAX_AGE_HOURS * 3600
    log(f"scout: {len(items)} entries read from {len(config.RSS_FEEDS)} feeds")
    items = [i for i in items if i.ts >= cutoff and i.ts <= time.time() + 3600]
    seen, uniq = set(), []
    for i in items:
        key = (i.publisher, i.title.lower())
        if key not in seen:
            seen.add(key)
            uniq.append(i)
    log(f"scout: {len(uniq)} fresh rss items from {len(set(i.publisher for i in uniq))} publishers")
    return uniq

def _resolve_channel(handle, mem):
    cid = mem.d["channels"].get(handle)
    if cid:
        return cid
    r = http_get(f"https://www.youtube.com/{handle}", headers={"Cookie": "CONSENT=YES+1; SOCS=CAI"}, retries=1)
    if not r:
        return None
    for pat in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"externalId":"(UC[\w-]{22})"', r'"channelId":"(UC[\w-]{22})"'):
        m = re.search(pat, r.text)
        if m:
            mem.d["channels"][handle] = m.group(1)
            return m.group(1)
    return None

def scout_videos(mem):
    def one(handle):
        cid = _resolve_channel(handle, mem)
        if not cid:
            log(f"scout: channel not found: {handle}")
            return []
        d = _fetch_feed(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
        out = []
        for e in (d.entries[:12] if d else []):
            vid = e.get("yt_videoid") or ""
            if not vid:
                continue
            thumb = ""
            if e.get("media_thumbnail"):
                thumb = e["media_thumbnail"][0].get("url", "")
            try:
                views = int((e.get("media_statistics") or {}).get("views", 0))
            except Exception:
                views = 0
            out.append(Item(_clean(e.get("title", "")), e.get("link", f"https://www.youtube.com/watch?v={vid}"),
                            _clean(e.get("summary", ""))[:300], _ts(e), "YouTube:" + (e.get("author") or handle),
                            "video", "", thumb, vid, e.get("author") or handle, views))
        return out
    items = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(one, config.YOUTUBE_CHANNELS):
            items += res
    cutoff = time.time() - config.MAX_AGE_HOURS * 3600
    items = [i for i in items if i.ts >= cutoff and len(i.title) > 10]
    log(f"scout: {len(items)} recent videos from {len(set(i.channel for i in items))} channels")
    return items

def scout_trends():
    """Returns a list of trending search phrases (Google Trends)."""
    terms = []
    for u in config.TREND_FEEDS:
        d = _fetch_feed(u)
        for e in (d.entries[:25] if d else []):
            t = _clean(e.get("title", ""))
            if t:
                terms.append(t)
    log(f"scout: {len(terms)} google-trends phrases")
    return terms
