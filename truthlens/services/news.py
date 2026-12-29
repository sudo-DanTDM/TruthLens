"""News analysis: writing style, language patterns, and claims compared with sources."""
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

from . import sources
from .errors import AnalysisError, Unavailable
from .fetcher import domain_of, fetch_article
from .language import analyse_language, overlap, pick_claims

CONFIDENCE_CAP = 0.95
MIN_CLASSIFIER_WORDS = 25   # the style model was trained on articles, not headlines
MIN_OVERLAP = 0.5           # share of claim words a source must contain to count as evidence
SHOW_OVERLAP = 0.34         # ...and to be listed as related
STANCE = 0.80

# How much one agreeing item is worth, by who said it.
WEIGHT = {"rating": 0.85, "factcheck": 0.72, "outlet": 0.55, "reference": 0.35}


class TextModels:
    def __init__(self):
        self._lock = threading.Lock()
        self._loaded = {}

    @staticmethod
    def files(model_dir):
        return {
            "news": [os.path.join(model_dir, "news", f) for f in ("config.json", "pytorch_model.bin", "vocab.json")],
            "nli": [os.path.join(model_dir, "nli", f) for f in ("config.json", "model.safetensors", "tokenizer.json")],
        }

    def get(self, name, model_dir):
        with self._lock:
            if name not in self._loaded:
                if not all(os.path.exists(p) for p in self.files(model_dir)[name]):
                    raise Unavailable("The model is not installed. Run: python scripts/download_models.py")
                try:
                    from transformers import AutoModelForSequenceClassification, AutoTokenizer
                    folder = os.path.join(model_dir, name)
                    self._loaded[name] = (
                        AutoTokenizer.from_pretrained(folder, local_files_only=True),
                        AutoModelForSequenceClassification.from_pretrained(folder, local_files_only=True).eval())
                except Exception as exc:
                    raise Unavailable(f"The model could not be loaded: {exc}") from exc
            return self._loaded[name]


models = TextModels()


def classify_style(text, model_dir):
    """Probability that the text is written like the fake articles in the training set."""
    import torch
    tokenizer, model = models.get("news", model_dir)
    with torch.inference_mode():
        logits = model(**tokenizer(text, return_tensors="pt", truncation=True, max_length=512)).logits
    return float(logits.softmax(-1)[0, 0])


def compare(pairs, model_dir):
    """For each (source text, claim): probabilities that the source contradicts / supports the claim."""
    import torch
    tokenizer, model = models.get("nli", model_dir)
    with torch.inference_mode():
        enc = tokenizer([a for a, _ in pairs], [b for _, b in pairs], return_tensors="pt",
                        padding=True, truncation=True, max_length=256)
        probs = model(**enc).logits.softmax(-1)
    return [(float(p[0]), float(p[1])) for p in probs]


HEDGED = re.compile(r"\?\s*$|^(?:did|is|are|was|were|does|do|has|have|can|will|what|why|how|who)\b|\bclaims?\b|\bsays?\b|\bfact[- ]check", re.I)


DENIAL = re.compile(r"\b(?:no|not|never|nothing|cannot|false|fake|hoax|myths?|debunk\w*|unfounded|baseless|misleading|fabricated|untrue|"
                    r"misinformation|conspiracy|incorrect|don'?t fall|doctored|satir\w*)\b|n['’]t\b", re.I)


def stance_of(item, claim, contradiction, entailment):
    """Return (stance, strength). stance: contradicts | supports | related."""
    relevance = overlap(claim, item["text"])
    if item["kind"] == "rating":
        rating = sources.read_rating(item["rating"])
        # A rating applies to the claim the checker looked at, so that claim must match ours.
        if relevance >= MIN_OVERLAP and rating and contradiction < STANCE:
            strength = min(1.0, 0.4 + relevance * 0.6)
            return {"false": ("contradicts", strength), "true": ("supports", strength),
                    "mixed": ("contradicts", strength * 0.55)}[rating]
        return "related", 0.0
    if relevance < MIN_OVERLAP:
        return "related", 0.0
    # The model also scores unrelated sentences as contradictions, so a source has to
    # deny something in words, or be about nearly the same statement.
    denies = bool(DENIAL.search(item["text"])) and not DENIAL.search(claim)
    if contradiction >= STANCE and (denies or relevance >= 0.8):
        return "contradicts", contradiction * min(1.0, 0.5 + relevance / 2)
    if item["kind"] == "factcheck" and denies and relevance >= 0.66 and entailment < 0.5:
        return "contradicts", 0.85 * relevance
    # Fact-checkers often use the false claim itself as the title, so a title
    # that repeats the claim is never read as support. Nor is a question or quote.
    if entailment >= STANCE and item["kind"] != "factcheck" and not HEDGED.search(item["title"]):
        return "supports", entailment * min(1.0, 0.5 + relevance / 2)
    return "related", 0.0


def combine(items, stance):
    """Noisy-or: independent items add up, and no pile of weak ones reaches certainty."""
    left, publishers = 1.0, set()
    for item in sorted(items, key=lambda i: -WEIGHT[i["kind"]] * i["strength"]):
        if item["stance"] == stance and item["publisher"] not in publishers:
            publishers.add(item["publisher"])  # one vote per publisher
            left *= 1 - WEIGHT[item["kind"]] * item["strength"]
    return round(1 - left, 3)


def decide(claims, style, language, publisher=None, satire=None, sources_ok=True):
    """Label from the evidence. Pure function.

    claims: [{against, support, covered}], headline first. style and language are 0..1 or None.
    Returns (verdict, confidence or None, reason).
    """
    if satire:
        return "manipulated", CONFIDENCE_CAP, f"{satire} publishes satire. The story is not meant as fact."
    against = max((c["against"] for c in claims), default=0.0)
    support = claims[0]["support"] if claims else 0.0
    covered = any(c["covered"] for c in claims)
    language = language or 0.0

    if against >= 0.65 and against > support + 0.2:
        return "manipulated", min(against, CONFIDENCE_CAP), "Trusted sources contradict a central claim."
    if against >= 0.35 and support >= 0.35:
        return "suspicious", max(against, support) * 0.7, "Trusted sources disagree with each other about this claim."
    if support >= 0.65:
        if language >= 0.5:
            return "suspicious", 0.55, "Trusted sources report the main claim, but the wording is misleading."
        return "authentic", min(support, 0.90), "Trusted sources report the same main claim."
    if against >= 0.35:
        return "suspicious", max(0.5, against), "One source casts doubt on a claim."
    if style is not None and style >= 0.9 and language >= 0.3:
        return "suspicious", min(0.80, 0.5 + language / 2), \
            "No source settles the claims, but the text is written like known fake articles and uses misleading language."
    if language >= 0.45:
        return "suspicious", min(0.75, 0.4 + language / 2), "No source settles the claims, but the wording shows several warning signs."
    if covered:
        return "suspicious", 0.5, "Fact-checkers have written about this topic. Read their articles before you trust the claim."
    if publisher and support >= 0.3:
        return "authentic", 0.65, f"{publisher} is an established outlet and another source reports the main claim."
    if not sources_ok:
        return "inconclusive", None, "The outside sources could not be searched, so the claims were not checked."
    return "inconclusive", None, "No trusted source was found that confirms or contradicts the claims."


SEARCHES = [
    ("Google Fact Check", lambda claim, cfg: sources.google_factcheck(claim, cfg["GOOGLE_FACTCHECK_API_KEY"])),
    ("Google News", lambda claim, cfg: sources.google_news(claim, cfg["ENABLE_GOOGLE_NEWS"])),
    ("Wikipedia", lambda claim, cfg: sources.wikipedia(claim)),
]


def gather(claims, cfg):
    """Search every source for every claim at once. Returns (items per claim, source status)."""
    cfg = dict(cfg)
    found, problems, answered = [[] for _ in claims], {}, set()
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(i, name, pool.submit(search, claim, cfg))
                for i, claim in enumerate(claims) for name, search in SEARCHES]
        for i, name, job in jobs:
            try:
                found[i].extend(job.result())
                answered.add(name)
            except Unavailable as exc:
                problems[name] = str(exc)
            except Exception:
                problems[name] = f"{name} returned an answer that could not be read."
    status = [{"name": name, "ok": name in answered, "message": "" if name in answered else problems.get(name, "")}
              for name, _ in SEARCHES]
    return found, status


def analyse_news(headline, body, url, cfg, progress):
    model_dir = cfg["MODEL_DIR"]
    domain = publisher = satire = None
    if url:
        progress(8, "Opening the article")
        page = fetch_article(url)
        headline, body, domain = headline or page["headline"], page["body"], page["domain"]
        publisher = sources.match_domain(domain, sources.TRUSTED)
        satire = sources.match_domain(domain, sources.SATIRE)
    if len(re.findall(r"[A-Za-z]{2,}", f"{headline} {body}")) < 3:
        raise AnalysisError("There is not enough English text to analyse. Enter a full headline or article.")

    progress(20, "Reading the language")
    language = analyse_language(headline, body)
    missing, style, style_note = [], None, None
    if len(body.split()) < MIN_CLASSIFIER_WORDS:
        style_note = f"Needs at least {MIN_CLASSIFIER_WORDS} words of article text."
    else:
        progress(30, "Comparing the writing style")
        try:
            style = classify_style(f"{headline}. {body}" if headline else body, model_dir)
        except Unavailable as exc:
            style_note = str(exc)
            missing.append(f"Writing-style model: {exc}")

    progress(45, "Searching trusted sources")
    claims = pick_claims(headline, body)
    found, status = gather(claims, cfg)
    sources_ok = any(s["ok"] for s in status)

    progress(75, "Comparing claims with sources")
    nli_ok = True
    results = []
    for claim, items in zip(claims, found):
        items = [i for i in items if overlap(claim, f"{i['title']} {i['text']}") >= SHOW_OVERLAP]
        if domain:  # the article is not evidence for itself
            items = [i for i in items if domain_of(i["url"]) != domain and i["publisher"] != publisher]
        scores = [(0.0, 0.0)] * len(items)
        if items and nli_ok:
            try:
                scores = compare([(i["text"], claim) for i in items], model_dir)
            except Unavailable as exc:
                nli_ok = False
                missing.append(f"Claim comparison model: {exc}")
        for item, (contradiction, entailment) in zip(items, scores):
            item["stance"], item["strength"] = stance_of(item, claim, contradiction, entailment)
            item["strength"] = round(item["strength"], 3)
        order = {"contradicts": 0, "supports": 0, "related": 1}
        items.sort(key=lambda i: (order[i["stance"]], -i["strength"], -overlap(claim, i["text"]), -WEIGHT[i["kind"]]))
        results.append({
            "claim": claim, "against": combine(items, "contradicts"), "support": combine(items, "supports"),
            "covered": any(i["kind"] in ("rating", "factcheck") and overlap(claim, i["text"]) >= 0.6 for i in items),
            "evidence": [{k: v for k, v in i.items() if k != "text" or i["kind"] == "reference"} for i in items[:6]],
        })
    if style is None and not (sources_ok and nli_ok):
        reasons = missing + [f"{s['name']}: {s['message']}" for s in status if not s["ok"]]
        raise Unavailable("Neither the text model nor the source comparison could run. " + " ".join(reasons))

    progress(92, "Writing the report")
    verdict, confidence, reason = decide(results, style, language["score"], publisher, satire, sources_ok and nli_ok)
    return {
        "verdict": verdict, "confidence": confidence, "summary": reason,
        "classifier_score": style, "language_score": language["score"],
        "headline": headline, "body": body,
        "details": {"claims": results, "language": language, "sources": status, "missing": missing,
                    "style_note": style_note, "domain": domain, "publisher": publisher, "satire": satire},
    }
