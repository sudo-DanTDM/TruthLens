"""Rule-based checks for misleading language, and selection of claims to verify."""
import re

# key, label, weight, pattern, explanation
RULES = [
    ("sensational", "Sensational wording", 0.22, r"\b(shocking|stunned|stunning truth|bombshell|jaw[- ]dropping|unbelievable|"
     r"mind[- ]blowing|explosive|outrage(?:ous)?|horrifying|terrifying|you won'?t believe|what happens next|goes viral|"
     r"destroyed|slammed|epic|insane)\b", "Strong emotion can stand in for evidence."),
    ("conspiracy", "Hidden-truth framing", 0.30, r"\b(they don'?t want you to know|what (?:they|the media)[^.]{0,20}(?:hiding|won'?t tell)|"
     r"cover[- ]?up|secret(?:ly)? (?:plan|plot|agenda)|deep state|mainstream media (?:won'?t|refuses|is silent)|"
     r"big pharma|wake up|hoax|suppressed|the truth about)\b", "Claiming that the truth is hidden excuses the lack of a source."),
    ("miracle", "Miracle or cure claim", 0.32, r"\b(miracle (?:cure|fruit|drink|remedy|pill|treatment)|cures? (?:cancer|diabetes|covid(?:-19)?|"
     r"aids|hiv|alzheimer'?s|arthritis|everything|all)|100 ?% (?:effective|cure|guaranteed|safe)|doctors (?:hate|are stunned|stunned)|"
     r"instant(?:ly)? (?:cure|heal)s?|one (?:weird|simple) trick)\b", "Real treatments are described with trials and limits."),
    ("pressure", "Pressure to share", 0.30, r"\b(share (?:this )?(?:before|now|immediately|with everyone)|before (?:it'?s|it is|this is|they) (?:deleted?|removed?|banned|taken down)|"
     r"forward this|spread the word|act now|urgent(?:ly)?|must (?:read|watch|share))\b", "Urgency discourages checking."),
    ("vague", "Unnamed source", 0.14, r"\b((?:some|many|several|top) (?:experts?|scientists?|doctors?|people|insiders?) (?:say|says|believe|claim|confirm)s?|"
     r"scientists (?:say|have proven|confirm)|studies (?:show|prove)|sources (?:say|claim)|it is (?:said|believed)|"
     r"reportedly|allegedly|rumou?rs?|according to (?:sources|insiders))\b", "A claim is hard to check when nobody is named."),
    ("absolute", "Absolute certainty", 0.12, r"\b(undeniable|irrefutable|proven fact|without (?:a )?doubt|everyone knows|no one can deny|"
     r"guaranteed|always works|never fails)\b", "Careful reporting leaves room for doubt."),
]
RULES = [(k, l, w, re.compile(p, re.I), e) for k, l, w, p, e in RULES]
CAPS = re.compile(r"\b[A-Z]{4,}(?:\s+[A-Z]{3,})*\b")
ACRONYMS = {"NASA", "UNESCO", "UNICEF", "NATO", "COVID", "ISRO", "FIFA", "OPEC", "ASEAN", "INTERPOL", "HTML", "NCERT",
            "AIDS", "ICMR", "NEET", "USAID", "SARS", "ASCII", "BRICS", "NDTV", "MSNBC"}

STOP = set("""a an and are as at be been being but by can could did do does for from had has have he her his how i if in into is it its
just may might more most no nor not now of on or our out over own said say says she should so some such than that the their them then
there these they this those to too under up us very was we were what when where which who whom why will with would you your new after
before about also all any because between both during each few fact check
stunned stunning shocking shocked breaking bombshell unbelievable amazing incredible secret miracle completely exposed revealed urgent viral
day days doctors experts people thousands""".split())


def analyse_language(headline, body):
    text = f"{headline}\n{body}".strip()
    words = max(1, len(re.findall(r"\w+", text)))
    hits, weights = [], []
    for key, label, weight, pattern, why in RULES:
        found = [{"start": m.start(), "end": m.end(), "text": m.group(0)} for m in pattern.finditer(text)]
        if found:
            hits.append({"key": key, "label": label, "why": why, "count": len(found), "matches": found[:12]})
            # In a long article one phrase means little, so weight falls with length.
            density = min(1.0, len(found) * 120 / max(words, 120))
            weights.append(weight * (0.35 + 0.65 * density))
    caps = [m for m in CAPS.finditer(text) if not set(m.group(0).split()) <= ACRONYMS]
    shouting = len(caps) >= 2 or (headline and headline.isupper() and len(headline) > 15)
    if shouting and len(caps) / words > 0.01:
        hits.append({"key": "caps", "label": "Words in capitals", "why": "Shouting signals emotion, not evidence.",
                     "count": len(caps), "matches": [{"start": m.start(), "end": m.end(), "text": m.group(0)} for m in caps[:12]]})
        weights.append(0.16)
    marks = list(re.finditer(r"!{2,}|\?{2,}|[!?]{3,}", text))
    if marks or text.count("!") >= 3:
        spots = marks or list(re.finditer("!", text))
        hits.append({"key": "marks", "label": "Heavy punctuation", "why": "Repeated marks push a reaction.",
                     "count": len(spots), "matches": [{"start": m.start(), "end": m.end(), "text": m.group(0)} for m in spots[:12]]})
        weights.append(0.12)
    remaining = 1.0
    for w in weights:
        remaining *= 1 - w
    return {"score": round(1 - remaining, 3), "patterns": hits, "words": words}


def keywords(text):
    """Lower-cased content words with light stemming, for matching claims to sources."""
    out = []
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text.lower()):
        token = re.sub(r"'s?$", "", token)
        if token in STOP or (len(token) < 3 and not re.search(r"\d", token)):
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if token.endswith(suffix) and len(token) - len(suffix) >= 4:
                token = token[:-len(suffix)]
                break
        if token not in out:
            out.append(token)
    return out


def overlap(claim, other):
    """Share of the claim's content words that also appear in the other text."""
    want = keywords(claim)
    have = set(keywords(other))
    return sum(k in have for k in want) / len(want) if want else 0.0


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])[\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])|\n+", text)
    return [" ".join(p.split()) for p in parts if p.strip()]


CHECKABLE = re.compile(r"\b(\d[\d,.]*|percent|million|billion|crore|lakh|cause[sd]?|cures?|kill(?:s|ed)?|ban(?:s|ned)?|prove[sdn]?|"
                       r"found|discover(?:s|ed)|announce[sd]?|confirm(?:s|ed)|died|won|first|never|all)\b", re.I)
OPINION = re.compile(r"\b(i think|i believe|in my opinion|should|must|perhaps|maybe|hopefully)\b", re.I)


def pick_claims(headline, body, limit=3):
    """The headline first, then the sentences that make the most checkable statements."""
    claims = []
    if len(keywords(headline)) >= 2:
        claims.append(headline.strip())
    scored = []
    for position, sentence in enumerate(split_sentences(body)[:60]):
        count = len(sentence.split())
        if not 5 <= count <= 45 or sentence.endswith("?") or len(keywords(sentence)) < 3:
            continue
        score = min(3, len(CHECKABLE.findall(sentence)))
        score += min(2, len(re.findall(r"(?<!^)\b[A-Z][a-z]+", sentence)) * 0.5)
        score += 1.0 if position < 4 else 0
        score -= 2 if OPINION.search(sentence) else 0
        if any(overlap(sentence, c) > 0.7 for c in claims):
            continue
        scored.append((-score, position, sentence))
    for _, _, sentence in sorted(scored):
        if len(claims) >= limit:
            break
        if not any(overlap(sentence, c) > 0.7 for c in claims):
            claims.append(sentence)
    if not claims and (headline or body).strip():
        claims.append((headline or split_sentences(body)[0]).strip()[:300])
    return claims
