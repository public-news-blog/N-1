"""NEURON 4 - Researcher + Analyst: collects evidence from every source and builds a verified fact sheet."""
import re
from urllib.parse import quote
from . import config, llm
from .util import http_get, log, clip, norm_text, tokens

try:
    import trafilatura
except Exception:
    trafilatura = None
from bs4 import BeautifulSoup

def fetch_text(url):
    r = http_get(url, timeout=20, retries=1)
    if not r:
        return ""
    txt = ""
    if trafilatura:
        try:
            txt = trafilatura.extract(r.text, include_comments=False, include_tables=False) or ""
        except Exception:
            txt = ""
    if len(txt) < 300:
        try:
            soup = BeautifulSoup(r.text, "lxml")
            txt = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p"))
        except Exception:
            pass
    return re.sub(r"\s+", " ", txt).strip()

def gather(cluster, max_sources=5):
    seen, picks = set(), []
    for it in sorted([i for i in cluster.items if i.kind == "rss"], key=lambda i: -i.ts):
        if it.publisher in seen:
            continue
        seen.add(it.publisher)
        picks.append(it)
        if len(picks) >= max_sources:
            break
    ev = []
    for it in picks:
        body = fetch_text(it.link)
        text = body if len(body) > 400 else (it.title + ". " + it.summary)
        ev.append({"publisher": it.publisher, "title": it.title, "url": it.link, "text": clip(text, 2400),
                   "image": it.image, "ts": it.ts})
    log(f"researcher: {len(ev)} sources, {sum(len(e['text']) for e in ev)} chars")
    return ev

def wiki_background(keyword):
    """Safe background: only text that exists on Wikipedia, returned with its link."""
    try:
        import requests
        r = requests.get("https://en.wikipedia.org/w/api.php", params={"action": "opensearch", "search": keyword, "limit": 1, "format": "json"}, timeout=12)
        j = r.json()
        if not j[1]:
            return None
        title, url = j[1][0], j[3][0]
        if len(set(tokens(title)) & set(tokens(keyword))) == 0:
            return None
        s = requests.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(title.replace(" ", "_")), timeout=12).json()
        ext = (s.get("extract") or "").strip()
        if len(ext) < 120:
            return None
        return {"title": title, "url": url, "text": clip(ext, 700)}
    except Exception:
        return None

def _sources_block(ev):
    return "\n\n".join(f"[S{i + 1}] {e['publisher']} - {e['title']}\n{e['text']}" for i, e in enumerate(ev))

def basic_factsheet(cluster, ev):
    conf = []
    for e in ev[:3]:
        first = re.split(r"(?<=[.!?])\s+", e["text"])[:2]
        conf += [s for s in first if 40 < len(s) < 260]
    return {"keyword": " ".join(cluster.keywords[:3]).title(), "category": cluster.category,
            "angle": ev[0]["title"] if ev else "", "confirmed": conf[:6], "claims": [], "numbers": [],
            "background": [], "unknowns": []}

def factsheet(cluster, ev):
    prompt = f"""You are a meticulous news researcher. Read the source excerpts about ONE story and build a fact sheet.
Use ONLY information found in the excerpts. Do not add outside knowledge. Write every item in your own words.

{_sources_block(ev)}

Return JSON with exactly these keys:
"keyword": the main search keyword for this story, 2-4 words, proper nouns allowed,
"category": one of {config.CATEGORIES},
"angle": one sentence describing what is new and why readers care,
"confirmed": list of 5-8 facts reported by at least two sources or stated as official record,
"claims": list of objects {{"text": "...", "by": "who says it"}} for allegations, predictions, opinions or single-source details,
"numbers": list of exact figures with context, copied exactly as written in the sources,
"background": list of 2-4 background facts that appear in the excerpts,
"unknowns": list of 2-4 questions the sources do not answer yet."""
    j = llm.chat_json(prompt, model=config.FAST_MODEL, max_tokens=1400)
    if not isinstance(j, dict) or not j.get("confirmed"):
        raise ValueError("factsheet JSON invalid")
    j["confirmed"] = [str(x) for x in j.get("confirmed", []) if x][:8]
    cl = []
    for c in j.get("claims", []) or []:
        if isinstance(c, dict) and c.get("text"):
            cl.append({"text": str(c["text"]), "by": str(c.get("by", "a source"))})
        elif isinstance(c, str):
            cl.append({"text": c, "by": "a source"})
    j["claims"] = cl[:6]
    for k in ("numbers", "background", "unknowns"):
        j[k] = [str(x) for x in (j.get(k) or []) if x][:6]
    if j.get("category") not in config.CATEGORIES:
        j["category"] = cluster.category
    kw = str(j.get("keyword") or "").strip()
    j["keyword"] = kw if 3 <= len(kw) <= 40 else " ".join(cluster.keywords[:3]).title()
    return j

def evidence_blob(ev, facts, wiki=None):
    parts = [e["title"] + " " + e["text"] for e in ev]
    parts += facts.get("confirmed", []) + facts.get("numbers", []) + facts.get("background", [])
    parts += [c["text"] for c in facts.get("claims", [])]
    if wiki:
        parts.append(wiki["text"])
    return norm_text(" ".join(parts))
