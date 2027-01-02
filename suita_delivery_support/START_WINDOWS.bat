@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  echo Python 3 launcher was not found.
  echo Please install Python 3 and run: py -3 -m pip install -r requirements.txt
  pause
  exit /b 1
)
py -3 -c "import flask, scipy" >nul 2>&1
if errorlevel 1 (
  echo Required Python packages are missing.
  echo Install them once using: py -3 -m pip install -r requirements.txt
  pause
  exit /b 1
)
start "" /min cmd /c "timeout /t 3 /nobreak >nul ^& start http://127.0.0.1:5000/matlab-comparison"
py -3 app.py
pause
