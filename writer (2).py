"""NEURON 5 - Writer: turns the fact sheet into an original, human-sounding English news report."""
import json, random, re
from . import config, llm
from .util import log, clip, tokens

SYSTEM = (f"You are a senior staff reporter at {config.SITE_NAME}, an English-language news site. "
          "Write clear, natural, human journalistic English with varied sentence length. "
          "NEVER invent facts, numbers, names, dates or quotes: use only the supplied fact sheet. "
          "Attribute claims and allegations (according to, officials said, the report says). "
          "Do not copy sentences from sources. Avoid cliches such as 'in today's fast-paced world', 'delve', 'tapestry', "
          "'game-changer', 'landscape', 'in conclusion', 'it is worth noting'. No emojis. Never mention being an AI.")

VOICES = {
    "wire": "Crisp wire-service style: short declarative sentences, most important fact first.",
    "explainer": "Friendly explainer: talk to the reader, define terms simply, use 'what this means' framing.",
    "analytical": "Measured analysis: weigh evidence, separate fact from interpretation, calm tone.",
    "narrative": "Narrative reporting: open with a vivid but factual scene-setting sentence, then unfold events.",
    "qa": "Question-led reporting: each section answers a question a curious reader would ask.",
}

def pick_voice(mem):
    used = mem.d.get("voices", [])[-3:]
    opts = [v for v in VOICES if v not in used] or list(VOICES)
    v = random.choice(opts)
    mem.d["voices"].append(v)
    return v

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
    return "\n".join(lines)

def _plain(txt):
    txt = re.sub(r"[*#_`>]+", "", txt or "")
    txt = re.sub(r"^\s*[-•\d.]+\s+", "", txt, flags=re.M)
    return txt.strip()

def _paras(txt):
    ps = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", _plain(txt)) if len(p.strip()) > 40]
    return ps[:3]

def plan(facts, voice, post_type):
    kw = facts["keyword"]
    prompt = f"""Plan a {post_type} news article.
STYLE: {VOICES[voice]}
MAIN KEYWORD: {kw}
ANGLE: {facts.get('angle', '')}

{_facts_text(facts)}

Return JSON with keys:
"title": plain English headline, at most 58 characters, STARTS with the main keyword or a close form of it, no quotes, no clickbait, no colon spam,
"lead": a self-contained 1-2 sentence summary of 150 to 158 characters that contains the main keyword,
"key_points": 3 to 5 short bullet sentences,
"sections": 3 or 4 objects {{"h2": "descriptive subheading", "brief": "what this section covers using the facts above"}},
"faq": 3 or 4 questions a reader would really ask,
"image_alt": a literal 8-14 word description of a suitable news photo."""
    j = llm.chat_json(prompt, SYSTEM, config.FAST_MODEL, 0.5, 1100)
    ok = isinstance(j, dict) and j.get("title") and j.get("lead") and isinstance(j.get("sections"), list) and len(j["sections"]) >= 2
    if not ok:
        raise ValueError("plan invalid")
    return j

def write_section(h2, brief, facts, voice, words=170, model=None):
    prompt = f"""Write the section "{h2}" of a news article.
STYLE: {VOICES[voice]}
SECTION BRIEF: {brief}

{_facts_text(facts)}

Rules: 2 paragraphs, about {words} words in total. Use only the facts above. Attribute claims. Plain text only: no headings, no bullets, no markdown, no quotation marks unless quoting a fact exactly. Separate paragraphs with a blank line."""
    out = llm.chat(prompt, SYSTEM, model or config.WRITER_MODEL, temperature=0.75, max_tokens=520)
    ps = _paras(out)
    if not ps:
        raise ValueError("empty section")
    return ps

def write_faq_answer(q, facts, model=None):
    prompt = f"""Answer this reader question for a news article in 35-60 words, plain text.
QUESTION: {q}
{_facts_text(facts)}
Use only the facts above. If they do not answer it, say clearly that this has not been confirmed yet."""
    return clip(_plain(llm.chat(prompt, SYSTEM, model or config.FAST_MODEL, temperature=0.4, max_tokens=140)), 420)

def write_article(facts, voice, ev, wiki=None):
    post_type = random.choice(["news report", "news report", "explainer", "analysis"]) if len(facts["confirmed"]) >= 4 else "news report"
    p = plan(facts, voice, post_type)
    kw = facts["keyword"]
    sections = []
    for s in p["sections"][:4]:
        if not isinstance(s, dict) or not s.get("h2"):
            continue
        try:
            sections.append({"h2": clip(str(s["h2"]), 90), "paras": write_section(str(s["h2"]), str(s.get("brief", "")), facts, voice)})
        except Exception as e:
            log("writer: section skipped:", e)
    if len(sections) < 2:
        raise ValueError("not enough sections written")
    faq = []
    for q in (p.get("faq") or [])[:4]:
        try:
            a = write_faq_answer(str(q), facts)
            if len(a) > 30:
                faq.append({"q": clip(str(q), 140), "a": a})
        except Exception:
            pass
    kp = [clip(str(x), 200) for x in (p.get("key_points") or []) if x][:5]
    art = {"title": clip(_plain(str(p["title"])).strip('"\''), 70), "keyword": kw, "lead": clip(_plain(str(p["lead"])), 200),
           "key_points": kp, "sections": sections, "confirmed": facts["confirmed"], "claims": facts["claims"],
           "unknowns": facts.get("unknowns", []), "faq": faq, "category": facts["category"], "voice": voice,
           "post_type": post_type, "image_alt": clip(str(p.get("image_alt") or kw), 140),
           "wiki": wiki}
    return art
