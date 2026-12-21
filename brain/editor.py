"""NEURON 6 - Critic + Healer: checks SEO rules and facts; other neurons repair whatever fails."""
import re
from . import config, llm
from .util import log, clip, norm_text, tokens

CLICHES = [r"in today'?s (?:fast[- ]paced|digital|ever[- ]changing)[^.,]*", r"\bdelve[sd]?\b", r"\btapestry\b", r"\bgame[- ]changer\b",
           r"\bin conclusion\b", r"\bit is worth noting\b", r"\bit'?s worth noting\b", r"\bin the realm of\b", r"\bnavigat(?:e|ing) the (?:complex|landscape)[^.,]*",
           r"\bever-evolving\b", r"\bunlock(?:s|ing)? the (?:power|potential)[^.,]*", r"\bat the end of the day\b"]
CLICHE_RE = re.compile("|".join(CLICHES), re.I)
NUM_RE = re.compile(r"[$£€]?\d[\d,]*(?:\.\d+)?%?")
QUOTE_RE = re.compile(r"[“\"]([^”\"]{20,300})[”\"]")

def body_paras(art):
    return [p for s in art["sections"] for p in s["paras"]]

def word_count(art):
    return sum(len(p.split()) for p in body_paras(art)) + sum(len(x["a"].split()) for x in art["faq"])

def _ungrounded_numbers(text, blob):
    bad = []
    b = blob.replace(",", "")
    for m in NUM_RE.findall(text):
        n = re.sub(r"[$£€,%]", "", m)
        if len(n) < 2 and "%" not in m and "$" not in m:
            continue
        if re.fullmatch(r"(?:19|20)\d\d", n):
            continue
        if n and n not in b:
            bad.append(m)
    return bad

def _ungrounded_quotes(text, blob):
    return [q for q in QUOTE_RE.findall(text) if len(q.split()) >= 4 and norm_text(q) not in blob]

def critique(art, blob):
    issues = []
    t, kw, lead = art["title"], art["keyword"], art["lead"]
    if not t:
        issues.append(("title_missing", ""))
    else:
        if len(t) > 60:
            issues.append(("title_long", len(t)))
        if not set(tokens(kw)) & set(tokens(t[: max(25, len(t) // 2)])):
            issues.append(("title_kw", kw))
    if not (140 <= len(lead) <= 165) or not (set(tokens(kw)) & set(tokens(lead))):
        issues.append(("lead", len(lead)))
    first100 = " ".join(" ".join(body_paras(art)).split()[:100]) + " " + lead
    if not (set(tokens(kw)) & set(tokens(first100))):
        issues.append(("kw_first100", kw))
    wc = word_count(art)
    if wc < 320:
        issues.append(("too_short", wc))
    for si, s in enumerate(art["sections"]):
        for pi, p in enumerate(s["paras"]):
            if CLICHE_RE.search(p):
                issues.append(("cliche", (si, pi)))
            nums = _ungrounded_numbers(p, blob)
            qs = _ungrounded_quotes(p, blob)
            if nums or qs:
                issues.append(("ungrounded", (si, pi, nums, qs)))
    return issues

def _sentences(p):
    return re.split(r"(?<=[.!?])\s+", p)

def _drop_bad_sentences(p, nums, qs):
    keep = []
    for s in _sentences(p):
        if any(n in s for n in nums) or any(q in s for q in qs):
            continue
        keep.append(s)
    return " ".join(keep).strip()

def _fix_title(art):
    kw = art["keyword"]
    try:
        j = llm.chat_json(f'Rewrite this news headline to be at most 56 characters, starting with "{kw}", plain English, no quotes, no clickbait. '
                          f'Headline: {art["title"]}\nReturn JSON {{"title": "..."}}', model=config.FAST_MODEL, max_tokens=120)
        t = str(j.get("title", "")).strip() if isinstance(j, dict) else ""
        if 15 <= len(t) <= 60:
            return t
    except Exception:
        pass
    t = art["title"] or kw
    if kw.lower() not in t.lower():
        t = f"{kw}: {t}"
    return clip(t, 58)

def _fix_lead(art):
    kw = art["keyword"]
    facts = art["confirmed"][:3]
    try:
        j = llm.chat_json(f'Write ONE summary sentence of 150-158 characters for a news article, containing "{kw}". Facts: ' + " ".join(facts) +
                          '\nReturn JSON {"lead": "..."}', model=config.FAST_MODEL, max_tokens=160)
        l = str(j.get("lead", "")).strip() if isinstance(j, dict) else ""
        if 140 <= len(l) <= 165:
            return l
    except Exception:
        pass
    base = (art["sections"][0]["paras"][0] if art["sections"] else art["title"])
    sents = _sentences(base)
    s = sents[0]
    if kw.lower() not in s.lower():
        s = f"{kw}: {s}"
    if len(s) < 140 and len(sents) > 1 and len(s) + 1 + len(sents[1]) <= 165:
        s = s + " " + sents[1]
    return s if len(s) <= 165 else clip(s, 160)

def _rewrite_para(p, why):
    try:
        out = llm.chat(f"Rewrite this paragraph. {why} Keep the meaning, keep it about the same length, plain text only.\n\n{p}",
                       model=config.FAST_MODEL, temperature=0.5, max_tokens=320)
        out = re.sub(r"[*#_`]+", "", out).strip()
        return out if len(out.split()) > 20 else p
    except Exception:
        return p

def heal(art, issues, blob, facts):
    """Each issue is repaired by a specialised neuron; always has a no-LLM fallback."""
    from . import writer
    codes = {c for c, _ in issues}
    if "title_missing" in codes or "title_long" in codes or "title_kw" in codes:
        art["title"] = _fix_title(art)
    if "lead" in codes:
        art["lead"] = _fix_lead(art)
    if "kw_first100" in codes and art["sections"]:
        art["sections"][0]["paras"][0] = f"{art['keyword']} is at the centre of this story. " + art["sections"][0]["paras"][0]
    for code, d in issues:
        if code == "cliche":
            si, pi = d
            p = art["sections"][si]["paras"][pi]
            q = _rewrite_para(p, "Remove clichés and filler phrases; write plainly like a human reporter.")
            q = CLICHE_RE.sub("", q)
            art["sections"][si]["paras"][pi] = re.sub(r"\s{2,}", " ", q).strip()
        elif code == "ungrounded":
            si, pi, nums, qs = d
            p = art["sections"][si]["paras"][pi]
            art["sections"][si]["paras"][pi] = _drop_bad_sentences(p, nums, qs) or p
    art["sections"] = [s for s in art["sections"] if any(len(p) > 40 for p in s["paras"])]
    for s in art["sections"]:
        s["paras"] = [p for p in s["paras"] if len(p) > 40]
    if "too_short" in codes and not any(x["h2"] == "Why this matters" for x in art["sections"]):
        try:
            ps = writer.write_section("Why this matters", "Explain the significance and what happens next, using only the facts.", facts, art["voice"], 200)
            clean = []
            for p in ps:                                   # new text goes through the same fact guard
                p = _drop_bad_sentences(p, _ungrounded_numbers(p, blob), _ungrounded_quotes(p, blob))
                p = re.sub(r"\s{2,}", " ", CLICHE_RE.sub("", p)).strip()
                if len(p) > 40:
                    clean.append(p)
            if clean:
                art["sections"].append({"h2": "Why this matters", "paras": clean})
        except Exception as e:
            log("healer: could not extend article:", e)
    return art

def peer_review(art, facts):
    """A second neuron reads the finished text and removes sentences the fact sheet does not support."""
    text = "\n".join(body_paras(art))
    prompt = f"""You are a fact-checker. Compare the ARTICLE with the FACT SHEET.
List up to 4 sentences from the article that state specific facts (numbers, names, dates, quotes) that are NOT supported by the fact sheet. Copy each sentence exactly.
If everything is supported return an empty list.

FACT SHEET:
{chr(10).join(facts['confirmed'] + facts['numbers'] + facts['background'] + [c['text'] for c in facts['claims']])}

ARTICLE:
{clip(text, 5000)}

Return JSON {{"unsupported": ["exact sentence", "..."]}}"""
    try:
        j = llm.chat_json(prompt, model=config.FAST_MODEL, max_tokens=500)
    except Exception:
        return art
    bad = [s for s in (j.get("unsupported") if isinstance(j, dict) else []) or [] if isinstance(s, str) and len(s) > 25][:4]
    removed = 0
    for s in art["sections"]:
        for i, p in enumerate(s["paras"]):
            for b in bad:
                if b in p and len(_sentences(p)) > 2:
                    s["paras"][i] = p.replace(b, "").strip()
                    p = s["paras"][i]
                    removed += 1
    log(f"peer-review: removed {removed} unsupported sentence(s)")
    return art
