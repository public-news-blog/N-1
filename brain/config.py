"""AI News Reporter Brain - central configuration. Everything here is pre-filled; edit only if you want to."""
import os
from zoneinfo import ZoneInfo

def _i(k, d):
    try:
        return int(os.getenv(k, d))
    except Exception:
        return d

SITE_NAME = "AI News Reporter"
SITE_URL = os.getenv("SITE_URL", "")      # your blog address, e.g. https://yourblog.blogspot.com (no trailing slash)
LOGO_URL = os.getenv("LOGO_URL", "")      # optional: direct link to your logo image
REPO = os.getenv("GITHUB_REPOSITORY", "")
BRANCH = os.getenv("GITHUB_REF_NAME", "main") or "main"

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
FAST_MODEL = os.getenv("FAST_MODEL", "qwen2.5:3b-instruct")      # scout/analyst/critic/art-director
WRITER_MODEL = os.getenv("WRITER_MODEL", "qwen2.5:7b-instruct")  # article writer
REVIEW_MODEL = os.getenv("REVIEW_MODEL", "llama3.2:3b")          # second AI family: reviews the writer's work
COUNCIL_ROUNDS = _i("COUNCIL_ROUNDS", 3)                         # max repair rounds before a story is dropped

# Posts per day. A "day" is the full 24 hours of US Eastern time.
TIMEZONE = ZoneInfo("America/New_York")
SCHEDULE = [("2027-01-01", 4), ("2027-02-01", 6), ("2027-04-01", 8), ("2027-07-01", 10),
            ("2027-10-01", 12), ("2028-01-01", 15), ("2028-07-01", 18), ("2029-01-01", 20)]
# share of posts per hour (ET): night 1, US daytime/evening 3, late evening 2
HOUR_WEIGHTS = [1] * 6 + [3] * 16 + [2] * 2

def manual_run():
    """True when a person pressed Run workflow (the watchdog marks its own runs with auto=true)."""
    return os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.getenv("AUTO_RUN") != "true"

def daily_quota(day):
    """day: 'YYYY-MM-DD'"""
    n = 4                                   # until December 2026
    for start, k in SCHEDULE:
        if day >= start:
            n = k
    return n

def slots(quota):
    """Publishing times as minutes after midnight ET, denser when US readers are awake."""
    total, out, hour, before = sum(HOUR_WEIGHTS), [], 0, 0
    for n in range(quota):
        target = (n + 0.5) * total / quota
        while before + HOUR_WEIGHTS[hour] < target:
            before += HOUR_WEIGHTS[hour]
            hour += 1
        out.append(int(60 * (hour + (target - before) / HOUR_WEIGHTS[hour])))
    return out

MIN_SOURCES = _i("MIN_SOURCES", 3)       # a story must appear in this many different publishers
MAX_AGE_HOURS = _i("MAX_AGE_HOURS", 24)

# Site sections (they must match the menu labels in the theme)
CATEGORIES = ["AI", "World", "Politics", "Business", "Technology", "Science", "Sports", "Health",
              "Fact Check", "Entertainment", "Environment", "Education", "Crime", "History", "Future"]

# (publisher, feed url, default category) - one publisher counts ONCE per story, however many feeds it has
RSS_FEEDS = [
    ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml", "World"),
    ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml", "Business"),
    ("BBC", "https://feeds.bbci.co.uk/news/technology/rss.xml", "Technology"),
    ("BBC", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "Science"),
    ("BBC", "https://feeds.bbci.co.uk/news/health/rss.xml", "Health"),
    ("BBC", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml", "Entertainment"),
    ("BBC", "https://feeds.bbci.co.uk/sport/rss.xml", "Sports"),
    ("BBC", "https://feeds.bbci.co.uk/news/politics/rss.xml", "Politics"),
    ("The Guardian", "https://www.theguardian.com/world/rss", "World"),
    ("The Guardian", "https://www.theguardian.com/business/rss", "Business"),
    ("The Guardian", "https://www.theguardian.com/technology/rss", "Technology"),
    ("The Guardian", "https://www.theguardian.com/science/rss", "Science"),
    ("The Guardian", "https://www.theguardian.com/environment/rss", "Environment"),
    ("The Guardian", "https://www.theguardian.com/sport/rss", "Sports"),
    ("NPR", "https://feeds.npr.org/1004/rss.xml", "World"),
    ("NPR", "https://feeds.npr.org/1006/rss.xml", "Business"),
    ("NPR", "https://feeds.npr.org/1019/rss.xml", "Technology"),
    ("NPR", "https://feeds.npr.org/1128/rss.xml", "Health"),
    ("NPR", "https://feeds.npr.org/1014/rss.xml", "Politics"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "World"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", "Business"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml", "Technology"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml", "Science"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml", "Health"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml", "Politics"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Sports.xml", "Sports"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "World"),
    ("CNN", "http://rss.cnn.com/rss/edition.rss", "World"),
    ("CNN", "http://rss.cnn.com/rss/edition_world.rss", "World"),
    ("CNN", "http://rss.cnn.com/rss/edition_technology.rss", "Technology"),
    ("CNN", "http://rss.cnn.com/rss/money_news_international.rss", "Business"),
    ("Sky News", "https://feeds.skynews.com/feeds/rss/world.xml", "World"),
    ("Sky News", "https://feeds.skynews.com/feeds/rss/business.xml", "Business"),
    ("Sky News", "https://feeds.skynews.com/feeds/rss/technology.xml", "Technology"),
    ("Sky News", "https://feeds.skynews.com/feeds/rss/politics.xml", "Politics"),
    ("DW", "https://rss.dw.com/rdf/rss-en-all", "World"),
    ("France 24", "https://www.france24.com/en/rss", "World"),
    ("ABC News", "https://abcnews.go.com/abcnews/internationalheadlines", "World"),
    ("ABC News", "https://abcnews.go.com/abcnews/topstories", "World"),
    ("ABC News", "https://abcnews.go.com/abcnews/technologyheadlines", "Technology"),
    ("CBS News", "https://www.cbsnews.com/latest/rss/world", "World"),
    ("CBS News", "https://www.cbsnews.com/latest/rss/main", "World"),
    ("NBC News", "http://feeds.nbcnews.com/nbcnews/public/world", "World"),
    ("NBC News", "http://feeds.nbcnews.com/nbcnews/public/news", "World"),
    ("The Independent", "https://www.independent.co.uk/news/world/rss", "World"),
    ("Washington Post", "https://feeds.washingtonpost.com/rss/world", "World"),
    ("Politico", "https://rss.politico.com/politics-news.xml", "Politics"),
    ("Euronews", "https://www.euronews.com/rss?format=mrss&level=theme&name=news", "World"),
    ("Times of India", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms", "World"),
    ("Hindustan Times", "https://www.hindustantimes.com/feeds/rss/world-news/rssfeed.xml", "World"),
    ("The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss", "World"),
    ("Straits Times", "https://www.straitstimes.com/news/world/rss.xml", "World"),
    ("CNA", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511", "World"),
    ("Japan Times", "https://www.japantimes.co.jp/feed/", "World"),
    ("SCMP", "https://www.scmp.com/rss/91/feed", "World"),
    ("TechCrunch", "https://techcrunch.com/feed/", "Technology"),
    ("The Verge", "https://www.theverge.com/rss/index.xml", "Technology"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "Technology"),
    ("Wired", "https://www.wired.com/feed/rss", "Technology"),
    ("Engadget", "https://www.engadget.com/rss.xml", "Technology"),
    ("CNET", "https://www.cnet.com/rss/news/", "Technology"),
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html", "Business"),
    ("CNBC", "https://www.cnbc.com/id/100727362/device/rss/rss.html", "World"),
    ("MarketWatch", "http://feeds.marketwatch.com/marketwatch/topstories/", "Markets"),
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex", "Finance"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", "Crypto"),
    ("Cointelegraph", "https://cointelegraph.com/rss", "Crypto"),
    ("ESPN", "https://www.espn.com/espn/rss/news", "Sports"),
    ("Sky Sports", "https://www.skysports.com/rss/12040", "Sports"),
    ("CBS Sports", "https://www.cbssports.com/rss/headlines/", "Sports"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/all.xml", "Science"),
    ("NASA", "https://www.nasa.gov/rss/dyn/breaking_news.rss", "Science"),
    ("Space.com", "https://www.space.com/feeds/all", "Science"),
    ("Phys.org", "https://phys.org/rss-feed/", "Science"),
    ("STAT News", "https://www.statnews.com/feed/", "Health"),
    ("WHO", "https://www.who.int/rss-feeds/news-english.xml", "Health"),
    ("Variety", "https://variety.com/feed/", "Entertainment"),
    ("Hollywood Reporter", "https://www.hollywoodreporter.com/feed/", "Entertainment"),
    ("Deadline", "https://deadline.com/feed/", "Movies"),
    ("Mongabay", "https://news.mongabay.com/feed/", "Environment"),
    ("Electrek", "https://electrek.co/feed/", "Automotive"),
    ("Motor1", "https://www.motor1.com/rss/articles/all/", "Automotive"),
    ("Skift", "https://skift.com/feed/", "Travel"),
    ("OilPrice", "https://oilprice.com/rss/main", "Energy"),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/", "Security"),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/", "Security"),
    ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews", "Security"),
    ("Inside Higher Ed", "https://www.insidehighered.com/rss.xml", "Education"),
]

RSS_FEEDS += [
    ("The Guardian", "https://www.theguardian.com/politics/rss", "Politics"),
    ("The Hill", "https://thehill.com/feed/", "Politics"),
    ("NBC News", "http://feeds.nbcnews.com/nbcnews/public/politics", "Politics"),
]

RSS_FEEDS += [
    ("TechCrunch", "https://techcrunch.com/category/artificial-intelligence/feed/", "AI"),
    ("The Verge", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "AI"),
    ("The Guardian", "https://www.theguardian.com/technology/artificialintelligenceai/rss", "AI"),
    ("Full Fact", "https://fullfact.org/feed/all/", "Fact Check"),
    ("Snopes", "https://www.snopes.com/feed/", "Fact Check"),
    ("PolitiFact", "https://www.politifact.com/rss/all/", "Fact Check"),
    ("The Guardian", "https://www.theguardian.com/education/rss", "Education"),
    ("NPR", "https://feeds.npr.org/1013/rss.xml", "Education"),
    ("BBC", "https://feeds.bbci.co.uk/news/education/rss.xml", "Education"),
]

RSS_FEEDS += [
    ("The Guardian", "https://www.theguardian.com/uk/ukcrime/rss", "Crime"),
    ("The Guardian", "https://www.theguardian.com/us-news/us-crime/rss", "Crime"),
    ("The Independent", "https://www.independent.co.uk/news/uk/crime/rss", "Crime"),
    ("CBS News", "https://www.cbsnews.com/latest/rss/crime", "Crime"),
    ("The Guardian", "https://www.theguardian.com/science/archaeology/rss", "History"),
    ("Smithsonian", "https://www.smithsonianmag.com/rss/history/", "History"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/fossils_ruins.xml", "History"),
    ("Phys.org", "https://phys.org/rss-feed/science-news/archaeology-fossils/", "History"),
    ("MIT Technology Review", "https://www.technologyreview.com/feed/", "Future"),
    ("SingularityHub", "https://singularityhub.com/feed/", "Future"),
    ("Futurism", "https://futurism.com/feed", "Future"),
]

RSS_FEEDS += [
    ('BBC', 'https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml', 'World'),
    ('BBC', 'https://feeds.bbci.co.uk/news/world/asia/rss.xml', 'World'),
    ('The Guardian', 'https://www.theguardian.com/us-news/rss', 'World'),
    ('New York Times', 'https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml', 'World'),
    ('Washington Post', 'https://feeds.washingtonpost.com/rss/politics', 'Politics'),
    ('Washington Post', 'https://feeds.washingtonpost.com/rss/business/technology', 'Technology'),
    ('NPR', 'https://feeds.npr.org/1001/rss.xml', 'World'),
    ('PBS NewsHour', 'https://www.pbs.org/newshour/feeds/rss/headlines', 'World'),
    ('Axios', 'https://api.axios.com/feed/', 'World'),
    ('Time', 'https://time.com/feed/', 'World'),
    ('Newsweek', 'https://www.newsweek.com/rss', 'World'),
    ('Fox News', 'https://moxie.foxnews.com/google-publisher/latest.xml', 'World'),
    ('Fox News', 'https://moxie.foxnews.com/google-publisher/politics.xml', 'Politics'),
    ('CBC', 'https://www.cbc.ca/webfeed/rss/rss-world', 'World'),
    ('ABC Australia', 'https://www.abc.net.au/news/feed/51120/rss.xml', 'World'),
    ('Indian Express', 'https://indianexpress.com/section/world/feed/', 'World'),
    ('NDTV', 'https://feeds.feedburner.com/ndtvnews-world-news', 'World'),
    ('Dawn', 'https://www.dawn.com/feeds/world', 'World'),
    ('The Daily Star', 'https://www.thedailystar.net/news/world/rss.xml', 'World'),
    ('Middle East Eye', 'https://www.middleeasteye.net/rss', 'World'),
    ('UN News', 'https://news.un.org/feed/subscribe/en/news/all/rss.xml', 'World'),
    ('Business Insider', 'https://www.businessinsider.com/rss', 'Business'),
    ('Fortune', 'https://fortune.com/feed/', 'Business'),
    ('Forbes', 'https://www.forbes.com/business/feed/', 'Business'),
    ('VentureBeat', 'https://venturebeat.com/category/ai/feed/', 'AI'),
    ('Wired', 'https://www.wired.com/feed/tag/ai/latest/rss', 'AI'),
    ('ZDNet', 'https://www.zdnet.com/news/rss.xml', 'Technology'),
    ('9to5Mac', 'https://9to5mac.com/feed/', 'Technology'),
    ('Android Authority', 'https://www.androidauthority.com/feed/', 'Technology'),
    ('BBC', 'https://feeds.bbci.co.uk/sport/football/rss.xml', 'Sports'),
    ('The Guardian', 'https://www.theguardian.com/football/rss', 'Sports'),
    ('ESPN', 'https://www.espn.com/espn/rss/soccer/news', 'Sports'),
    ('ESPNcricinfo', 'https://www.espncricinfo.com/rss/content/story/feeds/0.xml', 'Sports'),
    ('Medical Xpress', 'https://medicalxpress.com/rss-feed/', 'Health'),
    ('Live Science', 'https://www.livescience.com/feeds/all', 'Science'),
    ('New Scientist', 'https://www.newscientist.com/feed/home/', 'Science'),
    ('Nature', 'https://www.nature.com/nature.rss', 'Science'),
    ('Variety', 'https://variety.com/v/film/feed/', 'Entertainment'),
    ('Rolling Stone', 'https://www.rollingstone.com/feed/', 'Entertainment'),
    ('Carbon Brief', 'https://www.carbonbrief.org/feed/', 'Environment'),
]

# Other feed labels are filed under one of the sections. None = that feed is skipped.
CATEGORY_MAP = {
    "Security": "Technology", "Automotive": "Technology",
    "Economy": "Business", "Finance": "Business", "Markets": "Business", "Crypto": "Business", "Banking": "Business",
    "Real Estate": "Business", "Agriculture": "Business", "Energy": "Business",
    "Weather": "Environment", "Movies": "Entertainment", "Lifestyle": None, "Travel": None,
}
RSS_FEEDS = [(p_, u_, CATEGORY_MAP.get(c_, c_)) for p_, u_, c_ in RSS_FEEDS if CATEGORY_MAP.get(c_, c_) in CATEGORIES]

# YouTube channels by @handle. Channel IDs are resolved automatically and cached in data/memory.json.
YOUTUBE_CHANNELS = [
    "@BBCNews", "@aljazeeraenglish", "@SkyNews", "@dwnews", "@FRANCE24English", "@WION",
    "@Reuters", "@AssociatedPress", "@BloombergTelevision", "@CNBCtelevision", "@NBCNews",
    "@ABCNews", "@CBSNews", "@CNN", "@guardiannews", "@TheVerge", "@mkbhd", "@TechCrunch",
    "@TED", "@NASA", "@Vox", "@johnnyharris", "@cnaglobal", "@euronews", "@ESPN", "@SkySportsFootball",
    "@MSNBC", "@FoxNews", "@PBSNewsHour", "@Channel4News", "@itvnews", "@CBCNews", "@abcnewsaustralia", "@ndtv", "@IndiaToday", "@Firstpost", "@TRTWorld", "@business", "@markets", "@YahooFinance", "@FinancialTimes", "@wsj", "@nytimes", "@washingtonpost", "@TheEconomist", "@axios", "@politico", "@WIRED", "@Engadget", "@CNET", "@twominutepapers", "@NatGeo", "@Veritasium", "@kurzgesagt", "@NASASpaceflight", "@WHO", "@Variety", "@THR", "@CBSSports", "@FOXSports", "@NBA", "@NFL", "@ICC",
]

# Extra "what is trending right now" signal (not used as article sources)
TREND_FEEDS = [
    "https://trends.google.com/trending/rss?geo=US",
    "https://trends.google.com/trending/rss?geo=GB",
    "https://trends.google.com/trending/rss?geo=IN",
    "https://trends.google.com/trending/rss?geo=CA",
    "https://trends.google.com/trending/rss?geo=AU",
    "https://trends.google.com/trending/rss?geo=BD",
]
