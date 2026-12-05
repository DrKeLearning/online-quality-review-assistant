@echo off
title OQRA v3.0 Live Canvas Extractor
cd /d "%~dp0"

"PASTE_YOUR_PYTHON_EXE_PATH_HERE" canvas_api_to_oqra.py

echo.
echo Press any key to close this window...
pause >nul
