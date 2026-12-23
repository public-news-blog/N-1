"""NEURON 7 - The Council: several different local AIs read the finished article and vote.
Nothing is published until EVERY desk approves. A desk that objects must point to the exact words;
other AIs then repair the text and everybody votes again. A story that cannot win a unanimous
vote is dropped and the brain moves on to the next story."""
import re
import requests
from . import config, llm, editor
from .util import log, clip, norm_text

_INSTALLED = None

def _installed():
    global _INSTALLED
    if _INSTALLED is None:
        try:
            r = requests.get(config.OLLAMA_HOST + "/api/tags", timeout=10).json()
            _INSTALLED = {m.get("name", "") for m in r.get("models", [])}
        except Exception:
            _INSTALLED = set()
    return _INSTALLED

def _model(wanted):
    """Use the wanted model if it is installed, otherwise fall back to the fast model."""
    have = _installed()
    if not have or wanted in have or wanted + ":latest" in have:
        return wanted
    log(f"council: model {wanted} is not installed - using {config.FAST_MODEL} instead")
    return config.FAST_MODEL

# (desk name, model, job description) - different model families catch different mistakes
DESKS = [
    ("fact desk", lambda: config.WRITER_MODEL,
     "You are the FACT DESK. Find statements in the article that the FACT SHEET does not support: wrong or invented numbers, names, "
     "dates, quotes, causes or outcomes, and allegations written as if they were confirmed."),
    ("neutrality desk", lambda: config.REVIEW_MODEL,
     "You are the NEUTRALITY AND SAFETY DESK. Find statements that take sides, speculate, predict, insult, blame a named person or "
     "group without a source, or present an unconfirmed claim as fact. In crime stories, also find any wording that treats "
     "an unconvicted person as guilty, names a minor or a victim of a sexual offence, or gives graphic detail."),
    ("clarity desk", lambda: config.FAST_MODEL,
     "You are the CLARITY DESK. Find sentences that are confusing, repeat earlier text, contradict another sentence, are cut off, "
     "or are not plain English."),
]

# ------------------------------------------------------------------ text helpers
def _facts(f):
    out = ["CONFIRMED:"] + [f"- {x}" for x in f.get("confirmed", [])]
    out += ["NUMBERS:"] + [f"- {x}" for x in f.get("numbers", [])]
    out += ["CLAIMS (not confirmed):"] + [f"- {c['text']} ({c['by']})" for c in f.get("claims", [])]
    out += ["BACKGROUND:"] + [f"- {x}" for x in f.get("background", [])]
    return "\n".join(out)

def _numbered(art):
    lines = [f"TITLE: {art['title']}", f"LEAD: {art['lead']}"]
    for si, s in enumerate(art["sections"], 1):
        lines.append(f"## {s['h2']}")
        for pi, p in enumerate(s["paras"], 1):
            lines.append(f"[S{si}P{pi}] {p}")
    return "\n".join(lines)

def _locate(art, at):
    if at == "TITLE":
        return art["title"]
    if at == "LEAD":
        return art["lead"]
    m = re.fullmatch(r"S(\d+)P(\d+)", at)
    if m:
        si, pi = int(m.group(1)) - 1, int(m.group(2)) - 1
        if 0 <= si < len(art["sections"]) and 0 <= pi < len(art["sections"][si]["paras"]):
            return art["sections"][si]["paras"][pi]
    return None

def _valid(art, raw, desk):
    """An objection only counts if it quotes words that really are at the place it names."""
    out = []
    for p in (raw if isinstance(raw, list) else []):
        if not isinstance(p, dict):
            continue
        at = str(p.get("at", "")).strip().upper()
        quote = str(p.get("quote", "")).strip()
        text = _locate(art, at)
        if text is None or len(quote) < 8 or norm_text(quote) not in norm_text(text):
            continue
        out.append({"desk": desk, "at": at, "quote": quote, "issue": clip(str(p.get("issue", "")), 200),
                    "fix": clip(str(p.get("fix", "")), 200)})
    return out[:3]

# ------------------------------------------------------------------ voting
def _vote(desk, model_fn, role, art, facts):
    """Returns a list of valid objections ([] = approve) or None if the desk could not vote."""
    prompt = f"""{role}
Compare the ARTICLE with the FACT SHEET. Report only real problems, at most 3, each with the exact words copied from the article.
If the article is fine, return an empty list.

FACT SHEET:
{_facts(facts)}

ARTICLE:
{clip(_numbered(art), 7000)}

Return JSON: {{"problems": [{{"at": "S1P2 or TITLE or LEAD", "quote": "exact words copied from that place", "issue": "what is wrong", "fix": "how to repair it"}}]}}"""
    try:
        j = llm.chat_json(prompt, model=_model(model_fn()), max_tokens=500)
    except Exception as e:
        log(f"council: {desk} could not vote ({type(e).__name__})")
        return None
    if not isinstance(j, dict):
        return None
    return _valid(art, j.get("problems"), desk)

# ------------------------------------------------------------------ repair
def _cut(para, quote):
    """Delete the sentence(s) containing the disputed words."""
    sents = editor._sentences(para)
    nq = norm_text(quote)
    hits = [s for s in sents if nq in norm_text(s) or (len(norm_text(s)) > 20 and norm_text(s) in nq)]
    if not hits:
        hits = [s for s in sents if nq[:30] and nq[:30] in norm_text(s)]
    return " ".join(s for s in sents if s not in hits).strip()

def _rewrite(para, probs, facts, blob):
    listing = "\n".join(f'- "{p["quote"]}": {p["issue"]} {p["fix"]}' for p in probs)
    prompt = f"""Rewrite this paragraph of a news article so that the problems listed are fixed.
Use ONLY the facts below. If something cannot be supported by the facts, delete it. Plain text only, no headings, about the same length.

FACTS:
{_facts(facts)}

PROBLEMS:
{listing}

PARAGRAPH:
{para}"""
    out = llm.chat(prompt, model=config.WRITER_MODEL, temperature=0.4, max_tokens=420)
    out = re.sub(r"[*#_`]+", "", out).strip()
    out = editor._drop_bad_sentences(out, editor._ungrounded_numbers(out, blob), editor._ungrounded_quotes(out, blob))
    out = re.sub(r"\s{2,}", " ", editor.CLICHE_RE.sub("", out)).strip()
    return out if len(out.split()) > 20 else None

def _prune(art):
    for s in art["sections"]:
        s["paras"] = [p for p in s["paras"] if len(p) > 40]
    art["sections"] = [s for s in art["sections"] if s["paras"]]

def _repair(art, problems, facts, blob, strikes):
    by_place = {}
    for p in problems:
        by_place.setdefault(p["at"], []).append(p)
    edits = []                                  # collect first, apply after (paragraph numbers must not shift)
    for at, probs in by_place.items():
        if at == "TITLE":
            art["title"] = editor._fix_title(art)
            continue
        if at == "LEAD":
            art["lead"] = editor._fix_lead(art)
            continue
        m = re.fullmatch(r"S(\d+)P(\d+)", at)
        si, pi = int(m.group(1)) - 1, int(m.group(2)) - 1
        para = art["sections"][si]["paras"][pi]
        for p in probs:
            k = norm_text(p["quote"])
            strikes[k] = strikes.get(k, 0) + 1
        new = None
        if all(strikes[norm_text(p["quote"])] < 2 for p in probs):
            try:
                new = _rewrite(para, probs, facts, blob)       # first objection: another AI rewrites the paragraph
            except Exception as e:
                log(f"council: rewrite failed ({type(e).__name__})")
        if new is None:                                        # objection repeated (or rewrite failed): cut the disputed sentence
            new = para
            for p in probs:
                new = _cut(new, p["quote"])
        edits.append((si, pi, new))
    for si, pi, new in edits:
        art["sections"][si]["paras"][pi] = new
    _prune(art)
    return art

# ------------------------------------------------------------------ the vote
def deliberate(art, blob, facts, rounds=None):
    """Returns (article, unanimous). The rules desk (SEO + number/quote grounding) is one voter, the AI desks are the others."""
    rounds = rounds or config.COUNCIL_ROUNDS
    strikes = {}
    for rnd in range(1, rounds + 2):                       # `rounds` repair passes, then one final vote
        issues = editor.critique(art, blob)
        problems, approved, rejected, abstained = [], [], [], []
        for name, model_fn, role in DESKS:
            res = _vote(name, model_fn, role, art, facts)
            if res is None:
                abstained.append(name)
            elif res:
                rejected.append(name)
                problems += res
            else:
                approved.append(name)
        if issues:
            rejected.append("rules desk")
        else:
            approved.append("rules desk")
        log(f"council round {rnd}: approve={approved} reject={rejected} abstain={abstained}")
        if len(approved) + len(rejected) < 2:
            log("council: not enough desks could vote - cannot confirm the article")
            return art, False
        if not rejected:
            log(f"council: UNANIMOUS approval in round {rnd}")
            return art, True
        for p in problems:
            log(f"  - {p['desk']} @ {p['at']}: {p['issue']}")
        if rnd == rounds + 1:
            break
        if issues:
            art = editor.heal(art, issues, blob, facts)
        art = _repair(art, problems, facts, blob, strikes)
    log("council: no unanimous approval - story dropped")
    return art, False
