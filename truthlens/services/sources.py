"""Outside sources that claims are compared with.

Each search function returns a list of evidence items or raises Unavailable.
An item: {source, publisher, title, url, date, kind, rating, text}
kind is one of: rating (a published fact-check verdict), factcheck, outlet, reference.
"""
import re
from email.utils import parsedate_to_datetime
from urllib.parse import quote
from xml.etree import ElementTree

import requests

from .errors import Unavailable
from .language import keywords, split_sentences

FACT_CHECKERS = {
    "snopes.com": "Snopes", "politifact.com": "PolitiFact", "factcheck.org": "FactCheck.org",
    "fullfact.org": "Full Fact", "altnews.in": "Alt News", "boomlive.in": "BOOM",
    "factcheck.afp.com": "AFP Fact Check", "africacheck.org": "Africa Check", "leadstories.com": "Lead Stories",
}
TRUSTED = {
    "reuters.com": "Reuters", "apnews.com": "Associated Press", "bbc.com": "BBC", "bbc.co.uk": "BBC",
    "thehindu.com": "The Hindu", "indianexpress.com": "The Indian Express", "npr.org": "NPR",
    "theguardian.com": "The Guardian", "dw.com": "DW", "aljazeera.com": "Al Jazeera", "nature.com": "Nature",
    "who.int": "World Health Organization", "nasa.gov": "NASA", "pib.gov.in": "Press Information Bureau",
}
SATIRE = {"theonion.com": "The Onion", "babylonbee.com": "The Babylon Bee", "fakingnews.com": "Faking News",
          "newsthump.com": "NewsThump", "thebeaverton.com": "The Beaverton", "clickhole.com": "ClickHole",
          "waterfordwhispersnews.com": "Waterford Whispers News"}
HEADERS = {"User-Agent": "TruthLens/1.0 (claim lookup)"}
TIMEOUT = 8


def match_domain(host, table):
    host = (host or "").lower()
    return next((name for domain, name in table.items() if host == domain or host.endswith("." + domain)), None)


def _get(url, params, name):
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise Unavailable(f"{name} could not be reached.") from exc
    if resp.status_code != 200:
        raise Unavailable(f"{name} answered with error {resp.status_code}.")
    return resp


def query_terms(claim, count=8):
    """The words most worth searching for, in their original form and order."""
    seen, out = set(), []
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", claim):
        stem = keywords(token)
        if stem and stem[0] not in seen:
            seen.add(stem[0])
            out.append(token)
    return " ".join(out[:count])


# ---------------------------------------------------------------- published ratings

# Checked in this order: "mostly false" and "not true" must not read as true.
MIXED = re.compile(r"half|mixture|mixed|partly|partially|missing context|lacks context|needs context|unproven|"
                   r"exaggerat|out of context|mostly true", re.I)
FALSE = re.compile(r"false|fake|incorrect|pants on fire|not true|untrue|hoax|misleading|fabricated|altered|"
                   r"debunked|no evidence|baseless|scam|wrong|manipulated|doctored|ai[- ]generated|satire", re.I)
TRUE = re.compile(r"\b(true|correct|accurate|legit|verified|confirmed)\b", re.I)


def read_rating(text):
    if MIXED.search(text or ""):
        return "mixed"
    if FALSE.search(text or ""):
        return "false"
    return "true" if TRUE.search(text or "") else None


def google_factcheck(claim, api_key):
    if not api_key:
        raise Unavailable("No API key is set. Add GOOGLE_FACTCHECK_API_KEY to the .env file.")
    data = _get("https://factchecktools.googleapis.com/v1alpha1/claims:search",
                {"query": query_terms(claim), "languageCode": "en", "pageSize": 8, "key": api_key},
                "Google Fact Check").json()
    items = []
    for entry in data.get("claims", []):
        for review in entry.get("claimReview", [])[:1]:
            if not str(review.get("url", "")).startswith(("http://", "https://")):
                continue
            items.append({
                "source": "Google Fact Check", "publisher": review.get("publisher", {}).get("name") or "Fact-checker",
                "title": review.get("title") or entry.get("text", ""), "url": review["url"],
                "date": (review.get("reviewDate") or "")[:10], "kind": "rating",
                "rating": review.get("textualRating", ""), "text": entry.get("text", ""),
            })
    return items


# ---------------------------------------------------------------- news search

def google_news(claim, enabled=True):
    """Fact-checkers and established outlets only, through the Google News feed."""
    if not enabled:
        raise Unavailable("Google News search is turned off in the settings.")
    terms = query_terms(claim)
    items, seen, failures = [], set(), 0
    for table, kind in ((FACT_CHECKERS, "factcheck"), (TRUSTED, "outlet")):
        sites = " OR ".join(f"site:{d}" for d in table)
        try:
            resp = _get("https://news.google.com/rss/search",
                        {"q": f"{terms} ({sites})", "hl": "en-US", "gl": "US", "ceid": "US:en"}, "Google News")
            root = ElementTree.fromstring(resp.content)
        except (Unavailable, ElementTree.ParseError):
            failures += 1
            continue
        for node in root.iter("item"):
            source = node.find("source")
            host = re.sub(r"^https?://", "", source.get("url", "") if source is not None else "").split("/")[0]
            publisher = match_domain(host, table)
            title, link = node.findtext("title") or "", node.findtext("link") or ""
            if source is not None and source.text and title.endswith(" - " + source.text):
                title = title[: -len(source.text) - 3]
            if not publisher or not link.startswith("https://") or title in seen:
                continue
            seen.add(title)
            try:
                date = parsedate_to_datetime(node.findtext("pubDate")).date().isoformat()
            except (TypeError, ValueError):
                date = ""
            items.append({"source": "Google News", "publisher": publisher, "title": title, "url": link,
                          "date": date, "kind": kind, "rating": "", "text": title})
            if sum(i["kind"] == kind for i in items) >= 12:
                break
    if failures == 2:
        raise Unavailable("Google News could not be reached.")
    return items


# ---------------------------------------------------------------- reference

def wikipedia(claim, _unused=None):
    """Introductions of the best matching Wikipedia articles, one item per article."""
    api = "https://en.wikipedia.org/w/api.php"
    data = _get(api, {"action": "query", "generator": "search", "gsrsearch": query_terms(claim), "gsrlimit": 4,
                      "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": "max", "format": "json"},
                "Wikipedia").json()
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    want = set(keywords(claim))
    items = []
    for page in pages:
        sentences = split_sentences(page.get("extract", ""))[:15]
        if not sentences:
            continue
        # Compare the claim with the sentence that shares the most words with it.
        best = max(sentences, key=lambda s: len(want & set(keywords(s))))
        items.append({"source": "Wikipedia", "publisher": "Wikipedia", "title": page["title"],
                      "url": "https://en.wikipedia.org/wiki/" + quote(page["title"].replace(" ", "_")),
                      "date": "", "kind": "reference", "rating": "", "text": best[:600]})
    return items
