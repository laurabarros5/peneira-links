@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === 1/3 Capturando links do Telegram ===
.venv\Scripts\python.exe scripts\run_capture.py
echo.
echo === 2/3 Lendo e classificando (pode levar alguns minutos) ===
.venv\Scripts\python.exe scripts\run_worker.py
echo.
echo === 3/3 Itens para avaliacao ===
.venv\Scripts\python.exe scripts\ver_fila.py --detalhe
echo.
pause
