"""
app.py - The Streamlit user interface for the Pharma GEO Analyzer.

Run it with:   streamlit run app.py

Flow: upload a file -> click Analyze -> 6 agents run one after another ->
the report is shown on the page -> download it as PDF / DOCX.

Everything runs on your own computer: no API key, no internet, no cost.
"""

import logging

import streamlit as st

from analyzer import analyze_content, review_authority
from faq_generator import discover_faqs
from geo_scorer import score_geo
from report_generator import DISCLAIMER, build_docx, build_pdf, generate_report
from rewriter import rewrite_content
from utils import AppError, extract_text, get_max_input_chars, truncate_text

logger = logging.getLogger("pharma_geo.app")

# The 6 steps, with the status message shown while each one runs.
STEPS = [
    "Agent 1/6: Analyzing the content...",
    "Agent 2/6: Scoring GEO, citation readiness and readability...",
    "Agent 3/6: Discovering missing FAQs and medical topics...",
    "Agent 4/6: Reviewing medical authority and compliance...",
    "Agent 5/6: Rewriting weak sections into AI-friendly content...",
    "Agent 6/6: Writing the final report...",
]


def show_sidebar():
    """Draw the sidebar: instructions, the mode and the medical disclaimer."""
    with st.sidebar:
        st.header("How to use")
        st.markdown(
            "1. Upload a **PDF, DOCX or TXT** file with pharma, healthcare, biotech or medical content.\n"
            "2. Click **Analyze**.\n"
            "3. Wait a few seconds while 6 rule-based agents review it.\n"
            "4. Read the report in the tabs.\n"
            "5. Download the **PDF report** and the **rewritten DOCX**."
        )
        st.divider()
        st.markdown("**Mode:** offline, rule-based (no API, no internet, free)")
        st.markdown(f"**Max input:** {get_max_input_chars():,} characters")
        st.divider()
        st.warning(DISCLAIMER, icon="⚕️")


def run_pipeline(text, file_name):
    """Run the 6 agents one after another, updating a progress bar and status box.

    Args:
        text: the (possibly truncated) document text.
        file_name: the name of the uploaded file (shown in the report).

    Returns:
        A dict with every agent's output plus the final report.
    """
    progress = st.progress(0, text="Starting analysis...")
    results = {"file_name": file_name}

    with st.status("Running the 6 GEO agents...", expanded=True) as status:
        # Agent 1: what is this document?
        status.update(label=STEPS[0]); st.write(STEPS[0])
        results["analysis"] = analyze_content(text)
        progress.progress(1 / 6, text="Content analyzed")

        # Agent 2: how AI-ready is it? (uses Agent 1's output)
        status.update(label=STEPS[1]); st.write(STEPS[1])
        results["geo_scores"] = score_geo(text, results["analysis"])
        progress.progress(2 / 6, text="GEO scores ready")

        # Agent 3: which questions and topics are missing? (uses Agent 1's output)
        status.update(label=STEPS[2]); st.write(STEPS[2])
        results["faqs"] = discover_faqs(text, results["analysis"])
        progress.progress(3 / 6, text="FAQs discovered")

        # Agent 4: how credible and compliant is it?
        status.update(label=STEPS[3]); st.write(STEPS[3])
        results["authority"] = review_authority(text)
        progress.progress(4 / 6, text="Authority reviewed")

        # Agent 5: rewrite the weak parts (uses Agents 1, 2 and 3)
        status.update(label=STEPS[4]); st.write(STEPS[4])
        results["rewrite"] = rewrite_content(text, results["analysis"], results["geo_scores"], results["faqs"])
        progress.progress(5 / 6, text="Content rewritten")

        # Agent 6: put it all together
        status.update(label=STEPS[5]); st.write(STEPS[5])
        results["report"] = generate_report(results)
        progress.progress(1.0, text="Done!")

        # Build the download files once, now, so download clicks are instant.
        results["pdf_bytes"] = build_pdf(results["report"])
        results["docx_bytes"] = build_docx(results["rewrite"])

        status.update(label="Analysis complete ✅", state="complete", expanded=False)

    return results


def show_list(items, empty_text="None found."):
    """Show a list of strings as Markdown bullets (or a short note if empty).

    Args:
        items: list of strings.
        empty_text: what to show when the list is empty.
    """
    if items:
        st.markdown("\n".join(f"- {item}" for item in items))
    else:
        st.caption(empty_text)


def show_results(results):
    """Draw the metric cards, the 7 tabs and the download buttons.

    Args:
        results: the dict returned by run_pipeline().
    """
    report = results["report"]
    sections = report["sections"]
    geo = results["geo_scores"]
    authority = results["authority"]

    st.subheader(f"Results for: {results['file_name']}")
    st.caption(f"{report.get('document_type', '')} · Audience: {report.get('target_audience', '')}")

    # --- 4 metric cards ---
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("GEO Score", f"{geo['geo_score']}/100")
    col2.metric("AI Citation Readiness", f"{geo['ai_citation_readiness_score']}/100")
    col3.metric("AI Readability", f"{geo['ai_readability_score']}/100")
    col4.metric("Credibility", f"{authority['credibility_score']}/100")

    # --- Download buttons (results live in session_state, so clicking keeps the page) ---
    dl1, dl2 = st.columns(2)
    base_name = results["file_name"].rsplit(".", 1)[0]
    dl1.download_button(
        "Download Report (PDF)", data=results["pdf_bytes"],
        file_name=f"{base_name}_GEO_report.pdf", mime="application/pdf",
        width="stretch",
    )
    dl2.download_button(
        "Download Rewritten Content (DOCX)", data=results["docx_bytes"],
        file_name=f"{base_name}_GEO_rewrite.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        width="stretch",
    )

    # --- Tabs ---
    tabs = st.tabs([
        "Executive Summary", "Scores & Authority", "Missing FAQs", "Missing Topics",
        "Suggestions", "Rewritten Content", "Final Recommendations",
    ])

    with tabs[0]:
        st.markdown(sections["Executive Summary"]["text"] or "_No summary returned._")
        with st.expander("Content analysis details"):
            analysis = results["analysis"]
            st.markdown(f"**Document type:** {analysis['document_type']}")
            st.markdown(f"**Target audience:** {analysis['target_audience']}")
            st.markdown("**Main topics:**"); show_list(analysis["main_topics"])
            st.markdown("**Key claims:**"); show_list(analysis["key_claims"])
            st.markdown("**Summary:**"); st.write(analysis["summary"])

    with tabs[1]:
        left, right = st.columns(2)
        with left:
            st.markdown("#### GEO scores")
            st.markdown(f"**GEO Score: {geo['geo_score']}/100**. {geo['geo_score_justification']}")
            st.markdown(f"**AI Citation Readiness: {geo['ai_citation_readiness_score']}/100**. "
                        f"{geo['ai_citation_readiness_justification']}")
            st.markdown(f"**AI Readability: {geo['ai_readability_score']}/100**. {geo['ai_readability_justification']}")
            st.markdown("**Strengths**"); show_list(geo["strengths"])
            st.markdown("**Weaknesses**"); show_list(geo["weaknesses"])
            st.markdown("**Weak sections found**")
            for excerpt in results["analysis"]["weak_sections"]:
                st.markdown(f"> {excerpt}")
        with right:
            st.markdown("#### Medical authority and credibility")
            st.markdown(f"**Credibility: {authority['credibility_score']}/100**. {authority['credibility_justification']}")
            st.markdown("**Evidence signals found**"); show_list(authority["evidence_signals_found"])
            st.markdown("**Evidence signals missing**"); show_list(authority["evidence_signals_missing"])
            st.markdown("**Compliance risks**")
            if authority["compliance_risks"]:
                for risk in authority["compliance_risks"]:
                    icon = {"High": "🔴", "Medium": "🟠", "Low": "🟡"}.get(risk["severity"].capitalize(), "⚪")
                    line = f"{icon} **{risk['severity']}**: {risk['risk']}"
                    if risk["excerpt"]:
                        line += f'  \n  _"{risk["excerpt"]}"_'
                    st.markdown(line)
            else:
                st.caption("No compliance risks flagged.")
            st.markdown("**Recommendations**"); show_list(authority["recommendations"])

    with tabs[2]:
        faqs = sections["Missing FAQs"]
        if not faqs:
            st.caption("No missing FAQs found.")
        for number, faq in enumerate(faqs, start=1):
            with st.expander(f"{number}. {faq['question']}"):
                st.markdown(f"**Why it matters:** {faq['why_it_matters']}")
                st.markdown(f"**Suggested answer:** {faq['suggested_answer']}")

    with tabs[3]:
        topics = sections["Missing Medical Topics"]
        if not topics:
            st.caption("No missing medical topics found.")
        for topic in topics:
            st.markdown(f"- **{topic['topic']}**" + (f": {topic['reason']}" if topic["reason"] else ""))
        # Show the full checklist, so the user can see what was found too.
        with st.expander("Full medical topic checklist"):
            for name, hits in geo.get("topic_coverage", {}).items():
                mark = "✅" if hits > 1 else "⚠️" if hits == 1 else "❌"
                st.markdown(f"{mark} {name} ({hits} mention{'s' if hits != 1 else ''})")

    with tabs[4]:
        suggestions = sections["GEO Improvement Suggestions"]
        if not suggestions:
            st.caption("No suggestions returned.")
        for priority, icon in (("High", "🔴"), ("Medium", "🟠"), ("Low", "🟢")):
            group = [s for s in suggestions if s["priority"] == priority]
            if group:
                st.markdown(f"#### {icon} {priority} priority")
                for s in group:
                    st.markdown(f"**{s['suggestion']}**  \n"
                                f"*Reason:* {s['reason']}  \n"
                                f"*Expected impact:* {s['expected_impact']}")

    with tabs[5]:
        rewrite = results["rewrite"]
        st.info("Placeholders like [CITATION NEEDED] or [ADD CLINICAL DATA] mark places where you must "
                "add verified information before publishing.")
        for number, section in enumerate(rewrite["rewritten_sections"], start=1):
            st.markdown(f"#### Section {number}")
            before, after = st.columns(2)
            with before:
                st.markdown("**Before**")
                st.markdown(f"> {section['original_excerpt']}")
            with after:
                st.markdown("**After**")
                st.markdown(section["rewritten_text"])
            if section["changes_made"]:
                st.markdown("**Changes made:**"); show_list(section["changes_made"])
            st.divider()
        st.markdown("### Full rewritten version")
        with st.container(border=True):
            st.markdown(rewrite["full_rewritten_content"] or "_No full rewrite returned._")

    with tabs[6]:
        show_list(sections["Final Recommendations"], "No recommendations returned.")
        st.caption(DISCLAIMER)


def main():
    """Build the whole page."""
    # Page settings must come first.
    st.set_page_config(page_title="Pharma GEO Analyzer", page_icon="💊", layout="wide")

    st.title("💊 Pharma GEO Analyzer")
    st.markdown(
        "**GEO (Generative Engine Optimization)** measures how likely AI assistants such as ChatGPT, "
        "Claude, Perplexity and Google AI Overviews are to *understand, trust and cite* your content. "
        "Upload a pharmaceutical or medical document to get GEO scores, a credibility review, missing "
        "FAQs and an AI-friendly rewrite. Everything runs locally on your computer using transparent "
        "rules, so no API key or internet connection is needed."
    )

    show_sidebar()

    # --- File upload ---
    uploaded_file = st.file_uploader("Upload a document", type=["pdf", "docx", "txt"],
                                     help="PDF, DOCX or TXT, up to 10 MB.")

    text, file_name = None, None
    if uploaded_file is not None:
        file_name = uploaded_file.name
        # If a different file is uploaded, forget the old results.
        if st.session_state.get("results_file") != file_name:
            st.session_state.pop("results", None)
        try:
            full_text = extract_text(uploaded_file)
            text, was_truncated = truncate_text(full_text)
            st.success(f"**{file_name}** loaded: {len(full_text):,} characters.")
            if was_truncated:
                st.warning(
                    f"This document is long, so only the first {len(text):,} characters will be analyzed "
                    f"(limit: MAX_INPUT_CHARS={get_max_input_chars():,} in your .env file)."
                )
        except AppError as exc:
            st.error(str(exc))
        except Exception:
            logger.exception("Unexpected error while reading %s", file_name)
            st.error("Something went wrong while reading this file. Please try another file.")

    # --- Analyze button (disabled until we have usable text) ---
    if st.button("Analyze", type="primary", disabled=text is None):
        try:
            st.session_state["results"] = run_pipeline(text, file_name)
            st.session_state["results_file"] = file_name
        except AppError as exc:
            # A friendly error we wrote ourselves: safe to show.
            logger.error("Analysis failed: %s", exc)
            st.error(f"Analysis failed: {exc}")
        except Exception:
            # Anything unexpected: log the full traceback, show a friendly message.
            logger.exception("Unexpected error during analysis")
            st.error("Something unexpected went wrong during the analysis. Please try again "
                     "with another file. The terminal window shows the technical details.")

    # --- Results (kept in session_state so download clicks don't erase them) ---
    if "results" in st.session_state:
        st.divider()
        show_results(st.session_state["results"])


# Streamlit runs this file as the main script, so main() is called on "streamlit run app.py".
# Importing app.py from Python (e.g. for testing) does not start the UI.
if __name__ == "__main__":
    main()
