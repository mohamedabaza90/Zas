@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===== ZAS OneBrain =====
where python >nul 2>nul || (echo لازم تنزل Python من python.org الأول & pause & exit /b 1)
if not exist .venv python -m venv .venv
fc /b requirements.txt .venv\installed.txt >nul 2>nul
if errorlevel 1 (
  echo بنجهز البرنامج... ممكن ياخد دقيقة
  .venv\Scripts\python -m pip install -q -r requirements.txt && copy /y requirements.txt .venv\installed.txt >nul
)
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn onebrain.main:create_app --factory --port 8000
pause
