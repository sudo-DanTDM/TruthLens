"""The decision rules, language checks and source handling."""
import pytest

from truthlens.services import media, news, sources
from truthlens.services.errors import AnalysisError
from truthlens.services.fetcher import extract, fetch_article, is_public
from truthlens.services.language import analyse_language, overlap, pick_claims


@pytest.mark.parametrize("face,ai,kw,verdict", [
    (0.95, 0.1, {}, "manipulated"), (0.1, 0.99, {}, "manipulated"), (0.5, 0.1, {}, "suspicious"),
    (0.1, 0.1, {}, "authentic"), (None, None, {}, "inconclusive"), (0.1, 0.1, {"short_edge": 100}, "inconclusive"),
    (0.1, 0.99, {"video": True}, "suspicious"), (None, 0.1, {"video": True}, "inconclusive"),
    (0.1, 0.1, {"declared_generator": "Midjourney"}, "manipulated")])
def test_media_verdicts(face, ai, kw, verdict):
    assert media.decide(face, ai, **kw)[0] == verdict


def test_confidence_is_never_certain():
    for face in (0.0, 0.5, 1.0, None):
        for ai in (0.0, 0.5, 1.0, None):
            confidence = media.decide(face, ai)[1]
            assert confidence is None or 0 < confidence <= 0.95


def claim(against=0.0, support=0.0, covered=False):
    return {"against": against, "support": support, "covered": covered}


@pytest.mark.parametrize("claims,style,language,verdict", [
    ([claim(against=0.8)], None, 0, "manipulated"), ([claim(support=0.8)], None, 0, "authentic"),
    ([claim(support=0.8)], None, 0.6, "suspicious"), ([claim(0.5, 0.5)], None, 0, "suspicious"),
    ([claim(covered=True)], None, 0, "suspicious"), ([claim()], 0.99, 0.5, "suspicious"),
    ([claim()], 0.99, 0.0, "inconclusive"), ([claim()], None, 0, "inconclusive")])
def test_news_verdicts(claims, style, language, verdict):
    assert news.decide(claims, style, language)[0] == verdict


def test_style_alone_never_condemns_a_story():
    assert news.decide([claim()], 1.0, 1.0)[0] == "suspicious"


@pytest.mark.parametrize("text,expected", [("Pants on Fire!", "false"), ("Mostly false", "false"), ("Not true", "false"), ("Half True", "mixed"),
                                           ("Mostly True", "mixed"), ("True", "true"), ("Correct", "true"), ("Explainer", None)])
def test_ratings(text, expected):
    assert sources.read_rating(text) == expected


def item(kind, title, rating=""):
    return {"kind": kind, "title": title, "text": title, "rating": rating, "publisher": "P"}


def test_stance_rules():
    c = "Lemon water cures cancer"
    assert news.stance_of(item("factcheck", "No, lemon water does not cure cancer"), c, 0.99, 0)[0] == "contradicts"
    # A fact-checker's title that repeats the claim is not support for it.
    assert news.stance_of(item("factcheck", "Lemon water cures cancer"), c, 0, 0.99)[0] == "related"
    assert news.stance_of(item("outlet", "Senator claims lemon water cures cancer"), c, 0, 0.99)[0] == "related"
    # The comparison model calls unrelated sentences contradictions; those must not count.
    assert news.stance_of(item("outlet", "Cancer charity opens a water park"), c, 0.99, 0)[0] == "related"
    assert news.stance_of(item("rating", c, "False"), c, 0, 0.99)[0] == "contradicts"


def test_one_vote_per_publisher():
    a = {"kind": "outlet", "stance": "supports", "strength": 1.0, "publisher": "BBC"}
    assert news.combine([a, a, a], "supports") == news.combine([a], "supports")
    assert news.combine([a, {**a, "publisher": "NPR"}], "supports") > news.combine([a], "supports")


def test_language():
    bad = analyse_language("SHOCKING miracle cure", "Big Pharma does not want this. Share this before it is deleted!!")
    good = analyse_language("Bank holds rates", "The central bank left its main rate unchanged on Wednesday.")
    assert bad["score"] > 0.6 and good["score"] == 0
    text = "SHOCKING miracle cure\nBig Pharma does not want this. Share this before it is deleted!!"
    assert all(text[m["start"]:m["end"]] == m["text"] for p in bad["patterns"] for m in p["matches"])


def test_claims_and_overlap():
    claims = pick_claims("Bank raises rates", "I think this is bad. The bank raised rates to 6 percent on Monday. Is it over?")
    assert claims[0] == "Bank raises rates" and any("6 percent" in c for c in claims) and len(claims) <= 3
    assert overlap("India lands on the Moon", "Moon landing by India") >= 0.6 and overlap("cats", "dogs") == 0


@pytest.mark.parametrize("address,ok", [("127.0.0.1", False), ("10.0.0.5", False), ("169.254.169.254", False), ("::1", False),
                                        ("::ffff:127.0.0.1", False), ("192.168.1.1", False), ("93.184.215.14", True)])
def test_address_filter(address, ok):
    assert is_public(address) is ok


@pytest.mark.parametrize("url", ["http://localhost.localdomain/", "http://127.0.0.1/", "file:///etc/passwd", "http://127.0.0.1:5000/admin", "ftp://a.b/"])
def test_private_addresses_are_not_fetched(url):
    with pytest.raises(AnalysisError):
        fetch_article(url)


def test_article_extraction():
    para = "<p>" + "The council approved the new library plan on Monday evening. " * 3 + "</p>"
    page = f"<html><head><title>T</title></head><body><nav><p>{'menu ' * 20}</p></nav><article><h1>Library approved</h1>{para * 3}</article></body></html>"
    out = extract(page.encode())
    assert out["headline"] == "Library approved" and "menu" not in out["body"] and "council approved" in out["body"]
