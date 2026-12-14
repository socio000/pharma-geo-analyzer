"""
analyzer.py - Agent 1 (Content Analyzer) and Agent 4 (Medical Authority Reviewer).

Offline version: both agents use simple, transparent rules (keyword lists and
pattern matching) instead of an AI model. Every rule is written out below, so
you can read exactly why the app says what it says, and change it.
"""

import re
from collections import Counter

from utils import (
    ABSOLUTE_TERMS,
    CITATION_PATTERNS,
    COMPARATIVE_PHRASES,
    CREDENTIAL_PATTERNS,
    DATE_PATTERNS,
    OFF_LABEL_PHRASES,
    REGULATORY_PATTERNS,
    TRIAL_PATTERNS,
    VAGUE_PHRASES,
    clamp_score,
    count_matches,
    find_phrases,
    get_sections,
    shorten,
    split_paragraphs,
    split_sentences,
    top_keywords,
    topic_coverage,
    words_of,
)

# ----------------------------------------------------------------------------
# Rules for Agent 1 (edit these to change how documents are classified)
# ----------------------------------------------------------------------------

# Document type: the first rule whose keywords appear at least `min_hits` times wins.
DOCUMENT_TYPE_RULES = [
    ("Prescribing information / label", ["indications and usage", "dosage and administration", "contraindications", "warnings and precautions", "adverse reactions", "full prescribing information"], 3),
    ("Press release", ["announced today", "press release", "forward-looking statements", "nasdaq", "nyse", "investor relations"], 2),
    ("Clinical trial summary", ["randomized", "randomised", "placebo", "primary endpoint", "phase 3", "phase iii", "participants", "enrolled", "hazard ratio", "confidence interval"], 4),
    ("Scientific / journal article", ["abstract", "methods", "results", "discussion", "conclusion", "et al", "doi"], 4),
    ("HCP brochure / medical education", ["healthcare professional", "hcp", "clinicians", "prescribers", "physicians", "mechanism of action", "pharmacokinetics"], 2),
    ("Patient education article", ["your doctor", "you may", "if you", "ask your", "talk to your", "you should"], 2),
]

# Words that make a sentence a "claim" (something the document says is true).
CLAIM_WORDS = [
    "reduce", "reduces", "reduced", "lower", "lowers", "lowered", "improve", "improves", "improved",
    "increase", "increases", "prevent", "prevents", "effective", "efficacy", "approved", "shown to",
    "proven", "cure", "cures", "safe", "works", "helps", "decrease", "decreases", "relief", "risk",
]

# Phrases that address patients directly.
PATIENT_WORDS = ["you", "your", "yours"]

# Words that suggest content written for healthcare professionals.
HCP_WORDS = ["healthcare professional", "health care professional", "hcp", "prescribing information", "pharmacokinetic", "pharmacodynamic", "hazard ratio", "confidence interval", "p-value", "p <", "titrate", "contraindicated", "prescriber", "clinician", "efficacy endpoint", "mg/kg", "auc", "cmax"]


# ----------------------------------------------------------------------------
# Agent 1: Content Analyzer
# ----------------------------------------------------------------------------

def _detect_document_type(text):
    """Pick a document type using DOCUMENT_TYPE_RULES.

    Args:
        text: the document text.

    Returns:
        A short label such as "Patient education article".
    """
    lower = text.lower()
    for label, keywords, min_hits in DOCUMENT_TYPE_RULES:
        hits = sum(lower.count(keyword) for keyword in keywords)
        if hits >= min_hits:
            return label
    return "General medical / health content"


def _detect_audience(text):
    """Guess who the content is written for, by counting "you" words vs. technical words.

    Args:
        text: the document text.

    Returns:
        A short description of the audience.
    """
    words = words_of(text)
    total = max(1, len(words))
    patient_share = sum(1 for w in words if w in PATIENT_WORDS) / total
    hcp_hits = sum(text.lower().count(term) for term in HCP_WORDS)
    if hcp_hits >= 3 and patient_share < 0.01:
        return "Healthcare professionals (HCPs)"
    if patient_share >= 0.015:
        return "Patients and caregivers"
    if hcp_hits >= 1:
        return "Mixed: informed patients and healthcare professionals"
    return "General public"


def _key_claims(sentences, limit=8):
    """Pick the sentences that make factual or medical claims.

    Args:
        sentences: list of sentences.
        limit: maximum number of claims.

    Returns:
        A list of claim sentences, shortened if very long.
    """
    claims = []
    for sentence in sentences:
        if sentence.endswith("?"):
            continue
        if find_phrases(sentence, CLAIM_WORDS) or re.search(r"\d+\s?%", sentence):
            claims.append(shorten(sentence, 220))
        if len(claims) >= limit:
            break
    return claims


def _extractive_summary(sentences, target_words=200):
    """Build a summary by picking the most informative sentences (an "extractive" summary).

    Each sentence gets a score from how many of the document's frequent words it
    contains. The best sentences are kept in their original order until the
    summary reaches about ``target_words`` words.

    Args:
        sentences: the document's sentences.
        target_words: the approximate summary length.

    Returns:
        The summary text.
    """
    if not sentences:
        return ""
    frequencies = Counter(w for s in sentences for w in words_of(s) if len(w) > 3)
    scored = []
    for index, sentence in enumerate(sentences):
        sentence_words = words_of(sentence)
        if len(sentence_words) < 5:
            continue
        score = sum(frequencies[w] for w in sentence_words) / len(sentence_words)
        if index == 0:
            score *= 1.5  # the opening sentence usually says what the document is about
        scored.append((score, index, sentence))
    chosen, word_count = [], 0
    for score, index, sentence in sorted(scored, reverse=True):
        chosen.append((index, sentence))
        word_count += len(sentence.split())
        if word_count >= target_words:
            break
    return " ".join(sentence for _, sentence in sorted(chosen))


def _weak_sections(text, sentences, limit=6):
    """Find passages that are vague, promotional, too long or unstructured.

    Args:
        text: the document text.
        sentences: the document's sentences.
        limit: maximum number of excerpts.

    Returns:
        A list of short excerpts quoted from the document.
    """
    weak = []
    # 1. Sentences with absolute, vague, comparative or off-label wording.
    for sentence in sentences:
        if find_phrases(sentence, ABSOLUTE_TERMS + VAGUE_PHRASES + COMPARATIVE_PHRASES + OFF_LABEL_PHRASES):
            weak.append(shorten(sentence))
    # 2. Very long sentences (over 35 words) are hard to quote.
    for sentence in sentences:
        if len(sentence.split()) > 35:
            weak.append(shorten(sentence))
    # 3. Long paragraphs (over 120 words): "walls of text".
    for paragraph in split_paragraphs(text):
        if len(paragraph.split()) > 120:
            weak.append(shorten(paragraph))
    # Remove duplicates but keep the order.
    unique = list(dict.fromkeys(weak))
    return unique[:limit]


def analyze_content(text):
    """Agent 1: describe the document (type, audience, topics, claims, summary, weak sections).

    Args:
        text: the document text.

    Returns:
        A dict with keys: document_type, target_audience, main_topics,
        key_claims, summary, weak_sections.
    """
    sentences = split_sentences(text)

    # Main topics: the document's own headings first, then its most frequent keywords.
    headings = [h for h, _ in get_sections(text) if h != "Introduction" and len(h) < 70]
    keywords = [k.title() for k in top_keywords(text, limit=8)]
    covered_topics = [topic for topic, hits in topic_coverage(text).items() if hits > 0]
    main_topics = list(dict.fromkeys(headings[:5] + keywords[:4] + covered_topics[:3]))[:8]

    return {
        "document_type": _detect_document_type(text),
        "target_audience": _detect_audience(text),
        "main_topics": main_topics,
        "key_claims": _key_claims(sentences),
        "summary": _extractive_summary(sentences),
        "weak_sections": _weak_sections(text, sentences),
    }


# ----------------------------------------------------------------------------
# Agent 4: Medical Authority Reviewer
# ----------------------------------------------------------------------------

def _first_match(text, pattern):
    """Return the first piece of text that matches a regex pattern, or an empty string."""
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return match.group(0).strip() if match else ""


def _sentence_with(text, phrase):
    """Return the first sentence that contains the phrase (case-insensitive)."""
    for sentence in split_sentences(text):
        if phrase.lower() in sentence.lower():
            return shorten(sentence, 200)
    return ""


def review_authority(text):
    """Agent 4: rate the document's medical credibility and flag compliance risks.

    Scoring rubric (points add up to at most 100):
      citations 25, clinical trial references 15, regulatory status 15,
      author/reviewer credentials 15, dates 10, safety information 20.
    Each compliance risk then subtracts points (High 6, Medium 3, Low 1; at most 25 in total).

    Args:
        text: the document text.

    Returns:
        A dict with keys: credibility_score (int 0-100), credibility_justification,
        evidence_signals_found, evidence_signals_missing, compliance_risks
        (list of dicts with risk, excerpt, severity) and recommendations.
    """
    coverage = topic_coverage(text)
    found, missing, recommendations = [], [], []
    score = 0

    # --- 1. Count each evidence signal ---
    citations = count_matches(text, CITATION_PATTERNS)
    trials = count_matches(text, TRIAL_PATTERNS)
    regulatory = count_matches(text, REGULATORY_PATTERNS, flags=re.MULTILINE)
    credentials = count_matches(text, CREDENTIAL_PATTERNS, flags=re.MULTILINE)
    dates = count_matches(text, DATE_PATTERNS)
    safety_hits = coverage["Side effects"] + coverage["Warnings and precautions"] + coverage["Contraindications"]

    # --- 2. Score each signal and note what was found or missing ---
    if citations >= 3:
        score += 25; found.append(f"Cites sources ({citations} citation markers, e.g. '{_first_match(text, '|'.join(CITATION_PATTERNS))}')")
    elif citations >= 1:
        score += 12; found.append(f"Some source references ({citations})"); missing.append("Too few citations for the claims made")
    else:
        missing.append("No citations or references section")
        recommendations.append("Add a References section citing peer-reviewed studies, guidelines or the official prescribing information for every efficacy and safety claim.")

    if trials >= 2:
        score += 15; found.append(f"Clinical trial references (e.g. '{_first_match(text, '|'.join(TRIAL_PATTERNS))}')")
    elif trials == 1:
        score += 7; found.append("One clinical trial reference")
    else:
        missing.append("No clinical trial evidence (trial names, phases, NCT numbers, results)")
        recommendations.append("Name the key clinical trials (with NCT number, phase and main result) that support the efficacy claims.")

    if regulatory >= 1:
        score += 15; found.append(f"Regulatory status mentioned (e.g. '{_first_match(text, '|'.join(REGULATORY_PATTERNS))}')")
    else:
        missing.append("No regulatory status (e.g. FDA or EMA approval and approved indication)")
        recommendations.append("State the regulatory status and the exact approved indication (for example 'approved by the FDA in [YEAR] for ...').")

    if credentials >= 1:
        score += 15; found.append(f"Author or reviewer credentials (e.g. '{_first_match(text, '|'.join(CREDENTIAL_PATTERNS))}')")
    else:
        missing.append("No author or medical reviewer credentials")
        recommendations.append("Add an author byline and a 'Medically reviewed by [NAME, MD/PharmD]' line.")

    if dates >= 1:
        score += 10; found.append(f"Dates present (e.g. '{_first_match(text, '|'.join(DATE_PATTERNS))}')")
    else:
        missing.append("No publication or last-reviewed date")
        recommendations.append("Show a 'Last reviewed: [DATE]' line so readers and AI assistants can judge freshness.")

    if safety_hits >= 3:
        score += 20; found.append("Safety information present (side effects / warnings / contraindications)")
    elif safety_hits >= 1:
        score += 10; found.append("Some safety information"); missing.append("Safety information is thin")
    else:
        missing.append("No safety information")

    # --- 3. Compliance risks ---
    risks = []
    flagged_spans = []  # positions already flagged, so overlapping words ("very safe" / "safe for almost everyone") count once
    lower_text = text.lower()
    for term in find_phrases(text, ABSOLUTE_TERMS):
        start = lower_text.find(term)
        end = start + len(term)
        if any(start < f_end and end > f_start for f_start, f_end in flagged_spans):
            continue
        flagged_spans.append((start, end))
        excerpt = _sentence_with(text, term)
        severity = "High" if term in ("cure", "cures", "cured", "proven to cure", "no side effects", "guaranteed", "100%", "risk-free", "risk free", "completely safe") else "Medium"
        risks.append({"risk": f"Absolute or promotional language: '{term}'", "excerpt": excerpt, "severity": severity})
    if safety_hits == 0:
        risks.append({"risk": "Missing safety information (no side effects, warnings or contraindications)", "excerpt": "", "severity": "High"})
    if citations == 0:
        for phrase in find_phrases(text, ["studies show", "research shows", "proven", "clinically proven", "shown to"]):
            risks.append({"risk": f"Unsupported claim: '{phrase}' with no citation", "excerpt": _sentence_with(text, phrase), "severity": "Medium"})
    for phrase in find_phrases(text, COMPARATIVE_PHRASES):
        risks.append({"risk": f"Comparative claim '{phrase}' needs head-to-head evidence", "excerpt": _sentence_with(text, phrase), "severity": "Medium"})
    for phrase in find_phrases(text, OFF_LABEL_PHRASES):
        risks.append({"risk": f"Possible off-label wording: '{phrase}'", "excerpt": _sentence_with(text, phrase), "severity": "High"})
    for phrase in find_phrases(text, ["ask your doctor if", "is right for you"])[:1]:
        risks.append({"risk": f"Promotional call to action: '{phrase}' (check local rules for direct-to-consumer advertising)", "excerpt": _sentence_with(text, phrase), "severity": "Low"})

    # Each risk lowers the score (High 6, Medium 3, Low 1 points, at most 25 in total).
    penalty = min(25, sum({"High": 6, "Medium": 3, "Low": 1}[r["severity"]] for r in risks))
    credibility = clamp_score(score - penalty)

    # --- 4. Recommendations for the risks ---
    if any("Absolute" in r["risk"] for r in risks):
        recommendations.append("Replace absolute words such as 'cures' or 'very safe' with accurate, balanced wording supported by the label.")
    if safety_hits < 3:
        recommendations.append("Add complete, balanced safety information: common and serious side effects, warnings and contraindications.")
    if any("off-label" in r["risk"].lower() for r in risks):
        recommendations.append("Remove or rewrite wording that suggests uses outside the approved indication.")
    recommendations.append("Send the final content through medical, legal and regulatory (MLR) review before publishing.")

    # One-sentence justification.
    if credibility >= 70:
        justification = f"Strong evidence signals ({len(found)} found) with few compliance risks."
    elif credibility >= 40:
        justification = f"Some evidence signals ({len(found)} found), but {len(missing)} key signals are missing and {len(risks)} compliance risk(s) were flagged."
    else:
        justification = f"Few evidence signals ({len(found)} found); {len(missing)} key signals are missing and {len(risks)} compliance risk(s) lower trust."

    return {
        "credibility_score": credibility,
        "credibility_justification": justification,
        "evidence_signals_found": found,
        "evidence_signals_missing": missing,
        "compliance_risks": risks,
        "recommendations": list(dict.fromkeys(recommendations)),
    }
