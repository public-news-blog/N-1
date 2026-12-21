"""NEURON 3 - Editor-in-Chief: decides WHETHER to publish now and WHICH story."""
from dataclasses import dataclass
from . import config
from .util import utcnow, log

@dataclass
class Decision:
    publish: bool
    reason: str
    candidates: list

def candidates(mem, clusters):
    """Fixed turn-by-turn rotation: the category after the last published one goes first.
    A category with no usable story is passed over until the next round."""
    cats = config.CATEGORIES
    last = next((p.get("category") for p in reversed(mem.recent(30)) if p.get("category") in cats), None)
    start = cats.index(last) + 1 if last else 0
    out = []
    for k in range(len(cats)):
        cat = cats[(start + k) % len(cats)]
        pool = [c for c in clusters if c.category == cat
                and not mem.is_duplicate(c.keywords) and not mem.recently_failed(c.id)]
        good = [c for c in pool if len(c.publishers) >= config.MIN_SOURCES] \
            or [c for c in pool if len(c.publishers) >= max(2, config.MIN_SOURCES - 1)]
        out += sorted(good, key=lambda c: -c.score)
    return out

def due_now(now):
    """How many posts should exist by this time of day. Slots are spread over 00:00-23:00 UTC,
    leaving the last hour free to catch up."""
    quota = config.daily_quota(now.strftime("%Y-%m-%d"))
    minutes = now.hour * 60 + now.minute
    return min(quota, int(minutes // (23 * 60 / quota)) + 1)

def decide(mem, clusters, force=False, skip_gate=False, dry=False):
    now = utcnow()
    quota = config.daily_quota(now.strftime("%Y-%m-%d"))
    done = mem.posts_today()
    if not dry:                                   # the daily number is never exceeded, not even manually
        if done >= quota:
            return Decision(False, f"daily number {quota} reached", [])
        if not force and done >= due_now(now):
            return Decision(False, f"on schedule ({done}/{quota} today)", [])
    cands = candidates(mem, clusters)
    if not cands:
        return Decision(False, "no fresh story is reported by enough publishers yet", [])
    return Decision(True, f"post {done + 1} of {quota} today", cands)
