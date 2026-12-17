@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   MediaVault Web 前端 — 一键安装启动
echo ========================================
echo.

:: 检查 Node.js
where node >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Node.js，请先安装：https://nodejs.org
    pause
    exit /b 1
)

echo [1/2] 安装依赖（首次较慢，约30秒）...
call npm install
if %errorlevel% neq 0 (
    echo [错误] 依赖安装失败
    pause
    exit /b 1
)

echo [2/2] 启动开发服务器...
echo.
echo   浏览器打开 → http://localhost:5173/app/
echo   Ctrl+C 停止
echo.
call npm run dev

pause
