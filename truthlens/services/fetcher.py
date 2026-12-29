"""Fetch an article from a user-supplied address without exposing the local network."""
import ipaddress
import re
from urllib.parse import urlparse

import urllib3
from bs4 import BeautifulSoup
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from .errors import AnalysisError

MAX_BYTES = 3 * 2**20
USER_AGENT = "TruthLens/1.0 (article reader)"


class BlockedAddress(Exception):
    pass


def is_public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


class _Guard:
    """Checks the address actually connected to, before any request is sent.

    Checking the socket rather than the host name also covers redirects and
    names that resolve differently the second time.
    """

    def _new_conn(self):
        if self.port not in (80, 443):
            raise BlockedAddress
        sock = super()._new_conn()
        if not is_public(sock.getpeername()[0]):
            sock.close()
            raise BlockedAddress
        return sock


class _GuardedHTTP(_Guard, HTTPConnection):
    pass


class _GuardedHTTPS(_Guard, HTTPSConnection):
    pass


class _PoolHTTP(HTTPConnectionPool):
    ConnectionCls = _GuardedHTTP


class _PoolHTTPS(HTTPSConnectionPool):
    ConnectionCls = _GuardedHTTPS


def _manager():
    pool = urllib3.PoolManager(timeout=urllib3.Timeout(connect=5, read=10),
                               retries=urllib3.Retry(total=4, connect=1, read=0, redirect=4))
    pool.pool_classes_by_scheme = {"http": _PoolHTTP, "https": _PoolHTTPS}
    return pool


def valid_url(url):
    try:
        parts = urlparse(url)
        return parts.scheme in ("http", "https") and "." in (parts.hostname or "") and not parts.username
    except ValueError:
        return False


def domain_of(url):
    return re.sub(r"^www\.", "", (urlparse(url).hostname or "").lower())


def fetch_article(url):
    """Return {headline, body, domain}. Raises AnalysisError with a readable reason."""
    if not valid_url(url):
        raise AnalysisError("Enter a full web address that starts with http:// or https://.")
    paste = " Paste the article text instead."
    try:
        resp = _manager().request("GET", url, preload_content=False,
                                  headers={"User-Agent": USER_AGENT, "Accept": "text/html",
                                           "Accept-Encoding": "gzip, deflate"})
        try:
            if resp.status != 200:
                raise AnalysisError(f"The site answered with error {resp.status}." + paste)
            if "html" not in resp.headers.get("Content-Type", "").lower():
                raise AnalysisError("That address is not a web page." + paste)
            raw = resp.read(MAX_BYTES, decode_content=True)
        finally:
            resp.close()
    except BlockedAddress as exc:
        raise AnalysisError("That address is not on the public web, so it was not opened.") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise AnalysisError("The site could not be reached." + paste) from exc
    article = extract(raw)
    if len(article["body"].split()) < 30:
        raise AnalysisError("No article text was found on that page." + paste)
    article["domain"] = domain_of(url)
    return article


def extract(raw):
    soup = BeautifulSoup(raw, "html.parser")
    og = soup.find("meta", property="og:title")
    title = (og.get("content") if og else None) or (soup.h1.get_text(" ", strip=True) if soup.h1 else None) \
        or (soup.title.get_text(strip=True) if soup.title else "")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "figure", "noscript"]):
        tag.decompose()
    # The article is the container that directly holds the most paragraph text.
    totals = {}
    for p in soup.find_all("p"):
        words = len(p.get_text(" ", strip=True).split())
        if words >= 8:
            for parent in list(p.parents)[:3]:
                entry = totals.setdefault(id(parent), [0, parent])
                entry[0] += words
    body = ""
    if totals:
        best = max(totals.values(), key=lambda e: e[0])[0]
        node = min((e for e in totals.values() if e[0] >= best * 0.9),
                   key=lambda e: len(e[1].get_text()))[1]
        parts = [p.get_text(" ", strip=True) for p in node.find_all("p")]
        body = "\n\n".join(t for t in parts if len(t.split()) >= 5)
    return {"headline": " ".join((title or "").split())[:500], "body": body[:30000]}
