@echo off
chcp 65001 >nul
cd /d "%~dp0backend"

if not exist ".env" (
    if exist "..\.env.example" (
        copy /Y "..\.env.example" ".env" >nul
        echo [提示] 已创建 backend\.env
        echo 请先编辑 backend\.env，填写 DEEPSEEK_API_KEY、IMAGE_API_KEY 等配置，
        echo 并修改 ADMIN_PASSWORD、EMPLOYEE_PASSWORD 与 AUTH_SECRET。
        echo 保存后重新运行 start_backend.bat。
        pause
        exit /b 1
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 创建虚拟环境 .venv ...
    python -m venv .venv
)

echo [2/3] 安装依赖 ...
".venv\Scripts\python.exe" -m pip install -r "..\requirements.txt"

echo [3/3] 启动后端 http://localhost:8000 ...
".venv\Scripts\python.exe" -m uvicorn app.main:app --reload --port 8000
pause
