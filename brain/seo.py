"""NEURON 11 - SEO Architect: builds theme-compatible HTML, internal links only (no outbound links), labels."""
import html, json, os, re, datetime as dt
from . import config, gitio
from .util import tokens, clip, slugify, log

def esc(s):
    return html.escape(s or "", quote=True)

def pick_internal_links(posts, art, n=3):
    """posts: recent posts of the blog [{title,url,labels}]. Best topical matches first."""
    kw = set(tokens(art["keyword"] + " " + art["title"]))
    scored = []
    for p in posts or []:
        s = len(kw & set(tokens(p.get("title", "")))) * 2 + (2 if art["category"] in (p.get("labels") or []) else 0)
        scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    out = [p for s, p in scored if s > 0][:n]
    return out[:n]

def labels_for(art, video):
    """Blogger has no separate tags, so the ONLY label is the category."""
    return [art["category"]]

def topics_for(art):
    """Topic words for structured data only; never published as Blogger labels."""
    text = " . ".join([art["title"], art["lead"]] + list(art.get("confirmed") or []))
    low = text.lower()
    names = []
    for m in _NAME.finditer(text):
        n = _LEAD.sub("", m.group(0)).strip(" .'\u2019")
        if len(n.split()) >= 2 and not set(n.split()) & _NOT_NAME:
            names.append(n)
    labels = [art["category"]]
    for t in list(art.get("tags") or []) + [art.get("keyword", "")] + names:
        t = re.sub(r"[^\w .'-]", "", str(t)).strip(" .")
        if 3 <= len(t) <= 30 and len(t.split()) <= 3 and re.search(rf"\b{re.escape(t.lower())}\b", low) \
                and not any(t.lower() in x.lower() or x.lower() in t.lower() for x in labels):
            labels.append(t)
    return labels[1:6]

def clean_points(kp):
    """Key points as a clean list: accepts a list or a plain text block, drops empty/one-letter junk."""
    if isinstance(kp, str):
        kp = re.split(r"[\r\n]+|\s+[-\u2022*]\s+", kp)
    out = []
    for k in kp or []:
        k = re.sub(r"^[\s\-\u2022*\d.)]+", "", str(k)).strip()
        if len(k) >= 12:
            out.append(k)
    return out[:5]

_NUM = re.compile(r"[$\u00a3\u20ac]\s?\d[\d,.]*(?:\s?(?:million|billion|trillion|thousand|bn)\b)?"
                  r"|\b\d[\d,.]*\s?(?:%|percent|per cent|million|billion|trillion|thousand)(?!\w)|\b\d{1,3}(?:,\d{3})+\b")
_NAME = re.compile(r"\b[A-Z][\w.'\u2019-]+(?:\s+(?:(?:of|de|al|bin|van|von)\s+)?[A-Z][\w.'\u2019-]+){1,3}\b")
_LEAD = re.compile(r"^(?:(?:The|A|An|In|On|At|By|For|From|With|After|Before|During|Under|Over|He|She|They|It|His|Her|Their|This|That|These|Those|But|And|However|While|Meanwhile|According|Officials|Police|Speaking|Earlier|Later|Last|Next|Some|Many|Most|Several|Both|Our|We|Its|If|When|As|Since|Despite|Although)\s+)+")
_NOT_NAME = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December", "News", "Reuters", "Read"}

def emphasise(text, limit=2):
    """HTML-escaped paragraph with its key figures and full names in <strong> (at most `limit`, default 2)."""
    cands = []
    for m in _NUM.finditer(text):
        cands.append((0, m.start(), m.end()))
    for m in _NAME.finditer(text):
        a, phrase = m.start(), m.group(0)
        lead = _LEAD.match(phrase)
        if lead:
            a += lead.end()
            phrase = phrase[lead.end():]
        words = phrase.split()
        if len(words) >= 2 and not any(w.strip(".,'\u2019") in _NOT_NAME for w in words):
            cands.append((1, a, a + len(phrase)))
    chosen = []
    for kind, a, b in sorted(cands):
        if len(chosen) >= limit:
            break
        if all(b <= x or a >= y for x, y in chosen):
            chosen.append((a, b))
    out, pos = [], 0
    for a, b in sorted(chosen):
        out.append(esc(text[pos:a]) + "<strong>" + esc(text[a:b]) + "</strong>")
        pos = b
    out.append(esc(text[pos:]))
    return "".join(out)

def _is_repeat(text, seen):
    t = set(tokens(text))
    return bool(t) and any(len(t & o) / len(t) >= 0.75 for o in seen)

def dedupe(art):
    """The article body wins; lists and FAQ that only say the same thing again are dropped."""
    split = lambda p: re.split(r"(?<=[.!?])\s+(?=[A-Z])", p)
    seen = [set(tokens(x)) for p in [art["lead"]] + [p for s in art["sections"] for p in s["paras"]] for x in split(p)]
    def fresh(items, text_of):
        out = []
        for item in items or []:
            text = text_of(item)
            if not all(_is_repeat(x, seen) for x in split(text)):
                out.append(item)
                seen.extend(set(tokens(x)) for x in split(text))
        return out
    a = dict(art)
    a["key_points"] = fresh(clean_points(art.get("key_points")), str)
    a["confirmed"] = fresh(art.get("confirmed"), str)
    a["claims"] = fresh(art.get("claims"), lambda c: c["text"])
    a["unknowns"] = fresh(art.get("unknowns"), str)
    a["faq"] = fresh(art.get("faq"), lambda f: f["a"])
    return a

def video_block(video):
    """Click-to-play thumbnail. There is no <iframe> or video markup until a reader taps it, so Google treats
    the page as a news article and not as a (failed) video watch page. The <img> is also the card thumbnail."""
    play = ("var f=document.createElement('iframe');"
            "f.src='https://www.youtube-nocookie.com/embed/'+this.getAttribute('data-id')+'?autoplay=1&rel=0&playsinline=1';"
            "f.title=this.getAttribute('aria-label');"
            "f.allow='autoplay; encrypted-media; picture-in-picture; fullscreen';"
            "f.allowFullscreen=true;"
            "f.style.cssText='position:absolute;top:0;left:0;width:100%;height:100%;border:0';"
            "this.innerHTML='';this.appendChild(f);this.onclick=null;this.onkeydown=null;")
    key = "if(event.key==='Enter'||event.key===' '){event.preventDefault();this.click();}"
    return (f'<div class="yt-lite" data-id="{esc(video["id"])}" role="button" tabindex="0" aria-label="Play video: {esc(video["title"])}" '
            f'style="position:relative;width:100%;aspect-ratio:16/9;overflow:hidden;background:#000;cursor:pointer" '
            f'onclick="{esc(play)}" onkeydown="{esc(key)}">'
            f'<img src="{esc(video["thumb"])}" alt="{esc(video["title"])}" width="{video["w"]}" height="{video["h"]}" '
            f'style="display:block;width:100%;height:100%!important;object-fit:cover;margin:0" />'
            f'<span aria-hidden="true" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:68px;height:48px;'
            f'border-radius:12px;background:#c00;color:#fff;font-size:22px;line-height:48px;text-align:center">&#9654;</span>'
            f'</div>'
            f'<p><small>Video: {esc(video["channel"])} (YouTube). '
            f'Plays in the official player; all rights belong to the channel.</small></p>')

def _ld(d):
    """JSON-LD script tag; '</' is escaped so the data can never close the script early."""
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/") + "</script>"

LOGO_PATH = "site_images/anr-logo.png"

def _logo_url():
    """Public URL of the publisher logo. Uses LOGO_URL if set; otherwise creates a simple
    300x60 text logo once (site_images/anr-logo.png) and serves it through jsDelivr.
    Upload your own anr-logo.png to site_images/ at any time and it is used automatically."""
    if getattr(config, "LOGO_URL", ""):
        return config.LOGO_URL
    if not config.REPO:
        return ""
    try:
        if not os.path.exists(LOGO_PATH):
            from PIL import Image, ImageDraw, ImageFont
            os.makedirs("site_images", exist_ok=True)
            im = Image.new("RGB", (300, 60), (200, 16, 46))
            d = ImageDraw.Draw(im)
            txt, size = config.SITE_NAME.upper(), 34
            f = ImageFont.load_default(size)
            while size > 12 and d.textlength(txt, font=f) > 270:
                size -= 2
                f = ImageFont.load_default(size)
            d.text(((300 - d.textlength(txt, font=f)) / 2, 30), txt, font=f, fill=(255, 255, 255), anchor="lm")
            im.save(LOGO_PATH, "PNG", optimize=True)
            gitio.push([LOGO_PATH], "brand: publisher logo")
            log("logo created:", LOGO_PATH)
        return f"https://cdn.jsdelivr.net/gh/{config.REPO}@{config.BRANCH}/{LOGO_PATH}"
    except Exception as e:
        log("logo skipped:", e)
        return ""

def article_schema(art, image=None):
    """Basic NewsArticle: headline, publication time and publisher (name + logo).
    The theme merges this into its own full NewsArticle, so Google sees only one."""
    site = (getattr(config, "SITE_URL", "") or "https://ai-newsreporter.blogspot.com").rstrip("/")
    pub = {"@type": "NewsMediaOrganization", "name": config.SITE_NAME, "url": site + "/"}
    logo = _logo_url()
    if logo:
        pub["logo"] = {"@type": "ImageObject", "url": logo, "width": 300, "height": 60}
    d = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": clip(art["title"], 110),
         "datePublished": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "publisher": pub,
         "description": clip(art.get("lead", ""), 160), "articleSection": art.get("category", ""),
         "author": {"@type": "Organization", "name": config.SITE_NAME, "url": site + "/"}}
    d["dateModified"] = d["datePublished"]
    d["inLanguage"] = "en"
    d["isAccessibleForFree"] = True
    if art.get("labels"):
        d["keywords"] = art["labels"]
    if image and image.get("url"):
        d["image"] = [image["url"]]
    crumbs = [(config.SITE_NAME, site + "/")]
    if art.get("category"):
        crumbs.append((art["category"], f'{site}/search/label/{art["category"].replace(" ", "%20")}'))
    trail = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(crumbs, 1)]}
    return _ld(d) + "\n" + _ld(trail)

def render(art, image, video, links, evidence):
    """image: {url, alt, w, h} = the video thumbnail"""
    art = dedupe(art)
    h = []
    h.append(f'<p class="lead">{esc(art["lead"])}</p>')
    h.append(video_block(video))
    kps = clean_points(art.get("key_points"))
    if kps:
        h.append('<div class="key-points"><h2>Key points</h2><ul>' + "".join(f"<li>{esc(k)}</li>" for k in kps) + "</ul></div>")
    ids = []
    for i, s in enumerate(art["sections"]):
        ids.append(f"s{i + 1}-" + (slugify(s["h2"], 40) or "section"))
    for i, s in enumerate(art["sections"]):
        h.append(f'<h2 id="{ids[i]}">{esc(s["h2"])}</h2>' + "".join(f"<p>{emphasise(p)}</p>" for p in s["paras"]))
    if art["confirmed"] or art["claims"]:
        h.append("<h2>What is confirmed and what is still claimed</h2>")
        if art["confirmed"]:
            h.append("<h3>Confirmed so far</h3><ul>" + "".join(f"<li>{esc(x)}</li>" for x in art["confirmed"][:6]) + "</ul>")
        if art["claims"]:
            h.append("<h3>Claims and allegations (not independently confirmed)</h3><ul>" +
                     "".join(f'<li>{esc(c["text"])} <em>({esc(c["by"])})</em></li>' for c in art["claims"][:5]) + "</ul>")
        if art.get("unknowns"):
            h.append("<h3>Still unknown</h3><ul>" + "".join(f"<li>{esc(x)}</li>" for x in art["unknowns"][:4]) + "</ul>")
    w = art.get("wiki")
    if w:
        h.append(f'<h2>Further context</h2><p>{esc(w["text"])} <em>(Background: Wikipedia)</em></p>')
    if art["faq"]:
        h.append("<h2>Frequently asked questions</h2>" +
                 "".join(f'<div class="faq-item"><h3>{esc(f["q"])}</h3><p>{esc(f["a"])}</p></div>' for f in art["faq"]))
    if links:
        h.append("<h2>Related reading on AI News Reporter</h2><ul>" +
                 "".join(f'<li><a href="{esc(l["url"])}">{esc(l["title"])}</a></li>' for l in links) + "</ul>")
    src = "".join(f'<li>{esc(e["publisher"])}: {esc(clip(e["title"], 110))}</li>' for e in evidence)
    h.append(f'<div class="sources"><h2>Sources</h2><ul>{src}</ul>'
             '<p>This report was compiled from the outlets above, written with AI assistance, and checked automatically against those sources. '
             'Figures and quotes that could not be matched to a source were removed. See our <a href="/p/editorial-policy.html">editorial policy</a>.</p></div>')
    h.append(article_schema(art, image))
    return "\n".join(x for x in h if x)
