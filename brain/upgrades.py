"""Linked sources. Switched on from main.py."""
from . import research, seo

def install():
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
