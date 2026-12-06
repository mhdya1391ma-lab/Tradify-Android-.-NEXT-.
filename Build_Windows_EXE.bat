@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
 echo Python 3.10+ not found. Install Python and enable Add to PATH.
 pause
 exit /b 1
)
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
py -m PyInstaller --noconfirm --clean --onefile --windowed --name Tradify tradify.py
if exist dist\Tradify.exe (
 echo Build successful: dist\Tradify.exe
) else (
 echo Build failed. Review errors above.
)
pause
