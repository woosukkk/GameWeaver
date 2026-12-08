@echo off
rem ASCII only: cmd.exe misreads UTF-8 batch files.
cd /d "%~dp0"
docker compose down
echo [GameWeaver] Stopped. Saved plans stay in the Docker volume.
pause
