"""
report_generator.py - Agent 6 (Report Generator) plus PDF and DOCX export.

Offline version:
  * generate_report(all_results): writes the executive summary, prioritized
    suggestions and final recommendations from fixed rules, then assembles the report.
  * build_pdf(report): turns the report into PDF bytes with reportlab.
  * build_docx(rewrite_result): turns the rewritten Markdown into DOCX bytes with python-docx.
"""

import io
import re
from datetime import datetime
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# The report sections, in the order they appear everywhere.
REPORT_SECTIONS = [
    "Executive Summary",
    "GEO Score",
    "AI Citation Readiness Score",
    "AI Readability Score",
    "Medical Authority and Credibility",
    "Missing FAQs",
    "Missing Medical Topics",
    "GEO Improvement Suggestions",
    "AI-Friendly Rewritten Content",
    "Final Recommendations",
]

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}

DISCLAIMER = (
    "Automated, rule-based analysis. Not medical or regulatory advice. Review all content with qualified "
    "medical, legal and regulatory experts before publishing."
)

# ----------------------------------------------------------------------------
# Suggestion rules (edit these to change the suggestions)
# Each rule: (keyword to look for in the weaknesses / missing signals, priority,
#             suggestion, reason, expected impact)
# ----------------------------------------------------------------------------

SUGGESTION_RULES = [
    ("no named sources", "High", "Add citations to peer-reviewed studies, guidelines or the prescribing information for every efficacy and safety claim.",
     "AI assistants prefer content that shows where its facts come from, especially for health topics.", "Higher citation readiness and credibility; more likely to be quoted as a source."),
    ("efficacy claims with no supporting source", "High", "Support every efficacy claim with a specific source and number, or remove it.",
     "Unsupported medical claims lower trust and create compliance risk.", "Fewer compliance risks; claims become quotable facts."),
    ("promotional or absolute language", "High", "Replace absolute or promotional words ('cures', 'very safe', 'revolutionary') with balanced, label-consistent wording.",
     "Absolute claims are a regulatory red flag and make AI assistants less likely to trust the page.", "Lower compliance risk and higher credibility."),
    ("few or no specific statistics", "High", "Add specific, sourced numbers (for example trial results, percentages, populations studied).",
     "Concrete statistics are among the most quoted elements in AI answers.", "Higher citation readiness."),
    ("no headings", "High", "Organize the content under clear H2/H3 headings, ideally phrased as the questions people ask.",
     "Headings let AI assistants find and extract the answer to a specific question.", "Higher readability and better matching to user questions."),
    ("missing dates or author", "Medium", "Add an author byline, a medical reviewer with credentials and a 'last reviewed' date.",
     "Expertise and freshness signals (E-E-A-T) help AI assistants decide which health sources to trust.", "Higher credibility and citation readiness."),
    ("few named entities", "Medium", "Use full names for the medicine (brand and generic), the condition, organizations and trials.",
     "Named entities help AI assistants connect the content to what users ask about.", "Better matching to queries and more precise citations."),
    ("few short, self-contained", "Medium", "Write key facts as short, self-contained sentences that name the subject (8-25 words).",
     "AI assistants quote single sentences; each should make sense on its own.", "More quotable sentences; higher citation readiness."),
    ("no bullet or numbered lists", "Medium", "Use bullet lists for side effects, steps, warnings and key facts.",
     "Lists are easy for AI assistants to extract and reuse.", "Higher readability."),
    ("paragraphs are long", "Medium", "Break long paragraphs into 1-3 sentence paragraphs and put the direct answer first.",
     "Short paragraphs make the main point easy to find and extract.", "Higher readability."),
    ("walls of text", "Medium", "Split any paragraph over 150 words into shorter paragraphs or a list.",
     "Long blocks hide key facts from both readers and AI assistants.", "Higher readability."),
    ("hard to read", "Medium", "Use simpler words and shorter sentences (aim for a Flesch reading ease of 50 or more).",
     "Plain language makes content easier to summarize correctly.", "Higher readability and wider audience reach."),
    ("vague claims", "Medium", "Replace vague phrases ('many patients', 'studies show') with specific, sourced facts.",
     "Vague statements cannot be cited or verified.", "Higher citation readiness."),
    ("rarely defined", "Low", "Define medical terms in plain language the first time they appear, or add a short glossary.",
     "Definitions are often quoted directly by AI assistants answering 'what is' questions.", "Better readability and more 'what is' citations."),
    ("heavy technical jargon", "Low", "Reduce technical jargon or explain it for the target audience.",
     "Jargon makes content harder to summarize for general users.", "Higher readability."),
    ("opening paragraph is long", "Low", "Start with a 1-2 sentence direct answer summarizing what the medicine is and who it is for.",
     "AI assistants often quote the first clear answer they find.", "More likely to be used as the summary answer."),
]


# ----------------------------------------------------------------------------
# Agent 6: Report Generator
# ----------------------------------------------------------------------------

def _build_suggestions(geo, faqs, authority):
    """Create prioritized GEO improvement suggestions from the other agents' findings.

    Args:
        geo: output of geo_scorer.score_geo().
        faqs: output of faq_generator.discover_faqs().
        authority: output of analyzer.review_authority().

    Returns:
        A list of suggestion dicts sorted High -> Medium -> Low.
    """
    findings = " ".join(geo.get("weaknesses", []) + authority.get("evidence_signals_missing", [])).lower()
    suggestions = []
    for keyword, priority, suggestion, reason, impact in SUGGESTION_RULES:
        if keyword in findings:
            suggestions.append({"priority": priority, "suggestion": suggestion, "reason": reason, "expected_impact": impact})

    # Compliance risks marked High always produce a High suggestion.
    high_risks = [r for r in authority.get("compliance_risks", []) if r.get("severity") == "High"]
    if high_risks:
        suggestions.append({
            "priority": "High",
            "suggestion": f"Fix the {len(high_risks)} high-severity compliance risk(s) listed in the authority review (for example: {high_risks[0]['risk']}).",
            "reason": "High-severity risks can block MLR approval and reduce trust.",
            "expected_impact": "Lower regulatory risk and higher credibility.",
        })

    # Missing medical topics.
    missing = [t["topic"] for t in faqs.get("missing_medical_topics", [])]
    if missing:
        priority = "High" if any(t in missing for t in ("Side effects", "Contraindications", "Warnings and precautions")) else "Medium"
        suggestions.append({
            "priority": priority,
            "suggestion": f"Add sections for the missing or thin topics: {', '.join(missing[:6])}{'...' if len(missing) > 6 else ''}.",
            "reason": "Complete topic coverage lets AI assistants answer more questions from this one page.",
            "expected_impact": "Higher topical completeness and GEO score.",
        })

    # FAQ block.
    if faqs.get("missing_faqs"):
        suggestions.append({
            "priority": "Medium",
            "suggestion": "Add an FAQ section answering the missing questions listed in this report, with short, sourced answers.",
            "reason": "FAQ formats match how people phrase questions to AI assistants.",
            "expected_impact": "More matches to user questions; more direct citations.",
        })

    suggestions.sort(key=lambda s: PRIORITY_ORDER.get(s["priority"].lower(), 1))
    return suggestions[:12]


def _executive_summary(analysis, geo, faqs, authority, suggestions):
    """Write the executive summary from the findings, using fill-in-the-blank sentences.

    Returns:
        The summary text (about 150-250 words).
    """
    def band(score):
        """Turn a score into a word."""
        return "excellent" if score >= 80 else "good" if score >= 60 else "in need of work" if score >= 40 else "poor"

    high_risks = [r for r in authority.get("compliance_risks", []) if r.get("severity") == "High"]
    missing_topics = [t["topic"] for t in faqs.get("missing_medical_topics", [])]
    high_priority = [s["suggestion"] for s in suggestions if s["priority"] == "High"]

    parts = [
        f"This document appears to be a {analysis.get('document_type', 'medical document').lower()} written for "
        f"{analysis.get('target_audience', 'a general audience').lower()}.",
        f"Its overall GEO score is {geo.get('geo_score', 0)}/100, which is {band(geo.get('geo_score', 0))}. "
        f"AI citation readiness scores {geo.get('ai_citation_readiness_score', 0)}/100 and AI readability scores "
        f"{geo.get('ai_readability_score', 0)}/100.",
        f"Medical credibility scores {authority.get('credibility_score', 0)}/100. {authority.get('credibility_justification', '')}",
    ]
    if geo.get("strengths"):
        parts.append(f"Its main strengths are: {'; '.join(s.lower() for s in geo['strengths'][:3])}.")
    if geo.get("weaknesses"):
        parts.append(f"The biggest weaknesses for AI visibility are: {'; '.join(w.lower() for w in geo['weaknesses'][:3])}.")
    if high_risks:
        parts.append(f"{len(high_risks)} high-severity compliance risk(s) were flagged and should be fixed first.")
    if missing_topics:
        parts.append(f"The content does not fully cover {len(missing_topics)} important medical topic(s), including "
                     f"{', '.join(t.lower() for t in missing_topics[:4])}.")
    if high_priority:
        parts.append(f"The highest-impact next step is to {high_priority[0][0].lower() + high_priority[0][1:]}")
    parts.append("This analysis was produced by automated rules and must be reviewed by qualified medical, legal and "
                 "regulatory experts before any content is published.")
    return " ".join(parts)


def _final_recommendations(suggestions, authority):
    """Create the ordered list of final next steps.

    Returns:
        A list of 4-8 short recommendation strings.
    """
    steps = [s["suggestion"] for s in suggestions if s["priority"] == "High"][:3]
    steps += [s["suggestion"] for s in suggestions if s["priority"] == "Medium"][:2]
    steps += [
        "Use the rewritten content in this report as a starting draft and replace every placeholder such as [CITATION NEEDED] with verified information.",
        "Send the final version through medical, legal and regulatory (MLR) review before publishing.",
        "Re-run this analysis on the revised content to confirm the scores improved.",
    ]
    return list(dict.fromkeys(steps))[:8]


def generate_report(all_results):
    """Agent 6: write the summary parts with rules and assemble the full report.

    Args:
        all_results: a dict with keys ``analysis``, ``geo_scores``, ``faqs``,
            ``authority``, ``rewrite`` (outputs of agents 1-5) and optionally
            ``file_name``.

    Returns:
        A report dict with metadata (title, date, file_name, scores) and a
        ``sections`` dict holding each of the 10 report sections in order.
    """
    analysis = all_results.get("analysis", {})
    geo = all_results.get("geo_scores", {})
    faqs = all_results.get("faqs", {})
    authority = all_results.get("authority", {})
    rewrite = all_results.get("rewrite", {})

    # 1. Prioritized suggestions, then the summary and final steps that build on them.
    suggestions = _build_suggestions(geo, faqs, authority)
    summary = _executive_summary(analysis, geo, faqs, authority, suggestions)
    final_recommendations = _final_recommendations(suggestions, authority)

    # 2. Put everything into one report dict with the sections in order.
    return assemble_report(
        file_name=all_results.get("file_name", "Uploaded document"),
        analysis=analysis, geo=geo, faqs=faqs, authority=authority, rewrite=rewrite,
        executive_summary=summary, suggestions=suggestions, final_recommendations=final_recommendations,
    )


def assemble_report(file_name, analysis, geo, faqs, authority, rewrite,
                    executive_summary, suggestions, final_recommendations):
    """Put all agent results into one report dict (no API call).

    This is split out from generate_report() so it can be tested with dummy data.

    Args:
        file_name: name of the analyzed file.
        analysis, geo, faqs, authority, rewrite: outputs of agents 1-5.
        executive_summary: text from Agent 6.
        suggestions: prioritized suggestion dicts from Agent 6.
        final_recommendations: list of strings from Agent 6.

    Returns:
        The report dict.
    """
    sections = {
        "Executive Summary": {"text": executive_summary},
        "GEO Score": {
            "score": geo.get("geo_score", 0),
            "justification": geo.get("geo_score_justification", ""),
            "strengths": geo.get("strengths", []),
            "weaknesses": geo.get("weaknesses", []),
        },
        "AI Citation Readiness Score": {
            "score": geo.get("ai_citation_readiness_score", 0),
            "justification": geo.get("ai_citation_readiness_justification", ""),
        },
        "AI Readability Score": {
            "score": geo.get("ai_readability_score", 0),
            "justification": geo.get("ai_readability_justification", ""),
        },
        "Medical Authority and Credibility": authority,
        "Missing FAQs": faqs.get("missing_faqs", []),
        "Missing Medical Topics": faqs.get("missing_medical_topics", []),
        "GEO Improvement Suggestions": suggestions,
        "AI-Friendly Rewritten Content": rewrite,
        "Final Recommendations": final_recommendations,
    }
    return {
        "title": "Pharma GEO Analysis Report",
        "date": datetime.now().strftime("%d %B %Y, %H:%M"),
        "file_name": file_name,
        "document_type": analysis.get("document_type", ""),
        "target_audience": analysis.get("target_audience", ""),
        "scores": {
            "GEO Score": geo.get("geo_score", 0),
            "AI Citation Readiness": geo.get("ai_citation_readiness_score", 0),
            "AI Readability": geo.get("ai_readability_score", 0),
            "Credibility": authority.get("credibility_score", 0),
        },
        "sections": sections,
        "disclaimer": DISCLAIMER,
    }


# ----------------------------------------------------------------------------
# PDF export (reportlab)
# ----------------------------------------------------------------------------

# Characters the built-in PDF fonts cannot draw, with safe replacements.
_PDF_CHAR_REPLACEMENTS = {
    "≥": ">=", "≤": "<=", "→": "->", "←": "<-",
    "≈": "~", "≠": "!=", " ": " ", "​": "",
    "✓": "v", "✔": "v", "✗": "x", "μ": "µ",
}


def _pdf_text(text):
    """Make text safe for a reportlab Paragraph: replace unsupported characters,
    escape &, < and >, and turn simple Markdown bold/italic into PDF tags.

    Args:
        text: any string.

    Returns:
        A string safe to pass to reportlab's Paragraph.
    """
    text = str(text or "")
    for char, replacement in _PDF_CHAR_REPLACEMENTS.items():
        text = text.replace(char, replacement)
    # Drop any other character outside the range the standard fonts support.
    text = "".join(ch if ord(ch) < 256 or ch in "‘’“”–—•…™€" else "?" for ch in text)
    text = escape(text)
    # **bold** and *italic* -> <b> and <i>
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", text)
    return text


def _pdf_styles():
    """Create the paragraph styles used in the PDF.

    Returns:
        A dict of style name -> ParagraphStyle.
    """
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("TitleX", parent=base["Title"], fontSize=22, spaceAfter=6,
                                textColor=colors.HexColor("#0B3D63")),
        "meta": ParagraphStyle("Meta", parent=base["Normal"], alignment=TA_CENTER,
                               textColor=colors.HexColor("#555555"), fontSize=9.5),
        "h1": ParagraphStyle("H1", parent=base["Heading1"], fontSize=16, spaceBefore=14,
                             spaceAfter=6, textColor=colors.HexColor("#0B3D63")),
        "h2": ParagraphStyle("H2", parent=base["Heading2"], fontSize=13, spaceBefore=10, spaceAfter=4),
        "h3": ParagraphStyle("H3", parent=base["Heading3"], fontSize=11.5, spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("Body", parent=base["BodyText"], fontSize=10, leading=14, spaceAfter=5),
        "small": ParagraphStyle("Small", parent=base["BodyText"], fontSize=8.5, leading=11,
                                textColor=colors.HexColor("#555555")),
        "quote": ParagraphStyle("Quote", parent=base["BodyText"], fontSize=9.5, leading=13,
                                leftIndent=12, textColor=colors.HexColor("#444444"),
                                backColor=colors.HexColor("#F3F5F7"), borderPadding=5, spaceAfter=6),
        "cell": ParagraphStyle("Cell", parent=base["BodyText"], fontSize=9, leading=12),
        "cell_bold": ParagraphStyle("CellBold", parent=base["BodyText"], fontSize=9.5,
                                    leading=12, fontName="Helvetica-Bold", textColor=colors.white),
    }


def _bullets(items, style):
    """Build a bullet list flowable from a list of strings.

    Args:
        items: list of strings.
        style: the ParagraphStyle for each item.

    Returns:
        A ListFlowable, or a Paragraph saying "None" when the list is empty.
    """
    items = [item for item in items if str(item).strip()]
    if not items:
        return Paragraph("<i>None.</i>", style)
    return ListFlowable(
        [ListItem(Paragraph(_pdf_text(item), style), leftIndent=12) for item in items],
        bulletType="bullet", start="•", leftIndent=12, bulletFontSize=8,
    )


def _markdown_to_flowables(markdown, styles):
    """Convert simple Markdown (headings, bullets, numbered lists, paragraphs) to PDF flowables.

    Args:
        markdown: the Markdown text.
        styles: the dict from _pdf_styles().

    Returns:
        A list of reportlab flowables.
    """
    flowables, bullet_buffer, paragraph_buffer = [], [], []

    def flush_paragraph():
        """Write any collected paragraph lines as one Paragraph."""
        if paragraph_buffer:
            flowables.append(Paragraph(_pdf_text(" ".join(paragraph_buffer)), styles["body"]))
            paragraph_buffer.clear()

    def flush_bullets():
        """Write any collected bullet lines as one list."""
        if bullet_buffer:
            flowables.append(_bullets(list(bullet_buffer), styles["body"]))
            bullet_buffer.clear()

    for raw_line in (markdown or "").split("\n"):
        line = raw_line.strip()
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        bullet = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", line)
        if not line:
            flush_paragraph(); flush_bullets()
        elif heading:
            flush_paragraph(); flush_bullets()
            level = len(heading.group(1))
            style = styles["h2"] if level <= 2 else styles["h3"]
            flowables.append(Paragraph(_pdf_text(heading.group(2)), style))
        elif bullet:
            flush_paragraph()
            bullet_buffer.append(bullet.group(1))
        else:
            flush_bullets()
            paragraph_buffer.append(line)
    flush_paragraph(); flush_bullets()
    return flowables


def build_pdf(report):
    """Create the full analysis report as a PDF.

    Args:
        report: the dict returned by generate_report() / assemble_report().

    Returns:
        The PDF file as bytes (ready for st.download_button).
    """
    styles = _pdf_styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, title=report.get("title", "Pharma GEO Analysis Report"),
        leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
    )
    story = []
    sections = report.get("sections", {})

    # --- Title block: title, date, source file ---
    story.append(Paragraph(_pdf_text(report.get("title")), styles["title"]))
    story.append(Paragraph(f"Generated: {_pdf_text(report.get('date'))}", styles["meta"]))
    story.append(Paragraph(f"Source file: {_pdf_text(report.get('file_name'))}", styles["meta"]))
    if report.get("document_type"):
        story.append(Paragraph(
            f"Document type: {_pdf_text(report['document_type'])} | Audience: {_pdf_text(report.get('target_audience'))}",
            styles["meta"]))
    story.append(Spacer(1, 12))

    # --- Scores table ---
    justifications = {
        "GEO Score": sections.get("GEO Score", {}).get("justification", ""),
        "AI Citation Readiness": sections.get("AI Citation Readiness Score", {}).get("justification", ""),
        "AI Readability": sections.get("AI Readability Score", {}).get("justification", ""),
        "Credibility": sections.get("Medical Authority and Credibility", {}).get("credibility_justification", ""),
    }
    table_rows = [[Paragraph("Metric", styles["cell_bold"]), Paragraph("Score", styles["cell_bold"]),
                   Paragraph("Why", styles["cell_bold"])]]
    for name, score in report.get("scores", {}).items():
        table_rows.append([Paragraph(f"<b>{_pdf_text(name)}</b>", styles["cell"]),
                           Paragraph(f"<b>{score}</b> / 100", styles["cell"]),
                           Paragraph(_pdf_text(justifications.get(name, "")), styles["cell"])])
    table = Table(table_rows, colWidths=[4.2 * cm, 2.3 * cm, 10.5 * cm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B3D63")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F5F7")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<i>{_pdf_text(report.get('disclaimer', DISCLAIMER))}</i>", styles["small"]))

    # --- Each section with a heading ---
    for number, name in enumerate(REPORT_SECTIONS, start=1):
        content = sections.get(name)
        if name == "AI-Friendly Rewritten Content":
            story.append(PageBreak())  # the rewrite is long, so start it on a new page
        story.append(Paragraph(f"{number}. {_pdf_text(name)}", styles["h1"]))

        if name == "Executive Summary":
            for para in str(content.get("text", "")).split("\n"):
                if para.strip():
                    story.append(Paragraph(_pdf_text(para), styles["body"]))

        elif name in ("GEO Score", "AI Citation Readiness Score", "AI Readability Score"):
            story.append(Paragraph(f"<b>Score: {content.get('score', 0)} / 100</b>", styles["body"]))
            story.append(Paragraph(_pdf_text(content.get("justification", "")), styles["body"]))
            if name == "GEO Score":
                story.append(Paragraph("Strengths", styles["h3"]))
                story.append(_bullets(content.get("strengths", []), styles["body"]))
                story.append(Paragraph("Weaknesses", styles["h3"]))
                story.append(_bullets(content.get("weaknesses", []), styles["body"]))

        elif name == "Medical Authority and Credibility":
            story.append(Paragraph(f"<b>Credibility score: {content.get('credibility_score', 0)} / 100</b>", styles["body"]))
            story.append(Paragraph(_pdf_text(content.get("credibility_justification", "")), styles["body"]))
            story.append(Paragraph("Evidence signals found", styles["h3"]))
            story.append(_bullets(content.get("evidence_signals_found", []), styles["body"]))
            story.append(Paragraph("Evidence signals missing", styles["h3"]))
            story.append(_bullets(content.get("evidence_signals_missing", []), styles["body"]))
            story.append(Paragraph("Compliance risks", styles["h3"]))
            risks = [f"<b>[{r.get('severity', '')}]</b> {r.get('risk', '')}"
                     + (f' (excerpt: "{r["excerpt"]}")' if r.get("excerpt") else "")
                     for r in content.get("compliance_risks", [])]
            story.append(_bullets(risks, styles["body"]))
            story.append(Paragraph("Recommendations", styles["h3"]))
            story.append(_bullets(content.get("recommendations", []), styles["body"]))

        elif name == "Missing FAQs":
            if not content:
                story.append(Paragraph("<i>None.</i>", styles["body"]))
            for i, faq in enumerate(content or [], start=1):
                story.append(Paragraph(f"Q{i}. {_pdf_text(faq.get('question'))}", styles["h3"]))
                story.append(Paragraph(f"<b>Why it matters:</b> {_pdf_text(faq.get('why_it_matters'))}", styles["body"]))
                story.append(Paragraph(f"<b>Suggested answer:</b> {_pdf_text(faq.get('suggested_answer'))}", styles["body"]))

        elif name == "Missing Medical Topics":
            items = [f"**{t.get('topic', '')}**" + (f": {t['reason']}" if t.get("reason") else "")
                     for t in content or []]
            story.append(_bullets(items, styles["body"]))

        elif name == "GEO Improvement Suggestions":
            if not content:
                story.append(Paragraph("<i>None.</i>", styles["body"]))
            for s in content or []:
                story.append(Paragraph(f"[{_pdf_text(s.get('priority'))}] {_pdf_text(s.get('suggestion'))}", styles["h3"]))
                story.append(Paragraph(f"<b>Reason:</b> {_pdf_text(s.get('reason'))}", styles["body"]))
                story.append(Paragraph(f"<b>Expected impact:</b> {_pdf_text(s.get('expected_impact'))}", styles["body"]))

        elif name == "AI-Friendly Rewritten Content":
            for i, sec in enumerate(content.get("rewritten_sections", []), start=1):
                story.append(Paragraph(f"Section {i}: before", styles["h3"]))
                story.append(Paragraph(_pdf_text(sec.get("original_excerpt")), styles["quote"]))
                story.append(Paragraph(f"Section {i}: after", styles["h3"]))
                story.extend(_markdown_to_flowables(sec.get("rewritten_text", ""), styles))
                story.append(Paragraph("<b>Changes made:</b>", styles["body"]))
                story.append(_bullets(sec.get("changes_made", []), styles["body"]))
            story.append(Paragraph("Full rewritten content", styles["h2"]))
            story.extend(_markdown_to_flowables(content.get("full_rewritten_content", ""), styles))

        elif name == "Final Recommendations":
            story.append(_bullets(content or [], styles["body"]))

    # Disclaimer at the very end too.
    story.append(Spacer(1, 14))
    story.append(Paragraph(f"<i>{_pdf_text(report.get('disclaimer', DISCLAIMER))}</i>", styles["small"]))

    # Page numbers in the footer of every page.
    def add_page_number(canvas, document):
        """Draw the page number and app name at the bottom of each page."""
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(2 * cm, 1.2 * cm, "Pharma GEO Analyzer")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    return buffer.getvalue()


# ----------------------------------------------------------------------------
# DOCX export (python-docx)
# ----------------------------------------------------------------------------

def _add_markdown_runs(paragraph, text):
    """Add text to a Word paragraph, turning **bold** and *italic* into real formatting.

    Args:
        paragraph: a python-docx Paragraph.
        text: one line of Markdown text.
    """
    # Split into pieces like "**bold**", "*italic*" and plain text.
    for piece in re.split(r"(\*\*.+?\*\*|\*[^*\s][^*]*?\*)", text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            paragraph.add_run(piece[2:-2]).bold = True
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            paragraph.add_run(piece[1:-1]).italic = True
        else:
            paragraph.add_run(piece)


def build_docx(rewrite_result):
    """Create a Word document from the rewritten content.

    Markdown headings (#, ##, ###) become Word headings, "- " / "* " lines become
    bullets and "1. " lines become numbered items.

    Args:
        rewrite_result: the dict returned by rewriter.rewrite_content().

    Returns:
        The DOCX file as bytes (ready for st.download_button).
    """
    document = Document()

    # Use a readable default font.
    normal_style = document.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(11)

    # Title and disclaimer at the top.
    document.add_heading("AI-Friendly Rewritten Content", level=0)
    note = document.add_paragraph()
    note_run = note.add_run(
        DISCLAIMER + " Replace every placeholder such as [CITATION NEEDED] or [ADD CLINICAL DATA] "
        "with verified information before publishing."
    )
    note_run.italic = True
    note_run.font.size = Pt(9)

    markdown = rewrite_result.get("full_rewritten_content", "") or ""
    # If the full version is missing, fall back to the individual rewritten sections.
    if not markdown.strip():
        markdown = "\n\n".join(sec.get("rewritten_text", "") for sec in rewrite_result.get("rewritten_sections", []))

    # Convert the Markdown line by line.
    for raw_line in markdown.split("\n"):
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue  # empty lines just separate paragraphs

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        numbered = re.match(r"^\d+[.)]\s+(.*)$", stripped)

        if heading:
            # "# Title" -> Heading 1, "## Section" -> Heading 2, and so on (max level 4).
            level = min(len(heading.group(1)), 4)
            document.add_heading(heading.group(2).replace("**", "").strip(), level=level)
        elif bullet:
            # Indented bullets (2+ spaces) become second-level bullets.
            indent = len(line) - len(line.lstrip())
            style = "List Bullet 2" if indent >= 2 else "List Bullet"
            _add_markdown_runs(document.add_paragraph(style=style), bullet.group(1))
        elif numbered:
            _add_markdown_runs(document.add_paragraph(style="List Number"), numbered.group(1))
        elif re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            continue  # skip Markdown horizontal rules
        else:
            _add_markdown_runs(document.add_paragraph(), stripped)

    # Save to memory and return the bytes.
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
