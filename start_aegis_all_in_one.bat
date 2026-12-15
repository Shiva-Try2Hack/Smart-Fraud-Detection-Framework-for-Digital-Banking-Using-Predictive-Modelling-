@echo off
title Aegis - Complete Stack Launcher (Server + Desktop UI + Cloudflare Tunnel)
color 0A
echo =========================================================================
echo    Aegis - FULL SERVER + MONITORING UI + CLOUDFLARE LAUNCHER
echo =========================================================================
echo.

echo [*] Launching Cloudflare Tunnel for Public Mobile App Access...
start "AEGIS Cloudflare Tunnel" cmd /c "cloudflared.exe tunnel --url http://127.0.0.1:8000"

echo [*] Launching Server Admin Surveillance GUI...
start "AEGIS Surveillance GUI" cmd /c "python server_ui.py"

echo [*] Launching FastAPI Backend Server...
call start_aegis_247_server.bat
