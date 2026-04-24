@echo off
SET CHROME1="C:\Program Files\Google\Chrome\Application\chrome.exe"
SET CHROME2="C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
SET PROFILE=C:\tmp\chrome-profile

IF EXIST %CHROME1% (
    echo Starting Chrome with remote debugging on port 9222...
    start "" %CHROME1% --remote-debugging-port=9222 --user-data-dir=%PROFILE%
    echo Chrome launched. Keep this window open and start the agent with: python webhook_listener.py
    goto done
)

IF EXIST %CHROME2% (
    echo Starting Chrome with remote debugging on port 9222...
    start "" %CHROME2% --remote-debugging-port=9222 --user-data-dir=%PROFILE%
    echo Chrome launched. Keep this window open and start the agent with: python webhook_listener.py
    goto done
)

echo ERROR: Chrome not found. Install Google Chrome or update the path in this script.
pause
exit /b 1

:done
