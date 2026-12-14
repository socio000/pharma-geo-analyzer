"""
geo_scorer.py - Agent 2 (GEO Scorer).

Offline version: scores the document with a fixed, transparent rubric, so the
same document always gets exactly the same scores.
"""

import re
import statistics

from utils import (
    ABSOLUTE_TERMS,
    CITATION_PATTERNS,
    CREDENTIAL_PATTERNS,
    DATE_PATTERNS,
    DRUG_SUFFIXES,
    find_main_subject,
    REGULATORY_PATTERNS,
    VAGUE_PHRASES,
    clamp_score,
    count_matches,
    find_phrases,
    flesch_reading_ease,
    get_sections,
    is_heading,
    is_list_item,
    split_paragraphs,
    split_sentences,
    topic_coverage,
    words_of,
)

# ----------------------------------------------------------------------------
# Rubric settings (edit these to change the scoring)
# ----------------------------------------------------------------------------

# Every score starts here, then each rule adds or removes points.
START_SCORE = 50
BONUS = 10
PENALTY = 10

# Weights for the overall GEO score.
WEIGHT_CITATION = 0.4
WEIGHT_READABILITY = 0.3
WEIGHT_COMPLETENESS = 0.3

# Phrases that show a medical term is being defined.
DEFINITION_PATTERNS = [r"\bis a (type|kind|class|group) of\b", r"\bmeans\b", r"\brefers to\b", r"\b(also|sometimes) called\b", r"\bknown as\b", r"\bis defined as\b", r"\bis when\b", r"\bis a condition\b"]

# Named organizations AI assistants recognize.
ORGANIZATIONS = r"\b(FDA|EMA|WHO|CDC|NIH|NHS|NICE|MHRA|CDSCO|AHA|ADA|ESC|ACC)\b"


def _citation_readiness(text, sentences):
    """Score how easy it is for an AI to quote and attribute facts (rubric in the code).

    Args:
        text: the document text.
        sentences: the document's sentences.

    Returns:
        A tuple ``(score, good_points, bad_points)``.
    """
    score, good, bad = START_SCORE, [], []

    # +10: specific numbers with context (percentages, doses, counts).
    stats = len(re.findall(r"\b\d+(\.\d+)?\s?(%|percent|mg|mcg|ml|mmol|mg/dl|patients|participants|people|weeks|months|years)\b", text, re.IGNORECASE))
    if stats >= 3:
        score += BONUS; good.append(f"Contains {stats} specific statistics or measurements")
    else:
        bad.append("Few or no specific statistics (numbers with context)")

    # +10: named sources.
    citations = count_matches(text, CITATION_PATTERNS)
    if citations >= 2:
        score += BONUS; good.append(f"Names sources or references ({citations})")
    else:
        bad.append("No named sources, studies or guidelines")

    # +10: named entities (drug names, organizations, capitalized multi-word names).
    drug_names = {w for w in re.findall(r"\b[A-Za-z]{5,}\b", text) if w.lower().endswith(DRUG_SUFFIXES)}
    orgs = set(re.findall(ORGANIZATIONS, text))
    if find_main_subject(text) != "this treatment":
        drug_names.add(find_main_subject(text))  # the product name the document repeats
    if len(drug_names) + len(orgs) >= 2:
        score += BONUS; good.append("Uses named entities AI can recognize (drugs, organizations)")
    else:
        bad.append("Few named entities (drug names, organizations, trial names)")

    # +10: short, self-contained, quotable sentences (8-25 words containing a number or a capitalized name).
    quotable = [s for s in sentences if 8 <= len(s.split()) <= 25 and (re.search(r"\d", s) or re.search(r"\s[A-Z][a-z]{3,}", s))]
    if sentences and len(quotable) / len(sentences) >= 0.3:
        score += BONUS; good.append(f"{len(quotable)} short, quotable factual sentences")
    else:
        bad.append("Few short, self-contained factual sentences an AI could quote")

    # +10: dates and credentials.
    if count_matches(text, DATE_PATTERNS) and count_matches(text, CREDENTIAL_PATTERNS, flags=re.MULTILINE):
        score += BONUS; good.append("Shows dates and author/reviewer credentials")
    else:
        bad.append("Missing dates or author/reviewer credentials")

    # -10 each: vague claims, promotional language, claims without sources.
    vague = find_phrases(text, VAGUE_PHRASES)
    if len(vague) >= 2:
        score -= PENALTY; bad.append(f"Vague claims such as '{vague[0]}' and '{vague[1]}'")
    promo = find_phrases(text, ABSOLUTE_TERMS)
    if promo:
        score -= PENALTY; bad.append(f"Promotional or absolute language such as '{promo[0]}'")
    if citations == 0 and find_phrases(text, ["reduce", "lower", "lowers", "improve", "effective", "prevent", "proven", "shown to"]):
        score -= PENALTY; bad.append("Efficacy claims with no supporting source")

    return clamp_score(score), good, bad


def _readability(text, sentences):
    """Score how easy the content is for an AI to parse and summarize (rubric in the code).

    Args:
        text: the document text.
        sentences: the document's sentences.

    Returns:
        A tuple ``(score, good_points, bad_points, flesch)``.
    """
    score, good, bad = START_SCORE, [], []
    lines = [line for line in text.split("\n") if line.strip()]
    paragraphs = split_paragraphs(text)
    headings = [line for line in lines if is_heading(line)]
    flesch = flesch_reading_ease(text)

    # +10: clear heading structure.
    if len(headings) >= 3:
        score += BONUS; good.append(f"Clear heading structure ({len(headings)} headings)")
    elif not headings:
        score -= PENALTY; bad.append("No headings: AI cannot tell where topics start")
    else:
        bad.append("Only one or two headings")

    # +10: short paragraphs.
    sentence_counts = [len(split_sentences(p)) for p in paragraphs] or [0]
    if statistics.mean(sentence_counts) <= 4:
        score += BONUS; good.append("Short paragraphs (4 sentences or fewer on average)")
    else:
        bad.append("Paragraphs are long on average")

    # +10: lists.
    list_items = [line for line in lines if is_list_item(line)]
    if len(list_items) >= 3:
        score += BONUS; good.append(f"Uses lists ({len(list_items)} list items)")
    else:
        bad.append("No bullet or numbered lists for side effects, steps or key facts")

    # +10: plain language.
    if flesch >= 50:
        score += BONUS; good.append(f"Plain language (Flesch reading ease {flesch:.0f})")
    else:
        bad.append(f"Hard to read (Flesch reading ease {flesch:.0f}; aim for 50+)")

    # +10: definitions of medical terms.
    definitions = count_matches(text, DEFINITION_PATTERNS)
    if definitions >= 2:
        score += BONUS; good.append(f"Defines medical terms ({definitions} definitions)")
    else:
        bad.append("Medical terms are rarely defined")

    # -10 each: walls of text, heavy jargon, buried answer.
    if any(len(p.split()) > 150 for p in paragraphs):
        score -= PENALTY; bad.append("Contains walls of text (paragraphs over 150 words)")
    words = words_of(text)
    long_word_share = sum(1 for w in words if len(w) >= 12) / max(1, len(words))
    if long_word_share > 0.06:
        score -= PENALTY; bad.append("Heavy technical jargon")
    if paragraphs and len(paragraphs[0].split()) > 80:
        score -= PENALTY; bad.append("The opening paragraph is long, so the key answer is buried")

    return clamp_score(score), good, bad, flesch


def score_geo(text, analysis):
    """Agent 2: give the document a GEO score, a citation-readiness score and a readability score.

    Args:
        text: the document text.
        analysis: the dict returned by analyzer.analyze_content() (used for weak sections).

    Returns:
        A dict with integer scores (0-100) and a one-sentence justification for
        each, plus lists of strengths and weaknesses.
    """
    sentences = split_sentences(text)
    citation, cit_good, cit_bad = _citation_readiness(text, sentences)
    readability, read_good, read_bad, flesch = _readability(text, sentences)

    # Topical completeness: share of the medical topic checklist the document covers.
    coverage = topic_coverage(text)
    covered = sum(1 for hits in coverage.values() if hits > 0)
    completeness = 100 * covered / len(coverage)

    # Overall GEO score: weighted mix of the three parts.
    geo = clamp_score(WEIGHT_CITATION * citation + WEIGHT_READABILITY * readability + WEIGHT_COMPLETENESS * completeness)

    def band(score):
        """Turn a score into a word."""
        return "excellent" if score >= 80 else "good" if score >= 60 else "needs work" if score >= 40 else "poor"

    return {
        "geo_score": geo,
        "geo_score_justification": (
            f"Overall {band(geo)}: citation readiness {citation}, readability {readability}, "
            f"and the document covers {covered} of {len(coverage)} key medical topics."
        ),
        "ai_citation_readiness_score": citation,
        "ai_citation_readiness_justification": (
            f"{band(citation).capitalize()}: {len(cit_good)} citation signals present"
            + (f"; main gap: {cit_bad[0].lower()}." if cit_bad else ".")
        ),
        "ai_readability_score": readability,
        "ai_readability_justification": (
            f"{band(readability).capitalize()}: Flesch reading ease {flesch:.0f}"
            + (f"; main gap: {read_bad[0].lower()}." if read_bad else ".")
        ),
        "strengths": (cit_good + read_good)[:6] or ["No clear GEO strengths detected yet"],
        "weaknesses": (cit_bad + read_bad)[:6] or ["No major GEO weaknesses detected"],
        "topic_coverage": coverage,
    }
