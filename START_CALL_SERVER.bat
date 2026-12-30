@echo off
setlocal
cd /d "%~dp0"
echo ======================================================
echo   SUKUNA CALL ^& LIVE ACTIVITY SERVER (port 8088)
echo ======================================================
if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo [NOTE] Created .env from .env.example — fill in your Twilio credentials!
)
if not exist "config\approved_contacts.json" (
    copy /Y "config\approved_contacts.example.json" "config\approved_contacts.json" >nul
    echo [NOTE] Created config\approved_contacts.json — put your real mobile number in E.164 format!
)

start "SUKUNA Dashboard Server" python -u -c "from core.runtime_paths import load_dotenv_if_present; load_dotenv_if_present(); from actions.ide_agent import ide_agent; import time; print(ide_agent({'action':'start_dashboard','open_browser':False})); print('Dashboard listening on http://127.0.0.1:8088'); time.sleep(86400)"
timeout /t 2 /nobreak >nul

where cloudflared >nul 2>&1
if %errorlevel%==0 (
    echo [OK] Starting Cloudflare HTTPS tunnel for port 8088...
    cloudflared tunnel --url http://127.0.0.1:8088
    goto :end
)
if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
    echo [OK] Starting Cloudflare HTTPS tunnel for port 8088...
    "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:8088
    goto :end
)
if exist "C:\Program Files\cloudflared\cloudflared.exe" (
    echo [OK] Starting Cloudflare HTTPS tunnel for port 8088...
    "C:\Program Files\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:8088
    goto :end
)
where ngrok >nul 2>&1
if %errorlevel%==0 (
    echo [OK] Starting ngrok HTTPS tunnel for port 8088...
    ngrok http 8088
    goto :end
)

echo.
echo [ACTION NEEDED] No HTTPS tunnel tool found (cloudflared / ngrok).
echo Install one with winget (free):
echo     winget install Cloudflare.cloudflared
echo   OR:
echo     winget install Ngrok.Ngrok
echo Then re-run START_CALL_SERVER.bat and paste the https://.../api/telephony/incoming
echo URL into Twilio Console -> Phone Numbers -> Voice Webhook (HTTP POST).
pause
:end
endlocal
