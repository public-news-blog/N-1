"""NEURON 5 - Writer: turns the fact sheet into an original, human-sounding English news report.
Fixed shape: one-line summary -> Background -> What happened -> Reactions -> What happens next, in short paragraphs."""
import json, random, re
from . import config, llm
from .util import log, clip, tokens

SYSTEM = (f"You are a veteran staff reporter at {config.SITE_NAME}, writing for ordinary readers. "
          "Write the way a good human journalist writes, not the way a chatbot writes: plain words, active verbs (said, rose, fell, warned, agreed), "
          "concrete detail, and one idea per sentence. Mix short sentences (6-10 words) with longer ones (20-28 words). "
          "Start paragraphs with the fact, never with a general statement about the topic. Name who said what. "
          "NEVER invent facts, numbers, names, dates or quotes: use only the supplied fact sheet. Attribute claims and allegations "
          "(according to, officials said, the report says). Do not copy sentences from sources. "
          "Do NOT use: 'moreover', 'furthermore', 'additionally', 'it is important to note', 'this highlights', 'this underscores', "
          "'plays a crucial role', 'in today's world', 'landscape', 'delve', 'tapestry', 'game-changer', 'in conclusion', "
          "'a testament to', 'shed light on'. Do not write lists of three adjectives. Do not moralise. No rhetorical questions. "
          "No emojis. Never mention being an AI.")

VOICES = {
    "wire": "Wire-service reporter: short, declarative sentences; the most important fact comes first; no flourish.",
    "explainer": "Patient explainer: write like you are telling a smart friend what happened, define any term the first time you use it, keep it warm but factual.",
    "analytical": "Level-headed analyst: say what is known, what is claimed and what is unknown; calm tone; no drama.",
    "narrative": "Scene reporter: open with one concrete, factual detail, then unfold events in the order they happened.",
    "qa": "Direct reporter: each paragraph quietly answers a question a curious reader would ask next.",
}

# the fixed order requested for every article
ROLES = [
    ("background", "Background",
     "Give the context: what led up to this story. Use only the background and confirmed facts. Keep today's news to a single passing reference."),
    ("event", "What happened",
     "Report the main event: who did what, when and where. Put the most important detail first."),
    ("reaction", "Reactions",
     "Report how officials, companies, experts or the public responded. Attribute every statement to its source. "
     "If the facts contain no reactions, say plainly that no official response has been reported yet."),
    ("impact", "What happens next",
     "Explain what the facts say happens next and who is affected. Do not predict: use only what is stated or still unknown."),
]

def pick_voice(mem):
    used = mem.d.get("voices", [])[-3:]
    opts = [v for v in VOICES if v not in used] or list(VOICES)
    v = random.choice(opts)
    mem.d["voices"].append(v)
    return v

# extra newsroom rules for sensitive sections
DESK_RULES = {
    "Crime": "A suspect is innocent until convicted: write 'accused' or 'charged', attribute allegations, do not name minors or victims of sexual offences, no graphic detail.",
    "History": "Separate established findings from researchers' interpretations and attribute each interpretation.",
    "Future": "Report only announced plans or published research, say who expects what, and never present a forecast as fact.",
    "Science": "Name who did the research and do not overstate what one study shows.",
}

def _facts_text(f):
    lines = ["CONFIRMED FACTS:"] + [f"- {x}" for x in f["confirmed"]]
    if f.get("claims"):
        lines += ["CLAIMS / ALLEGATIONS (must be attributed):"] + [f"- {c['text']} (says: {c['by']})" for c in f["claims"]]
    if f.get("numbers"):
        lines += ["EXACT NUMBERS:"] + [f"- {x}" for x in f["numbers"]]
    if f.get("background"):
        lines += ["BACKGROUND:"] + [f"- {x}" for x in f["background"]]
    if f.get("unknowns"):
        lines += ["STILL UNKNOWN:"] + [f"- {x}" for x in f["unknowns"]]
    if f.get("category") in DESK_RULES:
        lines += ["EDITORIAL RULE (follow it, never quote it):", DESK_RULES[f["category"]]]
    return "\n".join(lines)

# ---- the "human polish": machine-sounding phrases are replaced with what a reporter would write
_SWAPS = [
    (r"\b(?:Moreover|Furthermore|Additionally|In addition),?\s+", ""),
    (r"\bIt is (?:important|worth) (?:to note|noting) that\s+", ""),
    (r"\bIt'?s (?:important|worth) (?:to note|noting) that\s+", ""),
    (r"\bplays? a (?:crucial|pivotal|vital|key) role in\b", "matters for"),
    (r"\b(?:underscores?|underscored|underscoring)\b", "shows"),
    (r"\bhighlights?\b(?= (?:the|how|that))", "shows"),
    (r"\ba testament to\b", "proof of"),
    (r"\bshed(?:s|ding)? light on\b", "explain"),
    (r"\bin order to\b", "to"),
    (r"\bdue to the fact that\b", "because"),
    (r"\ba number of\b", "several"),
    (r"\bnumerous\b", "many"),
    (r"\bindividuals\b", "people"),
    (r"\butili[sz]e[sd]?\b", "use"),
    (r"\bcommence[sd]?\b", "begin"),
    (r"\bapproximately\b", "about"),
    (r"\bremains to be seen\b", "is not yet clear"),
    (r"\s+[\u2014\u2013]\s+", ", "),
    (r"\u2014", ", "),
]

def humanize(txt):
    for pat, rep in _SWAPS:
        txt = re.sub(pat, rep, txt, flags=re.I)
    txt = re.sub(r"\s+,", ",", txt)
    txt = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), txt)
    return re.sub(r"[ \t]{2,}", " ", txt).strip()

def _plain(txt):
    txt = re.sub(r"[*#_`>]+", "", txt or "")
    txt = re.sub(r"^\s*[-•\d.]+\s+", "", txt, flags=re.M)
    return txt.strip()

def _paras(txt):
    ps = [humanize(re.sub(r"\s+", " ", p).strip()) for p in re.split(r"\n\s*\n", _plain(txt)) if len(p.strip()) > 40]
    return ps[:3]

def plan(facts, voice, post_type):
    kw = facts["keyword"]
    prompt = f"""Plan a news article.
STYLE: {VOICES[voice]}
MAIN KEYWORD: {kw}
ANGLE: {facts.get('angle', '')}

{_facts_text(facts)}

Return JSON with keys:
"title": plain English headline, at most 58 characters, STARTS with the main keyword or a close form of it, no quotes, no clickbait, no colon spam,
"lead": ONE sentence, 120 to 150 characters, that tells the whole story and contains the main keyword,
"key_points": 3 to 5 short bullet sentences,
"sections": exactly 4 objects in this order: 1 background, 2 what happened, 3 reactions, 4 what happens next. Each is {{"h2": "specific subheading of 3-8 words that suits THIS story", "brief": "what the section covers, using the facts above"}},
"faq": 3 or 4 questions a reader would really ask,
"tags": 2 to 4 short topic labels (places, organisations, people or subjects named in the facts, 1-3 words each),
"image_alt": a literal 8-14 word description of a suitable news photo."""
    j = llm.chat_json(prompt, SYSTEM, config.FAST_MODEL, 0.5, 1100)
    ok = isinstance(j, dict) and j.get("title") and j.get("lead")
    if not ok:
        raise ValueError("plan invalid")
    return j

def write_section(h2, brief, facts, voice, words=150, model=None, role_note="", already=""):
    prompt = f"""Write the section "{h2}" of a news article.
STYLE: {VOICES[voice]}
SECTION BRIEF: {brief}
{('JOB OF THIS SECTION: ' + role_note) if role_note else ''}

{_facts_text(facts)}
{('ALREADY WRITTEN (do not state any of this again, add only new information):' + chr(10) + already) if already else ''}

Rules: 1 to 3 SHORT paragraphs of 2 to 3 sentences each (at most {words} words in total; write less if the facts are thin, never pad). Use only the facts above. Attribute claims. Plain text only: no headings, no bullets, no markdown, no quotation marks unless quoting a fact exactly. Separate paragraphs with a blank line."""
    out = llm.chat(prompt, SYSTEM, model or config.WRITER_MODEL, temperature=0.75, max_tokens=520)
    ps = _paras(out)
    if not ps:
        raise ValueError("empty section")
    return ps

def write_faq_answer(q, facts, model=None):
    prompt = f"""Answer this reader question for a news article in 35-60 words, plain text, like a reporter talking to a reader.
QUESTION: {q}
{_facts_text(facts)}
Use only the facts above. If they do not answer it, say clearly that this has not been confirmed yet."""
    return clip(humanize(_plain(llm.chat(prompt, SYSTEM, model or config.FAST_MODEL, temperature=0.4, max_tokens=140))), 420)

def drop_repeats(lead, sections):
    """Remove sentences that nearly repeat the lead or an earlier sentence."""
    seen = [set(tokens(lead))]
    out = []
    for sec in sections:
        paras = []
        for p in sec["paras"]:
            keep = []
            for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z])", p):
                t = set(tokens(sent))
                if t and any(len(t & o) / len(t | o) >= 0.65 for o in seen if o):
                    continue
                seen.append(t)
                keep.append(sent)
            if keep:
                paras.append(" ".join(keep))
        if paras:
            out.append({"h2": sec["h2"], "paras": paras})
    return out if len(out) >= 2 else sections

def write_article(facts, voice, ev, wiki=None):
    post_type = "news report"
    p = plan(facts, voice, post_type)
    kw = facts["keyword"]
    planned = [s for s in (p.get("sections") or []) if isinstance(s, dict)]
    sections = []
    for i, (role, default_h2, note) in enumerate(ROLES):
        s = planned[i] if i < len(planned) else {}
        h2 = clip(_plain(str(s.get("h2") or default_h2)), 70)
        brief = str(s.get("brief") or note)
        try:
            sections.append({"h2": h2, "paras": write_section(h2, brief, facts, voice, role_note=note,
                                                          already=" ".join(p_ for x in sections for p_ in x["paras"]))})
        except Exception as e:
            log(f"writer: section '{role}' skipped:", e)
    if len(sections) < 2:
        raise ValueError("not enough sections written")
    sections = drop_repeats(str(p["lead"]), sections)
    faq = []
    for q in (p.get("faq") or [])[:4]:
        try:
            a = write_faq_answer(str(q), facts)
            if len(a) > 30:
                faq.append({"q": clip(str(q), 140), "a": a})
        except Exception:
            pass
    kp = [clip(humanize(str(x)), 200) for x in (p.get("key_points") or []) if x][:5]
    art = {"title": clip(_plain(str(p["title"])).strip('"\''), 70), "keyword": kw, "lead": clip(_plain(str(p["lead"])), 200),
           "key_points": kp, "sections": sections, "confirmed": facts["confirmed"], "claims": facts["claims"],
           "unknowns": facts.get("unknowns", []), "faq": faq, "category": facts["category"], "voice": voice,
           "post_type": post_type, "image_alt": clip(str(p.get("image_alt") or kw), 140),
           "wiki": wiki, "tags": p.get("tags") if isinstance(p.get("tags"), list) else []}
    return art
