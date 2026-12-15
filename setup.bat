@echo off
chcp 65001 >nul
title 空調報價系統 - 環境安裝
cd /d "%~dp0"

echo ============================================
echo   📊 空調報價系統 - 環境安裝
echo ============================================
echo.

REM 建立 venv（若不存在）
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 建立虛擬環境...
    uv venv .venv
    if errorlevel 1 (
        echo [錯誤] 請先安裝 uv（pip install uv）
        pause
        exit /b 1
    )
) else (
    echo [1/3] 虛擬環境已存在 ✓
)

REM 安裝套件
echo [2/3] 安裝套件...
uv pip install --python .venv\Scripts\python.exe fastapi "uvicorn[standard]" openpyxl pytest httpx python-multipart pillow

REM 安裝完成
echo [3/3] 安裝完成 ✓
echo.
echo   請執行 start.bat 啟動系統
echo.
pause
