import re, json, time, hashlib, datetime as dt
from urllib.parse import urlparse
import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 AINewsReporterBot/1.0")
LOG = []

def log(*a):
    line = f"[{dt.datetime.utcnow():%H:%M:%S}] " + " ".join(str(x) for x in a)
    print(line, flush=True)
    LOG.append(line)

def utcnow():
    return dt.datetime.now(dt.timezone.utc)

def http_get(url, timeout=20, headers=None, retries=2, **kw):
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    for i in range(retries + 1):
        try:
            r = requests.get(url, headers=h, timeout=timeout, **kw)
            if r.status_code == 200:
                return r
            if r.status_code in (401, 403, 404, 410):
                return None
        except Exception:
            pass
        time.sleep(1.2 * (i + 1))
    return None

STOP = set("""a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her here
hers him his how i if in into is it its just me more most my no nor not now of off on once only or other our out over
own same she should so some such than that the their them then there these they this those through to too under until
up very was we were what when where which while who whom why will with would you your says say said new news live
update updates report reports amid after over year years day days today week man woman people first latest video watch
get gets set big top one two three us uk""".split())

def tokens(text):
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z'\-]{2,}|\d{2,}", (text or "").lower()):
        w = w.strip("'-")
        if not w or w in STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out

def slugify(s, maxlen=60):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:maxlen].strip("-") or "news"

def sha(s, n=10):
    return hashlib.sha1((s or "").encode("utf-8", "ignore")).hexdigest()[:n]

def clip(s, n):
    s = (s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-– ")

def domain_of(url):
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""

def extract_json(text):
    if not text:
        return None
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    for op, cl in (("{", "}"), ("[", "]")):
        s, e = t.find(op), t.rfind(cl)
        if s != -1 and e > s:
            try:
                return json.loads(t[s:e + 1])
            except Exception:
                continue
    return None

def norm_text(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9% ]+", " ", (s or "").lower())).strip()
