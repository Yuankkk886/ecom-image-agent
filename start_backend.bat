@echo off
chcp 65001 >nul
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 创建虚拟环境 .venv ...
    python -m venv .venv
)

echo [2/3] 安装依赖 ...
".venv\Scripts\python.exe" -m pip install -r "..\requirements.txt"

echo [3/3] 启动后端 http://localhost:8000 ...
".venv\Scripts\python.exe" -m uvicorn app.main:app --reload --port 8000
pause
