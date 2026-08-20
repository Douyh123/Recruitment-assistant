@echo off
chcp 65001 >nul 2>&1
title HR 招聘助手

echo.
echo  ╔══════════════════════════════════════╗
echo  ║          HR 招聘助手 启动中            ║
echo  ╚══════════════════════════════════════╝
echo.

cd /d "%~dp0"

REM 检查 Python
where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo  [错误] 未找到 Python，请先安装 Python 3.10+ 并添加到 PATH。
    pause
    exit /b 1
)

REM 检查是否已安装依赖
python -c "import fastapi, uvicorn, openai, dotenv" >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo  [提示] 首次运行，正在安装依赖...
    pip install -r requirements.txt
    if %ERRORLEVEL% neq 0 (
        echo  [错误] 依赖安装失败，请手动运行 pip install -r requirements.txt
        pause
        exit /b 1
    )
    echo  [成功] 依赖安装完成。
    echo.
)

REM 检查 .env 配置
findstr "DASHSCOPE_API_KEY=" .env >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo  [警告] 未找到 .env 配置文件，请先编辑 .env 填入 API Key。
)

echo  [启动] 服务地址：http://127.0.0.1:8000
echo  [提示] 请在浏览器中打开上述地址。
echo  [退出] 按 Ctrl+C 可停止服务。
echo.

start "" http://127.0.0.1:8000
python app.py

pause
