@echo off
rem Serves this folder on http://localhost:8765 and opens it in the browser.
rem Opening index.html directly (file://) blocks the colour picker, so use this instead.
rem Keep this window open while you use the website. Set NO_BROWSER=1 to start without opening it.
cd /d "%~dp0"
set "PYTHON=py"
py --version >nul 2>&1 || set "PYTHON=python"
%PYTHON% --version >nul 2>&1 || goto nopython
rem The browser opens two seconds later, when the server is ready.
if not defined NO_BROWSER start "" /b cmd /c "ping -n 3 127.0.0.1 >nul & start http://localhost:8765/"
%PYTHON% -m http.server 8765 --bind 127.0.0.1
echo.
echo The website has stopped. If it never opened, it may already be running in another window.
pause
exit /b
:nopython
echo Python was not found, so the website cannot start.
pause