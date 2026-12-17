@echo off
setlocal
cd /d "%~dp0"
title Build Chosem HaTochnayot v0.6.1

for %%F in ("assets\window_guard.ico" "assets\window_guard_icon.png" "assets\tray_icon_32.png") do (
  if not exist %%F (
    echo ERROR: %%F is missing.
    pause
    exit /b 1
  )
)

python -m pip install --upgrade -r requirements-build.txt
if errorlevel 1 goto :failed

python -m py_compile window_guard.py guardian.py runtime_state.py
if errorlevel 1 goto :failed

python -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name ChosemHaTochnayot ^
  --icon "assets\window_guard.ico" ^
  --add-data "assets\window_guard.ico;assets" ^
  --add-data "assets\window_guard_icon.png;assets" ^
  --add-data "assets\tray_icon_32.png;assets" ^
  --hidden-import guardian ^
  window_guard.py
if errorlevel 1 goto :failed
echo.
echo Build completed: dist\ChosemHaTochnayot.exe (single-file distribution)
echo.
pause
exit /b 0

:failed
echo.
echo Build failed. Review the errors above.
pause
exit /b 1
