@echo off
title OQRA v3.0 Live Canvas Extractor
cd /d "%~dp0"

"C:\ProgramData\miniconda3\python.exe" canvas_api_to_oqra.py

echo.
echo Press any key to close this window...
pause >nul