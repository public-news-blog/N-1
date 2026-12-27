"""NEURON - Transcript: reads what the video says (captions). Returns "" if YouTube gives none or blocks us."""
import os
from .util import log, clip

def fetch(video_id, limit=3500):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        kw = {}
        user, pw = os.getenv("YT_PROXY_USER"), os.getenv("YT_PROXY_PASS")
        if user and pw:                       # optional Webshare residential proxy
            from youtube_transcript_api.proxies import WebshareProxyConfig
            kw["proxy_config"] = WebshareProxyConfig(proxy_username=user, proxy_password=pw)
        data = YouTubeTranscriptApi(**kw).fetch(video_id, languages=["en", "en-US", "en-GB"])
        text = " ".join(s.text.replace("\n", " ") for s in data if not s.text.startswith("["))
        log(f"transcript: {len(text)} chars")
        return clip(text, limit)
    except Exception as e:
        log(f"transcript: not available ({type(e).__name__})")
        return ""
