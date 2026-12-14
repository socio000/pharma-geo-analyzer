"""
utils.py - Shared helper functions for the Pharma GEO Analyzer (offline version).

Everything runs on your own computer. There are no API calls and no internet
connection is needed. This file contains:
  * settings
  * extracting text from uploaded PDF, DOCX and TXT files
  * simple text-analysis helpers (sentences, paragraphs, headings, readability)
  * the medical topic checklist and keyword lists the agents share
  * simple text chunking
"""

import io
import logging
import os
import re
from collections import Counter

from docx import Document
from pypdf import PdfReader

# Set up a logger. Errors are written to the terminal, never shown raw to the user.
logger = logging.getLogger("pharma_geo")
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

# ----------------------------------------------------------------------------
# Settings (change these numbers if you like)
# ----------------------------------------------------------------------------

# Largest file we accept: 10 MB.
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

# Longer documents are cut to this many characters. You can also set the
# environment variable MAX_INPUT_CHARS to override it.
DEFAULT_MAX_INPUT_CHARS = 200000

# File types the app understands.
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt")


class AppError(Exception):
    """A friendly error whose message is safe to show directly to the user."""


def get_max_input_chars():
    """Return the character limit (MAX_INPUT_CHARS environment variable, or the default).

    Returns:
        An int greater than zero.
    """
    raw_value = os.getenv("MAX_INPUT_CHARS", str(DEFAULT_MAX_INPUT_CHARS)).strip()
    try:
        value = int(raw_value)
        return value if value > 0 else DEFAULT_MAX_INPUT_CHARS
    except ValueError:
        logger.warning("MAX_INPUT_CHARS=%r is not a number, using the default.", raw_value)
        return DEFAULT_MAX_INPUT_CHARS


# ----------------------------------------------------------------------------
# Shared keyword lists (edit these to tune the analysis)
# ----------------------------------------------------------------------------

# The medical topics a complete pharma page should cover, with the words that
# show a topic is present. Each entry: topic name -> list of keywords (lowercase).
MEDICAL_TOPICS = {
    "What it is and what it treats": ["indicated", "used to treat", "treats", "treatment of", "indication", "is a medicine", "is a drug", "approved for", "used for"],
    "Mechanism of action": ["works by", "mechanism", "inhibit", "blocks", "receptor", "enzyme", "binds", "acts on", "works in"],
    "Dosage and administration": ["dose", "dosage", " mg", "once a day", "once daily", "twice daily", "tablet", "capsule", "injection", "administer", "how do i take", "how to take", "take it"],
    "Side effects": ["side effect", "adverse", "nausea", "headache", "dizziness", "muscle ache", "rash", "upset stomach", "stomach upset"],
    "Contraindications": ["contraindicat", "should not take", "do not take", "must not", "should not use", "not recommended for", "who should not"],
    "Warnings and precautions": ["warning", "precaution", "boxed warning", "serious risk", "risk of", "caution", "tell your doctor if"],
    "Drug interactions": ["interact", "interaction", "grapefruit", "other medicines", "other medications", "alcohol"],
    "Special populations": ["pregnan", "breastfeed", "children", "pediatric", "paediatric", "elderly", "older adults", "kidney", "renal", "liver disease", "hepatic"],
    "Clinical trial evidence": ["clinical trial", "randomized", "randomised", "placebo", "phase 2", "phase 3", "phase ii", "phase iii", "study found", "participants", "endpoint"],
    "Regulatory status": ["fda", "ema", "mhra", "cdsco", "approved", "approval", "authorized", "authorised", "licensed"],
    "Overdose and missed dose": ["overdose", "missed dose", "miss a dose", "took too much", "take too much"],
    "Storage": ["store ", "storage", "room temperature", "refrigerat"],
    "When to seek medical help": ["call your doctor", "seek medical", "emergency", "talk to your doctor", "ask your doctor", "contact your doctor"],
}

# Absolute or promotional words that are risky in pharma content.
ABSOLUTE_TERMS = [
    "cure", "cures", "cured", "guaranteed", "guarantee", "100%", "completely safe", "totally safe",
    "no side effects", "risk-free", "risk free", "miracle", "revolutionary", "breakthrough",
    "the best", "best treatment", "safe for everyone", "safe for almost everyone", "very safe",
    "perfectly safe", "always works", "never fails", "instant relief", "proven to cure",
]

# Vague phrases that make content hard for AI to cite.
VAGUE_PHRASES = [
    "studies show", "research shows", "many patients", "many people", "lots of people",
    "some people say", "experts agree", "doctors recommend", "it is believed", "amazing results",
    "thousands of people", "millions of people", "a lot of", "very effective", "highly effective",
    "significantly better", "is known to", "may help with", "and more",
]

# Words that suggest off-label promotion.
OFF_LABEL_PHRASES = ["off-label", "off label", "also used for", "can also treat", "may also treat", "also helps with", "unapproved use"]

# Comparative claims that need head-to-head evidence.
COMPARATIVE_PHRASES = ["better than", "superior to", "more effective than", "safer than", "works faster than", "outperforms"]

# Patterns that show the content cites sources.
CITATION_PATTERNS = [
    r"\bet al\.?", r"\bdoi[:\s]", r"\[\d+\]", r"\(\d{4}\)", r"^references\b", r"^sources?\b", r"^bibliography\b",
    r"\b(nejm|new england journal|lancet|jama|bmj|nature|pubmed|cochrane)\b", r"\bguideline", r"\bjournal\b",
    r"https?://",
]

# Patterns for clinical-trial references.
TRIAL_PATTERNS = [r"\bNCT\d{8}\b", r"\bphase\s+(1|2|3|4|i|ii|iii|iv)\b", r"\brandomi[sz]ed\b", r"\bplacebo\b", r"\bdouble[- ]blind\b", r"\bclinical trial"]

# Regulatory bodies and approval language.
REGULATORY_PATTERNS = [r"\bFDA\b", r"\bEMA\b", r"\bMHRA\b", r"\bCDSCO\b", r"\bHealth Canada\b", r"\bTGA\b", r"\bapproved\b", r"\bapproval\b"]

# Author / reviewer credentials.
CREDENTIAL_PATTERNS = [r"\bM\.?D\.?\b", r"\bPh\.?D\.?\b", r"\bPharm\.?D\.?\b", r"\bR\.?N\.?\b", r"\bMBBS\b", r"\bDr\.\s+[A-Z]", r"\breviewed by\b", r"\bwritten by\b", r"\bauthor\b"]

# Dates.
DATE_PATTERNS = [
    r"\b(19|20)\d{2}\b",
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}",
    r"\b(last updated|updated on|published on|reviewed on)\b",
]

# Drug-name endings (helps spot medicine names).
DRUG_SUFFIXES = ("mab", "nib", "statin", "pril", "sartan", "olol", "azole", "cillin", "mycin", "vir", "tide", "gliptin", "gliflozin", "parin", "dronate", "prazole", "oxetine", "afil", "lukast", "cycline", "floxacin", "dipine", "semide", "lumab", "zumab", "ximab")

# Common English words ignored when finding keywords.
STOPWORDS = set("""
a about above after again against all almost also am an and any are as at be because been before being below
between both but by can could did do does doing don down during each few for from further had has have having
he her here hers him his how i if in into is it its itself just let like may me might more most much must my
no nor not now of off on once only or other our out over own per same she should so some such than that the
their them then there these they this those through to too under until up upon us very was we were what when
where which while who whom why will with within without would you your yours yourself also however therefore
often usually take taking get gets one two three use used using people person patient patients doctor doctors
help helps time times day days make makes many well even new may can cannot dont doesn't don't it's i'm you're
""".split())


# ----------------------------------------------------------------------------
# Text extraction
# ----------------------------------------------------------------------------

def clean_text(text):
    """Tidy up extracted text: normalize line endings and remove extra blank space.

    Args:
        text: the raw text string.

    Returns:
        The cleaned text string.
    """
    # Use one style of line ending everywhere.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Remove invisible "null" characters that sometimes appear in PDFs.
    text = text.replace("\x00", "")
    # Collapse runs of spaces and tabs into a single space.
    text = re.sub(r"[ \t]+", " ", text)
    # Strip spaces at the start and end of each line.
    text = "\n".join(line.strip() for line in text.split("\n"))
    # Allow at most one empty line between paragraphs.
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _read_pdf(data):
    """Extract text from PDF bytes using pypdf.

    Args:
        data: the file contents as bytes.

    Returns:
        The text of all pages joined together.
    """
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        logger.exception("Could not open PDF")
        raise AppError("This PDF could not be opened. It may be damaged or password-protected.") from exc

    # Password-protected PDFs: try an empty password, which works for many files.
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise AppError("This PDF is password-protected. Please upload an unlocked copy.") from exc

    # Read every page and keep the text.
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def _read_docx(data):
    """Extract text from DOCX bytes using python-docx (paragraphs and tables).

    Word headings are marked with "## " so the analysis can see the document's structure.

    Args:
        data: the file contents as bytes.

    Returns:
        The document text.
    """
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        logger.exception("Could not open DOCX")
        raise AppError("This Word file could not be opened. Please check that it is a valid .docx file.") from exc

    parts = []
    for paragraph in document.paragraphs:
        style_name = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
        # Keep headings recognizable, and keep bullets as "- " lines.
        if style_name.startswith("heading") or style_name == "title":
            parts.append("\n## " + paragraph.text)
        elif "list" in style_name and paragraph.text.strip():
            parts.append("- " + paragraph.text)
        else:
            parts.append(paragraph.text)

    # Text inside tables (each row becomes one line, cells separated by " | ").
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))

    return "\n".join(parts)


def _read_txt(data):
    """Decode TXT bytes: try UTF-8 first, then fall back to latin-1.

    Args:
        data: the file contents as bytes.

    Returns:
        The decoded text.
    """
    try:
        # "utf-8-sig" is UTF-8 that also removes a byte-order mark if there is one.
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # latin-1 can decode any byte, so this never fails.
        return data.decode("latin-1")


def extract_text(uploaded_file):
    """Extract clean text from an uploaded PDF, DOCX or TXT file.

    Args:
        uploaded_file: a Streamlit UploadedFile, or any object with a ``name``
            attribute and a ``getvalue()`` (or ``read()``) method.

    Returns:
        The cleaned text of the document.

    Raises:
        AppError: if the file is empty, too large, an unsupported type, or has
            no extractable text (for example a scanned PDF).
    """
    file_name = getattr(uploaded_file, "name", "uploaded file")
    extension = os.path.splitext(file_name)[1].lower()

    # 1. Check the file type.
    if extension not in SUPPORTED_EXTENSIONS:
        raise AppError(f"Unsupported file type '{extension or 'unknown'}'. Please upload a PDF, DOCX or TXT file.")

    # 2. Read the raw bytes.
    data = uploaded_file.getvalue() if hasattr(uploaded_file, "getvalue") else uploaded_file.read()

    # 3. Check the size.
    if not data:
        raise AppError("The uploaded file is empty.")
    if len(data) > MAX_FILE_SIZE_BYTES:
        raise AppError(f"The file is {len(data) / (1024 * 1024):.1f} MB. The maximum size is 10 MB.")

    # 4. Extract the text with the right reader for the file type.
    if extension == ".pdf":
        text = _read_pdf(data)
    elif extension == ".docx":
        text = _read_docx(data)
    else:
        text = _read_txt(data)

    # 5. Clean the text and make sure something useful is left.
    text = clean_text(text)
    if len(text) < 20:
        if extension == ".pdf":
            raise AppError(
                "No text could be extracted from this PDF. It is probably a scanned image. "
                "Please run it through OCR (text recognition) first, or upload a DOCX or TXT version."
            )
        raise AppError("No readable text was found in this file.")
    return text


def truncate_text(text, max_chars=None):
    """Shorten text to at most ``max_chars`` characters.

    Args:
        text: the document text.
        max_chars: the character limit (defaults to get_max_input_chars()).

    Returns:
        A tuple ``(text, was_truncated)``. The UI uses ``was_truncated`` to warn the user.
    """
    if max_chars is None:
        max_chars = get_max_input_chars()
    if len(text) <= max_chars:
        return text, False
    # Cut at the last line break before the limit, so we don't stop mid-sentence.
    cut = text.rfind("\n", 0, max_chars)
    if cut < max_chars * 0.8:
        cut = max_chars
    return text[:cut].rstrip(), True


def chunk_text(text, chunk_size=8000, overlap=200):
    """Split long text into overlapping chunks.

    Args:
        text: the text to split.
        chunk_size: maximum characters per chunk.
        overlap: how many characters each chunk shares with the previous one.

    Returns:
        A list of text chunks.
    """
    if chunk_size <= overlap:
        raise ValueError("chunk_size must be larger than overlap")
    chunks, start = [], 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        # Prefer to end a chunk at a paragraph break.
        if end < len(text):
            paragraph_break = text.rfind("\n\n", start, end)
            if paragraph_break > start + chunk_size // 2:
                end = paragraph_break
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - overlap
    return [chunk for chunk in chunks if chunk]


# ----------------------------------------------------------------------------
# Text-analysis helpers used by the agents
# ----------------------------------------------------------------------------

def is_list_item(line):
    """Return True if the line is a bullet or numbered list item."""
    return bool(re.match(r"^\s*([-*•▪◦]|\d+[.)])\s+", line))


def is_heading(line):
    """Guess whether a line is a heading.

    A heading is a Markdown "#" line, or a short line (1-12 words) that does not
    end like a normal sentence, or a short line that ends with a question mark.

    Args:
        line: one line of text.

    Returns:
        True if the line looks like a heading.
    """
    line = line.strip()
    if not line:
        return False
    if line.startswith("#"):
        return True
    if is_list_item(line):
        return False
    words = line.split()
    if not 1 <= len(words) <= 12 or len(line) > 90:
        return False
    if line.endswith("?"):
        return True
    if line[-1] in ".,;:!" or line.islower():
        return False
    # The line starts with a capital letter (or is all capitals).
    return line.isupper() or line[0].isupper()


def heading_text(line):
    """Return a heading line without Markdown "#" marks."""
    return line.strip().lstrip("#").strip()


def split_paragraphs(text):
    """Split text into paragraphs (blocks separated by empty lines), without headings.

    Args:
        text: the document text.

    Returns:
        A list of paragraph strings.
    """
    paragraphs = []
    for block in re.split(r"\n\s*\n", text):
        lines = [line for line in block.split("\n") if line.strip() and not is_heading(line)]
        if lines:
            paragraphs.append(" ".join(lines).strip())
    return paragraphs


def split_sentences(text):
    """Split text into sentences. Headings are skipped; list items count as sentences.

    Args:
        text: any text.

    Returns:
        A list of sentence strings.
    """
    sentences = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or is_heading(line):
            continue
        line = re.sub(r"^([-*•▪◦]|\d+[.)])\s+", "", line)
        # Split after . ! ? when followed by a space and a capital letter or number.
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", line):
            if len(part.split()) >= 3:
                sentences.append(part.strip())
    return sentences


def get_sections(text):
    """Split the document into (heading, body) sections.

    Text before the first heading gets the heading "Introduction".

    Args:
        text: the document text.

    Returns:
        A list of ``(heading, body_text)`` tuples. A heading with no body
        (such as the document title) is kept with an empty body.
    """
    sections, current_heading, current_lines = [], "Introduction", []
    for line in text.split("\n"):
        if is_heading(line):
            if any(l.strip() for l in current_lines) or current_heading != "Introduction":
                sections.append((current_heading, "\n".join(current_lines).strip()))
            current_heading, current_lines = heading_text(line), []
        else:
            current_lines.append(line)
    if any(l.strip() for l in current_lines):
        sections.append((current_heading, "\n".join(current_lines).strip()))
    return sections


def words_of(text):
    """Return the lowercase words in the text."""
    return re.findall(r"[a-zA-Z][a-zA-Z'\-]*", text.lower())


def count_syllables(word):
    """Roughly count the syllables in an English word (good enough for readability scores)."""
    word = word.lower().strip("'-")
    if len(word) <= 3:
        return 1
    word = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", word)
    word = re.sub(r"^y", "", word)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", word)))


def flesch_reading_ease(text):
    """Calculate the Flesch Reading Ease score (higher = easier; 60+ is plain English).

    Args:
        text: any text.

    Returns:
        A float, usually between 0 and 100.
    """
    sentences = split_sentences(text) or [text]
    words = words_of(" ".join(sentences))
    if not words:
        return 0.0
    syllables = sum(count_syllables(w) for w in words)
    return 206.835 - 1.015 * (len(words) / len(sentences)) - 84.6 * (syllables / len(words))


def count_matches(text, patterns, flags=re.IGNORECASE | re.MULTILINE):
    """Count how many times any of the regex patterns appear in the text."""
    return sum(len(re.findall(pattern, text, flags)) for pattern in patterns)


def find_phrases(text, phrases):
    """Find which phrases from a list appear in the text (whole words, case-insensitive).

    Args:
        text: the text to search.
        phrases: list of lowercase phrases.

    Returns:
        A list of the phrases that were found.
    """
    lower = text.lower()
    found = []
    for phrase in phrases:
        pattern = r"(?<![a-z])" + re.escape(phrase.strip()) + r"(?![a-z])"
        if re.search(pattern, lower):
            found.append(phrase)
    return found


def sentences_with_keywords(text, keywords, limit=3):
    """Return up to ``limit`` sentences that contain any of the keywords (simple substring match).

    Args:
        text: the text to search.
        keywords: list of lowercase keywords (word starts such as "pregnan" work too).
        limit: maximum number of sentences to return.

    Returns:
        A list of sentences.
    """
    results = []
    for sentence in split_sentences(text):
        lower = " " + sentence.lower() + " "
        if any(keyword in lower for keyword in keywords):
            results.append(sentence)
            if len(results) >= limit:
                break
    return results


def topic_coverage(text):
    """Check which medical topics from MEDICAL_TOPICS the document covers.

    Args:
        text: the document text.

    Returns:
        A dict of topic -> number of keyword hits (0 means missing).
    """
    lower = " " + text.lower() + " "
    return {topic: sum(lower.count(keyword) for keyword in keywords) for topic, keywords in MEDICAL_TOPICS.items()}


def top_keywords(text, limit=10):
    """Find the most frequent meaningful words and two-word phrases.

    Args:
        text: the document text.
        limit: how many to return.

    Returns:
        A list of keywords, most frequent first.
    """
    words = [w for w in words_of(text) if len(w) > 3 and w not in STOPWORDS]
    singles = Counter(words)
    pairs = Counter(f"{a} {b}" for a, b in zip(words, words[1:]) if a != b)
    # Two-word phrases that appear at least twice come first.
    keywords = [pair for pair, count in pairs.most_common(limit) if count >= 2]
    for word, _ in singles.most_common(limit * 2):
        if not any(word in keyword.split() for keyword in keywords):
            keywords.append(word)
    return keywords[:limit]


def find_main_subject(text):
    """Guess the main product or condition the document is about.

    Looks for drug-like names first (e.g. words ending in -statin or -mab),
    then the most frequent capitalized word that is not at the start of a sentence.

    Args:
        text: the document text.

    Returns:
        A short string such as "Lipitorex", or "this treatment" if nothing is found.
    """
    capitalized = Counter()
    for sentence in split_sentences(text):
        tokens = re.findall(r"[A-Za-z][A-Za-z\-]+", sentence)
        for position, token in enumerate(tokens):
            if position > 0 and token[0].isupper() and not token.isupper() and len(token) > 3 and token.lower() not in STOPWORDS:
                capitalized[token] += 1
    # Words in headings count too.
    for heading, _ in get_sections(text):
        for token in re.findall(r"[A-Z][a-z][A-Za-z\-]+", heading):
            if token.lower() not in STOPWORDS:
                capitalized[token] += 1
    # Prefer names that look like medicines.
    drug_like = [w for w, _ in capitalized.most_common() if w.lower().endswith(DRUG_SUFFIXES)]
    if drug_like:
        return drug_like[0]
    if capitalized:
        word, count = capitalized.most_common(1)[0]
        if count >= 2:
            return word
    return "this treatment"


def shorten(text, max_chars=280):
    """Cut text to ``max_chars`` characters at a word boundary, adding "..." if cut."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit(" ", 1)[0] + "..."


def clamp_score(value):
    """Round a number and keep it between 0 and 100."""
    return int(max(0, min(100, round(value))))
