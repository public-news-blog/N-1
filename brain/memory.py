"""Long-term memory of the brain (committed back to the repo after each run)."""
import json, os, time
from .util import utcnow, sha
from . import config

PATH = "data/memory.json"

DEFAULT = {"posts": [], "seen": [], "failed": {}, "channels": {}, "used_images": [], "events": [], "voices": [], "stats": {"runs": 0, "posted": 0}}

class Memory:
    def __init__(self, d):
        self.d = d

    @classmethod
    def load(cls):
        d = {}
        try:
            with open(PATH, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            pass
        for k, v in DEFAULT.items():
            d.setdefault(k, json.loads(json.dumps(v)))
        return cls(d)

    def save(self):
        self.d["posts"] = self.d["posts"][-1000:]
        self.d["used_images"] = self.d["used_images"][-800:]
        self.d["events"] = self.d["events"][-150:]
        self.d["voices"] = self.d["voices"][-12:]
        self.d["failed"] = {k: v for k, v in self.d["failed"].items() if time.time() - v < 86400}
        os.makedirs("data", exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, PATH)

    def event(self, msg):
        self.d["events"].append({"t": utcnow().isoformat(timespec="seconds"), "m": str(msg)[:300]})

    def posts_today(self):
        """Automatic posts of the current US Eastern day (manual posts are not counted)."""
        import datetime as dt
        day = utcnow().astimezone(config.TIMEZONE).date()
        n = 0
        for p in self.d["posts"]:
            if p.get("manual") or not p.get("ts"):
                continue
            t = dt.datetime.fromisoformat(p["ts"])
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
            n += t.astimezone(config.TIMEZONE).date() == day
        return n

    def seen_before(self, cluster):
        """True if any source article of this story was already used for a post (kept forever)."""
        seen = set(self.d["seen"])
        return any(sha(i.link or i.title.lower()) in seen for i in cluster.items)

    def minutes_since_last(self):
        if not self.d["posts"]:
            return 10 ** 6
        import datetime as dt
        try:
            last = dt.datetime.fromisoformat(self.d["posts"][-1]["ts"])
            return (utcnow() - last).total_seconds() / 60
        except Exception:
            return 10 ** 6

    def recent(self, n=6):
        return self.d["posts"][-n:]

    def is_duplicate(self, keywords, days=14):
        import datetime as dt
        ks = set(keywords)
        if not ks:
            return False
        for p in self.d["posts"]:
            try:
                age = (utcnow() - dt.datetime.fromisoformat(p["ts"])).total_seconds() / 86400
            except Exception:
                continue
            if age > days:
                continue
            pk = set(p.get("keywords", []))
            if pk and len(ks & pk) / max(1, min(len(ks), len(pk))) >= 0.6:
                return True
        return False

    def mark_failed(self, cid):
        self.d["failed"][cid] = time.time()

    def recently_failed(self, cid, hours=6):
        t = self.d["failed"].get(cid)
        return bool(t and time.time() - t < hours * 3600)

    def add_post(self, rec):
        rec["ts"] = utcnow().isoformat(timespec="seconds")
        self.d["posts"].append(rec)
        self.d["stats"]["posted"] += 1
