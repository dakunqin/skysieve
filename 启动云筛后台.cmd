@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -Command "if (-not (Test-NetConnection 127.0.0.1 -Port 8790 -InformationLevel Quiet -WarningAction SilentlyContinue)) {Start-Process -WindowStyle Hidden -FilePath '.\.venv\Scripts\python.exe' -ArgumentList '-m','skysieve.admin'; Start-Sleep -Seconds 3}"
start "" "http://127.0.0.1:8790/"
