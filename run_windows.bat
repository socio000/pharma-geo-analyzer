@echo off
REM ============================================================
REM  Pharma GEO Analyzer - one-click start for Windows
REM  Double-click this file. The first run installs everything
REM  (takes 1-3 minutes); later runs start in a few seconds.
REM ============================================================
setlocal
cd /d "%~dp0"
title Pharma GEO Analyzer

REM If the virtual environment already works, skip straight to it.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul && goto :have_venv
    echo The existing .venv folder is broken. Recreating it...
    rmdir /s /q ".venv"
)

REM ------------------------------------------------------------
REM 1. Find a REAL Python 3.10+.
REM    Each candidate is actually run, so the fake "python" that
REM    only opens the Microsoft Store is rejected automatically.
REM ------------------------------------------------------------
:find_python
set "PYTHON="
set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"

REM a) The official "py" launcher (installed by python.org).
py -3 -c "%CHECK%" >nul 2>nul && set "PYTHON=py -3" && goto :found_python

REM b) "python" on the PATH (skipped if it is the Microsoft Store shortcut).
python -c "%CHECK%" >nul 2>nul && set "PYTHON=python" && goto :found_python

REM c) "python3" on the PATH.
python3 -c "%CHECK%" >nul 2>nul && set "PYTHON=python3" && goto :found_python

REM d) The usual install folders, in case Python is installed but not on the PATH.
for /d %%D in ("%LocalAppData%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "C:\Python3*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "%CHECK%" >nul 2>nul && set "PYTHON="%%~D\python.exe"" && goto :found_python
    )
)

REM ------------------------------------------------------------
REM 2. No usable Python: explain, and offer to install it.
REM ------------------------------------------------------------
echo.
echo ============================================================
echo  Python 3.10 or newer was not found on this computer.
echo ============================================================
echo.
echo  (If you saw a message about the Microsoft Store, that was
echo   only a shortcut, not a real Python installation.)
echo.

REM Offer an automatic install with winget (built into Windows 10/11), if available.
where winget >nul 2>nul
if errorlevel 1 goto :manual_install
if defined TRIED_WINGET goto :manual_install
choice /c YN /m " Install Python 3.12 automatically now (needs internet)"
if errorlevel 2 goto :manual_install
set "TRIED_WINGET=1"
echo.
echo Installing Python 3.12. Accept any Windows prompts that appear...
winget install --exact --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
echo.
echo Checking for Python again...
goto :find_python

:manual_install
echo.
echo  Please install Python yourself (takes about 2 minutes):
echo.
echo   1. Go to  https://www.python.org/downloads/
echo   2. Click the yellow "Download Python 3.x" button and run the file.
echo   3. IMPORTANT: on the first screen, tick
echo        "Add python.exe to PATH"
echo      at the bottom, then click "Install Now".
echo   4. When it finishes, double-click run_windows.bat again.
echo.
echo  Opening the download page in your browser...
start "" https://www.python.org/downloads/
echo.
pause
exit /b 1

:found_python
echo Using Python: %PYTHON%

REM ------------------------------------------------------------
REM 3. Create the virtual environment the first time.
REM ------------------------------------------------------------
echo Creating a virtual environment in .venv ...
%PYTHON% -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Could not create the virtual environment.
    echo Try moving this folder somewhere simple, like C:\pharma-geo-analyzer,
    echo and double-click run_windows.bat again.
    pause
    exit /b 1
)

:have_venv
REM ------------------------------------------------------------
REM 4. Install the packages the first time (or when requirements.txt changes).
REM ------------------------------------------------------------
fc /b requirements.txt .venv\installed-requirements.txt >nul 2>nul
if not errorlevel 1 goto :start_app
echo Installing packages, this can take a few minutes the first time...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Package installation failed. Check your internet connection and try again.
    pause
    exit /b 1
)
copy /y requirements.txt .venv\installed-requirements.txt >nul

:start_app
REM ------------------------------------------------------------
REM 5. Start the app. Your browser opens at http://localhost:8501
REM ------------------------------------------------------------
echo.
echo Starting Pharma GEO Analyzer... Your browser will open shortly.
echo If it does not, open http://localhost:8501 yourself.
echo To stop the app, close this window or press Ctrl+C.
echo.
".venv\Scripts\python.exe" -m streamlit run app.py
pause
