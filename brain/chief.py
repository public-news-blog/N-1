"""NEURON 3 - Editor-in-Chief: decides WHETHER to publish now and WHICH story."""
import random
from dataclasses import dataclass
from . import config
from .util import utcnow, log

@dataclass
class Decision:
    publish: bool
    reason: str
    candidates: list

def _hour_weight(h):
    if h < 4: return 0.35
    if h < 7: return 0.5
    if h < 12: return 0.8
    if h < 23: return 1.0
    return 0.7

def candidates(mem, clusters, relax=False):
    recent_cats = [p.get("category") for p in mem.recent(3)]
    need = config.MIN_SOURCES if not relax else max(2, config.MIN_SOURCES - 1)
    out = []
    for c in clusters:
        if len(c.publishers) < need:
            continue
        if mem.is_duplicate(c.keywords) or mem.recently_failed(c.id):
            continue
        s = c.score * (0.75 if c.category in recent_cats[-2:] else 1.0)
        out.append((s, c))
    out.sort(key=lambda x: -x[0])
    return [c for _, c in out]

def decide(mem, clusters, force=False, skip_gate=False):
    cands = candidates(mem, clusters)
    gap = mem.minutes_since_last()
    if not cands and (gap > 480 or force):
        cands = candidates(mem, clusters, relax=True)
    if not cands:
        return Decision(False, "no fresh story is reported by enough publishers yet", [])
    if force or skip_gate:
        return Decision(True, "forced/manual or gate already passed", cands)
    if mem.posts_today() >= config.MAX_POSTS_PER_DAY:
        return Decision(False, f"daily limit {config.MAX_POSTS_PER_DAY} reached", cands)
    now = utcnow()
    rnd = random.Random(now.strftime("%Y-%m-%d"))
    target_gap = rnd.randint(40, 110)           # a different rhythm every day
    top = cands[0]
    hot = top.score >= 70 and len(top.publishers) >= 6
    need = 20 if hot else target_gap
    if gap < need:
        return Decision(False, f"too soon ({gap:.0f} min < {need} min)", cands)
    p = 1.0 if gap > 360 else _hour_weight(now.hour)
    if random.random() > p:
        return Decision(False, f"quiet hour, waiting (p={p})", cands)
    return Decision(True, "breaking story" if hot else "right moment", cands)
