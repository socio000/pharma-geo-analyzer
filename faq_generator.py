"""
faq_generator.py - Agent 3 (FAQ Discovery Agent).

Offline version: checks the document against a list of questions people often
ask AI assistants about medicines. Suggested answers only reuse sentences found
in the document; when the document has no answer, a placeholder is inserted.
"""

from utils import MEDICAL_TOPICS, find_main_subject, sentences_with_keywords, shorten, topic_coverage

# ----------------------------------------------------------------------------
# Question templates (edit these to change the FAQs). {subject} is replaced by
# the product or condition the document is about.
# Each topic: (question, why it matters, placeholder used when the document has no answer)
# ----------------------------------------------------------------------------

FAQ_TEMPLATES = {
    "What it is and what it treats": ("What is {subject} and what is it used for?", "This is usually the first question people ask an AI assistant, and a direct one-sentence answer is very likely to be quoted.", "[ADD APPROVED INDICATION FROM PRESCRIBING INFORMATION]"),
    "Mechanism of action": ("How does {subject} work?", "AI assistants explain how treatments work; a plain-language mechanism makes the page a citable source.", "[ADD MECHANISM OF ACTION]"),
    "Dosage and administration": ("How should I take {subject}, and what is the usual dose?", "Dosing questions are very common, and AI assistants need a clear, sourced answer.", "[ADD DOSAGE FROM PRESCRIBING INFORMATION]"),
    "Side effects": ("What are the common and serious side effects of {subject}?", "Safety is one of the top questions, and balanced side-effect information builds trust.", "[ADD SAFETY INFORMATION]"),
    "Contraindications": ("Who should not take {subject}?", "Contraindications protect patients and are expected in trustworthy medical content.", "[ADD CONTRAINDICATIONS FROM PRESCRIBING INFORMATION]"),
    "Warnings and precautions": ("What warnings and precautions should I know about before taking {subject}?", "Warnings are required for fair balance and help AI assistants give safe answers.", "[ADD WARNINGS AND PRECAUTIONS]"),
    "Drug interactions": ("Does {subject} interact with other medicines, food or alcohol?", "Interaction questions are frequent, and a clear answer makes the page more useful and citable.", "[ADD DRUG INTERACTIONS]"),
    "Special populations": ("Can {subject} be used during pregnancy, while breastfeeding, or in children and older adults?", "People often ask about their own situation; covering special groups increases relevance.", "[ADD SPECIAL POPULATIONS INFORMATION]"),
    "Clinical trial evidence": ("What clinical evidence supports {subject}?", "AI assistants favor content that names its evidence; trial results raise credibility.", "[ADD CLINICAL DATA] [CITATION NEEDED]"),
    "Regulatory status": ("Is {subject} approved by the FDA or EMA?", "Approval status is a strong trust signal that AI assistants look for.", "[ADD REGULATORY STATUS AND APPROVAL DATE]"),
    "Overdose and missed dose": ("What should I do if I miss a dose or take too much {subject}?", "Practical safety questions are common and are rarely answered clearly.", "[ADD MISSED DOSE AND OVERDOSE INSTRUCTIONS]"),
    "Storage": ("How should {subject} be stored?", "A short storage answer completes the page and answers a common practical question.", "[ADD STORAGE INSTRUCTIONS]"),
    "When to seek medical help": ("When should I call my doctor or get emergency help?", "Clear 'when to seek help' guidance is a key safety and trust signal.", "[ADD WHEN TO SEEK MEDICAL HELP]"),
}

# Extra general questions used when there are fewer than 8 gaps.
GENERAL_FAQS = [
    ("How long does it take for {subject} to work?", "Timing questions are very common and are rarely answered directly.", "[ADD TIME TO EFFECT FROM CLINICAL DATA]"),
    ("How long will I need to take {subject}?", "Duration of treatment is a frequent patient question.", "[ADD TREATMENT DURATION]"),
    ("How much does {subject} cost, and is it covered by insurance?", "Cost and access questions are common and show the page answers real needs.", "[ADD COST AND ACCESS INFORMATION]"),
    ("Are there alternatives to {subject}?", "People ask AI assistants to compare options; mentioning alternatives fairly adds balance.", "[ADD ALTERNATIVES] [CITATION NEEDED]"),
]

MIN_FAQS, MAX_FAQS = 8, 12


def _suggested_answer(text, topic, placeholder):
    """Build a short answer from the document's own sentences, or a placeholder.

    Args:
        text: the document text.
        topic: a key of MEDICAL_TOPICS (or None for general questions).
        placeholder: text used when the document has no answer.

    Returns:
        The suggested answer string.
    """
    if topic:
        sentences = sentences_with_keywords(text, MEDICAL_TOPICS[topic], limit=2)
        if sentences:
            answer = " ".join(shorten(s, 220) for s in sentences)
            return f"From the document: {answer} Rewrite this as a direct answer and add a source. [CITATION NEEDED]"
    return f"The document does not answer this. {placeholder}"


def discover_faqs(text, analysis):
    """Agent 3: find missing FAQs and missing medical topics.

    Args:
        text: the document text.
        analysis: the dict returned by analyzer.analyze_content() (not needed by the rules,
            kept so the function signature matches the original design).

    Returns:
        A dict with ``missing_faqs`` (list of {question, why_it_matters,
        suggested_answer}) and ``missing_medical_topics`` (list of {topic, reason}).
    """
    subject = find_main_subject(text)
    coverage = topic_coverage(text)

    # 1. Topics with no hits are missing; topics with one hit are too thin.
    missing_topics, thin_topics = [], []
    for topic, hits in coverage.items():
        if hits == 0:
            missing_topics.append({"topic": topic, "reason": f"The document never covers {topic.lower()}, which people commonly ask AI assistants about."})
        elif hits == 1:
            thin_topics.append(topic)
            missing_topics.append({"topic": topic, "reason": f"{topic} is only mentioned briefly; expand it into a clear section."})

    # 2. FAQs: missing topics first, then thin ones, then well-covered ones (as "make it a direct answer").
    ordered_topics = (
        [t for t, h in coverage.items() if h == 0]
        + thin_topics
        + [t for t, h in sorted(coverage.items(), key=lambda item: item[1]) if h > 1]
    )
    faqs = []
    for topic in ordered_topics:
        question, why, placeholder = FAQ_TEMPLATES[topic]
        faqs.append({
            "question": question.format(subject=subject),
            "why_it_matters": why,
            "suggested_answer": _suggested_answer(text, topic, placeholder),
        })
        if len(faqs) >= MAX_FAQS:
            break

    # 3. Top up with general questions if there are fewer than the minimum.
    for question, why, placeholder in GENERAL_FAQS:
        if len(faqs) >= MIN_FAQS:
            break
        faqs.append({"question": question.format(subject=subject), "why_it_matters": why,
                     "suggested_answer": _suggested_answer(text, None, placeholder)})

    return {"missing_faqs": faqs[:MAX_FAQS], "missing_medical_topics": missing_topics}
