# 💊 Pharma GEO Analyzer

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![Streamlit](https://img.shields.io/badge/Streamlit-app-red) ![Offline](https://img.shields.io/badge/runs-100%25%20offline-green) ![Cost](https://img.shields.io/badge/cost-free-brightgreen)

**Is your medical content ready for AI search?** More and more people ask ChatGPT, Perplexity or Google AI
Overviews about medicines instead of searching the web. This app scores pharmaceutical, healthcare and
biotech content for **GEO (Generative Engine Optimization)**: how likely AI assistants are to understand,
trust and cite it. It then rewrites the content to be clearer, more balanced and easier to cite.

**It runs completely on your own laptop.** There's no API key, no account, no internet connection
needed after installation, and no cost. Your documents never leave your computer.

![Pharma GEO Analyzer: upload a document and get four scores](docs/screenshot-home.png)

## Highlights

- **Four scores (0-100):** GEO Score, AI Citation Readiness, AI Readability and Medical Credibility
- **Six rule-based "agents"** that analyze content, score it, find missing FAQs and topics, review
  medical authority, rewrite the text, and write a report
- **Compliance checks** that flag promotional or absolute claims such as "cures" or "100% safe"
- **Downloads:** a full PDF report and the rewritten content as a Word (DOCX) file
- **Transparent and predictable:** every rule is plain Python you can read and tune
- **Tech stack:** Python, Streamlit, pypdf, python-docx, ReportLab

![Scores, strengths, weaknesses and compliance risks](docs/screenshot-scores.png)

## What the app does

1. You upload one **PDF, DOCX or TXT** file.
2. You click **Analyze**.
3. Six "agents" (plain Python functions using transparent rules) review the document one after another:

   | # | Agent | What it does |
   |---|-------|--------------|
   | 1 | Content Analyzer | Finds the document type, audience, topics, key claims and weak passages, and writes a summary |
   | 2 | GEO Scorer | Gives a GEO score, an AI Citation Readiness score and an AI Readability score (0-100) using a fixed rubric |
   | 3 | FAQ Discovery | Lists 8-12 questions the document should answer, and the medical topics it is missing |
   | 4 | Medical Authority Reviewer | Rates credibility, finds evidence signals and flags compliance risks |
   | 5 | Content Rewriter | Rewrites risky or vague wording, adds structure, a glossary and an FAQ block, with placeholders instead of invented data |
   | 6 | Report Generator | Writes the executive summary, prioritized suggestions and final recommendations |

4. The report appears on the page within seconds.
5. You can download the **full report as a PDF** and the **rewritten content as a Word (DOCX) file**.

### How does it work without AI?

Each agent uses rules you can read and change:

- **Keyword checklists:** for 13 medical topics (side effects, dosage, contraindications, interactions
  and so on), for risky words ("cures", "100% safe"), for vague phrases ("studies show") and for
  evidence signals (citations, FDA/EMA, NCT trial numbers, author credentials, dates).
- **Measurements:** headings, paragraph length, lists, sentence length and the Flesch reading-ease
  score, a standard readability formula.
- **A fixed scoring rubric:** every score starts at 50, gains 10 points for each good signal and loses
  10 for each problem, so the same document always gets the same score.
- **Rewrite rules:** find-and-replace rules that make wording balanced, split long paragraphs, turn
  lists into bullets, and add placeholders such as `[CITATION NEEDED]`.

All the lists and rules are at the top of each agent file. For example, `REPLACEMENT_RULES` is in
`rewriter.py` and `MEDICAL_TOPICS` is in `utils.py`, so you can tune them for your own content.

The trade-off: rules are fast, free and predictable, but they don't really understand meaning the way
an AI model does. Treat the results as a structured checklist and starting draft, not as expert
judgment.

## What is GEO?

**GEO (Generative Engine Optimization)** is like SEO, but for AI assistants such as ChatGPT, Claude,
Perplexity and Google AI Overviews. Instead of "will Google rank this page?", GEO asks:

- Can an AI **understand** this content? (clear structure, headings, plain language, definitions)
- Will an AI **trust** it? (sources, clinical evidence, author credentials, dates, safety information)
- Will an AI **cite** it? (clear, quotable facts, statistics, named entities, direct answers)

## Folder structure

```
pharma-geo-analyzer/
├── run_windows.bat      # double-click to start on Windows
├── run_mac_linux.sh     # run "bash run_mac_linux.sh" to start on Mac or Linux
├── app.py               # Streamlit UI: upload, Analyze button, show results, downloads
├── analyzer.py          # Agent 1 (Content Analyzer) and Agent 4 (Medical Authority Reviewer)
├── geo_scorer.py        # Agent 2 (GEO Scorer)
├── faq_generator.py     # Agent 3 (FAQ Discovery Agent)
├── rewriter.py          # Agent 5 (Content Rewriter)
├── report_generator.py  # Agent 6 (Report Generator) plus PDF and DOCX export
├── utils.py             # file reading, text analysis helpers, shared keyword lists
├── docs/                # screenshots used in this README
├── samples/
│   └── sample_pharma_article.txt   # a small fictional test document
├── .streamlit/
│   └── config.toml      # app settings (no email prompt, no usage statistics)
├── requirements.txt     # the Python packages the app needs
├── .gitignore
└── README.md            # this file
```

## Quick start (easiest way)

You only need **Python 3.10 or newer**. If you don't have it, see Step 1 below.

First download the code: on GitHub click the green **Code** button > **Download ZIP** (or use `git clone`).

**Windows:** unzip the folder (right-click the zip > *Extract All*), then **double-click
`run_windows.bat`** inside the extracted folder. If Python is missing, the script offers to install it
for you.

**Mac / Linux:** unzip the folder, open Terminal in it, and run:

```bash
bash run_mac_linux.sh
```

The first time, the script creates a private Python environment and installs the packages, which
takes 1 to 3 minutes and needs internet. After that it starts in a few seconds and works offline.
Your browser opens at <http://localhost:8501>. To stop the app, close the window or press **Ctrl+C**.

## Manual setup (step by step)

Use this if you prefer to type the commands yourself, or if the quick start doesn't work.

### Step 1: Install Python

- **Windows:** download it from <https://www.python.org/downloads/>. In the installer, tick
  **"Add python.exe to PATH"** before clicking *Install Now*.
- **Mac:** download it from <https://www.python.org/downloads/>, or use Homebrew: `brew install python`.
- **Linux:** usually already installed. If not, on Ubuntu/Debian run
  `sudo apt install python3 python3-venv python3-pip`.

Check it worked in a terminal (Windows: *Command Prompt*; Mac: *Terminal*):

```bash
python --version      # Windows
python3 --version     # Mac / Linux
```

### Step 2: Open a terminal in the project folder

```bash
cd path/to/pharma-geo-analyzer
```

### Step 3: Create and activate a virtual environment

A virtual environment keeps this project's packages separate from the rest of your computer.

**Windows:**

```bat
python -m venv .venv
.venv\Scripts\activate
```

> If PowerShell says running scripts is disabled, use *Command Prompt* instead, or run
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

**Mac / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

You will see `(.venv)` at the start of the terminal line when it's active.

### Step 4: Install the packages

```bash
pip install -r requirements.txt
```

### Step 5: Run the app

```bash
streamlit run app.py
```

## How to use the app

1. Start the app (quick start or manual setup).
2. Click **Browse files** and choose a PDF, DOCX or TXT file (up to 10 MB). Try
   `samples/sample_pharma_article.txt` first.
3. Check the file name and character count shown under the uploader.
4. Click **Analyze**. A progress bar shows the 6 agents working, which takes a few seconds.
5. Read the results: four score cards at the top, then the tabs
   *Executive Summary, Scores & Authority, Missing FAQs, Missing Topics, Suggestions, Rewritten
   Content, Final Recommendations*.
6. Click **Download Report (PDF)** and **Download Rewritten Content (DOCX)**.
7. In the rewritten content, replace every placeholder such as `[CITATION NEEDED]` or
   `[ADD CLINICAL DATA]` with verified information. The app never invents clinical data.

## Optional setting

Very long documents are cut to 200,000 characters, and the app warns you when that happens. To change
the limit, edit `DEFAULT_MAX_INPUT_CHARS` in `utils.py`.

## Troubleshooting

**"Python was not found; run without arguments to install from the Microsoft Store..." (Windows)**
This means Python is not installed. Windows only has a shortcut that points to the Microsoft Store.
`run_windows.bat` detects this. It offers to install Python for you automatically (press **Y**), or
opens the download page. To install it yourself:

1. Go to <https://www.python.org/downloads/> and click the yellow **Download Python 3.x** button.
2. Run the downloaded file. On the first screen, **tick "Add python.exe to PATH"** at the bottom, then
   click **Install Now**.
3. When it finishes, double-click `run_windows.bat` again.

If the message still appears after installing, turn off the two *python.exe* / *python3.exe* entries
under *Settings > Apps > Advanced app settings > App execution aliases*, then try again.
The script also finds Python installed without "Add to PATH", so a restart usually isn't needed.

**"Could not create the virtual environment" (Windows)**
Usually the same cause as above: install Python first. If Python is installed, move the project folder
to a simple location such as `C:\pharma-geo-analyzer` (some cloud-synced or very long folder paths
cause problems) and run the script again.

**`bash: run_mac_linux.sh: Permission denied`**
Run it with `bash run_mac_linux.sh`, not `./run_mac_linux.sh`.

**"No text could be extracted from this PDF"**
The PDF is a scanned image, so there is no text to read. Run it through OCR (text recognition), for
example in Adobe Acrobat (*Scan & OCR*) or a free OCR tool, or upload a DOCX or TXT version.

**`ModuleNotFoundError: No module named 'streamlit'` (or another module)**
The virtual environment is not active, or the packages are not installed. Activate it (Step 3) and run
`pip install -r requirements.txt` again, or just use the run script.

**`'streamlit' is not recognized as an internal or external command`**
Same cause as above. You can also run `python -m streamlit run app.py`.

**Port 8501 is already in use**
The app is probably already running in another window. Close it, or run
`streamlit run app.py --server.port 8502`.

**The scores seem off for my document**
The rules are general. Edit the keyword lists at the top of `utils.py` and the agent files to fit your
content, for example by adding your product's terms to `MEDICAL_TOPICS` or `GLOSSARY`.

For any other error, look at the terminal window where the app is running, which shows the full
technical details.

## Cost

Free. Everything runs locally and no paid service is used.

## Medical disclaimer

**Automated, rule-based analysis. Not medical or regulatory advice. Review all content with qualified
medical, legal and regulatory experts before publishing.**

Every score, suggestion and rewrite must be checked by qualified people. All promotional or
educational pharmaceutical content must go through your organization's medical, legal and regulatory
(MLR) review before publication.
