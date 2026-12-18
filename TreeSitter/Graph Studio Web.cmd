@echo off
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" -B -m streamlit run web.py --server.address 127.0.0.1 --server.port 8502 --server.headless true
if errorlevel 1 pause
