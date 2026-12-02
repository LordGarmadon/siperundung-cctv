@echo off
rem Jalankan SIPERUNDUNG lokal + kamera AI. Argumen tambahan diteruskan ke app.py,
rem contoh:  run.bat --source video.mp4    atau    run.bat --no-camera
cd /d "%~dp0"
start "" http://127.0.0.1:5000
".venv\Scripts\python.exe" app.py %*
pause
