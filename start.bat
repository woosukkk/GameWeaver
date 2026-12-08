@echo off
rem ASCII only: cmd.exe misreads UTF-8 batch files.
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
  echo [GameWeaver] Docker Desktop is required: https://www.docker.com/products/docker-desktop/
  pause
  exit /b 1
)
docker info >nul 2>nul
if errorlevel 1 (
  echo [GameWeaver] Start Docker Desktop first, then run this again.
  pause
  exit /b 1
)

echo [GameWeaver] Starting. The first run downloads images and may take a few minutes.
docker compose up -d --build
if errorlevel 1 (
  echo [GameWeaver] Failed to start. See the messages above.
  pause
  exit /b 1
)

echo [GameWeaver] Waiting for the server...
powershell -NoProfile -Command "for($i=0;$i -lt 90;$i++){try{Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/health -TimeoutSec 2 | Out-Null; exit 0}catch{Start-Sleep 2}}; exit 1"
if errorlevel 1 (
  echo [GameWeaver] Server is not ready yet. Check: docker compose logs app
  pause
  exit /b 1
)

start "" http://localhost:8000
echo [GameWeaver] Running at http://localhost:8000  (stop with stop.bat)
pause
