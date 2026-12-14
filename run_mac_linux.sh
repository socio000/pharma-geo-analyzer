#!/usr/bin/env bash
# ============================================================
#  Pharma GEO Analyzer - one-command start for Mac and Linux
#  Run:  bash run_mac_linux.sh
#  The first run installs everything (1-3 minutes);
#  later runs start in a few seconds.
# ============================================================
set -e
cd "$(dirname "$0")"

# 1. Find Python 3.
if command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
elif command -v python >/dev/null 2>&1; then
    PYTHON=python
else
    echo "Python 3 was not found. Install Python 3.10+ from https://www.python.org/downloads/ and run this again."
    exit 1
fi

# 2. Check the version is 3.10 or newer.
if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Python 3.10 or newer is needed. You have: $("$PYTHON" --version)"
    exit 1
fi

# 3. Create the virtual environment the first time.
if [ ! -x ".venv/bin/python" ]; then
    echo "Creating a virtual environment in .venv ..."
    "$PYTHON" -m venv .venv
fi

# 4. Install the packages the first time (or when requirements.txt changes).
if ! cmp -s requirements.txt .venv/installed-requirements.txt; then
    echo "Installing packages, this can take a few minutes the first time..."
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
    cp requirements.txt .venv/installed-requirements.txt
fi

# 5. Start the app. Your browser opens at http://localhost:8501
echo ""
echo "Starting Pharma GEO Analyzer... Your browser will open shortly."
echo "To stop the app, press Ctrl+C in this window."
echo ""
exec .venv/bin/python -m streamlit run app.py
