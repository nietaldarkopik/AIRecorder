@echo off
title AI Recorder Studio
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [setup] Membuat environment Python...
  uv venv --python 3.12 .venv || goto :err
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt || goto :err
)
echo.
echo  AI Recorder Studio berjalan di  http://localhost:8765
echo  (tutup jendela ini untuk mematikan)
echo.
start "" http://localhost:8765
.venv\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8765
goto :eof
:err
echo Setup gagal. Pastikan uv, ffmpeg dan yt-dlp terpasang.
pause
