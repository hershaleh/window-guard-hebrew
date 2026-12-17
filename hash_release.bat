@echo off
cd /d "%~dp0"
if not exist "dist\ChosemHaTochnayot.exe" (
    echo Build ChosemHaTochnayot.exe first.
    pause
    exit /b 1
)
certutil -hashfile "dist\ChosemHaTochnayot.exe" SHA256 > SHA256SUMS.txt
type SHA256SUMS.txt
pause
