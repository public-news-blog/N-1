"""NEURONS 7-9 - Image Scout, Art Director (AI) and Retoucher: every image gets a different, AI-chosen look."""
import io, os, random, re, math
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from . import config, llm
from .util import http_get, log, slugify, sha, utcnow, domain_of

W, H = 1600, 900

def _set_canvas(width):
    """16:9 canvas. Big photos get 1600 px; smaller ones 1280 or 1200 px (still wide enough for Google Discover)
    so a photo is never blown up far beyond its real resolution - that is what made pictures look blurry."""
    global W, H
    W = int(width)
    H = W * 9 // 16

def _canvas_for(img):
    w = img.width
    return 1600 if w >= 1500 else 1280 if w >= 1100 else 1200
GRADES = {
    "natural": dict(c=1.04, s=1.05),
    "cinematic": dict(c=1.15, s=0.95, b=0.98, sh=(-0.06, 0.02, 0.08), hi=(0.07, 0.03, -0.06)),
    "warm_documentary": dict(c=1.08, s=0.9, b=1.02, g=1.05, sh=(0.02, 0, -0.03), hi=(0.05, 0.02, -0.04)),
    "cool_steel": dict(c=1.1, s=0.8, sh=(-0.03, 0, 0.06), hi=(-0.02, 0, 0.04)),
    "mono_contrast": dict(c=1.3, s=0.0),
    "faded_film": dict(c=0.92, s=0.85, b=1.04, g=1.1, fade=0.07, sh=(0.02, 0.01, 0.03)),
    "vivid_magazine": dict(c=1.18, s=1.35),
    "golden_hour": dict(c=1.06, s=1.1, b=1.03, sh=(0.02, 0, -0.02), hi=(0.09, 0.04, -0.07)),
    "noir_blue": dict(duo=((8, 12, 28), (210, 225, 245)), c=1.25),
    "duotone_red": dict(duo=((24, 6, 10), (255, 228, 218)), c=1.15),
    "duotone_teal": dict(duo=((6, 20, 26), (222, 246, 240)), c=1.15),
    "sepia_soft": dict(duo=((35, 22, 12), (246, 228, 194)), c=1.05),
    "matte": dict(c=0.95, s=0.95, fade=0.06),
}
SOBER = ["natural", "cinematic", "mono_contrast", "cool_steel", "warm_documentary"]
LAYOUTS = ["full_bleed", "bottom_fade", "framed", "side_bar", "corner_cut", "blur_matte"]
CROPS = ["smart", "center", "thirds_left", "thirds_right", "top_bias"]
EFFECTS = ["vignette", "sharpen"]
CLEAN = ["natural", "cinematic", "warm_documentary", "cool_steel", "vivid_magazine", "mono_contrast"]
ACCENTS = {"red": (200, 16, 46), "amber": (245, 158, 11), "teal": (13, 148, 136), "white": (245, 245, 245), "blue": (37, 99, 235)}
TAGS = ["chip_top", "chip_bottom", "none"]
GRIM = re.compile(r"\b(kill|dead|death|dies|died|attack|war|shoot|crash|disaster|earthquake|flood|bomb|massacre|victim|tragedy|fire)", re.I)

def _font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()

# ---------------------------------------------------------------- image scout
def _download(url):
    r = http_get(url, timeout=20, retries=1, headers={"Accept": "image/*"})
    if not r or len(r.content) > 12_000_000:
        return None
    try:
        im = Image.open(io.BytesIO(r.content))
        im = ImageOps.exif_transpose(im).convert("RGB")
        return im
    except Exception:
        return None

def _og_image(page_url):
    r = http_get(page_url, timeout=15, retries=0)
    if not r:
        return ""
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text) or \
        re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text)
    return m.group(1) if m else ""

def _sharpness(im):
    g = np.asarray(im.convert("L").resize((400, max(1, int(400 * im.height / im.width)))), dtype=np.float32)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())

def _bigger(url):
    """BBC serves the same photo in several widths: ask for the largest one first."""
    if "ichef.bbci.co.uk" in url:
        big = re.sub(r"/(?:\d{3,4})/", "/976/", url, count=1)
        if big != url:
            return [big, url]
    return [url]

def collect_candidates(cluster, mem):
    """Best usable photo among all feeds of the story. Returns dict or None."""
    used = set(mem.d["used_images"])
    urls = []
    for it in sorted(cluster.items, key=lambda i: -i.ts):
        if it.kind == "rss" and it.image and it.image not in urls:
            urls.append((it.image, it.publisher, it.link))
    for it in sorted([i for i in cluster.items if i.kind == "rss"], key=lambda i: -i.ts)[:6]:
        u = _og_image(it.link)
        if u and all(u != x[0] for x in urls):
            urls.append((u, it.publisher, it.link))
    best = None
    for u, pub, link in urls[:12]:
        if sha(u) in used:
            continue
        im = None
        for cu in _bigger(u):
            im = _download(cu)
            if im:
                break
        if not im or im.width < 640 or im.height < 360:
            continue
        ar = im.width / im.height
        if ar < 0.8 or ar > 3.2:
            continue
        # resolution matters most: a sharp 1200 px photo beats a soft 2000 px one, and anything under 900 px is a last resort
        score = min(im.width, 2000) * min(im.height, 1200) / 1e6 * 1.5 + min(_sharpness(im), 400) / 40 + (4 if im.width >= 1000 else 0) + (2 if im.width >= 1400 else 0)
        if not best or score > best["score"]:
            best = {"img": im, "score": score, "url": u, "credit": f"{pub}", "page": link}
    if best:
        log(f"image-scout: picked {best['img'].size} from {best['credit']}")
    return best

def openverse_fallback(keyword):
    try:
        r = requests.get("https://api.openverse.org/v1/images/", params={"q": keyword, "license_type": "commercial,modification", "page_size": 8, "mature": "false"}, timeout=15)
        for x in r.json().get("results", []):
            if (x.get("width") or 0) < 900:
                continue
            im = _download(x["url"])
            if im and im.width >= 900:
                cred = f"{x.get('creator') or 'Unknown'} / Openverse ({(x.get('license') or '').upper()} {x.get('license_version') or ''})".strip()
                return {"img": im, "url": x["url"], "credit": cred, "page": x.get("foreign_landing_url", ""), "score": 1}
    except Exception as e:
        log("openverse fallback failed:", e)
    return None

# ---------------------------------------------------------------- art director
def _stats(im):
    a = np.asarray(im.resize((96, 54)), dtype=np.float32) / 255
    lum = a @ np.array([0.299, 0.587, 0.114])
    sat = (a.max(2) - a.min(2)).mean()
    warm = float(a[..., 0].mean() - a[..., 2].mean())
    return {"brightness": round(float(lum.mean()), 2), "contrast": round(float(lum.std()), 2), "saturation": round(float(sat), 2),
            "warmth": round(warm, 2), "aspect": round(im.width / im.height, 2), "width": im.width}

def random_recipe(recent_sigs, grim=False):
    rnd = random.SystemRandom()
    for _ in range(20):
        r = {"grade": rnd.choice(SOBER if grim else CLEAN), "layout": rnd.choice(LAYOUTS), "crop": rnd.choice(CROPS),
             "effects": rnd.sample(EFFECTS, rnd.randint(1, len(EFFECTS))),
             "intensity": round(rnd.uniform(0.55, 1.0), 2), "accent": rnd.choice(list(ACCENTS)), "tag": rnd.choice(TAGS),
             "mark": rnd.random() < 0.6, "frame_tone": rnd.choice(["dark", "light"])}
        if f"{r['grade']}|{r['layout']}" not in recent_sigs:
            return r
    return r

def sanitize(r, recent_sigs, grim):
    d = random_recipe(recent_sigs, grim)
    if not isinstance(r, dict):
        return d
    out = dict(d)
    if r.get("grade") in CLEAN and not (grim and r["grade"] not in SOBER):
        out["grade"] = r["grade"]
    if r.get("layout") in LAYOUTS: out["layout"] = r["layout"]
    if r.get("crop") in CROPS: out["crop"] = r["crop"]
    if isinstance(r.get("effects"), list):
        fx = [e for e in r["effects"] if e in EFFECTS][:2]
        out["effects"] = fx
    try:
        out["intensity"] = min(1.0, max(0.4, float(r.get("intensity", out["intensity"]))))
    except Exception:
        pass
    if r.get("accent") in ACCENTS: out["accent"] = r["accent"]
    if r.get("tag") in TAGS: out["tag"] = r["tag"]
    if isinstance(r.get("mark"), bool): out["mark"] = r["mark"]
    if r.get("frame_tone") in ("dark", "light"): out["frame_tone"] = r["frame_tone"]
    if f"{out['grade']}|{out['layout']}" in recent_sigs:      # never repeat a recent look
        out["grade"], out["layout"] = d["grade"], d["layout"]
    return out

def direct(title, category, keyword, im, mem):
    recent = mem.d.get("styles", [])[-8:]
    grim = bool(GRIM.search(title))
    st = _stats(im)
    prompt = f"""You are the art director of a news site. Choose a UNIQUE photo treatment for this story image.
Headline: {title}
Category: {category}
Photo stats: {st}
Recently used looks (do NOT repeat these grade|layout pairs): {recent}
{"The story is tragic or serious: choose sober, restrained treatments only." if grim else "Be creative; pick what fits the mood."}

Allowed values:
grade: {CLEAN}
layout: {LAYOUTS}
crop: {CROPS}
effects: any 1-2 of {EFFECTS}
intensity: number 0.4-1.0
accent: {list(ACCENTS)}
tag: {TAGS}
mark: true/false
frame_tone: dark or light
Return JSON with exactly those keys."""
    j = llm.chat_json(prompt, model=config.FAST_MODEL, temperature=0.9, max_tokens=300)
    r = sanitize(j, recent, grim)
    r["source"] = "ai" if isinstance(j, dict) else "random"
    log("art-director:", r)
    return r

# ---------------------------------------------------------------- retoucher engine
def _smart_center(im):
    g = np.asarray(im.convert("L").resize((160, max(1, int(160 * im.height / im.width)))), dtype=np.float32)
    gy, gx = np.gradient(g)
    m = np.hypot(gx, gy) ** 1.5 + 1e-3
    ys, xs = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    return float((m * xs).sum() / m.sum() / g.shape[1]), float((m * ys).sum() / m.sum() / g.shape[0])

def _crop(im, mode):
    w, h = im.size
    t = W / H
    fx, fy = (0.5, 0.5)
    if mode == "smart": fx, fy = _smart_center(im)
    elif mode == "thirds_left": fx = 0.36
    elif mode == "thirds_right": fx = 0.64
    elif mode == "top_bias": fy = 0.33
    if w / h > t:
        nw = int(h * t); x0 = int(min(max(fx * w - nw / 2, 0), w - nw)); box = (x0, 0, x0 + nw, h)
    else:
        nh = int(w / t); y0 = int(min(max(fy * h - nh / 2, 0), h - nh)); box = (0, y0, w, y0 + nh)
    return im.crop(box).resize((W, H), Image.LANCZOS)

def _matte(im):
    bg = ImageOps.fit(im, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(38))
    bg = Image.eval(bg, lambda v: int(v * 0.55))
    sc = min(W * 0.9 / im.width, H * 0.88 / im.height)
    fg = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
    mask = Image.new("L", fg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fg.width, fg.height), 18, fill=255)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2), mask)
    return bg

LUM = np.array([0.299, 0.587, 0.114], dtype=np.float32)

def _grade(a, g, k):
    base = a
    if "duo" in g:
        lum = np.clip(((a @ LUM) - 0.5) * g.get("c", 1.1) + 0.5, 0, 1)
        d, l = np.array(g["duo"][0], dtype=np.float32) / 255, np.array(g["duo"][1], dtype=np.float32) / 255
        o = d + (l - d) * lum[..., None]
    else:
        o = a * g.get("b", 1.0)
        o = (o - 0.5) * g.get("c", 1.0) + 0.5
        lum = (o @ LUM)[..., None]
        o = lum + (o - lum) * g.get("s", 1.0)
        o = np.clip(o, 0, 1) ** (1 / g.get("g", 1.0))
        lum = (o @ LUM)
        if "sh" in g: o = o + np.array(g["sh"], dtype=np.float32) * (1 - lum)[..., None]
        if "hi" in g: o = o + np.array(g["hi"], dtype=np.float32) * lum[..., None]
        if "fade" in g: o = o * (1 - g["fade"]) + g["fade"] * 0.12
    return np.clip(base * (1 - k) + o * k, 0, 1)

def _fx(a, name, rnd):
    h, w = a.shape[:2]
    if name == "vignette":
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        return a * (1 - rnd.uniform(0.25, 0.5) * np.clip(d - 0.4, 0, 1) ** 1.5)[..., None]
    if name == "grain":
        return np.clip(a + np.random.default_rng(rnd.randint(0, 9999)).normal(0, rnd.uniform(0.015, 0.04), (h, w, 1)), 0, 1)
    if name == "glow":
        bright = np.clip((a - 0.62) * 3, 0, 1)
        bl = np.asarray(Image.fromarray((bright * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(20)), dtype=np.float32) / 255
        return 1 - (1 - a) * (1 - 0.35 * bl)
    if name == "sharpen":
        im = Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.UnsharpMask(2, 90, 3))
        return np.asarray(im, dtype=np.float32) / 255
    if name == "light_leak":
        cx, cy = rnd.choice([(0, 0), (1, 0), (0, 1), (1, 1)])
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.sqrt(((xx / w) - cx) ** 2 + ((yy / h) - cy) ** 2)
        m = (np.clip(1 - d / 0.9, 0, 1) ** 2 * 0.32)[..., None]
        col = np.array(rnd.choice([(1.0, 0.55, 0.25), (1.0, 0.35, 0.4), (0.6, 0.8, 1.0)]), dtype=np.float32)
        return 1 - (1 - a) * (1 - m * col)
    return a

def _layout(im, r, accent):
    name = r["layout"]
    d = ImageDraw.Draw(im, "RGBA")
    if name == "bottom_fade":
        a = np.asarray(im, dtype=np.float32)
        t = np.clip((np.arange(H) - H * 0.58) / (H * 0.42), 0, 1) ** 1.6
        a = a * (1 - 0.7 * t)[:, None, None]
        im = Image.fromarray(a.astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
        d.rectangle((0, H - 10, W, H), fill=accent + (255,))
    elif name == "framed":
        m = 30
        tone = (14, 18, 24) if r["frame_tone"] == "dark" else (244, 245, 247)
        canvas = Image.new("RGB", (W, H), tone)
        canvas.paste(im.resize((W - 2 * m, H - 2 * m), Image.LANCZOS), (m, m))
        im = canvas; d = ImageDraw.Draw(im, "RGBA")
        d.rectangle((m, m, W - m, H - m), outline=accent + (255,), width=3)
    elif name == "side_bar":
        d.rectangle((0, 0, 24, H), fill=accent + (255,))
    elif name == "corner_cut":
        d.polygon([(0, 0), (260, 0), (0, 260)], fill=accent + (235,))
    return im

def _tag(im, r, category, accent):
    d = ImageDraw.Draw(im, "RGBA")
    if r["tag"] != "none":
        f = _font(34); txt = category.upper()
        x0, y0, x1, y1 = d.textbbox((0, 0), txt, font=f)
        pw, ph = x1 - x0 + 36, y1 - y0 + 24
        x = 46 if r["layout"] != "corner_cut" else 120
        y = 46 if r["tag"] == "chip_top" else H - ph - 54
        if r["layout"] == "corner_cut" and r["tag"] == "chip_top": y = 40
        d.rectangle((x, y, x + pw, y + ph), fill=accent + (245,))
        dark = sum(accent) > 560
        d.text((x + 18, y + 10 - y0), txt, font=f, fill=(15, 15, 15, 255) if dark else (255, 255, 255, 255))
    if r["mark"]:
        f = _font(26); t = "YCY NEWS"
        x0, y0, x1, y1 = d.textbbox((0, 0), t, font=f)
        px, py = W - (x1 - x0) - 48, H - (y1 - y0) - 52
        d.text((px + 2, py + 2), t, font=f, fill=(0, 0, 0, 130))
        d.text((px, py), t, font=f, fill=(255, 255, 255, 190))
    return im

def render(img, r, category, seed=None):
    rnd = random.Random(seed)
    _set_canvas(_canvas_for(img))
    small_source = img.width < W * 0.55 or img.height < H * 0.55
    base = _matte(img) if (r["layout"] == "blur_matte" or small_source) else _crop(img, r["crop"])
    if not (r["layout"] == "blur_matte" or small_source):
        base = base.filter(ImageFilter.UnsharpMask(radius=1.4, percent=65, threshold=2))   # restores the edge crispness lost when resizing
    a = np.asarray(base, dtype=np.float32) / 255
    a = _grade(a, GRADES[r["grade"]], r["intensity"])
    for fx in r["effects"]:
        a = _fx(a, fx, rnd)
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    accent = ACCENTS[r["accent"]]
    im = _layout(im, r, accent)
    im = _tag(im, r, category, accent)
    return im.convert("RGB")

def brand_card(keyword, category, rnd=None):
    _set_canvas(1600)
    rnd = rnd or random.Random()
    pals = [((14, 18, 24), (200, 16, 46)), ((10, 25, 47), (37, 99, 235)), ((20, 30, 28), (13, 148, 136)), ((30, 20, 10), (245, 158, 11)), ((25, 12, 40), (168, 85, 247))]
    c1, c2 = rnd.choice(pals)
    yy, xx = np.mgrid[0:H, 0:W]
    t = ((xx / W) * 0.6 + (yy / H) * 0.4)[..., None]
    a = np.array(c1) * (1 - t) + np.array(c2) * t * 0.9
    im = Image.fromarray(a.astype(np.uint8)); d = ImageDraw.Draw(im, "RGBA")
    for _ in range(5):
        x, y, s = rnd.randint(0, W), rnd.randint(0, H), rnd.randint(120, 420)
        d.ellipse((x - s, y - s, x + s, y + s), fill=(255, 255, 255, rnd.randint(6, 16)))
    f = _font(84); words = keyword.upper().split(); lines, cur = [], ""
    for w_ in words:
        if len(cur + " " + w_) > 18 and cur: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    y = H // 2 - len(lines) * 55
    for ln in lines[:3]:
        d.text((90, y), ln, font=f, fill=(255, 255, 255, 240)); y += 105
    d.rectangle((90, y + 10, 330, y + 18), fill=ACCENTS["red"] + (255,))
    r = {"tag": "chip_top", "layout": "full_bleed", "mark": True}
    return _tag(im, r, category, ACCENTS["red"])

# ---------------------------------------------------------------- QC neuron
def qc(im):
    a = np.asarray(im.resize((160, 90)), dtype=np.float32) / 255
    lum = a @ LUM
    if lum.mean() < 0.12 or lum.mean() > 0.9: return False, f"exposure {lum.mean():.2f}"
    if lum.std() < 0.06: return False, f"flat {lum.std():.2f}"
    return True, "ok"

def save(im, keyword, outdir="site_images"):
    now = utcnow()
    folder = os.path.join(outdir, now.strftime("%Y"), now.strftime("%m"))
    os.makedirs(folder, exist_ok=True)
    name = f"{slugify(keyword, 48)}-{now.strftime('%d%H%M')}-{sha(keyword + str(now), 5)}.jpg"
    path = os.path.join(folder, name)
    for q in (90, 87, 84, 80, 76):
        im.save(path, "JPEG", quality=q, optimize=True, progressive=True)
        if os.path.getsize(path) < 460_000:
            break
    return path

def process(cand, recipe, category, keyword, mem):
    """Render with QC; if QC fails, a safe recipe is tried, then a brand card."""
    for attempt, r in enumerate([recipe, dict(recipe, grade="natural", layout="bottom_fade", effects=["sharpen"], intensity=0.6)]):
        try:
            im = render(cand["img"], r, category, seed=random.randint(0, 99999))
            ok, why = qc(im)
            if ok:
                mem.d.setdefault("styles", []).append(f"{r['grade']}|{r['layout']}")
                mem.d["styles"] = mem.d["styles"][-20:]
                return im, r
            log(f"retoucher: QC failed ({why}), healing")
        except Exception as e:
            log("retoucher error:", e)
    im = brand_card(keyword, category)
    return im, {"grade": "brand_card", "layout": "card"}
