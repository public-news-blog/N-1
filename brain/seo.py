"""NEURON 11 - SEO Architect: builds theme-compatible HTML, internal/external links, video schema, labels."""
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
    if len(out) < 2:
        out += [p for s, p in scored if p not in out][: 2 - len(out)]
    return out[:n]

def labels_for(art, video):
    labs = [art["category"]]
    if video and "Video Explainers" in config.CATEGORIES:
        labs.append("Video Explainers")
    if art["post_type"] == "explainer":
        labs.append("Explainer")
    return labs[:4]

def video_block(video):
    if not video:
        return ""
    return (f'<h2>Watch: {esc(clip(video["title"], 80))}</h2>'
            f'<iframe src="https://www.youtube-nocookie.com/embed/{video["id"]}" title="{esc(video["title"])}" width="560" height="315" '
            f'loading="lazy" allowfullscreen="allowfullscreen" frameborder="0"></iframe>'
            f'<p><small>Video: {esc(video["channel"])} on <a href="{esc(video["url"])}" rel="noopener" target="_blank">YouTube</a>. '
            f'Embedded from the official player; all rights belong to the channel.</small></p>')

def video_schema(video):
    if not video:
        return ""
    d = {"@context": "https://schema.org", "@type": "VideoObject", "name": video["title"], "description": video["title"],
         "thumbnailUrl": [f'https://i.ytimg.com/vi/{video["id"]}/hqdefault.jpg'],
         "uploadDate": dt.datetime.utcfromtimestamp(video["ts"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "embedUrl": f'https://www.youtube.com/embed/{video["id"]}', "contentUrl": video["url"]}
    return _ld(d)

def _ld(d):
    """JSON-LD script tag; '</' is escaped so the data can never close the script early."""
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/") + "</script>"

LOGO_PATH = "site_images/logo.png"

def _logo_url():
    """Public URL of the publisher logo. Uses LOGO_URL if set; otherwise creates a simple
    300x60 text logo once (site_images/logo.png) and serves it through jsDelivr.
    Upload your own logo.png to site_images/ at any time and it is used automatically."""
    if getattr(config, "LOGO_URL", ""):
        return config.LOGO_URL
    if not config.REPO:
        return ""
    try:
        if not os.path.exists(LOGO_PATH):
            from PIL import Image, ImageDraw
            from .visual import _font
            os.makedirs("site_images", exist_ok=True)
            im = Image.new("RGB", (300, 60), (200, 16, 46))
            d = ImageDraw.Draw(im)
            txt, size = config.SITE_NAME.upper(), 34
            f = _font(size)
            while size > 12 and d.textlength(txt, font=f) > 270:
                size -= 2
                f = _font(size)
            d.text(((300 - d.textlength(txt, font=f)) / 2, 30), txt, font=f, fill=(255, 255, 255), anchor="lm")
            im.save(LOGO_PATH, "PNG", optimize=True)
            gitio.push([LOGO_PATH], "brand: publisher logo")
            log("logo created:", LOGO_PATH)
        return f"https://cdn.jsdelivr.net/gh/{config.REPO}@{config.BRANCH}/{LOGO_PATH}"
    except Exception as e:
        log("logo skipped:", e)
        return ""

def article_schema(art):
    """Basic NewsArticle: headline, publication time and publisher (name + logo).
    The theme merges this into its own full NewsArticle, so Google sees only one."""
    site = (getattr(config, "SITE_URL", "") or "https://ycynews.blogspot.com").rstrip("/")
    pub = {"@type": "NewsMediaOrganization", "name": config.SITE_NAME, "url": site + "/"}
    logo = _logo_url()
    if logo:
        pub["logo"] = {"@type": "ImageObject", "url": logo, "width": 300, "height": 60}
    d = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": clip(art["title"], 110),
         "datePublished": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "publisher": pub}
    return _ld(d)

def render(art, image, video, links, evidence):
    """image: {url, alt, credit, page}"""
    h = []
    h.append(f'<p class="lead">{esc(art["lead"])}</p>')
    h.append('<figure class="separator">'
             f'<img src="{esc(image["url"])}" alt="{esc(image["alt"])}" width="1600" height="900" fetchpriority="high" decoding="async" />'
             f'<figcaption>Image: {esc(image["credit"])}'
             + (f' (<a href="{esc(image["page"])}" rel="noopener" target="_blank">source</a>)' if image.get("page") else "")
             + '. Edited by YCY News.</figcaption></figure>')
    if art["key_points"]:
        h.append('<div class="key-points"><h2>Key points</h2><ul>' + "".join(f"<li>{esc(k)}</li>" for k in art["key_points"]) + "</ul></div>")
    ids = []
    for i, s in enumerate(art["sections"]):
        ids.append(f"s{i + 1}-" + (slugify(s["h2"], 40) or "section"))
    for i, s in enumerate(art["sections"]):
        h.append(f'<h2 id="{ids[i]}">{esc(s["h2"])}</h2>' + "".join(f"<p>{esc(p)}</p>" for p in s["paras"]))
        if i == 0:
            h.append(video_block(video))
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
        h.append(f'<h2>Background</h2><p>{esc(w["text"])} <a href="{esc(w["url"])}" rel="noopener" target="_blank">Read more on Wikipedia</a>.</p>')
    if art["faq"]:
        h.append("<h2>Frequently asked questions</h2>" +
                 "".join(f'<div class="faq-item"><h3>{esc(f["q"])}</h3><p>{esc(f["a"])}</p></div>' for f in art["faq"]))
    if links:
        h.append("<h2>Related reading on YCY News</h2><ul>" +
                 "".join(f'<li><a href="{esc(l["url"])}">{esc(l["title"])}</a></li>' for l in links) + "</ul>")
    src = "".join(f'<li><a href="{esc(e["url"])}" rel="noopener" target="_blank">{esc(e["publisher"])}: {esc(clip(e["title"], 110))}</a></li>' for e in evidence)
    h.append(f'<div class="sources"><h2>Sources</h2><ul>{src}</ul>'
             '<p>This report was compiled from the outlets above, written with AI assistance, and checked automatically against those sources. '
             'Figures and quotes that could not be matched to a source were removed. See our <a href="/p/editorial-policy.html">editorial policy</a>.</p></div>')
    h.append(article_schema(art))
    h.append(video_schema(video))
    return "\n".join(x for x in h if x)
