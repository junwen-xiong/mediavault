@echo off
chcp 65001 >nul
echo ========================================
echo   MediaVault 打包脚本
echo ========================================
echo.

REM 1. 杀掉旧进程
echo [1/4] 关闭旧进程...
taskkill /f /im MediaVault.exe >nul 2>&1
timeout /t 2 /nobreak >nul

REM 2. 构建前端
echo [2/4] 构建 Vue3 前端...
cd /d "%~dp0web"
call npx vite build
if %errorlevel% neq 0 (
    echo 前端构建失败！
    pause
    exit /b 1
)
cd /d "%~dp0"

REM 3. PyInstaller 打包
echo [3/4] PyInstaller 打包...
pyinstaller MediaVault.spec --noconfirm
if %errorlevel% neq 0 (
    echo 打包失败！
    pause
    exit /b 1
)

REM 4. 完成
echo [4/4] 完成！
echo.
echo 输出: %~dp0dist\MediaVault.exe
for %%A in ("%~dp0dist\MediaVault.exe") do echo 大小: %%~zA 字节
echo.
pause
