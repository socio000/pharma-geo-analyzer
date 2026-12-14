"""
rewriter.py - Agent 5 (Content Rewriter).

Offline version: rewrites content with fixed rules instead of an AI model:
  * risky or vague wording is replaced with balanced wording plus placeholders
  * long paragraphs are split, and lists of items become bullet points
  * the document gets a clear H2/H3 structure, a "Key facts" summary up front,
    a glossary of medical terms, sections for missing topics, and an FAQ block

It never invents clinical data: wherever evidence is needed, it inserts a
placeholder such as [CITATION NEEDED] or [ADD CLINICAL DATA].
"""

import re

from utils import (
    find_main_subject,
    get_sections,
    is_list_item,
    split_sentences,
    topic_coverage,
)

# ----------------------------------------------------------------------------
# Rewrite rules (edit these to change the rewrites)
# Each rule: (regex pattern, replacement, description of the change)
# ----------------------------------------------------------------------------

REPLACEMENT_RULES = [
    (r"\b(revolutionary|breakthrough|miracle|amazing)\s+(?=\w)", "", "Removed promotional adjective"),
    (r"\bproven to cure\b", "may help treat [CITATION NEEDED]", "Replaced 'proven to cure' with balanced wording"),
    (r"\bcures\b", "is used to treat", "Replaced absolute claim 'cures' with 'is used to treat'"),
    (r"\bcure\b", "treat", "Replaced absolute claim 'cure' with 'treat'"),
    (r"\b(?:it is |is )?(?:very|completely|totally|perfectly) safe for (?:almost )?everyone\b", "is generally well tolerated, but it is not suitable for everyone [ADD SAFETY INFORMATION]", "Replaced absolute safety claim with balanced wording"),
    (r"\b(?:very|completely|totally|perfectly) safe\b", "generally well tolerated [ADD SAFETY INFORMATION]", "Replaced absolute safety claim"),
    (r"\bno side effects\b", "side effects [ADD SAFETY INFORMATION]", "Removed 'no side effects' claim"),
    (r"\b(?:guaranteed|100%)\s*", "", "Removed guarantee language"),
    (r"\b(?:one of )?the best (?:treatments?|options?)(?: available)?\b", "a treatment option", "Removed unsupported superiority claim"),
    (r"\bstudies show\b", "studies show [CITATION NEEDED]", "Added citation placeholder to 'studies show'"),
    (r"\bresearch shows\b", "research shows [CITATION NEEDED]", "Added citation placeholder to 'research shows'"),
    (r"\b(?:many|lots of|a lot of) (patients|people)\b", r"some \1 [ADD CLINICAL DATA]", "Replaced vague quantity with placeholder for data"),
    (r"\b(?:thousands|millions) of (patients|people)\b", r"\1 [ADD CLINICAL DATA]", "Replaced unverified number with placeholder for data"),
    (r"\bamazing results\b", "results [ADD CLINICAL DATA]", "Replaced 'amazing results' with placeholder for data"),
    (r"\b(?:very|highly) effective\b", "effective [ADD CLINICAL DATA]", "Replaced vague efficacy claim"),
    (r"\b(better than|superior to|more effective than)\b", r"\1 [ADD HEAD-TO-HEAD EVIDENCE]", "Flagged comparative claim for evidence"),
    (r"\bdon't\b", "do not", "Expanded contraction for clarity"),
    (r"\bcan't\b", "cannot", "Expanded contraction for clarity"),
]

# Plain-language definitions of common medical terms. These are general
# definitions, not product claims. Add your own terms here.
GLOSSARY = {
    "ldl": "LDL (low-density lipoprotein) is often called 'bad cholesterol' because high levels can build up in artery walls.",
    "hdl": "HDL (high-density lipoprotein) is often called 'good cholesterol' because it helps carry cholesterol away from the arteries.",
    "statin": "A statin is a class of medicine that lowers cholesterol by reducing how much cholesterol the liver makes.",
    "cholesterol": "Cholesterol is a waxy, fat-like substance in the blood that the body needs, but too much can raise heart disease risk.",
    "lipid panel": "A lipid panel is a blood test that measures cholesterol and triglyceride levels.",
    "liver enzymes": "Liver enzymes are proteins measured in a blood test to check how well the liver is working.",
    "contraindication": "A contraindication is a situation in which a medicine should not be used because it may cause harm.",
    "side effect": "A side effect is an unwanted effect of a medicine in addition to its intended effect.",
    "adverse event": "An adverse event is any unwanted medical occurrence in a person taking a medicine; it may or may not be caused by the medicine.",
    "placebo": "A placebo is an inactive treatment used in clinical trials for comparison.",
    "clinical trial": "A clinical trial is a research study in people that tests whether a treatment is safe and effective.",
    "randomized": "Randomized means participants in a study are assigned to groups by chance, which makes comparisons fairer.",
    "dosage": "Dosage is the amount of medicine to take and how often to take it.",
    "indication": "An indication is the condition or use that a medicine is approved to treat.",
    "mechanism of action": "Mechanism of action describes how a medicine produces its effect in the body.",
    "hypertension": "Hypertension is the medical term for high blood pressure.",
    "diabetes": "Diabetes is a condition in which blood sugar (glucose) levels are too high.",
    "insulin": "Insulin is a hormone that helps move sugar from the blood into the body's cells.",
    "biologic": "A biologic is a medicine made from living cells or organisms, such as an antibody.",
    "biosimilar": "A biosimilar is a biologic medicine that is highly similar to an already approved biologic.",
    "monoclonal antibody": "A monoclonal antibody is a lab-made protein that targets a specific part of a cell or virus.",
    "generic": "A generic medicine contains the same active ingredient as a brand-name medicine.",
    "off-label": "Off-label use means using a medicine in a way that is not included in its approved label.",
    "pharmacokinetics": "Pharmacokinetics describes how the body absorbs, distributes, breaks down and removes a medicine.",
    "efficacy": "Efficacy is how well a treatment works under the controlled conditions of a clinical trial.",
    "arteries": "Arteries are blood vessels that carry blood from the heart to the rest of the body.",
    "stroke": "A stroke happens when blood flow to part of the brain is blocked or a blood vessel in the brain bursts.",
    "heart attack": "A heart attack happens when blood flow to part of the heart muscle is blocked.",
    "immune system": "The immune system is the body's defense against infections and other threats.",
    "chemotherapy": "Chemotherapy is treatment that uses medicines to kill fast-growing cells, such as cancer cells.",
    "oncology": "Oncology is the branch of medicine that deals with cancer.",
    "vaccine": "A vaccine is a product that trains the immune system to recognize and fight a specific infection.",
    "antibiotic": "An antibiotic is a medicine that kills bacteria or stops them from growing.",
    "inflammation": "Inflammation is the body's response to injury or infection, which can cause redness, swelling and pain.",
}

# Sections added (with placeholders) when the document is missing a topic.
MISSING_TOPIC_PLACEHOLDERS = {
    "What it is and what it treats": "[ADD APPROVED INDICATION FROM PRESCRIBING INFORMATION]",
    "Mechanism of action": "[ADD MECHANISM OF ACTION IN PLAIN LANGUAGE]",
    "Dosage and administration": "[ADD DOSAGE FROM PRESCRIBING INFORMATION]",
    "Side effects": "[ADD SAFETY INFORMATION: COMMON AND SERIOUS SIDE EFFECTS]",
    "Contraindications": "[ADD CONTRAINDICATIONS FROM PRESCRIBING INFORMATION]",
    "Warnings and precautions": "[ADD WARNINGS AND PRECAUTIONS]",
    "Drug interactions": "[ADD DRUG INTERACTIONS]",
    "Special populations": "[ADD USE IN PREGNANCY, BREASTFEEDING, CHILDREN AND OLDER ADULTS]",
    "Clinical trial evidence": "[ADD CLINICAL DATA: TRIAL NAME, NCT NUMBER, PHASE, MAIN RESULT] [CITATION NEEDED]",
    "Regulatory status": "[ADD REGULATORY STATUS AND APPROVAL DATE]",
    "Overdose and missed dose": "[ADD MISSED DOSE AND OVERDOSE INSTRUCTIONS]",
    "Storage": "[ADD STORAGE INSTRUCTIONS]",
    "When to seek medical help": "[ADD WHEN TO SEEK MEDICAL HELP]",
}

# Common heading names turned into the questions people ask AI assistants.
# {subject} is replaced with the product or condition name.
QUESTION_HEADINGS = {
    "introduction": "What is {subject}?",
    "overview": "What is {subject}?",
    "side effects": "What are the side effects of {subject}?",
    "dosage": "How should {subject} be taken?",
    "how do i take it?": "How should I take {subject}?",
    "how to take": "How should I take {subject}?",
    "warnings": "What warnings apply to {subject}?",
    "interactions": "Does {subject} interact with other medicines?",
    "who should not take {subject}?": "Who should not take {subject}?",
}


def apply_replacements(text):
    """Apply every rule in REPLACEMENT_RULES to the text.

    Args:
        text: the text to rewrite.

    Returns:
        A tuple ``(new_text, changes)`` where changes is a list of descriptions.
    """
    changes = []
    for pattern, replacement, description in REPLACEMENT_RULES:
        new_text, count = re.subn(pattern, replacement, text, flags=re.IGNORECASE)
        if count:
            text = new_text
            changes.append(description)
    # Tidy up: double spaces, "a" before a vowel, and a capital letter at the start of each sentence.
    text = re.sub(r"\s{2,}", " ", text).strip()
    text = re.sub(r"\ba (?=[aeiouAEIOU])", "an ", text)
    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    return text, list(dict.fromkeys(changes))


def _list_to_bullets(sentence):
    """Turn a sentence that lists 3+ items ("get A, B or C") into an intro line plus bullets.

    Args:
        sentence: one sentence.

    Returns:
        A list of Markdown lines (just the sentence if it has no list).
    """
    match = re.match(r"^(.*?\b(?:get|include|includes|including|such as|like|experience)\b)\s+(.+?)[.!]?$", sentence)
    if not match:
        return [sentence]
    intro, items_text = match.group(1), match.group(2)
    items = [item.strip() for item in re.split(r",\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+", items_text) if item.strip()]
    if len(items) < 3 or any(len(item.split()) > 6 for item in items):
        return [sentence]
    return [f"{intro}:"] + [f"- {item[0].upper() + item[1:]}" for item in items]


def _rewrite_paragraph(paragraph):
    """Rewrite one paragraph: apply replacements, split long ones, turn lists into bullets.

    Args:
        paragraph: a block of text (may contain list lines).

    Returns:
        A tuple ``(markdown_lines, changes)``.
    """
    raw_lines = [line for line in paragraph.split("\n") if line.strip()]

    # Paragraphs that are already lists stay lists.
    if raw_lines and all(is_list_item(line) for line in raw_lines):
        lines, changes = [], []
        for line in raw_lines:
            new_line, line_changes = apply_replacements(re.sub(r"^\s*([-*•▪◦]|\d+[.)])\s+", "", line))
            lines.append(f"- {new_line}")
            changes += line_changes
        return lines, list(dict.fromkeys(changes))

    new_text, changes = apply_replacements(" ".join(paragraph.split()))
    sentences = split_sentences(new_text) or [new_text]

    lines, buffer = [], []
    for sentence in sentences:
        bullet_lines = _list_to_bullets(sentence)
        if len(bullet_lines) > 1:
            changes.append("Turned a list of items into bullet points")
            if buffer:
                lines += [" ".join(buffer), ""]
                buffer = []
            lines += bullet_lines + [""]
        else:
            buffer.append(sentence)
            # Keep paragraphs short: at most 2 sentences.
            if len(buffer) == 2:
                lines += [" ".join(buffer), ""]
                buffer = []
    if buffer:
        lines.append(" ".join(buffer))
    if len(sentences) > 2:
        changes.append("Split a long paragraph into short paragraphs")
    return lines, list(dict.fromkeys(changes))


def _question_heading(heading, subject):
    """Turn common headings into the question people would ask an AI assistant.

    Args:
        heading: the original heading text.
        subject: the main product or condition.

    Returns:
        The improved heading (unchanged if no rule matches).
    """
    key = heading.strip().rstrip(":").lower().replace(subject.lower(), "{subject}")
    template = QUESTION_HEADINGS.get(key)
    return template.format(subject=subject) if template else heading.strip().rstrip(":")


def _glossary_for(text):
    """Return Markdown glossary lines for the medical terms that appear in the text."""
    lower = text.lower()
    lines = []
    for term, definition in GLOSSARY.items():
        if re.search(r"\b" + re.escape(term), lower):
            label = term.upper() if len(term) <= 3 else term.capitalize()
            lines.append(f"- **{label}**: {definition}")
    return lines


def rewrite_content(text, analysis, geo_scores, faqs):
    """Agent 5: rewrite weak sections and the whole document into AI-citable Markdown.

    Args:
        text: the document text.
        analysis: the dict from analyzer.analyze_content() (uses weak_sections and key_claims).
        geo_scores: the dict from geo_scorer.score_geo() (not needed by the rules,
            kept so the function signature matches the original design).
        faqs: the dict from faq_generator.discover_faqs() (uses missing_faqs).

    Returns:
        A dict with ``rewritten_sections`` (list of {original_excerpt,
        rewritten_text, changes_made}) and ``full_rewritten_content`` (Markdown).
    """
    subject = find_main_subject(text)

    # --- 1. Rewrite each weak section on its own (for the before/after view) ---
    rewritten_sections = []
    for excerpt in analysis.get("weak_sections", []):
        lines, changes = _rewrite_paragraph(excerpt.replace("...", "").strip())
        if not changes:
            changes = ["Flagged as long or vague: add specific facts and a source [CITATION NEEDED]"]
            lines = lines + ["", "[ADD SPECIFIC FACTS] [CITATION NEEDED]"]
        rewritten_sections.append({
            "original_excerpt": excerpt,
            "rewritten_text": "\n".join(lines).strip(),
            "changes_made": changes,
        })

    # --- 2. Build the full rewritten document ---
    sections = get_sections(text)
    # Title: the document's first heading if it has one, otherwise the subject.
    title = sections[0][0] if sections and sections[0][0] != "Introduction" else (subject if subject != "this treatment" else "Overview")
    out = [f"# {title}", ""]

    # Key facts up front, so the direct answer comes first.
    # (Claims that start with "It" or "This" are skipped because they make no sense on their own.)
    claims = [apply_replacements(claim)[0] for claim in analysis.get("key_claims", [])
              if not claim.split()[0].lower() in ("it", "this", "they", "these", "that")][:4]
    if claims:
        out += ["## Key facts", ""] + [f"- {claim}" for claim in claims] + [""]

    # Each original section, rewritten with a clearer heading.
    for index, (heading, body) in enumerate(sections):
        if not body.strip():
            continue  # e.g. the title line on its own
        # The text right under the title becomes a "What is ...?" section.
        if index == 0 and heading == title:
            heading = "Introduction"
        out += [f"## {_question_heading(heading, subject)}", ""]
        for block in re.split(r"\n\s*\n", body):
            if block.strip():
                lines, _ = _rewrite_paragraph(block.strip())
                out += lines + [""]

    # Placeholder sections for important missing topics.
    missing = [topic for topic, hits in topic_coverage(text).items() if hits == 0]
    if missing:
        out += ["## Information to add before publishing", ""]
        for topic in missing:
            out += [f"### {topic}", "", MISSING_TOPIC_PLACEHOLDERS[topic], ""]

    # Glossary of medical terms that appear in the document.
    glossary = _glossary_for(text)
    if glossary:
        out += ["## Key terms explained", ""] + glossary + [""]

    # Short FAQ block built from Agent 3's findings.
    faq_items = faqs.get("missing_faqs", [])[:5]
    if faq_items:
        out += ["## Frequently Asked Questions", ""]
        for faq in faq_items:
            answer = faq["suggested_answer"].replace("From the document: ", "")
            answer = answer.replace(" Rewrite this as a direct answer and add a source.", "")
            answer = apply_replacements(answer)[0]
            out += [f"### {faq['question']}", "", answer, ""]

    # References and review placeholders.
    out += ["## References", "",
            "- [CITATION NEEDED: add the prescribing information and supporting studies]", "",
            "*Last reviewed: [ADD DATE]. Medically reviewed by: [ADD NAME, CREDENTIALS].*"]

    full = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return {"rewritten_sections": rewritten_sections, "full_rewritten_content": full}
