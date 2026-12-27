"""Local AI picture team (no paid API, no GPU, no copied photos) + linked sources. Switched on from main.py."""
import gc, time
import requests
from PIL import Image, ImageFilter
from . import config, llm, research, seo, visual
from .util import log, sha

MODEL = "Lykon/dreamshaper-8-lcm"          # open model, downloaded once per run and executed on the runner itself
CREDIT = "AI-generated illustration, not a real photo"
STYLE = "professional editorial news illustration, photorealistic, natural light, sharp focus, detailed, wide shot"
NEGATIVE = ("text, letters, words, caption, logo, watermark, flag with writing, close-up face, portrait, "
            "deformed hands, extra limbs, blood, gore, dead body, blurry, low quality")

def _scene(headlines):
    """Art director writes the scene; a second AI checks it. Returns an English image prompt."""
    feedback = ""
    for _ in range(2):
        j = llm.chat_json(
            "You are the art director of a news site. Describe ONE picture that fits this story.\n"
            f"Headlines: {headlines}\n"
            "Rules: at most 35 words; show places, objects or symbols of the topic; no real person, no names, "
            f"no brand, no logo, no written text, nothing violent. {feedback}\n"
            'Return JSON {"scene": "..."}', model=config.FAST_MODEL, temperature=0.7, max_tokens=150)
        scene = str(j.get("scene", "")).strip() if isinstance(j, dict) else ""
        if not scene:
            continue
        v = llm.chat_json(
            f"Headlines: {headlines}\nPicture idea: {scene}\n"
            "Is the idea clearly related to the story AND free of real people, names, logos and written text?\n"
            'Return JSON {"ok": true or false, "reason": "..."}', model=config.REVIEW_MODEL, temperature=0.1, max_tokens=120)
        if isinstance(v, dict) and v.get("ok") is True:
            return scene
        feedback = f"The last idea was rejected: {v.get('reason', '') if isinstance(v, dict) else ''}"
    return ""

def _free_ollama():
    """Unload the text models so the picture model has enough memory."""
    for m in (config.FAST_MODEL, config.WRITER_MODEL, config.REVIEW_MODEL):
        try:
            requests.post(config.OLLAMA_HOST + "/api/generate", json={"model": m, "keep_alive": 0}, timeout=60)
        except Exception:
            pass
    time.sleep(3)

def _paint(prompt, tries=2):
    import torch
    from diffusers import AutoPipelineForText2Image
    pipe = AutoPipelineForText2Image.from_pretrained(MODEL, torch_dtype=torch.float32)
    try:
        shots = [pipe(prompt=prompt, negative_prompt=NEGATIVE, width=768, height=432,
                      num_inference_steps=8, guidance_scale=2.0).images[0] for _ in range(tries)]
    finally:
        del pipe
        gc.collect()
    best = max(shots, key=visual._sharpness)          # quality inspector keeps the sharper picture
    big = best.convert("RGB").resize((1600, 900), Image.LANCZOS)
    return big.filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=2))

def candidate(cluster, mem):
    headlines = " | ".join(i.title for i in cluster.items[:4])
    scene = _scene(headlines)
    if not scene:
        log("picture-team: no approved idea, using the graphic card")
        return None
    log("picture-team: painting:", scene)
    _free_ollama()
    im = _paint(f"{scene}, {STYLE}")
    return {"img": im, "url": f"local-ai:{sha(scene + str(time.time()))}", "credit": CREDIT, "page": "", "score": 1}

def _recipe(*args, **kwargs):
    return {"grade": "natural", "layout": "full_bleed", "crop": "center", "effects": [], "intensity": 0.4,
            "accent": "red", "tag": "none", "mark": True, "frame_tone": "dark", "source": "fixed"}

def install():
    visual.collect_candidates = candidate
    visual.openverse_fallback = lambda keyword: None   # never take pictures from other sites
    visual.direct = _recipe

    gather, render = research.gather, seo.render

    def gather_with_links(cluster, *a, **kw):
        ev = gather(cluster, *a, **kw)
        links = {(i.publisher, i.title): i.link for i in cluster.items}
        for e in ev:
            e["link"] = links.get((e["publisher"], e["title"]), "")
        return ev

    def render_with_links(art, image, video, links, evidence):
        html = render(art, image, video, links, evidence)
        for e in evidence:
            if str(e.get("link", "")).startswith("http"):
                old = f'<li>{seo.esc(e["publisher"])}: {seo.esc(seo.clip(e["title"], 110))}</li>'
                new = (f'<li>{seo.esc(e["publisher"])}: <a href="{seo.esc(e["link"])}" rel="noopener" target="_blank">'
                       f'{seo.esc(seo.clip(e["title"], 110))}</a></li>')
                html = html.replace(old, new)
        return html

    research.gather, seo.render = gather_with_links, render_with_links
