"""
Outlet registry: RSS feed URLs + bias metadata + Reddit community metadata.

`leaning` uses two independent axes since Indian and global political coverage
don't map cleanly onto a single left-right scale:
  - govt_stance: "pro_govt" | "opposition" | "center" | "mixed_community" | "unknown"
  - editorial_lean: "left" | "right" | "center" | "community" | "unknown"

These labels are a STARTING POINT based on commonly cited media-bias
observations (not an authoritative rating). Always surface them to the user
as "project reference categorization" rather than absolute fact.
"""

OUTLETS = {
    "The Hindu": {
        "rss": "https://www.thehindu.com/news/national/feeder/default.rss",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
    "Indian Express": {
        "rss": "https://indianexpress.com/section/india/feed/",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
    "Times of India": {
        "rss": "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
    "NDTV": {
        "rss": "https://feeds.feedburner.com/ndtvnews-india-news",
        "govt_stance": "opposition",
        "editorial_lean": "center",
    },
    "Hindustan Times": {
        "rss": "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
    "News18": {
        "rss": "https://www.news18.com/rss/india.xml",
        "govt_stance": "pro_govt",
        "editorial_lean": "right",
    },
    "India Today": {
        "rss": "https://www.indiatoday.in/rss/1206514",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
    "Scroll.in": {
        "rss": "https://feeds.feedburner.com/ScrollinArticles.rss",
        "govt_stance": "opposition",
        "editorial_lean": "left",
    },
    "The Wire": {
        "rss": "https://thewire.in/feed/",
        "govt_stance": "opposition",
        "editorial_lean": "left",
    },
    "OpIndia": {
        "rss": "https://www.opindia.com/feed/",
        "govt_stance": "pro_govt",
        "editorial_lean": "right",
    },
    "Livemint": {
        "rss": "https://www.livemint.com/rss/news",
        "govt_stance": "center",
        "editorial_lean": "center",
    },
}

# Additional outlets commonly returned by Google News search (no direct RSS needed)
ADDITIONAL_OUTLET_BIAS = {
    "BBC": {"govt_stance": "center", "editorial_lean": "center"},
    "Reuters": {"govt_stance": "center", "editorial_lean": "center"},
    "Associated Press": {"govt_stance": "center", "editorial_lean": "center"},
    "AP News": {"govt_stance": "center", "editorial_lean": "center"},
    "Al Jazeera": {"govt_stance": "center", "editorial_lean": "left"},
    "The Guardian": {"govt_stance": "center", "editorial_lean": "left"},
    "Fox News": {"govt_stance": "center", "editorial_lean": "right"},
    "CNN": {"govt_stance": "center", "editorial_lean": "left"},
    "Bloomberg": {"govt_stance": "center", "editorial_lean": "center"},
    "ANI": {"govt_stance": "pro_govt", "editorial_lean": "center"},
    "PTI": {"govt_stance": "center", "editorial_lean": "center"},
    "Economic Times": {"govt_stance": "center", "editorial_lean": "center"},
    "Business Standard": {"govt_stance": "center", "editorial_lean": "center"},
    "Deccan Herald": {"govt_stance": "center", "editorial_lean": "center"},
    "The Quint": {"govt_stance": "opposition", "editorial_lean": "left"},
    "The Print": {"govt_stance": "center", "editorial_lean": "center"},
    "ThePrint": {"govt_stance": "center", "editorial_lean": "center"},
    "Swarajya": {"govt_stance": "pro_govt", "editorial_lean": "right"},
    "Republic": {"govt_stance": "pro_govt", "editorial_lean": "right"},
    "WION": {"govt_stance": "pro_govt", "editorial_lean": "right"},
}


def match_outlet_bias(source_name: str, platform: str = "news") -> dict:
    """
    Match a source name to our reference bias registry.
    Reddit discussions are tagged distinctly as community discussions.
    """
    if platform == "reddit":
        return {"govt_stance": "mixed_community", "editorial_lean": "community"}

    lower_src = (source_name or "").lower()
    if not lower_src:
        return {"govt_stance": "unknown", "editorial_lean": "unknown"}

    for registry in (OUTLETS, ADDITIONAL_OUTLET_BIAS):
        for outlet_name, meta in registry.items():
            lower_outlet = outlet_name.lower()
            if lower_outlet in lower_src or lower_src in lower_outlet:
                return {
                    "govt_stance": meta["govt_stance"],
                    "editorial_lean": meta["editorial_lean"],
                }

    return {"govt_stance": "unknown", "editorial_lean": "unknown"}
