"""THE BRAIN: wires all neurons together. Every neuron is isolated - if one fails, a fallback neuron takes over."""
import os, time, json, random, traceback
from . import config, llm, scout, trend, chief, research, writer, editor, council, visual, video, seo, gitio, panel
from .blogger import Blogger, AuthError
from .util import log, LOG, sha, utcnow, slugify

class Abort(Exception):
    pass

class Cortex:
    def __init__(self, mem, dry=False):
        self.mem, self.dry, self.blog = mem, dry, Blogger()

    # ---- synapse: run one neuron safely
    def fire(self, name, fn, *a, fallback=None, **kw):
        t = time.time()
        try:
            r = fn(*a, **kw)
            log(f"neuron[{name}] ok {time.time() - t:.1f}s")
            return r
        except AuthError:
            raise
        except Exception as e:
            log(f"neuron[{name}] FAILED {type(e).__name__}: {str(e)[:160]}")
            self.mem.event(f"{name} failed: {e}")
            if fallback is not None:
                try:
                    return fallback() if callable(fallback) else fallback
                except Exception as e2:
                    log(f"fallback of {name} failed too: {e2}")
            return None

    # ---- senses
    def sense(self):
        items = self.fire("scout-rss", scout.scout_rss, fallback=lambda: []) or []
        vids = self.fire("scout-video", scout.scout_videos, self.mem, fallback=lambda: []) or []
        terms = self.fire("scout-trends", scout.scout_trends, fallback=lambda: []) or []
        return self.fire("trend", trend.build_clusters, items + vids, terms, fallback=lambda: []) or []

    def plan(self, force=False):
        clusters = self.sense()
        dec = chief.decide(self.mem, clusters, force=force)
        log(f"chief: publish={dec.publish} reason={dec.reason}")
        return dec

    # ---- one full article
    def produce(self, cluster):
        log(f"=== producing: {cluster.keywords[:4]} | {len(cluster.publishers)} publishers | {cluster.category}")
        ev = self.fire("researcher", research.gather, cluster)
        if not ev:
            raise Abort("no evidence")
        facts = self.fire("analyst", research.factsheet, cluster, ev, fallback=lambda: research.basic_factsheet(cluster, ev))
        if not facts or not facts.get("confirmed"):
            raise Abort("no facts")
        wiki = self.fire("wiki-background", research.wiki_background, facts["keyword"])
        blob = research.evidence_blob(ev, facts, wiki)

        voice = writer.pick_voice(self.mem)
        art = None
        for attempt in range(2):
            art = self.fire("writer", writer.write_article, facts, voice, ev, wiki)
            if art:
                break
        if not art:
            raise Abort("writer failed")

        for rnd in range(3):                                     # critic <-> healer loop
            issues = editor.critique(art, blob)
            log(f"critic round {rnd + 1}: {[c for c, _ in issues]}")
            if not issues:
                break
            art = self.fire("healer", editor.heal, art, issues, blob, facts, fallback=lambda: art) or art
        art = self.fire("peer-review", editor.peer_review, art, facts, fallback=lambda: art) or art
        art, agreed = council.deliberate(art, blob, facts)       # every AI desk must approve
        if not agreed:
            raise Abort("the AI council did not reach unanimous approval")
        final = [c for c, _ in editor.critique(art, blob) if c in ("title_missing", "title_long", "ungrounded")]
        if final:
            art = editor.heal(art, editor.critique(art, blob), blob, facts)
        if editor.word_count(art) < 250 or len(art["sections"]) < 2 or not art["title"]:
            raise Abort(f"article too weak ({editor.word_count(art)} words)")

        # ---- visuals
        cand = self.fire("image-scout", visual.collect_candidates, cluster, self.mem) or \
            self.fire("openverse", visual.openverse_fallback, art["keyword"])
        if cand:
            recipe = self.fire("art-director", visual.direct, art["title"], art["category"], art["keyword"], cand["img"], self.mem,
                               fallback=lambda: visual.random_recipe(self.mem.d.get("styles", [])[-8:], bool(visual.GRIM.search(art["title"]))))
            res = self.fire("retoucher", visual.process, cand, recipe, art["category"], art["keyword"], self.mem)
        else:
            res = None
        if res:
            im, recipe = res
            credit, page = cand["credit"], cand.get("page", "")
            self.mem.d["used_images"].append(sha(cand["url"]))
        else:
            im, recipe = visual.brand_card(art["keyword"], art["category"]), {"grade": "brand_card", "layout": "card"}
            credit, page = "AI News Reporter graphic", ""
        path = visual.save(im, art["keyword"], "preview" if self.dry else "site_images")
        if self.dry:
            url = os.path.abspath(path)
        else:
            sha_ = gitio.push([path], f"image: {art['keyword'][:50]}")
            url = gitio.pick_live(*gitio.image_urls(path, sha_))
        image = {"url": url, "alt": art["title"], "credit": credit, "page": page, "w": im.width, "h": im.height}

        vid = self.fire("video-scout", video.pick, cluster, art["keyword"])
        posts = []
        if self.blog.ready:
            posts = self.fire("linker", self.blog.recent_posts, fallback=lambda: []) or []
        if len(posts) < 2:
            posts = [{"title": p["title"], "url": p["url"], "labels": [p.get("category")]} for p in self.mem.recent(60) if p.get("url")]
        links = seo.pick_internal_links(posts, art)
        labels = seo.labels_for(art, vid)
        art["labels"] = seo.topics_for(art)                  # schema keywords, not labels
        html = seo.render(art, image, vid, links, ev)

        if self.dry or not self.blog.ready:
            os.makedirs("preview", exist_ok=True)
            with open("preview/last_post.html", "w", encoding="utf-8") as f:
                f.write(f"<h1>{art['title']}</h1>\n{html}")
            log(f"DRY RUN: '{art['title']}' ({editor.word_count(art)} words, labels {labels}) saved to preview/")
            return
        post = self.blog.insert(art["title"], html, labels)
        chk = self.fire("verifier", self.blog.get, post["id"])
        log(f"verified status: {(chk or {}).get('status')}")
        self.mem.add_post({"title": art["title"], "url": post.get("url", ""), "keywords": cluster.keywords, "category": art["category"],
                           "voice": voice, "cluster": cluster.id, "style": f"{recipe.get('grade')}|{recipe.get('layout')}",
                           "sources": sorted(cluster.publishers)[:8], "video": bool(vid), "manual": config.manual_run()})
        self.mem.d["seen"] += [sha(i.link) for i in cluster.items if i.link]
        self.mem.save()                                          # never lose the record of a published post
        gitio.push(["data/memory.json"], "brain: memory after publish")
        if os.getenv("BLOGGER_SESSION"):                        # search description + robots tags
            self.fire("panel", panel.apply, post["id"], art["lead"])

    # ---- the whole run
    def run(self, posts=1, force=False, skip_gate=True):
        self.mem.d["stats"]["runs"] += 1
        if not llm.available():
            log("Ollama is not reachable - nothing written this run (will retry on next heartbeat)")
            self.mem.event("ollama unavailable")
            return 0
        clusters = self.sense()
        tried, done = set(), 0
        for _ in range(max(1, posts)):
            dec = chief.decide(self.mem, [c for c in clusters if c.id not in tried], force=force, skip_gate=skip_gate, dry=self.dry)
            if not dec.publish:
                log("chief:", dec.reason)
                break
            ok = False
            for c in dec.candidates[:3]:
                tried.add(c.id)
                try:
                    self.produce(c)
                    ok = True
                    done += 1
                    break
                except AuthError as e:
                    log("AUTH ERROR - check CLIENT_ID / CLIENT_SECRET / REFRESH_TOKEN:", e)
                    self.mem.event(f"auth error: {e}")
                    return done
                except Exception as e:
                    log(f"story abandoned ({type(e).__name__}): {e}")
                    log(traceback.format_exc()[-600:])
                    self.mem.mark_failed(c.id)
            if not ok:
                break
        return done

def write_summary():
    p = os.getenv("GITHUB_STEP_SUMMARY")
    if p:
        try:
            with open(p, "a", encoding="utf-8") as f:
                f.write("### AI News Reporter log\n```\n" + "\n".join(LOG[-60:]) + "\n```\n")
        except Exception:
            pass
