"""NEURON 2 - Trend detector: clusters the same story across ALL feeds and scores how viral it is."""
import math, time, hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from . import config
from .util import tokens, log

CAT_WORDS = {
    "AI": "openai chatgpt anthropic gemini chatbot artificial intelligence llm deepmind copilot",
    "Fact Check": "false fake misleading debunked hoax fact-check",
    "Sports": "match league cup goal coach player nba nfl fifa premier club tournament championship olympic cricket tennis golf formula",
    "Technology": "ai openai apple google microsoft nvidia chip software app iphone android startup robot tech cloud meta tesla",
    "Business": "company shares ceo merger earnings revenue profit tariff trade layoffs retail",
    "Finance": "bank loan interest inflation fed rate currency bond investor",
    "Markets": "stock market index nasdaq dow sensex oil gold wall street",
    "Crypto": "bitcoin ethereum crypto blockchain token coin",
    "Health": "health hospital disease virus vaccine cancer drug patients medical outbreak",
    "Science": "scientist research study space nasa planet climate species discovery physics",
    "Politics": "election president minister parliament senate congress vote government party prime campaign",
    "Entertainment": "singer album concert celebrity actor actress festival tv series star",
    "Movies": "film movie box office director trailer oscar netflix",
    "Environment": "climate wildfire flood emissions pollution wildlife conservation",
    "Energy": "oil gas solar nuclear power grid opec renewable",
    "Security": "hack cyber breach ransomware malware vulnerability",
    "Automotive": "car ev electric vehicle tesla ford toyota recall",
    "Travel": "airline flight airport tourism travel hotel",
    "Crime": "police arrested charged murder suspect shooting stabbing robbery fraud court jailed sentenced trial",
    "History": "archaeologists archaeology ancient fossil excavation century medieval artefact museum heritage",
    "Future": "future futuristic quantum fusion breakthrough prototype humanoid next-generation",
    "Education": "school university student teacher exam college",
    "Weather": "storm hurricane typhoon heatwave snow forecast cyclone",
}
CAT_SETS = {k: set(tokens(v)) for k, v in CAT_WORDS.items()}

@dataclass
class Cluster:
    id: str
    items: list
    keywords: list
    score: float
    publishers: set
    videos: list = field(default_factory=list)
    category: str = "World"
    trend_hit: bool = False

    @property
    def top_item(self):
        return sorted([i for i in self.items if i.kind == "rss"], key=lambda i: -i.ts)[0]

def _vec(item, idf):
    c = Counter(tokens(item.title) * 2 + tokens(item.summary[:300]))
    return {t: n * idf.get(t, 1.0) for t, n in c.items()}

def _cos(a, b, bn=None):
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = bn if bn is not None else math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0

def classify(items):
    votes = Counter()
    toks = Counter()
    for i in items:
        if i.category:
            votes[i.category] += 1 if i.category == "World" else 2
        toks.update(tokens(i.title + " " + i.summary[:200]))
    for cat, ws in CAT_SETS.items():
        votes[cat] += 0.7 * sum(toks[w] for w in ws if w in toks)
    best = votes.most_common(1)[0][0] if votes else "World"
    return best if best in config.CATEGORIES else "World"

def build_clusters(items, trend_terms=()):
    now = time.time()
    docs = [set(tokens(i.title + " " + i.summary[:300])) for i in items]
    df = Counter(t for d in docs for t in d)
    N = max(1, len(items))
    idf = {t: math.log((N + 1) / (n + 1)) + 1 for t, n in df.items()}
    clusters = []  # dict: items, cen, index
    index = defaultdict(set)
    for it in sorted(items, key=lambda i: -i.ts):
        v = _vec(it, idf)
        top = sorted(v, key=v.get, reverse=True)[:10]
        cand = set()
        for t in top:
            cand |= index[t]
        best, bs = None, 0.0
        for ci in cand:
            c = clusters[ci]
            shared = len(set(v) & set(c["cen"]))
            s = _cos(v, c["cen"])
            if s > bs and shared >= 2:
                best, bs = ci, s
        if best is not None and bs >= 0.30:
            c = clusters[best]
            c["items"].append(it)
            for k, val in v.items():
                c["cen"][k] = c["cen"].get(k, 0.0) + val
                index[k].add(best)
        else:
            clusters.append({"items": [it], "cen": dict(v)})
            for k in top:
                index[k].add(len(clusters) - 1)
    tt = [set(tokens(t)) for t in trend_terms]
    out = []
    for c in clusters:
        rss = [i for i in c["items"] if i.kind == "rss"]
        vids = [i for i in c["items"] if i.kind == "video"]
        pubs = {i.publisher for i in rss}
        if not pubs:
            continue
        kws = [k for k, _ in sorted(c["cen"].items(), key=lambda kv: -kv[1])[:6]]
        kset = set(kws)
        hit = any(len(t) >= 2 and len(t & kset) >= min(2, len(t)) for t in tt if t)
        rec = sum(math.exp(-max(0, now - i.ts) / 3600 / 12) for i in rss)
        score = len(pubs) * 10 + 0.6 * len(rss) + 2.0 * rec + (12 if hit else 0) + 3 * min(3, len(vids))
        cid = hashlib.sha1(" ".join(sorted(kws[:4])).encode()).hexdigest()[:10]
        out.append(Cluster(cid, c["items"], kws, score, pubs, vids, classify(rss), hit))
    out.sort(key=lambda x: -x.score)
    log(f"trend: {len(out)} clusters; top = {[(c.keywords[:3], len(c.publishers), round(c.score)) for c in out[:3]]}")
    return out
