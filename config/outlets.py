"""
Outlet registry: RSS feed URLs + bias metadata.

`leaning` uses two independent axes since Indian political coverage
doesn't map cleanly onto a single left-right scale:
  - govt_stance: "pro_govt" | "opposition" | "center"
  - editorial_lean: "left" | "right" | "center"

These labels are a STARTING POINT based on commonly cited media-bias
observations (not a rigorous rating like AllSides/Ad Fontes, which don't
cover Indian outlets well). Treat this file as something to refine over
time, and always show it to the user as "as categorized in this project"
rather than an authoritative rating.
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
    # "Firstpost": feed URL currently broken/moved — re-check firstpost.com footer for updated link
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
    # "The Print": feed URL currently broken/moved — re-check theprint.in footer for updated link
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
