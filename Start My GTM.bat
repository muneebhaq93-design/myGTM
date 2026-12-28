@echo off
REM Double-click this file to start My GTM on Windows.
REM It opens the dashboard in your browser. Close this window to stop My GTM.

title My GTM
REM Go to the folder this file is in (the My GTM folder), wherever that is.
cd /d "%~dp0"

REM Check that Python is installed (see the README Quick start).
where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.13 from python.org and tick "Add Python to PATH".
    pause
    exit /b 1
)

REM If My GTM is already running, just open it in the browser.
netstat -an | findstr /r /c:":8501 .*LISTENING" >nul
if not errorlevel 1 (
    echo My GTM is already running. Opening it in your browser.
    start "" http://localhost:8501
    timeout /t 3 >nul
    exit /b 0
)

echo Starting My GTM... your browser will open in a few seconds.
echo Keep this window open while you use My GTM. Close it to stop.
echo.

REM Open the browser after a short wait, so the dashboard is ready when the page loads.
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start "" http://localhost:8501"

REM Start the dashboard. "headless" skips Streamlit's first-run email question;
REM the line above opens the browser instead.
python -m streamlit run app.py --server.port 8501 --server.headless true

REM If Streamlit stops with an error, keep the window open so you can read it.
pause
